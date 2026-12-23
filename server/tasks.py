"""Ülesanded: VUTT-i sisene tegemata andmetööde nimekiri (#957, ADR 0095).

Nähtavuse ainus otsustaja on `is_visible`: loend, loendur ja ID-päring kasutavad kõik
sama funktsiooni, arvutatuna iga päringu ajal. Kustutatud teose viidet EI eemaldata,
sest see laiendaks ülesande lugejaskonda.

Sünkroonimised (`sync_pages`, `sync_persons`, `forget_users`) on olekupõhised: need
loevad seose kettalt, mitte sündmusest, nii et vahele jäänud kutse teeb ära järgmine.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Optional

from .auth import is_at_least, load_deleted_usernames, load_users
from .config import STATE_DIR, get_logger
from .utils import find_directory_by_id, generate_nanoid
from .work_parts import page_stems
from .work_sets_access import is_search_visible, load_work_metadata_by_id

logger = get_logger(__name__)

DB_PATH = os.path.join(STATE_DIR, "tasks.sqlite3")
MAX_TEXT = 2000
MAX_REASON = 1000
MAX_TARGETS = 10
MAX_LABEL = 300
CLOSED = ("done", "kept")
CHECK_KINDS = ("duplicate",)
REASON_MERGED = "merged"  # kood, mille tõlgib kasutajaliides

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS task (
        id TEXT PRIMARY KEY, text TEXT NOT NULL, private INTEGER NOT NULL,
        check_kind TEXT, source TEXT NOT NULL DEFAULT 'user',
        created_by TEXT NOT NULL, created_at INTEGER NOT NULL,
        assignee TEXT, status TEXT NOT NULL DEFAULT 'open',
        closed_by TEXT, closed_at INTEGER, reason TEXT
    );
    CREATE TABLE IF NOT EXISTS task_target (
        task_id TEXT NOT NULL REFERENCES task(id) ON DELETE CASCADE,
        pos INTEGER NOT NULL, kind TEXT NOT NULL,
        person_id TEXT, work_id TEXT, stem TEXT, label TEXT,
        PRIMARY KEY (task_id, pos)
    );
    CREATE INDEX IF NOT EXISTS task_target_person ON task_target(person_id);
    CREATE INDEX IF NOT EXISTS task_target_work ON task_target(work_id);
"""


class TaskError(ValueError):
    """Masinloetav kood + HTTP staatus."""

    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.status = status


def _not_found() -> TaskError:
    return TaskError("task_not_found", 404)


