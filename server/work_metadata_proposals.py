# server/work_metadata_proposals.py
"""Agendi teose metaandmete ettepanekud (#935, ADR 0094; mall ADR 0058, `exemplar_proposals`).

MCP esitab agendikoodiga AINULT ootel ettepaneku (`state/` SQLite). Ettepanek on
väljapõhiste ridade loend:

- `set`  — üks lubatud väli uueks väärtuseks; `seen` = väärtus, mida agent nägi
  (`fields_view` projektsioonis, sama mis `source` otspunkt tagastab);
- `flag` — kahtlus välja või terve teose (`field = "*"`) kohta; ei kirjuta midagi.

Igal real on `sources[]` (ESTER ja/või skaneeringu leht + tsitaat). Rea olek
(`review_state`) arvutatakse lugemisel elava `_metadata.json`-i vastu. Kinnitus
kontrollib `seen`-i uuesti `metadata_lock`-i SEES (`bulk_update_works` transform):
üks aegunud valitud rida → 409, midagi ei kirjutata. Valimata read jäävad ootele.

Lubatud väljad on suletud loend (`FIELDS`). Kogud (nähtavus), osad, seosed ja
eksemplarid/arhiiviviited ei ole siin — neil on oma kirjutusteed. Dateering käib
AINULT `dating`-u kaudu: `year`/`year_display` tuletab `dating_updates`.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from functools import wraps
from typing import Optional

from .config import STATE_DIR
from . import agent_handoff
from .work_dating import clean_dating

DB_PATH = os.path.join(STATE_DIR, "work_metadata_proposals.sqlite3")
KIND = "metadata"
MAX_USES = 20
MAX_ROWS = 20
MAX_SOURCES = 5
MAX_BODY_BYTES = 64_000
MAX_NOTE = 1000
MAX_QUOTE = 500
MAX_TITLE = 2000
MAX_LABEL = 300
MAX_BATCH = 200
PROPOSAL_TTL = 14 * 24 * 60 * 60

FIELDS = ("title", "dating", "location", "publisher", "genre", "languages", "type", "creators")
CREATOR_ROLES = ("praeses", "respondens", "auctor", "gratulator", "dedicator", "editor", "aui")
# Q-kood on väide (CLAUDE.md „Domeen"); sildid samad mis upload'i viisardis (`constants.ts`).
TYPES = {
    "Q1261026": {"id": "Q1261026", "label": "trükis", "source": "wikidata",
                 "labels": {"et": "trükis", "en": "printed matter"}},
    "Q87167": {"id": "Q87167", "label": "käsikiri", "source": "wikidata",
               "labels": {"et": "käsikiri", "en": "manuscript"}},
}
ESTER_REF = re.compile(r"^b\d{7,8}$")
QID = re.compile(r"^Q\d{1,12}$")
PERSON_ID = re.compile(r"^vutt:P[A-Za-z0-9_-]{1,40}$")
LANG = re.compile(r"^[a-z]{3}$")
_ROW_KEYS = {"op", "field", "value", "seen", "sources", "note"}
_DECIDED = ("accepted", "rejected")

# Otsus loeb ettepaneku, kirjutab teose ja siis payload'i tagasi (vt exemplar_proposals).
# Järjekord: _DECIDE_LOCK → metadata_lock.
_DECIDE_LOCK = threading.RLock()


def _serialized(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        with _DECIDE_LOCK:
            return fn(*args, **kwargs)
    return wrapper


class ProposalError(ValueError):
    """Vigane, aegunud või mittekinnitatav ettepanek; ei ole serveri sisemine viga."""


@contextmanager
def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    # 0644: varundus (`meelisf`) peab root'i loodud faili lugeda saama (#131, #619).
    try:
        fd = os.open(DB_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    db = sqlite3.connect(DB_PATH, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        # WAL keelatud: koodi kulutus ja INSERT on üks mitme faili tehing (ADR 0058).
        agent_handoff.attach(db)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS proposal (
                id TEXT PRIMARY KEY, work_id TEXT NOT NULL, username TEXT NOT NULL,
                created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                note TEXT, payload TEXT NOT NULL
            );
        """)
        with db:
            yield db
    finally:
        db.close()


