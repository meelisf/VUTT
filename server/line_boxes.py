"""Reakastide hoidla (#897): `data/{slug}/_line_boxes.json`, gitis (ADR 0040).

Tõde = viimane COMMITITUD seis. `git_ops.commit_add_and_remove` kirjutab faili enne
commitit ja vea korral jätab uue sisu tööpuusse — seepärast taastab `put_entries`
faili HEAD-ist ise ning käivitusel teeb sama `recover_uncommitted_all`.
Teosepõhine lukk (mitte `work_lock`): tuvastus kestab minuteid ja vahekommitid
ning ülevaatuse PUT kirjutavad sama faili.
"""
import hashlib
import json
import os
import subprocess
import threading
from datetime import datetime, timezone
from typing import Optional

from . import git_ops
from .config import get_logger

logger = get_logger(__name__)

FILENAME = "_line_boxes.json"

_locks: dict[str, threading.Lock] = {}
_locks_meta = threading.Lock()


class ConflictError(Exception):
    """Ülevaatuse konflikt (HTTP 409); `code`: entry_changed | stale | incomplete."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def work_lock(slug: str) -> threading.Lock:
    with _locks_meta:
        return _locks.setdefault(slug, threading.Lock())


def _empty() -> dict:
    return {"version": 1, "pages": {}}


def _path(work_dir: str) -> str:
    return os.path.join(work_dir, FILENAME)


def load(work_dir: str) -> dict:
    """Puuduv või vigane fail → tühi hoidla."""
    try:
        with open(_path(work_dir), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict) or not isinstance(data.get("pages"), dict):
        return _empty()
    return data


def image_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def page_state(entry: Optional[dict], current_image_sha: Optional[str]) -> str:
    """missing | stale | ok | bad | incomplete | unreviewed."""
    if not entry:
        return "missing"
    if current_image_sha != entry.get("image_sha256"):
        return "stale"
    state = (entry.get("review") or {}).get("state")
    if state in ("ok", "bad"):
        return state
    if not entry.get("complete"):
        return "incomplete"
    return "unreviewed"


def needs_detection(entry: Optional[dict], current_image_sha: str, current_rows: int) -> bool:
    """Puudub VÕI aegunud VÕI tühi leht, mille tekst annab nüüd ≥ 1 rea."""
    if not entry or entry.get("image_sha256") != current_image_sha:
        return True
    return not entry.get("rows") and current_rows >= 1


def _rel(path: str) -> str:
    return os.path.relpath(path, git_ops.BASE_DIR)


def _restore_from_head(path: str) -> None:
    """Taastab faili HEAD-ist; kui HEAD-is pole, kustutab (tööpuu ei tohi ajaloost ette jõuda)."""
    rel = _rel(path)
    if git_ops.head_bytes(rel) is None:
        if os.path.exists(path):
            os.remove(path)
        return
    subprocess.run(["git", "checkout", "HEAD", "--", rel], cwd=git_ops.BASE_DIR,
                   check=True, capture_output=True)


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _unchanged(path: str, data: dict) -> bool:
    """Muutusteta salvestus on no-op (ADR 0012): sama sisu või tühi hoidla ilma failita."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read() == _dump(data)
    except OSError:
        return not data["pages"]


def _write_locked(work_dir: str, data: dict, message: str, username: str) -> None:
    path = _path(work_dir)
    if _unchanged(path, data):
        return
    try:
        git_ops.commit_add_and_remove([(path, _dump(data))], [], message, username)
    except BaseException:
        try:
            _restore_from_head(path)
        except Exception as e:  # taaste ei tohi algset viga varjata
            logger.error("line_boxes: taaste HEAD-ist ebaõnnestus (%s): %s", path, e)
        raise


def put_entries(work_dir: str, entries: dict[str, dict], message: str, username: str,
                drop_orphans: set[str] = frozenset()) -> None:
    """Uuendab kirjed, eemaldab orvud, kirjutab + commitib; commiti vea korral taastab HEAD."""
    slug = os.path.basename(os.path.normpath(work_dir))
    with work_lock(slug):
        data = load(work_dir)
        data["version"] = 1
        data["pages"].update(entries)
        for name in drop_orphans:
            data["pages"].pop(name, None)
        _write_locked(work_dir, data, message, username)


def set_review(work_dir: str, filename: str, entry_id: str, state: Optional[str],
               username: str, current_image_sha: str) -> dict:
    """Seab/eemaldab ülevaatuse märke. LookupError (404) | ConflictError (409)."""
    slug = os.path.basename(os.path.normpath(work_dir))
    with work_lock(slug):
        data = load(work_dir)
        entry = data["pages"].get(filename)
        if entry is None:
            raise LookupError(filename)
        if entry.get("entry_id") != entry_id:
            raise ConflictError("entry_changed")
        if current_image_sha != entry.get("image_sha256"):
            raise ConflictError("stale")
        if state == "ok" and not entry.get("complete"):
            raise ConflictError("incomplete")
        current = (entry.get("review") or {}).get("state")
        if current == state:
            return entry  # sama olek (või juba tühi märge) → no-op, ajatempel ei liigu
        if state is None:
            entry["review"] = None
        else:
            entry["review"] = {
                "state": state, "by": username,
                "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        _write_locked(work_dir, data, f"Reakastid: ülevaatus {filename}", username)
        return entry


def recover_uncommitted_all(base_dir: str) -> list[str]:
    """Käivitusaegne taaste: commitimata `*/_line_boxes.json` → HEAD (või kustutus)."""
    try:
        candidates = [
            os.path.join(base_dir, d, FILENAME) for d in os.listdir(base_dir)
            if os.path.isfile(os.path.join(base_dir, d, FILENAME))
        ]
    except OSError:
        return []
    restored = []
    for path in git_ops.uncommitted_paths(candidates):
        try:
            _restore_from_head(path)
            restored.append(path)
            logger.warning("line_boxes: commitimata %s taastatud HEAD-ist", path)
        except Exception as e:
            logger.error("line_boxes: taaste ebaõnnestus (%s): %s", path, e)
    return restored
