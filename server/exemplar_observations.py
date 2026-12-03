# server/exemplar_observations.py
"""Vesimärgi/paberi vaatlused (#696 etapp 3, ADR 0091): `_exemplars/{eid}/observations.json`.

Vaatlus = üks vesimärgitüüp eksemplari kindlates kohtades (`kind: watermark`) VÕI vesimärgita
paber (`kind: unmarked`). Paberiandmed on vaatluse juures — eksemplar koosneb eri poognatest ja
vahelehtedest. Fail on gitis (nagu `images.json`), kirjutus `exemplar_locks` all, `revision` on
optimistlik lukk. Ainult eestikeelne sisu (paljas võti = et); hilisem inglise keel `*_en` kõrvale.

1. sammus kirjutab ainult import: allika identiteet (`source.kind`, `source.db_id`) on
korduskindluse võti ja olemasolevat vaatlust import EI muuda (uurija parandused on ohutud).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date
from typing import Optional

from . import exemplar_images as ei
from .config import get_logger
from .utils import generate_nanoid

logger = get_logger(__name__)

OBS_NAME = ei.OBSERVATIONS_NAME
KINDS = ("watermark", "unmarked")
PAPER_KEYS = ("type", "quality", "mould", "edge", "sheet_size", "chain_lines", "laid_lines", "characterization")
WATERMARK_KEYS = ("iph", "description", "text", "placement")
_TEXT_KEYS = ("locus", "description", "text", "placement", "comment")
_KEY_ORDER = ("id", "kind", "locus", "iph", "description", "text", "placement", "paper", "comment",
              "source", "added_by", "at")
_LONG = {"description", "comment"}
_MAX_LONG, _MAX_SHORT = 4000, 500
_IPH_CODE = re.compile(r"^[A-Z](\.[0-9]+)*$")
SOURCE_KINDS = frozenset({"paber"})
# Kliendi kirjes lubatud võtmed (muu → 400, nt 1. sammus puuduv `pages`).
_INPUT_KEYS = frozenset({"kind", "locus", "iph", "description", "text", "placement", "paper", "comment", "source"})


class ObservationsError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def observations_path(work_dir: str, eid: str) -> str:
    return os.path.join(ei.exemplar_dir(work_dir, eid), OBS_NAME)


def read_observations(work_dir: str, eid: str) -> dict:
    try:
        with open(observations_path(work_dir, eid), "r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except FileNotFoundError:
        return {"revision": 0, "observations": []}
    return {"revision": int(data.get("revision") or 0), "observations": list(data.get("observations") or [])}


def _text(value, field: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ObservationsError(f"Väli {field} peab olema tekst")
    value = value.strip()
    limit = _MAX_LONG if field in _LONG else _MAX_SHORT
    if len(value) > limit:
        raise ObservationsError(f"Väli {field} on liiga pikk")
    return value or None


def _iph(value) -> list:
    if value in (None, []):
        return []
    if not isinstance(value, list):
        raise ObservationsError("IPH peab olema loend")
    out = []
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("code"), str) \
                or not _IPH_CODE.match(item["code"].strip()):
            raise ObservationsError(f"Vigane IPH kood: {item!r}")
        entry = {"code": item["code"].strip()}
        label = _text(item.get("label"), "iph")
        if label:
            entry["label"] = label
        out.append(entry)
    return out


def _paper(value) -> dict:
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ObservationsError("Paberiandmed peavad olema objekt")
    unknown = set(value) - set(PAPER_KEYS)
    if unknown:
        raise ObservationsError(f"Tundmatu paberiväli: {sorted(unknown)}")
    out = {}
    for k in PAPER_KEYS:
        v = _text(value.get(k), f"paper.{k}")
        if v:
            out[k] = v
    return out


def clean_observation(raw: dict) -> dict:
    """Kliendi/impordi vaatlus → valideeritud kirje (ilma `id`, `source`, `added_by`, `at`)."""
    if not isinstance(raw, dict):
        raise ObservationsError("Vigane vaatlus")
    unknown = set(raw) - _INPUT_KEYS
    if unknown:
        raise ObservationsError(f"Tundmatu väli: {sorted(unknown)}")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise ObservationsError(f"Vigane vaatluse liik: {kind}")
    out: dict = {"kind": kind}
    for k in _TEXT_KEYS:
        v = _text(raw.get(k), k)
        if v:
            out[k] = v
    iph = _iph(raw.get("iph"))
    if iph:
        out["iph"] = iph
    paper = _paper(raw.get("paper"))
    if paper:
        out["paper"] = paper
    if kind == "unmarked" and any(k in out for k in WATERMARK_KEYS):
        raise ObservationsError("Vesimärgita paberil ei ole vesimärgi välju")
    if len(out) == 1:
        raise ObservationsError("Vaatlusel peab olema vähemalt üks sisuline väli")
    return {k: out[k] for k in _KEY_ORDER if k in out}


def clean_source(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ObservationsError("Allikas puudub")
    if raw.get("kind") not in SOURCE_KINDS:
        raise ObservationsError(f"Vigane allika liik: {raw.get('kind')}")
    db_id = raw.get("db_id")
    if isinstance(db_id, bool) or not isinstance(db_id, int):
        raise ObservationsError("source.db_id peab olema täisarv")
    out = {"kind": raw["kind"]}
    ref = _text(raw.get("ref"), "ref")
    if ref:
        out["ref"] = ref
    out["db_id"] = db_id
    url = _text(raw.get("url"), "url")
    if url:
        if not re.match(r"^https?://", url, re.I):
            raise ObservationsError("source.url peab olema http(s) aadress")
        out["url"] = url
    return out


def _identity(src: dict) -> tuple:
    return (src.get("kind"), src.get("db_id"))


def import_observations(work_dir: str, eid: str, items: list, username: str) -> dict:
    """Korduskindel import: olemasolev allika identiteet jäetakse PUUTUMATA, uus lõppu.
    Kõik skipped → no-op (revision ja commit muutumata, ADR 0012). Commit
    `rollback_on_error=True`-ga: tõrke korral ketas taastatud, `added` ainult edu korral."""
    from .git_ops import save_with_git
    if not isinstance(items, list) or not items:
        raise ObservationsError("Vaatlusi pole")
    prepared = []
    seen = set()
    for raw in items:
        if not isinstance(raw, dict):
            raise ObservationsError("Vigane vaatlus")
        src = clean_source(raw.get("source"))
        ident = _identity(src)
        if ident in seen:
            raise ObservationsError(f"Sama allikas kaks korda: {ident}")
        seen.add(ident)
        obs = clean_observation({k: v for k, v in raw.items() if k != "source"})
        prepared.append((ident, obs, src))

    with ei.exemplar_locks(work_dir):
        ei.require_exemplar(work_dir, eid)
        current = read_observations(work_dir, eid)
        have = {_identity(o.get("source") or {}) for o in current["observations"]}
        taken = {o.get("id") for o in current["observations"]}
        today = date.today().isoformat()
        added, skipped, new = [], [], []
        for ident, obs, src in prepared:
            if ident in have:
                skipped.append(ident[1])
                continue
            oid = generate_nanoid()
            while oid in taken:
                oid = generate_nanoid()
            taken.add(oid)
            record = {"id": oid, **obs, "source": src, "added_by": username, "at": today}
            new.append({k: record[k] for k in _KEY_ORDER if k in record})
            added.append(oid)
        if not new:
            return {"added": [], "skipped": skipped, "revision": current["revision"], "git_committed": True}
        data = {"revision": current["revision"] + 1, "observations": current["observations"] + new}
        path = observations_path(work_dir, eid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        res = save_with_git(path, json.dumps(data, ensure_ascii=False, indent=2), username,
                            message=f"Eksemplar: vaatlused +{len(new)} [{eid}]", rollback_on_error=True)
        if isinstance(res, dict) and res.get("success") is False:
            logger.error("Vaatluste import: commit ebaõnnestus (%s): %s", path, res)
            raise ObservationsError("Vaatluste salvestamine ebaõnnestus", 500)
        return {"added": added, "skipped": skipped, "revision": data["revision"], "git_committed": True}


def observation_counts(work_dir: str, exemplar_ids) -> dict:
    """Eksemplarivaate jaoks: `{eid: n}`, ainult vaatlustega eksemplarid."""
    out = {}
    for eid in exemplar_ids:
        if not isinstance(eid, str) or not ei.ID_RE.match(eid):
            continue
        n = len(read_observations(work_dir, eid)["observations"])
        if n:
            out[eid] = n
    return out