def _clean(db, now: int) -> None:
    """Aegunud ja täiesti otsustamata ettepanekud välja; otsustatud ridadega jäävad."""
    for row in db.execute("SELECT id, payload FROM proposal WHERE expires_at < ?", (now,)).fetchall():
        if not any(r.get("status") in _DECIDED for r in json.loads(row["payload"])["rows"]):
            db.execute("DELETE FROM proposal WHERE id=?", (row["id"],))


def issue_handoff(username: str, code: Optional[str] = None, work_id: Optional[str] = None) -> dict:
    """Ainult metaandmete kood (testidele); tavatee on ühtne agendikood (`agent_proposals`)."""
    out = agent_handoff.issue(username, "", {KIND: (work_id, MAX_USES)}, code=code)
    return {**out, "max_uses": MAX_USES}


# ── Projektsioon: väljad kujul, mida agent näeb ja `seen`-is tagasi saadab ──────

def _read_meta(work_dir: str) -> dict:
    try:
        with open(os.path.join(work_dir, "_metadata.json"), encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def _entity_view(e) -> Optional[dict]:
    if isinstance(e, dict):
        out = {"id": e.get("id") or None, "label": e.get("label") or e.get("name") or None}
        return out if out["id"] or out["label"] else None
    if isinstance(e, str) and e.strip():
        return {"id": None, "label": e.strip()}
    return None


def fields_view(meta: dict) -> dict:
    """Lubatud väljad agendi vaates. `seen` võrreldakse SELLE kuju järgi (`_key`)."""
    genre = meta.get("genre")
    genres = genre if isinstance(genre, list) else [genre] if genre else []
    t = meta.get("type")
    return {
        "title": meta.get("title") or "",
        "dating": meta.get("dating") or None,
        "location": _entity_view(meta.get("location")),
        "publisher": _entity_view(meta.get("publisher")),
        "genre": [g for g in (_entity_view(x) for x in genres) if g],
        "languages": [x for x in meta.get("languages") or [] if isinstance(x, str)],
        "type": (t.get("id") if isinstance(t, dict) else None) or None,
        "creators": [{"id": c.get("id") or None, "name": c.get("name") or None, "role": c.get("role") or None}
                     for c in meta.get("creators") or [] if isinstance(c, dict)],
    }


def _ent_key(e) -> Optional[str]:
    if not isinstance(e, dict):
        return None
    return e.get("id") or ("label:" + (e.get("label") or "").strip()) if (e.get("id") or e.get("label")) else None


def _key(field: str, value):
    """Võrdluskuju: olem = id (puudumisel silt), keeled hulgana, isikud (id|nimi, roll) järjendina.
    Kuvamiseks mõeldud sildi muutus (rikastus) ei tee rida aegunuks."""
    if field == "title":
        return (value or "").strip() if isinstance(value, str) else value
    if field in ("location", "publisher"):
        return _ent_key(value)
    if field == "genre":
        return sorted(k for k in (_ent_key(x) for x in value or []) if k) if isinstance(value, list) else value
    if field == "languages":
        return sorted(set(value)) if isinstance(value, list) else value
    if field == "creators":
        if not isinstance(value, list):
            return value
        return [((c.get("id") or c.get("name")), c.get("role")) for c in value if isinstance(c, dict)]
    return value                      # dating (dict), type (Q-kood)


# ── Esitus ───────────────────────────────────────────────────────────────────

def _clean_sources(raw, label: str, page_count: int) -> list:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SOURCES:
        raise ProposalError(f"invalid_source: {label}.sources")
    out = []
    for j, s in enumerate(raw):
        sl = f"{label}.sources[{j}]"
        if not isinstance(s, dict):
            raise ProposalError(f"invalid_source: {sl}")
        quote = s.get("quote")
        if quote is not None and (not isinstance(quote, str) or len(quote) > MAX_QUOTE):
            raise ProposalError(f"invalid_source: {sl}.quote")
        quote = quote.strip() if isinstance(quote, str) else ""
        if s.get("kind") == "ester" and set(s) <= {"kind", "ref", "quote"}:
            if not isinstance(s.get("ref"), str) or not ESTER_REF.fullmatch(s["ref"]):
                raise ProposalError(f"invalid_source: {sl}.ref")
            out.append({"kind": "ester", "ref": s["ref"], **({"quote": quote} if quote else {})})
        elif s.get("kind") == "page" and set(s) == {"kind", "page", "quote"}:
            page = s.get("page")
            if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= page_count:
                raise ProposalError(f"invalid_source: {sl}.page")
            if not quote:
                raise ProposalError(f"invalid_source: {sl}.quote")
            out.append({"kind": "page", "page": page, "quote": quote})
        else:
            raise ProposalError(f"invalid_source: {sl}")
    return out


def _clean_label(v, label: str) -> str:
    if not isinstance(v, str) or not v.strip() or len(v) > MAX_LABEL:
        raise ProposalError(f"invalid_value: {label}")
    return v.strip()


def _person(pid, label: str) -> dict:
    from .prosopography.person_crud import get_person
    if not isinstance(pid, str) or not PERSON_ID.fullmatch(pid):
        raise ProposalError(f"invalid_value: {label}.id")
    person = get_person(pid)
    if not person or person.get("record_status") == "tombstone" or person.get("merged_into"):
        raise ProposalError(f"unknown_person: {label}.id")
    name = (person.get("name") or {}).get("label")
    if not isinstance(name, str) or not name.strip():
        raise ProposalError(f"unknown_person: {label}.id")
    return {"id": pid, "name": name.strip()}


def _clean_value(field: str, v, label: str):
    """Väärtus salvestatavale kujule. Tagastab (salvestatav, vaade)."""
    if field == "title":
        if not isinstance(v, str) or not v.strip() or len(v) > MAX_TITLE:
            raise ProposalError(f"invalid_value: {label}")
        return v.strip()
    if field == "dating":
        if not isinstance(v, dict):
            raise ProposalError(f"invalid_value: {label}")
        try:
            return clean_dating(v)
        except ValueError as e:
            raise ProposalError(f"invalid_value: {label}: {e}")
    if field == "type":
        if v not in TYPES:
            raise ProposalError(f"invalid_value: {label}")
        return dict(TYPES[v])
    if field == "languages":
        if not isinstance(v, list) or not 1 <= len(v) <= 10 or \
                not all(isinstance(x, str) and LANG.fullmatch(x) for x in v):
            raise ProposalError(f"invalid_value: {label}")
        return list(dict.fromkeys(v))
    if field == "location":
        if v is None:
            return None
        if not isinstance(v, dict) or set(v) - {"id", "label"}:
            raise ProposalError(f"invalid_value: {label}")
        out = {"label": _clean_label(v.get("label"), f"{label}.label")}
        if v.get("id") is not None:
            if not isinstance(v["id"], str) or not QID.fullmatch(v["id"]):
                raise ProposalError(f"invalid_value: {label}.id")
            out.update(id=v["id"], source="wikidata")
        return out
    if field == "publisher":
        # Trükkal on isik (prosopograafia): ainult olemasolev VUTT-i kaart.
        if v is None:
            return None
        if not isinstance(v, dict) or set(v) != {"id"}:
            raise ProposalError(f"invalid_value: {label}")
        p = _person(v["id"], label)
        return {"id": p["id"], "label": p["name"]}
    if field == "genre":
        if not isinstance(v, list) or not 1 <= len(v) <= 5:
            raise ProposalError(f"invalid_value: {label}")
        out = []
        for j, g in enumerate(v):
            gl = f"{label}[{j}]"
            if not isinstance(g, dict) or set(g) != {"id", "label"} or \
                    not isinstance(g["id"], str) or not QID.fullmatch(g["id"]):
                raise ProposalError(f"invalid_value: {gl}")
            out.append({"id": g["id"], "label": _clean_label(g["label"], f"{gl}.label"), "source": "wikidata"})
        if len({g["id"] for g in out}) != len(out):
            raise ProposalError(f"invalid_value: {label}")
        return out[0] if len(out) == 1 else out
    if field == "creators":
        if not isinstance(v, list) or not 1 <= len(v) <= 50:
            raise ProposalError(f"invalid_value: {label}")
        out = []
        for j, c in enumerate(v):
            cl = f"{label}[{j}]"
            if not isinstance(c, dict) or set(c) != {"id", "role"} or c["role"] not in CREATOR_ROLES:
                raise ProposalError(f"invalid_value: {cl}")
            p = _person(c["id"], cl)
            out.append({"name": p["name"], "role": c["role"], "id": p["id"]})
        if len({(c["id"], c["role"]) for c in out}) != len(out):
            raise ProposalError(f"invalid_value: {label}")
        return out
    raise ProposalError(f"invalid_field: {label}")


def _view_of(field: str, stored):
    """Salvestatav väärtus → `fields_view` kuju (sama projektsioon nagu elav seis)."""
    return fields_view({field: stored})[field]


def _clean_row(raw, i: int, live: dict, page_count: int) -> dict:
    label = f"rows[{i}]"
    if not isinstance(raw, dict) or set(raw) - _ROW_KEYS or raw.get("op") not in ("set", "flag"):
        raise ProposalError(f"invalid_row: {label}")
    field = raw.get("field")
    sources = _clean_sources(raw.get("sources"), label, page_count)
    note = raw.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
        raise ProposalError(f"invalid_note: {label}.note")
    note = (note or "").strip() or None
    if raw["op"] == "flag":
        if field not in FIELDS and field != "*":
            raise ProposalError(f"invalid_field: {label}.field")
        if "value" in raw or "seen" in raw or not note:
            raise ProposalError(f"invalid_row: {label}")
        return {"op": "flag", "field": field, "sources": sources, "note": note, "status": "pending"}
    if field not in FIELDS:
        raise ProposalError(f"invalid_field: {label}.field")
    if "value" not in raw or "seen" not in raw:
        raise ProposalError(f"invalid_row: {label}")
    value = _clean_value(field, raw["value"], f"{label}.value")
    # Agent nägi teist seisu kui praegu → pole mõtet talletada (nagu exemplar_proposals).
    if _key(field, raw["seen"]) != _key(field, live[field]):
        raise ProposalError(f"stale_seen: {label}.seen")
    if _key(field, _view_of(field, value)) == _key(field, live[field]):
        raise ProposalError(f"no_change: {label}")
    return {"op": "set", "field": field, "value": value, "seen": live[field], "sources": sources,
            **({"note": note} if note else {}), "status": "pending"}


def _page_count(work_dir: str) -> int:
    from .work_parts import page_stems
    return len(page_stems(work_dir))


def read_source(code: str, work_id: str, work_dir: str) -> dict:
    """Väljade praegune vaade agendile (`seen` alus). Koodiga; ei kuluta."""
    agent_handoff.check(code, KIND, work_id, ProposalError)
    return {"work_id": work_id, "fields": fields_view(_read_meta(work_dir)),
            "pages": _page_count(work_dir), "types": sorted(TYPES), "roles": list(CREATOR_ROLES)}


def submit(code: str, work_id: str, work_dir: str, rows: list, note: Optional[str] = None) -> dict:
    """Talletab ainult ootel ettepaneku; teost ei muudeta."""
    if not isinstance(code, str) or len(code) > agent_handoff.MAX_CODE_LEN:
        raise ProposalError("invalid_or_expired_handoff")
    # Kood ENNE igat muud kontrolli (N19-06): router jõuab siia ainult olemasoleva teosega.
    agent_handoff.check(code, KIND, work_id, ProposalError, need_use=True)
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ProposalError("invalid_rows")
    if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
        raise ProposalError("invalid_note")
    live = fields_view(_read_meta(work_dir))
    pages = _page_count(work_dir)
    clean = [_clean_row(r, i, live, pages) for i, r in enumerate(rows)]
    fields = [r["field"] for r in clean if r["op"] == "set"]
    if len(set(fields)) != len(fields):
        raise ProposalError("duplicate_field")
    payload = json.dumps({"rows": clean}, ensure_ascii=False)
    if len(payload.encode()) > MAX_BODY_BYTES:
        raise ProposalError("proposal_too_large")
    now = int(time.time())
    proposal_id = secrets.token_urlsafe(16)
    with _db() as db:
        _clean(db, now)
        handoff = agent_handoff.consume(db, code, KIND, work_id, now, ProposalError)
        db.execute("INSERT INTO proposal VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (proposal_id, work_id, handoff["username"], now, now + PROPOSAL_TTL,
                    (note or "").strip() or None, payload))
    return {"proposal_id": proposal_id, "work_id": work_id, "status": "pending",
            "rows": len(clean), "expires_at": now + PROPOSAL_TTL}


