"""paber.ut.ee vesimärkide import VUTT-i (#696 etapp 3, ADR 0091).

Spets: docs/superpowers/specs/2026-12-03-vesimargi-vaatlus-design.md („Import").
Sisend: kohalik `~/kood/paber-arhiiv/andmed` (`eksemplarid.json`, `sobitus.csv`).
Kirjutab AINULT VUTT-i impordiotspunkti kaudu (`POST /works/{id}/exemplars/{eid}/observations/import`)
ja ainult olemasolevatesse eksemplaridesse — eksemplare ei looda (topeltide oht, liitmist pole).
Kuivkäivitus (vaikimisi) annab tabelid doktorandile: „Eksemplar puudub", „Teosevastet ei leitud",
„Kahtlane", „Valmis". Ainult eestikeelne plokk (`et`); ingliskeelne jääb arhiivi.

Kasutus:
    python3 -m scripts.paber_import --andmed ~/kood/paber-arhiiv/andmed --valjund <kaust>
    VUTT_ADMIN_TOKEN=… python3 -m scripts.paber_import --andmed … --valjund … --kirjuta
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.request
from typing import Callable, Optional

# paber.ut.ee vesimärgi silt → vaatluse võti (paberiväljad "paper.<võti>").
LABEL_MAP: dict[str, str] = {
    "Vesimärgi asukoht": "locus",
    "Vesimärgi klassifikatsioon IPH järgi": "iph",
    "Vesimärgi kirjeldus": "description",
    "Tekst vesimärgil": "text",
    "Vesimärgi paigutus lehel": "placement",
    "Kommentaar": "comment",
    "Paberi tüüp": "paper.type",
    "Paberi kvaliteet": "paper.quality",
    "Paberisõela tüüp": "paper.mould",
    "Paberi äär": "paper.edge",
    "Poogna (lehe) suurus": "paper.sheet_size",
    "Aheljoonte vahekaugus": "paper.chain_lines",
    "Ribijoonte tihedus": "paper.laid_lines",
    "Paberi iseloomustus": "paper.characterization",
}

# paber.ut.ee „Asukoht" → VUTT-i arhiivi võti (`/config/archives`, kontrollitud 2026-12-03).
HOLDER_MAP: dict[str, str] = {
    "Tartu Ülikooli Raamatukogu": "Tartu TÜR",
    "Tallinna Ülikooli Akadeemiline Raamatukogu": "Tallinn TLÜAR",
    "Eesti Kirjandusmuuseum": "Tartu EKM",
    "Ajalooarhiiv": "Tartu RA",
    "Tartu Ülikooli ajaloo muuseum": "Tartu TÜM",
    "Tallinna Linnaarhiiv": "Tallinn TLA",
}

DEFAULT_API = "https://vutt.utlib.ut.ee/api/files"


class UnknownLabel(ValueError):
    pass


# ── kaardistus ───────────────────────────────────────────────────────────────

def parse_iph(raw: str) -> list[dict]:
    """„A Inimene; mees\\nW Üksikud tähed" → [{code: A, label: …}, …]."""
    out = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([A-Z])(?:\s+(.*))?$", line)
        if not m:
            raise UnknownLabel(f"Vigane IPH rida: {line!r}")
        entry = {"code": m.group(1)}
        if m.group(2):
            entry["label"] = m.group(2).strip()
        out.append(entry)
    return out


def observation_from_watermark(wm: dict, paber_id: int) -> dict:
    """Üks paber.ut.ee vesimärk → impordikirje koos allikaga. Tundmatu silt → UnknownLabel."""
    obs: dict = {"kind": "watermark"}
    paper: dict = {}
    for label, value in (wm.get("valjad") or {}).items():
        key = LABEL_MAP.get(label)
        if key is None:
            raise UnknownLabel(f"Tundmatu silt: {label!r} (paber {paber_id})")
        if value is None or str(value).strip() == "":
            continue
        if key == "iph":
            obs["iph"] = parse_iph(value)
        elif key.startswith("paper."):
            paper[key[6:]] = str(value).strip()
        else:
            obs[key] = str(value).strip()
    if paper:
        obs["paper"] = paper
    nr = (wm.get("nr") or "").strip()
    db_id = int(wm["_db_id"])
    obs["source"] = {"kind": "paber", "ref": nr or f"db:{db_id}", "db_id": db_id,
                     "url": f"https://paber.ut.ee/ET/vesimargid/eksemplar/{paber_id}"}
    return obs


def observations_from_record(rec: dict) -> list[dict]:
    """Eksemplari kõik vesimärgid (ainult eestikeelne plokk)."""
    return [observation_from_watermark(wm, int(rec["id"])) for wm in (rec.get("et") or {}).get("vesimargid") or []]


# ── sobitus ──────────────────────────────────────────────────────────────────

_KONV = re.compile(r"\(\s*konv(?:oluut)?\.?\s*\)", re.I)


def normalize_shelfmark(s: str) -> str:
    s = _KONV.sub("", s or "")
    return re.sub(r"[\s.,;:\-]+", "", s).casefold()


