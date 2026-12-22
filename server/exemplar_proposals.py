# server/exemplar_proposals.py
"""Agendi eksemplari-ettepanekud (#703, ADR 0076 §7, ADR 0058 täiendus 2026-11-01).

Sama piir nagu osade ettepanekutel (`work_part_proposals`): MCP esitab agendikoodiga
AINULT ootel ettepaneku (`state/` SQLite, väljaspool teadusandmete gitti). Superadmin
otsustab teose halduse vahekaardil „Eksemplarid" rea kaupa või valitud read ühe
partiina; vastuvõtt käib `work_exemplars.apply_proposal_ops` kaudu (work_lock →
metadata_lock → `bulk_update_works`, üks commit).

Rida on kas uus eksemplar (`create`) või olemasoleva väljade muudatus (`update` +
`base`). Konflikt on rea tasemel: `review_state` arvutatakse igal lugemisel elava
`_metadata.json`-i ja hoidjate registri vastu, mitte ei salvestata — hoidja lisamine
registrisse vabastab rea ilma uue esituseta, toimetaja hilisem parandus teeb rea
`stale`-iks.

Aegumine kustutab ainult ettepaneku, mille ükski rida pole otsustatud. Otsustatud
ridadega ettepanek jääb alles („töödeldud" märge hilisemale läbikäigule); tema ootel
read on `expired` ega ole kinnitatavad.
"""
from __future__ import annotations

import os
import re
import time
from typing import Optional

from .config import STATE_DIR
from . import agent_handoff
from .proposal_store import (ROWS_SCHEMA, ProposalError, decision_lock, list_rows, load_picked, open_db,
                             parse_picks, pending_summary, read_meta, save_decided, submit_rows)
from .archives_registry import read_archives, resolve_holder
from . import work_exemplars as we

DB_PATH = os.path.join(STATE_DIR, "exemplar_proposals.sqlite3")
KIND = "exemplars"
MAX_USES = 20
MAX_ROWS = 30
MAX_BODY_BYTES = 64_000
MAX_QUOTE = 500
MAX_BATCH = 200
PROPOSAL_TTL = 14 * 24 * 60 * 60
ESTER_REF = re.compile(r"^b\d{7,8}$")
_ROW_KEYS = {"op", "exemplar_id", "fields", "base", "source"}
_SOURCE_KEYS = {"kind", "ref", "quote"}

_serialized = decision_lock()


def _db():
    return open_db(DB_PATH, ROWS_SCHEMA)


def issue_handoff(username: str, code: Optional[str] = None, work_id: Optional[str] = None) -> dict:
    """Ainult eksemplaride kood (testidele); tavatee on ühtne agendikood (`agent_proposals`)."""
    out = agent_handoff.issue(username, "", {KIND: (work_id, MAX_USES)}, code=code)
    return {**out, "max_uses": MAX_USES}


# ── Esitus ───────────────────────────────────────────────────────────────────

def _clean_source(raw, label: str) -> dict:
    if not isinstance(raw, dict) or set(raw) != _SOURCE_KEYS or raw.get("kind") != "ester":
        raise ProposalError(f"invalid_source: {label}.source")
    ref, quote = raw.get("ref"), raw.get("quote")
    if not isinstance(ref, str) or not ESTER_REF.fullmatch(ref):
        raise ProposalError(f"invalid_source: {label}.source.ref")
    if not isinstance(quote, str) or not quote.strip() or len(quote) > MAX_QUOTE:
        raise ProposalError(f"invalid_source: {label}.source.quote")
    return {"kind": "ester", "ref": ref, "quote": quote.strip()}


