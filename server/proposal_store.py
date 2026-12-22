"""Agendi ettepanekuhoidlate ühisosa (ADR 0058, täiendus 2026-12-22; D22-04).

Kaks kihti:
- KÕIK hoidlad: `ProposalError`, `open_db`, `decision_lock`, `read_meta`, `parse_picks`;
- REAPÕHISED hoidlad (payload = `{"rows": [{status, ...}]}`; eksemplarid, metaandmed ja
  iga uus samalaadne liik): `submit_rows`, `list_rows`, `pending_summary`,
  `load_picked`, `save_decided`.

Liigi moodulisse jääb see, mis on päriselt liigipõhine: rea valideerimine, elava seisu
vastu arvutatud olek ja vastuvõtu kirjutus. Piirarvud ja `DB_PATH` on samuti liigi omad
ja antakse kaasa igal kutsel.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from functools import wraps
from typing import Callable, Optional

from . import agent_handoff

MAX_NOTE = 1000
DECIDED = ("accepted", "rejected")
ROWS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS proposal (
        id TEXT PRIMARY KEY, work_id TEXT NOT NULL, username TEXT NOT NULL,
        created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
        note TEXT, payload TEXT NOT NULL
    );
"""


class ProposalError(ValueError):
    """Vigane, aegunud või mittekinnitatav ettepanek; ei ole serveri sisemine viga.
    Sõnum on masinloetav kood (nt `stale_page:t-001`), MCP annab selle agendile."""


# ── Kõik hoidlad ─────────────────────────────────────────────────────────────