def jaanson_numbers(exemplars: list) -> set[str]:
    out = set()
    for x in exemplars or []:
        src = (x or {}).get("source") or {}
        if src.get("kind") == "jaanson":
            m = re.search(r"\d+", src.get("ref") or "")
            if m:
                out.add(m.group(0))
    return out


def _paber_jaanson(rec: dict, row: dict) -> Optional[str]:
    # sobitus.csv veerus on kohati lisatekst („912.", „935 DSpace: …") → ainult number.
    m = re.match(r"\s*(\d+)", row.get("jaanson") or "")
    if m:
        return m.group(1)
    m = re.search(r"Jaanson:\s*(\d+)", ((rec.get("et") or {}).get("valjad") or {}).get("Muu info") or "")
    return m.group(1) if m else None


def match_exemplar(rec: dict, row: dict, vutt: dict) -> dict:
    """Spets „Import" p 1: automaatne vaste ainult siis, kui hoidja JA kohaviit on, täpselt üks
    eksemplar vastab ja vastuolusid ei ole. Kohaviida vaste üksi ei ole tõend."""
    valjad = (rec.get("et") or {}).get("valjad") or {}
    hoidja = (valjad.get("Asukoht") or "").strip()
    kohaviit = (valjad.get("Kohaviit") or "").strip()
    if not hoidja or not kohaviit:
        return {"status": "kahtlane", "eid": None, "reason": "hoidja/kohaviit puudub"}
    holder = HOLDER_MAP.get(hoidja)
    if not holder:
        return {"status": "kahtlane", "eid": None, "reason": f"tundmatu hoidja: {hoidja}"}
    markus = (row.get("markus") or "").strip()
    if markus:
        return {"status": "kahtlane", "eid": None, "reason": f"märkus: {markus}"}
    exemplars = vutt.get("exemplars") or []
    pj = _paber_jaanson(rec, row)
    vj = jaanson_numbers(exemplars)
    if pj and vj and pj not in vj:
        return {"status": "kahtlane", "eid": None, "reason": f"Jaanson {pj} ≠ {', '.join(sorted(vj))}"}
    want = normalize_shelfmark(kohaviit)
    same_holder = [x for x in exemplars if x.get("holder") == holder]
    hits = [x for x in same_holder if normalize_shelfmark(x.get("shelfmark") or "") == want]
    if len(hits) > 1:
        return {"status": "kahtlane", "eid": None, "reason": "mitu eksemplari"}
    if len(hits) == 1:
        return {"status": "valmis", "eid": hits[0]["id"], "reason": None}
    similar = [x for x in same_holder if want and (want in normalize_shelfmark(x.get("shelfmark") or "")
                                                   or normalize_shelfmark(x.get("shelfmark") or "") in want)
               and normalize_shelfmark(x.get("shelfmark") or "")]
    if similar:
        return {"status": "kahtlane", "eid": None, "reason": f"kohaviit sarnane: {similar[0].get('shelfmark')}"}
    if same_holder:
        # Sama hoidja eksemplar on olemas (kohaviit puudub või teisel kujul, nt EAA.957.2.438 vs
        # Best. 957, Verz. 2, Nr. 438) - inimene otsustab, muidu tekiks topelteksemplar (ülevaatus I2).
        shown = ", ".join(x.get("shelfmark") or "—" for x in same_holder)
        return {"status": "kahtlane", "eid": None, "reason": f"sama hoidjaga eksemplar olemas: {shown}"}
    return {"status": "eksemplar_puudub", "eid": None, "reason": None}


def flag_shared_exemplars(results: list[dict]) -> None:
    """Mitu paber.ut.ee kirjet samale VUTT-i eksemplarile (sama kohaviit, eri füüsilised eksemplarid,
    nt paber 506/611) - kõik kahtlaseks; kohaviida vaste üksi ei ole tõend (ülevaatus I3)."""
    groups: dict = {}
    for r in results:
        m = r.get("match")
        if m and m["status"] == "valmis":
            groups.setdefault((r["row"].get("work_id"), m["eid"]), []).append(r)
    for rows in groups.values():
        if len(rows) > 1:
            for r in rows:
                r["match"] = {"status": "kahtlane", "eid": None,
                              "reason": "mitu paber.ut.ee kirjet samale eksemplarile"}


# ── tabelid ──────────────────────────────────────────────────────────────────

def _vm_count(rec: dict) -> int:
    return len((rec.get("et") or {}).get("vesimargid") or [])


def _base_row(r: dict) -> dict:
    rec, row = r["rec"], r["row"]
    valjad = (rec.get("et") or {}).get("valjad") or {}
    n = _vm_count(rec)
    return {
        "paber_id": str(rec["id"]), "paber_url": rec.get("url") or "",
        "work_id": row.get("work_id") or "", "vutt_url": row.get("vutt_url") or "",
        "pealkiri": row.get("paber_pealkiri") or ((rec.get("et") or {}).get("paise") or {}).get("pealkiri", ""),
        "aasta": row.get("paber_aasta") or "",
        "hoidja": valjad.get("Asukoht", ""), "kohaviit": valjad.get("Kohaviit", ""),
        "jaanson": _paber_jaanson(rec, row) or "", "dspace": row.get("dspace") or "",
        "vesimarke": n, "vesimargita": "" if n else "jah",
        "formaat": valjad.get("Formaat", ""), "seisund": valjad.get("Raamatu seisundi üldhinnang", ""),
        "tupograafia": valjad.get("Tüpograafilised iseärasused", ""), "leidumus": valjad.get("Leidumus mujal", ""),
    }