def _clean_fields(raw, label: str, create: bool) -> dict:
    """Väljad salvestatavale kujule samade puhastajatega nagu käsitsi muutmisel."""
    if not isinstance(raw, dict) or not raw or set(raw) - set(we.EDITABLE_FIELDS):
        raise ProposalError(f"invalid_field: {label}.fields")
    out = {}
    for f, v in raw.items():
        try:
            out[f] = we._norm_field(f, v)
        except we.ExemplarError as e:
            raise ProposalError(f"{label}.fields.{f}: {e}")
    if create:
        if not out.get("holder"):
            raise ProposalError(f"invalid_field: {label}.fields.holder")
        out = {k: v for k, v in out.items() if v is not None}
    elif "holder" in out and not out["holder"]:
        raise ProposalError(f"invalid_field: {label}.fields.holder")
    if out.get("holder"):
        # Alias → võti (ADR 0076 täiendus 2026-11-02): eksemplar kannab ainult võtit.
        # Tundmatu kuju jääb alles ja rida on `blocked_holder`, kuni register teda tunneb.
        out["holder"] = resolve_holder(_archives(), out["holder"]) or out["holder"]
    try:
        we.normalize_exemplar({"id": "x", "holder": out.get("holder") or "x",
                               **{k: v for k, v in out.items() if k != "holder"}})
    except we.ExemplarError as e:
        raise ProposalError(f"{label}.fields: {e}")
    return out


def _clean_row(raw, i: int, live: dict) -> dict:
    label = f"rows[{i}]"
    if not isinstance(raw, dict) or set(raw) - _ROW_KEYS or raw.get("op") not in ("create", "update"):
        raise ProposalError(f"invalid_row: {label}")
    create = raw["op"] == "create"
    row = {"op": raw["op"], "fields": _clean_fields(raw.get("fields"), label, create),
           "source": _clean_source(raw.get("source"), label), "status": "pending"}
    of = (row["fields"].get("reproduction") or {}).get("of")
    if of is not None and (of not in live or of == raw.get("exemplar_id")):
        # Originaal peab olema teose olemasolev teine eksemplar (ADR 0076 §11).
        raise ProposalError(f"invalid_field: {label}.fields.reproduction.of")
    if create:
        if "exemplar_id" in raw or "base" in raw:
            raise ProposalError(f"invalid_row: {label}")
        return row
    ex_id = raw.get("exemplar_id")
    if not isinstance(ex_id, str) or ex_id not in live:
        raise ProposalError(f"unknown_exemplar: {label}.exemplar_id")
    base = raw.get("base")
    if not isinstance(base, dict) or set(base) != set(row["fields"]):
        raise ProposalError(f"invalid_base: {label}.base")
    try:
        clean_base = {f: we._norm_field(f, v) for f, v in base.items()}
    except we.ExemplarError as e:
        raise ProposalError(f"invalid_base: {label}.base: {e}")
    # Agent nägi teist seisu kui praegu → pole mõtet talletada (ADR 0076 §7).
    if any(clean_base[f] != live[ex_id].get(f) for f in clean_base):
        raise ProposalError(f"stale_base: {label}.base")
    return {**row, "exemplar_id": ex_id, "base": clean_base}


def submit(code: str, work_id: str, work_dir: str, rows: list, note: Optional[str] = None) -> dict:
    """Talletab ainult ootel ettepaneku; teost ei muudeta."""
    def clean(raw: list) -> list:
        live = _live(work_dir)
        return [_clean_row(r, i, live) for i, r in enumerate(raw)]
    return submit_rows(_db, KIND, code, work_id, rows, note, clean,
                       max_rows=MAX_ROWS, max_body=MAX_BODY_BYTES, ttl=PROPOSAL_TTL)


# ── Ülevaatus ────────────────────────────────────────────────────────────────

def _archives() -> dict:
    from .config import ARCHIVES_FILE
    return read_archives(ARCHIVES_FILE)


def _holders() -> set:
    # Sama lugemisviis mis `work_exemplars._check_holder`: register ja kinnitus ei tohi lahku minna.
    # Ainult võtmed: alias ei ole eksemplari hoidja.
    return set(_archives())


def _review_state(row: dict, expired: bool, live: dict, holders: set) -> str:
    """Rea olek elava seisu vastu (järjekord on tähenduslik)."""
    if row["status"] != "pending":
        return row["status"]
    if expired:
        return "expired"
    if row["op"] == "update":
        x = live.get(row["exemplar_id"])
        if x is None or any(row["base"][f] != x.get(f) for f in row["base"]):
            return "stale"
        fields = row["fields"]
        if "holder" in fields and fields["holder"] != x.get("holder") and fields["holder"] not in holders:
            return "blocked_holder"
        # Topelt ainult siis, kui muudatus puudutab hoidjat või kohaviita (vana topelt ei blokeeri muud).
        if ("holder" in fields or "shelfmark" in fields) and \
                we.duplicate_of({**x, **fields}, live.values(), skip_id=x["id"]):
            return "duplicate"
        return "pending"
    fields = row["fields"]
    if fields["holder"] not in holders:
        return "blocked_holder"
    if we.duplicate_of(fields, live.values()):
        return "duplicate"
    return "pending"


