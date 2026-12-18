"""Teose metaandmete ettepanek (#935, ADR 0094).

Agent loeb koodiga lubatud väljade praeguse vaate (`get_work_metadata_source`) —
SEE on `seen`-i alus, mitte `get_work`-i kuvatekst. VUTT talletab ettepaneku AINULT
ootel kujul; koodi andnud toimetaja otsustab teose halduse „Metaandmed" vahekaardil
rea kaupa.
"""
from __future__ import annotations

import json
import re

from .errors import VuttError

_WORK_ID = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
MAX_ROWS = 20


def _check_work_id(work_id: str) -> None:
    if not isinstance(work_id, str) or not _WORK_ID.fullmatch(work_id):
        raise VuttError("Vigane work_id; kasuta search_works'i tulemuse work_id-d.")


def source(client, handoff_code: str, work_id: str) -> str:
    _check_work_id(work_id)
    data = client.api_post("/works/metadata-proposals/source", {"code": handoff_code, "work_id": work_id})
    if not isinstance(data, dict) or not isinstance(data.get("fields"), dict):
        raise VuttError("VUTT ei tagastanud teose välju.")
    return json.dumps(data, ensure_ascii=False, indent=1)


def submit(client, handoff_code: str, work_id: str, rows: list, note: str | None = None) -> str:
    _check_work_id(work_id)
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise VuttError(f"Ettepanekus peab olema 1–{MAX_ROWS} rida.")
    body = {"code": handoff_code, "work_id": work_id, "rows": rows}
    if note:
        body["note"] = note
    result = client.api_post_once("/works/metadata-proposals/submit", body)
    return (f"Ettepanek talletatud teose {work_id} jaoks: {result.get('rows')} rida, "
            f"proposal_id={result.get('proposal_id')}. Toimetaja vaatab need üle teose halduse "
            "„Metaandmed\" vahekaardil; teost ei muudetud.")