# ── Ülevaatus ────────────────────────────────────────────────────────────────

def _review_state(row: dict, expired: bool, live: dict) -> str:
    if row["status"] != "pending":
        return row["status"]
    if expired:
        return "expired"
    if row["op"] == "set" and _key(row["field"], row["seen"]) != _key(row["field"], live[row["field"]]):
        return "stale"
    return "pending"


def _view(row: dict, index: int, expired: bool, live: dict) -> dict:
    out = {"index": index, **row, "review_state": _review_state(row, expired, live)}
    if row["op"] == "set":
        out["current"] = live[row["field"]]
        out["proposed"] = _view_of(row["field"], row["value"])
    return out


def list_for_work(work_id: str, work_dir: str, username: str, see_all: bool = False) -> list[dict]:
    """Kasutaja ettepanekud teosele (uuemad ees); `see_all` (superadmin) = kõigi omad (#869)."""
    now = int(time.time())
    with _db() as db:
        _clean(db, now)
        rows = db.execute("SELECT * FROM proposal WHERE work_id=? AND (? OR username=?) ORDER BY created_at DESC",
                          (work_id, see_all, username)).fetchall()
    live = fields_view(_read_meta(work_dir))
    out = []
    for p in rows:
        expired = p["expires_at"] <= now
        items = json.loads(p["payload"])["rows"]
        out.append({"proposal_id": p["id"], "username": p["username"], "created_at": p["created_at"],
                    "expires_at": p["expires_at"], "note": p["note"],
                    "rows": [_view(r, i, expired, live) for i, r in enumerate(items)]})
    return out