def build_tables(results: list[dict]) -> dict[str, list[dict]]:
    """`results` = [{"row": sobitusrida, "rec": paber kirje, "match": match_exemplar tulemus | None}].
    Vesimärgiga read enne (arvu järgi kahanevalt), vesimärgita järel."""
    t: dict[str, list[dict]] = {"valmis": [], "eksemplar_puudub": [], "teosevastet_ei_leitud": [], "kahtlane": []}
    for r in results:
        base = _base_row(r)
        if (r["row"].get("klass") or "") == "vasteta":
            t["teosevastet_ei_leitud"].append({**base, "tehtud": ""})
            continue
        m = r.get("match")
        if not m:
            continue
        if m["status"] == "valmis":
            t["valmis"].append({**base, "eid": m["eid"]})
        elif m["status"] == "eksemplar_puudub":
            t["eksemplar_puudub"].append({**base, "tehtud": ""})
        else:
            t["kahtlane"].append({**base, "pohjus": m["reason"]})
    for rows in t.values():
        rows.sort(key=lambda x: (-int(x["vesimarke"]), int(x["paber_id"])))
    return t


# ── CLI ──────────────────────────────────────────────────────────────────────

def _http_json(url: str, *, data: Optional[dict] = None, token: Optional[str] = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "vutt-paber-import"}
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run(andmed: str, valjund: str, *, fetch_exemplars: Callable[[str], dict],
        post_import: Optional[Callable[[str, str, list], dict]] = None, pause: float = 0.0) -> dict:
    """Kuivkäivitus (+ `post_import` olemasolul kirjutus). Tagastab tabelid."""
    with open(os.path.join(andmed, "eksemplarid.json"), encoding="utf-8") as f:
        recs = {int(r["id"]): r for r in json.load(f)}
    with open(os.path.join(andmed, "sobitus.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    results = []
    for row in rows:
        rec = recs.get(int(row["paber_id"]))
        if rec is None:
            continue
        match = None
        if row.get("klass") == "kindel" and row.get("work_id"):
            vutt = fetch_exemplars(row["work_id"])
            match = match_exemplar(rec, row, vutt)
            if match["status"] == "valmis" and _vm_count(rec):
                try:
                    observations_from_record(rec)
                except UnknownLabel as e:
                    match = {"status": "kahtlane", "eid": None, "reason": str(e)}
            if pause:
                time.sleep(pause)
        results.append({"row": row, "rec": rec, "match": match})
    flag_shared_exemplars(results)
    tables = build_tables(results)
    os.makedirs(valjund, exist_ok=True)
    for name, data in tables.items():
        cols = list(data[0].keys()) if data else ["paber_id"]
        with open(os.path.join(valjund, f"{name}.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(data)
    written = []
    if post_import:
        for r in tables["valmis"]:
            rec = recs[int(r["paber_id"])]
            items = observations_from_record(rec)
            if items:
                res = post_import(r["work_id"], r["eid"], items)
                written.append((r["paber_id"], len(res.get("added") or []), len(res.get("skipped") or [])))
    lines = ["# paber.ut.ee import — kokkuvõte", ""]
    lines += [f"- {name}: {len(data)}" for name, data in tables.items()]
    if post_import:
        lines += ["", "## Kirjutatud", ""] + [f"- paber {p}: lisatud {a}, vahele jäetud {s}" for p, a, s in written]
    with open(os.path.join(valjund, "kokkuvote.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return tables


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--andmed", required=True)
    ap.add_argument("--valjund", required=True)
    ap.add_argument("--api", default=DEFAULT_API)
    ap.add_argument("--kirjuta", action="store_true", help="kirjuta valmis-read VUTT-i")
    ap.add_argument("--token-env", default="VUTT_ADMIN_TOKEN", help="keskkonnamuutuja admini tokeniga")
    a = ap.parse_args(argv)
    api = a.api.rstrip("/")
    post = None
    if a.kirjuta:
        token = os.environ.get(a.token_env)
        if not token:
            print(f"--kirjuta vajab tokenit keskkonnamuutujas {a.token_env}", file=sys.stderr)
            return 2

        def post(work_id, eid, items):
            return _http_json(f"{api}/works/{work_id}/exemplars/{eid}/observations/import",
                              data={"items": items}, token=token)
    tables = run(os.path.expanduser(a.andmed), os.path.expanduser(a.valjund),
                 fetch_exemplars=lambda wid: _http_json(f"{api}/works/{wid}/exemplars"),
                 post_import=post, pause=0.2)
    for name, data in tables.items():
        print(f"{name}: {len(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