def _view(row: dict, index: int, expired: bool, live: dict, holders: set) -> dict:
    out = {"index": index, **row, "review_state": _review_state(row, expired, live, holders),
           "current": live.get(row["exemplar_id"]) if row["op"] == "update" else None}
    return out


def _live(work_dir: str) -> dict:
    return {x["id"]: x for x in read_meta(work_dir).get("exemplars") or [] if isinstance(x, dict)}


def list_for_work(work_id: str, work_dir: str, username: str, see_all: bool = False) -> list[dict]:
    live, holders = _live(work_dir), _holders()
    return list_rows(_db, work_id, username, see_all,
                     lambda r, i, expired: _view(r, i, expired, live, holders))


def list_pending_summary(username: str, see_all: bool = False) -> list[dict]:
    """`stale` = ootel read, mida praegu kinnitada ei saa (aegunud alus, topelt, hoidja)."""
    holders = _holders()
    return pending_summary(_db, username, see_all, lambda work_dir: _live(work_dir) if work_dir else {},
                           lambda r, live: _review_state(r, False, live, holders) != "pending")


@_serialized
def decide(work_id: str, work_dir: str, username: str, picks: list, action: str,
           background_tasks=None, see_all: bool = False) -> dict:
    """Valitud read (`[(proposal_id, index)]`) vastu ÜHE kirjutusega või tagasi.

    Klient saadab read, mida kasutaja nägi. Vastuvõtul peab iga rida olema praegu
    `pending` (mitte aegunud alus, topelt, registrist puuduv hoidja ega aegunud
    ettepanek); tagasilükkamisel piisab, et rida pole veel otsustatud.
    Atomaarne: üks mitteotsustatav rida → midagi ei kirjutata.
    """
    if action not in ("accept", "reject"):
        raise ProposalError("invalid_decision")
    keys = parse_picks(picks, MAX_BATCH)
    now = int(time.time())
    with _db() as db:
        loaded = load_picked(db, keys, work_id, username, see_all, now)
        live, holders = _live(work_dir), _holders()
        for pid, index in keys:
            items, expired = loaded[pid]
            # Kinnitada saab ainult kinnitatava rea; tagasi lükata iga otsustamata rea
            # (ka aegunud, topelt, puuduva hoidjaga) — muidu jääks ta loendisse ripakile.
            ok = (_review_state(items[index], expired, live, holders) == "pending" if action == "accept"
                  else items[index]["status"] == "pending")
            if not ok:
                raise ProposalError(f"not_decidable: {pid}/{index}")
        accepted: list = []
        if action == "accept":
            ops = []
            for pid, index in keys:
                r = loaded[pid][0][index]
                op = {"op": r["op"], "fields": r["fields"], "source_ref": r["source"]["ref"]}
                if r["op"] == "update":
                    op.update(exemplar_id=r["exemplar_id"], base=r["base"])
                ops.append(op)
            refs = ", ".join(dict.fromkeys(op["source_ref"] for op in ops))
            message = f"Eksemplar: {len(ops)} agendi ettepanekut vastu võetud (ESTER {refs})"
            try:
                accepted = we.apply_proposal_ops(work_dir, ops, username, message, background_tasks)
            except we.ExemplarError as e:
                code, _, i = str(e).partition(":")
                if code in ("stale", "duplicate") and i.isdigit():
                    pid, index = keys[int(i)]
                    raise ProposalError(f"{code}: {pid}/{index}")
                raise ProposalError(f"invalid_row: {e}")
        for n, (pid, index) in enumerate(keys):
            if action == "accept" and loaded[pid][0][index]["op"] == "create":
                loaded[pid][0][index]["created_exemplar_id"] = accepted[n]
        save_decided(db, loaded, keys, action, username, now)
    return {"accepted": accepted, "rejected": len(keys) if action == "reject" else 0}