def list_pending_summary(username: str, see_all: bool = False) -> list[dict]:
    """Ettepanekud, kus on otsustamata ridu (`/admin/agents` loend)."""
    from .utils import find_directory_by_id
    now = int(time.time())
    with _db() as db:
        _clean(db, now)
        rows = db.execute("SELECT * FROM proposal WHERE (? OR username=?) AND expires_at>? ORDER BY created_at DESC",
                          (see_all, username, now)).fetchall()
    cache, out = {}, []
    for p in rows:
        pending = [r for r in json.loads(p["payload"])["rows"] if r["status"] == "pending"]
        if not pending:
            continue
        if p["work_id"] not in cache:
            work_dir = find_directory_by_id(p["work_id"])
            cache[p["work_id"]] = fields_view(_read_meta(work_dir)) if work_dir else None
        live = cache[p["work_id"]]
        stale = len(pending) if live is None else \
            sum(1 for r in pending if _review_state(r, False, live) != "pending")
        out.append({"proposal_id": p["id"], "work_id": p["work_id"], "username": p["username"],
                    "created_at": p["created_at"], "pending": len(pending), "stale": stale})
    return out


def _parse_picks(picks) -> list[tuple[str, int]]:
    if not isinstance(picks, list) or not 0 < len(picks) <= MAX_BATCH:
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