@contextmanager
def _db(write: bool = True):
    """Ühendus; plokk on üks tehing. Kirjutaja võtab luku kohe (loe–muuda–kirjuta)."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    # 0644: varundus peab root'i loodud faili lugeda saama; kaitseb `state/` ise (700).
    try:
        os.close(os.open(DB_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
    except FileExistsError:
        pass
    db = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")  # kustutatud isiklik tekst ei jää faili
        db.executescript(_SCHEMA)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    finally:
        db.close()


# ── Nähtavus ─────────────────────────────────────────────────────────────────

class _Viewer:
    """Ühe päringu vaataja; teose metaandmed ja lehed loetakse päringu jooksul üks kord."""

    def __init__(self, user: dict):
        self.user = user
        self.name = user["username"]
        role = user.get("role") or "contributor"
        self.editor = is_at_least(role, "editor")
        self.admin = is_at_least(role, "admin")
        self._meta: dict = {}
        self._stems: dict = {}

    def meta(self, work_id: str) -> Optional[dict]:
        if work_id not in self._meta:
            try:
                meta = load_work_metadata_by_id(work_id)
            except (OSError, ValueError):
                logger.exception("Ülesanded: teose %s metaandmed on loetamatud", work_id)
                meta = None
            self._meta[work_id] = meta if isinstance(meta, dict) else None
        return self._meta[work_id]

    def sees_work(self, work_id: str) -> bool:
        meta = self.meta(work_id)
        return self.admin if meta is None else is_search_visible(meta, self.user)

    def stems(self, work_id: str) -> list:
        if work_id not in self._stems:
            path = find_directory_by_id(work_id)
            self._stems[work_id] = page_stems(path) if path and os.path.isdir(path) else []
        return self._stems[work_id]


def is_visible(task: dict, viewer: _Viewer) -> bool:
    """AINUS nähtavuse otsus (ADR 0095 p 2–4)."""
    if task["private"]:
        return task["created_by"] == viewer.name
    return viewer.editor and all(viewer.sees_work(t["work_id"]) for t in task["targets"] if t["work_id"])


def _rows(db, where: str = "1", args: tuple = ()) -> list[dict]:
    tasks = {r["id"]: {**dict(r), "targets": []} for r in
             db.execute(f"SELECT * FROM task WHERE {where} ORDER BY created_at DESC, id", args)}
    for r in db.execute(f"SELECT * FROM task_target WHERE task_id IN (SELECT id FROM task WHERE {where})"
                        " ORDER BY task_id, pos", args):
        tasks[r["task_id"]]["targets"].append(dict(r))
    return list(tasks.values())


def _load(db, task_id: str, viewer: _Viewer) -> dict:
    """Nähtav ülesanne või 404; nähtamatu ja puuduv annavad sama vastuse."""
    rows = _rows(db, "id = ?", (task_id,))
    if not rows or not is_visible(rows[0], viewer):
        raise _not_found()
    return rows[0]


def _can_edit(task: dict, viewer: _Viewer) -> bool:
    return task["created_by"] == viewer.name or (viewer.admin and not task["private"])


# ── Vastuse kuju ─────────────────────────────────────────────────────────────

def _person_label(person: Optional[dict]) -> str:
    return ((person or {}).get("name") or {}).get("label") or ""


def _target_view(t: dict, viewer: _Viewer) -> dict:
    if t["kind"] == "person":
        from .prosopography.person_crud import get_person
        person = get_person(t["person_id"])
        return {"kind": "person", "person_id": t["person_id"],
                "label": _person_label(person) or t["label"], "missing": person is None}
    if not viewer.sees_work(t["work_id"]):  # ainult isikliku ülesande omanikul (p 6)
        return {"kind": t["kind"], "hidden": True}
    meta = viewer.meta(t["work_id"])
    out = {"kind": t["kind"], "work_id": t["work_id"],
           "label": (meta or {}).get("title") or t["label"], "missing": meta is None}
    if t["kind"] == "page":
        stems = viewer.stems(t["work_id"])
        out["stem"] = t["stem"]
        out["page"] = stems.index(t["stem"]) + 1 if t["stem"] in stems else None
        out["missing"] = out["page"] is None
    return out


def _view(task: dict, viewer: _Viewer, users: dict) -> dict:
    def person(username):
        return {"username": username, "name": (users.get(username) or {}).get("name") or username} \
            if username else None
    is_open, edit = task["status"] == "open", _can_edit(task, viewer)
    return {
        "id": task["id"], "text": task["text"], "private": bool(task["private"]),
        "check_kind": task["check_kind"], "source": task["source"], "status": task["status"],
        "created_by": person(task["created_by"]), "created_at": task["created_at"],
        "assignee": person(task["assignee"]),
        "closed_by": person(task["closed_by"]), "closed_at": task["closed_at"], "reason": task["reason"],
        "targets": [_target_view(t, viewer) for t in task["targets"]],
        "can": {
            "edit": edit, "delete": edit,
            "claim": is_open and not task["private"] and not task["assignee"],
            "release": is_open and bool(task["assignee"]) and (task["assignee"] == viewer.name or viewer.admin),
            "publish": bool(task["private"]) and viewer.editor and is_open,
        },
    }


# ── Lugemine ─────────────────────────────────────────────────────────────────

def list_tasks(user: dict, closed: bool = False, person_id: Optional[str] = None,
               work_id: Optional[str] = None) -> list[dict]:
    where, args = ["status != 'open'" if closed else "status = 'open'"], []
    for column, value in (("person_id", person_id), ("work_id", work_id)):
        if value is not None:
            where.append(f"id IN (SELECT task_id FROM task_target WHERE {column} = ?)")
            args.append(value)
    viewer = _Viewer(user)
    with _db(write=False) as db:
        rows = _rows(db, " AND ".join(where), tuple(args))
    users = load_users()
    return [_view(t, viewer, users) for t in rows if is_visible(t, viewer)]


def can_add_to(user: dict, person_id: Optional[str] = None, work_id: Optional[str] = None) -> bool:
    """Kas objektile saab ülesande lisada — sama reegel mis `_clean_targets`-is (p 5)."""
    raw = ([{"kind": "person", "person_id": person_id}] if person_id is not None else []) \
        + ([{"kind": "work", "work_id": work_id}] if work_id is not None else [])
    try:
        _clean_targets(raw, _Viewer(user))
    except TaskError:
        return False
    return True


def counts(user: dict) -> dict:
    """Menüü ja sakkide arvud, samast nähtavusest mis loend."""
    viewer = _Viewer(user)
    with _db(write=False) as db:
        rows = _rows(db)
    rows = [t for t in rows if is_visible(t, viewer)]
    active = [t for t in rows if t["status"] == "open"]
    return {"mine": sum(1 for t in active if t["private"] or t["assignee"] == viewer.name),
            "shared": sum(1 for t in active if not t["private"]),
            "closed": len(rows) - len(active)}


def get_task(task_id: str, user: dict) -> dict:
    viewer = _Viewer(user)
    with _db(write=False) as db:
        task = _load(db, task_id, viewer)
    return _view(task, viewer, load_users())


# ── Sisendi kontroll ─────────────────────────────────────────────────────────

def _clean_text(value, limit: int, code: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > limit:
        raise TaskError(code)
    return text


def _clean_targets(raw, viewer: _Viewer) -> list[dict]:
    """Kontrollib objektid ja nähtavuse. Puuduv ja nähtamatu teos → sama viga (p 5)."""
    from .prosopography.person_crud import get_person
    if not isinstance(raw, list) or len(raw) > MAX_TARGETS:
        raise TaskError("invalid_targets")
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            raise TaskError("invalid_targets")
        kind = item.get("kind")
        person_id, work_id, stem = None, None, None
        if kind == "person" and isinstance(item.get("person_id"), str):
            person_id = item["person_id"]
            person = get_person(person_id)
            if person is None or person.get("record_status") == "tombstone":
                raise TaskError("target_not_found")
            label = _person_label(person)
        elif kind in ("work", "page") and isinstance(item.get("work_id"), str):
            work_id = item["work_id"]
            meta = viewer.meta(work_id)
            if meta is None or not viewer.sees_work(work_id):
                raise TaskError("target_not_found")
            label = str(meta.get("title") or "")
            if kind == "page":
                stem = item.get("stem")
                if stem not in viewer.stems(work_id):
                    raise TaskError("target_not_found")
        else:
            raise TaskError("invalid_targets")
        target = {"kind": kind, "person_id": person_id, "work_id": work_id, "stem": stem,
                  "label": label[:MAX_LABEL]}
        if target not in out:
            out.append(target)
    return out


def _write_targets(db, task_id: str, targets: list[dict]) -> None:
    db.execute("DELETE FROM task_target WHERE task_id = ?", (task_id,))
    db.executemany(
        "INSERT INTO task_target (task_id, pos, kind, person_id, work_id, stem, label) VALUES (?,?,?,?,?,?,?)",
        [(task_id, i, t["kind"], t["person_id"], t["work_id"], t["stem"], t["label"])
         for i, t in enumerate(targets)])


def _check_kind(value, targets: list[dict]) -> Optional[str]:
    if value is None:
        return None
    if value not in CHECK_KINDS or [t["kind"] for t in targets] != ["person", "person"]:
        raise TaskError("invalid_check_kind")
    return value


# ── Kirjutamine ──────────────────────────────────────────────────────────────

def create_task(user: dict, data: dict) -> dict:
    viewer = _Viewer(user)
    text = _clean_text(data.get("text"), MAX_TEXT, "invalid_text")
    private = data.get("private", False)
    if not isinstance(private, bool):
        raise TaskError("invalid_private")
    if not private and not viewer.editor:
        raise TaskError("editor_required", 403)
    targets = _clean_targets(data.get("targets") or [], viewer)
    check_kind = _check_kind(data.get("check_kind"), targets)
    task_id = generate_nanoid(12)
    with _db() as db:
        db.execute("INSERT INTO task (id, text, private, check_kind, created_by, created_at) VALUES (?,?,?,?,?,?)",
                   (task_id, text, int(private), check_kind, viewer.name, int(time.time())))
        _write_targets(db, task_id, targets)
    return get_task(task_id, user)


def update_task(task_id: str, user: dict, data: dict) -> dict:
    """Muudab teksti ja/või sihtobjekte või teeb isikliku ülesande ühiseks (`private: false`)."""
    if not data or set(data) - {"text", "targets", "private", "check_kind"}:
        raise TaskError("invalid_fields")
    viewer = _Viewer(user)
    with _db() as db:
        task = _load(db, task_id, viewer)
        if not _can_edit(task, viewer):
            raise TaskError("not_owner", 403)
        if task["status"] != "open":
            raise TaskError("task_closed", 409)
        text = _clean_text(data["text"], MAX_TEXT, "invalid_text") if "text" in data else task["text"]
        targets = _clean_targets(data["targets"], viewer) if "targets" in data else task["targets"]
        kind = data["check_kind"] if "check_kind" in data else task["check_kind"]
        if "check_kind" not in data and [t["kind"] for t in targets] != ["person", "person"]:
            kind = None  # objektide muutmine lõpetas topeltkaardi kontrolli
        kind = _check_kind(kind, targets)
        private = task["private"]
        if "private" in data and data["private"] is not bool(private):
            if data["private"] is not False:
                raise TaskError("cannot_make_private")
            if not viewer.editor:
                raise TaskError("editor_required", 403)
            # Ka muutmata objektid: õigus võis vahepeal kaduda.
            if not all(viewer.meta(t["work_id"]) is not None and viewer.sees_work(t["work_id"])
                       for t in targets if t["work_id"]):
                raise TaskError("target_not_found")
            private = 0
        db.execute("UPDATE task SET text = ?, private = ?, check_kind = ? WHERE id = ?",
                   (text, int(private), kind, task_id))
        if "targets" in data:
            _write_targets(db, task_id, targets)
    return get_task(task_id, user)


def _transition(task_id: str, user: dict, change) -> dict:
    viewer = _Viewer(user)
    with _db() as db:
        change(db, _load(db, task_id, viewer), viewer)
    return get_task(task_id, user)


def _update_one(db, code: str, sql: str, args: tuple) -> None:
    if db.execute(sql, args).rowcount != 1:
        raise TaskError(code, 409)


def claim_task(task_id: str, user: dict) -> dict:
    def change(db, task, viewer):
        _update_one(db, "not_claimable",
                    "UPDATE task SET assignee = ? WHERE id = ? AND status = 'open' AND private = 0"
                    " AND assignee IS NULL", (viewer.name, task_id))
    return _transition(task_id, user, change)


def release_task(task_id: str, user: dict) -> dict:
    def change(db, task, viewer):
        if task["assignee"] and task["assignee"] != viewer.name and not viewer.admin:
            raise TaskError("not_assignee", 403)
        _update_one(db, "not_claimed", "UPDATE task SET assignee = NULL WHERE id = ? AND status = 'open'"
                    " AND assignee IS NOT NULL", (task_id,))
    return _transition(task_id, user, change)


def close_task(task_id: str, user: dict, status, reason=None) -> dict:
    if status not in CLOSED:
        raise TaskError("invalid_status")
    if status == "kept" or reason:
        reason = _clean_text(reason, MAX_REASON, "reason_required")

    def change(db, task, viewer):
        _update_one(db, "task_closed",
                    "UPDATE task SET status = ?, reason = ?, closed_by = ?, closed_at = ?"
                    " WHERE id = ? AND status = 'open'",
                    (status, reason or None, viewer.name, int(time.time()), task_id))
    return _transition(task_id, user, change)


def reopen_task(task_id: str, user: dict) -> dict:
    def change(db, task, viewer):
        _update_one(db, "task_open",
                    "UPDATE task SET status = 'open', reason = NULL, closed_by = NULL, closed_at = NULL"
                    " WHERE id = ? AND status != 'open'", (task_id,))
    return _transition(task_id, user, change)


def delete_task(task_id: str, user: dict) -> None:
    viewer = _Viewer(user)
    with _db() as db:
        if not _can_edit(_load(db, task_id, viewer), viewer):
            raise TaskError("not_owner", 403)
        db.execute("DELETE FROM task WHERE id = ?", (task_id,))


# ── Sünkroonimine objektide muutustega (ADR 0095 p 7, 8, 11) ─────────────────

def _replace_targets(db, task: dict, replace) -> None:
    """`replace(t)` → asendused; tühi loend ei ole lubatud (viidet ei kaotata)."""
    out: list[dict] = []
    seen = set()
    for old in task["targets"]:
        for t in replace(old):
            key = (t["kind"], t["person_id"], t["work_id"], t["stem"])
            if key not in seen:
                seen.add(key)
                out.append(t)
    _write_targets(db, task["id"], out)


def _split_descendants(work_dir: str, stems: list[str]) -> dict[str, list[str]]:
    """Algne tüvi → praegused lehed teose järjekorras, lehe-JSON-ide `split_from` järgi."""
    out: dict[str, list[str]] = {}
    for stem in stems:
        try:
            with open(os.path.join(work_dir, stem + ".json"), encoding="utf-8") as f:
                origin = json.load(f).get("split_from")
        except (OSError, ValueError, AttributeError):
            continue
        for old in origin if isinstance(origin, list) else []:
            out.setdefault(old, []).append(stem)
    return out


def sync_pages(work_dir: str, work_id: str) -> None:
    """Poolitatud lehe viide läheb pooltele. Puuduv leht ilma järglasteta jääb muutmata."""
    with _db() as db:
        used = {r["stem"] for r in db.execute(
            "SELECT DISTINCT stem FROM task_target WHERE kind = 'page' AND work_id = ?", (work_id,))}
        if not used:
            return
        stems = page_stems(work_dir)
        gone = used - set(stems)
        if not gone:
            return
        halves = _split_descendants(work_dir, stems)

        def replace(t):
            if t["kind"] == "page" and t["work_id"] == work_id and t["stem"] in gone and t["stem"] in halves:
                return [{**t, "stem": s} for s in halves[t["stem"]]]
            return [t]
        for task in _rows(db, "id IN (SELECT task_id FROM task_target WHERE kind = 'page' AND work_id = ?)",
                          (work_id,)):
            _replace_targets(db, task, replace)


def _merge_target(person_id: str) -> Optional[dict]:
    """Liidetud kaardi lõplik sihtkaart; None, kui kaart ei ole liidetud."""
    from .prosopography.person_crud import get_person
    seen, person, moved = set(), get_person(person_id), False
    while person and person.get("merged_into") and person_id not in seen:
        seen.add(person_id)
        person_id, moved = person["merged_into"], True
        person = get_person(person_id)
    return {"person_id": person_id, "label": _person_label(person)[:MAX_LABEL]} if moved and person else None


def sync_persons() -> None:
    """Liidetud isikute viited sihtkaardile; lahtine topeltkaardi kontroll sulgub."""
    with _db() as db:
        moved = {}
        for r in db.execute("SELECT DISTINCT person_id FROM task_target WHERE kind = 'person'").fetchall():
            target = _merge_target(r["person_id"])
            if target:
                moved[r["person_id"]] = target
        if not moved:
            return

        def replace(t):
            return [{**t, **moved[t["person_id"]]}] if t["person_id"] in moved else [t]
        for task in _rows(db, "id IN (SELECT task_id FROM task_target WHERE kind = 'person')"):
            if not any(t["person_id"] in moved for t in task["targets"]):
                continue
            final = {moved.get(t["person_id"], t)["person_id"] for t in task["targets"]}
            _replace_targets(db, task, replace)
            if task["check_kind"] == "duplicate" and len(final) == 1:
                db.execute("UPDATE task SET status = 'done', reason = ?, closed_at = ?"
                           " WHERE id = ? AND status = 'open'", (REASON_MERGED, int(time.time()), task["id"]))


def forget_users(usernames) -> None:
    """Kustutatud kontod: isiklikud ülesanded kustuvad, võetud lahtised ühised vabanevad."""
    names = [(u,) for u in usernames]
    if not names:
        return
    with _db() as db:
        db.executemany("DELETE FROM task WHERE private = 1 AND created_by = ?", names)
        db.executemany("UPDATE task SET assignee = NULL WHERE status = 'open' AND assignee = ?", names)


def catch_up() -> None:
    """Serveri käivitusel: teeb ära sünkroonimised, mis varem ebaõnnestusid."""
    def pages():
        with _db() as db:
            ids = [r["work_id"] for r in db.execute(
                "SELECT DISTINCT work_id FROM task_target WHERE kind = 'page'")]
        for work_id in ids:
            path = find_directory_by_id(work_id)
            if path and os.path.isdir(path):
                sync_pages(path, work_id)
    for step in (lambda: forget_users(load_deleted_usernames()), sync_persons, pages):
        try:
            step()
        except Exception:
            logger.exception("Ülesannete järelsünk ebaõnnestus")