@contextmanager
def open_db(path: str, schema: str, migrate: Optional[Callable] = None):
    """Hoidla ühendus koos agendikoodi hoidlaga; plokk on üks tehing."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # 0644, mitte 0600: varundus (`meelisf`) peab root'i loodud faili lugeda saama
    # (#131, #619). Kõrvaliste eest kaitseb `state/` kataloog ise (700, S27-01).
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    db = sqlite3.connect(path, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        # WAL keelatud: koodi kulutus ja INSERT on üks mitme faili tehing (ADR 0058).
        agent_handoff.attach(db)
        db.executescript(schema)
        if migrate is not None:
            migrate(db)
        with db:
            yield db
    finally:
        db.close()


def decision_lock():
    """Dekoraator ühe hoidla otsustele. Otsus loeb ettepaneku, kirjutab teose ja siis
    payload'i tervikuna tagasi; kaks kiiret otsust kirjutaksid teineteise üle (#615).
    Järjekord: see lukk → work_lock → metadata_lock. Iga hoidla kutsub ÜHE korra."""
    lock = threading.RLock()

    def serialized(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            with lock:
                return fn(*args, **kwargs)
        return wrapper
    return serialized


def read_meta(work_dir: str) -> dict:
    try:
        with open(os.path.join(work_dir, "_metadata.json"), encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def parse_picks(picks, max_batch: int) -> list[tuple[str, int]]:
    """Kliendi valik `[(proposal_id, index)]`: kuju, lagi ja kordused."""
    if not isinstance(picks, list) or not 0 < len(picks) <= max_batch:
        raise ProposalError("invalid_decision")
    keys = []
    for pick in picks:
        pid, index = pick if isinstance(pick, (list, tuple)) and len(pick) == 2 else (None, None)
        if not isinstance(pid, str) or not isinstance(index, int) or isinstance(index, bool):
            raise ProposalError("invalid_decision")
        keys.append((pid, index))
    if len(set(keys)) != len(keys):
        raise ProposalError("invalid_decision")
    return keys


# ── Reapõhised hoidlad ───────────────────────────────────────────────────────
# `db` on liigi `_db` (kontekstihaldur `ROWS_SCHEMA`-ga).

def _rows(payload: str) -> list:
    return json.loads(payload)["rows"]


def _dump(rows: list) -> str:
    return json.dumps({"rows": rows}, ensure_ascii=False)


def _clean(conn, now: int) -> None:
    """Aegunud ja täiesti otsustamata ettepanekud välja; otsustatud ridadega jäävad."""
    for row in conn.execute("SELECT id, payload FROM proposal WHERE expires_at < ?", (now,)).fetchall():
        if not any(r.get("status") in DECIDED for r in _rows(row["payload"])):
            conn.execute("DELETE FROM proposal WHERE id=?", (row["id"],))


def submit_rows(db, kind: str, code: str, work_id: str, rows: list, note: Optional[str],
                clean: Callable[[list], list], *, max_rows: int, max_body: int, ttl: int) -> dict:
    """Talletab ainult ootel ettepaneku; teost ei muudeta. `clean(rows)` valideerib read."""
    # Kood ENNE igat muud kontrolli (N19-06): otspunkt on autentimata ja router jõuab siia
    # ainult olemasoleva teosega — koodita küsijale erinev viga (`invalid_rows`) reedaks
    # teose olemasolu. Ainult lugemine — kulub INSERT-iga.
    agent_handoff.check(code, kind, work_id, ProposalError, need_use=True)
    if not isinstance(rows, list) or not 1 <= len(rows) <= max_rows:
        raise ProposalError("invalid_rows")
    if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
        raise ProposalError("invalid_note")
    cleaned = clean(rows)
    payload = _dump(cleaned)
    if len(payload.encode()) > max_body:
        raise ProposalError("proposal_too_large")
    now = int(time.time())
    proposal_id = secrets.token_urlsafe(16)
    with db() as conn:
        _clean(conn, now)
        handoff = agent_handoff.consume(conn, code, kind, work_id, now, ProposalError)
        conn.execute("INSERT INTO proposal VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (proposal_id, work_id, handoff["username"], now, now + ttl,
                      (note or "").strip() or None, payload))
    return {"proposal_id": proposal_id, "work_id": work_id, "status": "pending",
            "rows": len(cleaned), "expires_at": now + ttl}


def list_rows(db, work_id: str, username: str, see_all: bool,
              view: Callable[[dict, int, bool], dict]) -> list[dict]:
    """Kasutaja ettepanekud teosele (uuemad ees), ootel ja otsustatud read koos olekuga.
    `see_all` (superadmin) = kõigi kasutajate omad (#869). `view(rida, index, aegunud)`."""
    now = int(time.time())
    with db() as conn:
        _clean(conn, now)
        found = conn.execute("SELECT * FROM proposal WHERE work_id=? AND (? OR username=?) ORDER BY created_at DESC",
                             (work_id, see_all, username)).fetchall()
    return [{"proposal_id": p["id"], "username": p["username"], "created_at": p["created_at"],
             "expires_at": p["expires_at"], "note": p["note"],
             "rows": [view(r, i, p["expires_at"] <= now) for i, r in enumerate(_rows(p["payload"]))]}
            for p in found]


def pending_summary(db, username: str, see_all: bool, live_of: Callable[[Optional[str]], object],
                    is_stale: Callable[[dict, object], bool]) -> list[dict]:
    """Ettepanekud, kus on otsustamata ridu (`/admin/agents` loend). `live_of(work_dir)`
    annab teose elava seisu (`work_dir` on `None`, kui teost enam ei ole; loetakse üks
    kord teose kohta), `stale` = ootel read, mida praegu kinnitada ei saa."""
    from .utils import find_directory_by_id
    now = int(time.time())
    with db() as conn:
        _clean(conn, now)
        found = conn.execute("SELECT * FROM proposal WHERE (? OR username=?) AND expires_at>? ORDER BY created_at DESC",
                             (see_all, username, now)).fetchall()
    cache: dict = {}
    out = []
    for p in found:
        pending = [r for r in _rows(p["payload"]) if r["status"] == "pending"]
        if not pending:
            continue
        if p["work_id"] not in cache:
            cache[p["work_id"]] = live_of(find_directory_by_id(p["work_id"]))
        live = cache[p["work_id"]]
        out.append({"proposal_id": p["id"], "work_id": p["work_id"], "username": p["username"],
                    "created_at": p["created_at"], "pending": len(pending),
                    "stale": sum(1 for r in pending if is_stale(r, live))})
    return out


def load_picked(conn, keys: list, work_id: str, username: str, see_all: bool, now: int) -> dict:
    """Valitud ettepanekud: `{proposal_id: (read, aegunud)}`. Võõras või puuduv ettepanek
    annab sama vea; ettepanekust väljas olev index → `not_decidable`."""
    loaded: dict = {}
    for pid, index in keys:
        if pid not in loaded:
            row = conn.execute("SELECT * FROM proposal WHERE id=? AND work_id=? AND (? OR username=?)",
                               (pid, work_id, see_all, username)).fetchone()
            if row is None:
                raise ProposalError("proposal_not_found")
            loaded[pid] = (_rows(row["payload"]), row["expires_at"] <= now)
    for pid, index in keys:
        if not 0 <= index < len(loaded[pid][0]):
            raise ProposalError(f"not_decidable: {pid}/{index}")
    return loaded


def save_decided(conn, loaded: dict, keys: list, action: str, username: str, now: int) -> None:
    """Märgib valitud read otsustatuks; valimata read jäävad ootele."""
    for pid, index in keys:
        loaded[pid][0][index].update(decided_by=username, decided_at=now,
                                     status="accepted" if action == "accept" else "rejected")
    for pid, (rows, _) in loaded.items():
        conn.execute("UPDATE proposal SET payload=? WHERE id=?", (_dump(rows), pid))