def _apply(work_dir: str, sets: list, username: str, proposal_ids: list, background_tasks) -> dict:
    """Valitud `set`-read üheks kirjutuseks; `seen` kontrollitakse luku SEES (ADR 0094 p 7)."""
    from .metadata_ops import BulkUpdateError, bulk_update_works
    meta_path = os.path.join(work_dir, "_metadata.json")
    stale: list = []

    def transform(meta: dict) -> dict:
        live = fields_view(meta)
        for key, r in sets:
            if _key(r["field"], r["seen"]) != _key(r["field"], live[r["field"]]):
                stale.append(key)
        if stale:
            raise ProposalError("stale")
        return {r["field"]: r["value"] for _, r in sets}

    fields = ", ".join(r["field"] for _, r in sets)
    message = f"Meta: agendi ettepanek ({fields})\n\nProposal: {', '.join(proposal_ids)}"
    try:
        counts = bulk_update_works([(meta_path, transform)], username, message,
                                   background_tasks=background_tasks, call_ptw=True, all_or_nothing=True)
    except BulkUpdateError as e:
        if stale:
            raise ProposalError("stale: " + ", ".join(f"{p}/{i}" for p, i in stale))
        raise ProposalError(f"write_failed: {e}")
    if counts.get("updated"):
        from .cache_invalidation import invalidate_all_caches
        invalidate_all_caches()
        if background_tasks is not None:
            # Sama järeltöö nagu /update-work-metadata: sildid (Wikidata) ja isikuväljad.
            from .entity_labels_ops import enrich_entity_labels_async
            from .people_ops import process_person_fields_metadata
            meta = _read_meta(work_dir)
            background_tasks.add_task(process_person_fields_metadata, meta)
            background_tasks.add_task(enrich_entity_labels_async, meta)
    return counts


@_serialized
def decide(work_id: str, work_dir: str, username: str, picks: list, action: str,
           background_tasks=None, see_all: bool = False) -> dict:
    """Valitud read (`[(proposal_id, index)]`) vastu ÜHE kirjutusega või tagasi.

    `set`-rea vastuvõtt kirjutab välja; `flag`-i vastuvõtt = „nähtud", kirjutust ei ole.
    Atomaarne: üks mitteotsustatav või aegunud rida → midagi ei kirjutata ega märgita.
    Valimata read jäävad ootele.
    """
    if action not in ("accept", "reject"):
        raise ProposalError("invalid_decision")
    keys = _parse_picks(picks)
    now = int(time.time())
    with _db() as db:
        loaded: dict = {}
        for pid, _ in keys:
            if pid not in loaded:
                row = db.execute("SELECT * FROM proposal WHERE id=? AND work_id=? AND (? OR username=?)",
                                 (pid, work_id, see_all, username)).fetchone()
                if row is None:
                    raise ProposalError("proposal_not_found")
                loaded[pid] = (json.loads(row["payload"])["rows"], row["expires_at"] <= now)
        live = fields_view(_read_meta(work_dir))
        for pid, index in keys:
            items, expired = loaded[pid]
            if not 0 <= index < len(items):
                raise ProposalError(f"not_decidable: {pid}/{index}")
            state = _review_state(items[index], expired, live)
            ok = state == "pending" if action == "accept" else items[index]["status"] == "pending"
            if not ok:
                raise ProposalError(f"{'stale' if state == 'stale' else 'not_decidable'}: {pid}/{index}")
        result = {"accepted": 0, "rejected": 0, "updated": False}
        if action == "accept":
            sets = [((pid, index), loaded[pid][0][index]) for pid, index in keys
                    if loaded[pid][0][index]["op"] == "set"]
            fields = [r["field"] for _, r in sets]
            if len(set(fields)) != len(fields):
                raise ProposalError("duplicate_field")
            if sets:
                counts = _apply(work_dir, sets, username, list(dict.fromkeys(p for (p, _), _ in sets)),
                                background_tasks)
                result["updated"] = bool(counts.get("updated"))
                result["git_committed"] = counts.get("git_committed", True)
            result["accepted"] = len(keys)
        else:
            result["rejected"] = len(keys)
        stamp = {"decided_by": username, "decided_at": now}
        for pid, index in keys:
            loaded[pid][0][index].update(stamp, status="accepted" if action == "accept" else "rejected")
        for pid, (items, _) in loaded.items():
            db.execute("UPDATE proposal SET payload=? WHERE id=?",
                       (json.dumps({"rows": items}, ensure_ascii=False), pid))
    return result
