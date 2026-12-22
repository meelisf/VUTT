#!/usr/bin/env python3
"""Eesti `õ`, mis muutus `ō`-ks, tagasi (#909).

Parandab AINULT sõnu, mis on `otilde_taastus_909.json`-is selle teose all: loend on
koostatud 2026-12-22 tootmise tekstidest (migratsiooni commit'id + eesti speller +
kontekst) ja üle vaadatud. Ülejäänud `ō` jääb puutumata — valdavalt on see õige
ladina lühend.

`õ` tuli eesti kirjakeelde alles XIX sajandil. Varasemat eesti allikateksti siin EI OLE:
trükis on seal `ö` (o kohal väike e; pildilt kontrollitud 4934p1 ja 6otsr5), nii et ka
`õ` oleks vale. Varastes teostes on loendis ainult tänapäevased märkused.

`1759-diarium` (h2pne7): esialgsest impordist jäänud read `<lk algus>` ja `<lk lõpp>`
eemaldatakse — transkriptsioonireeglid neid ei tunne ja lehe piir on fail ise.

CAS, ankrud ja üks commit teose kohta: `scripts/migrate_macron_corpus.apply_work`.

  docker exec vutt-backend python3 scripts/archive/otilde_taastus_909.py            # kuivkäivitus
  docker exec vutt-backend python3 scripts/archive/otilde_taastus_909.py --apply
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

BACK = str.maketrans("ōŌ", "õÕ")
# Rootsi kohanimi: rootsi keeles õ-d ei ole.
EXACT = {"Overslō": "Overslö"}
MARKER_WORK = "h2pne7"
MARKER_MESSAGE = "Impordi lehemärgid <lk algus>/<lk lõpp> eemaldatud, {n} lehte"
_START = re.compile(r"\A\s*<lk algus>[ \t]*(?:\n[ \t]*(?=\n))*(?:\n|\Z)")
_END = re.compile(r"(?:\A|\n)\s*<lk l[õō]pp>\s*\Z")
MESSAGE = "Eesti õ taastatud (ō → õ), {n} lehte (#909)"


def restore(text: str, words) -> tuple[str, list]:
    """(uus tekst, parandatud sõnad). Ainult terved sõnad loendist."""
    if not words:
        return text, []
    alternatives = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    # Kombineeriv märk sõna järel tähendab, et sõna jätkub.
    pattern = re.compile(rf"(?<![\w\u0300-\u036f])(?:{alternatives})(?![\w\u0300-\u036f])")
    done: list = []

    def swap(m):
        done.append(m.group())
        return EXACT.get(m.group(), m.group().translate(BACK))
    return pattern.sub(swap, text), done


def strip_markers(text: str) -> tuple[str, list]:
    """Lehemärk ainult lehe esimesel ja viimasel real; muu tekst jääb muutumata."""
    done = [m.group().strip() for m in (_START.search(text), _END.search(text)) if m]
    return _END.sub("", _START.sub("", text)), done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="kirjuta (vaikimisi kuivkäivitus)")
    ap.add_argument("--work", action="append", default=[], help="ainult see work_id (korduv)")
    args = ap.parse_args()

    from scripts.migrate_macron_corpus import apply_work, page_txts, read
    from server.utils import build_work_id_cache, find_directory_by_id

    with open(os.path.join(HERE, "otilde_taastus_909.json"), encoding="utf-8") as f:
        plan = json.load(f)
    build_work_id_cache()
    works = pages = count = 0
    for work_id, words in [*plan.items(), (MARKER_WORK, None)]:
        if args.work and work_id not in args.work:
            continue
        work_dir = find_directory_by_id(work_id)
        if not work_dir:
            print(f"{work_id}: TEOST EI LEITUD")
            continue
        plans, found = {}, []
        for txt in page_txts(work_dir):
            old = read(txt)
            new, done = strip_markers(old) if words is None else restore(old, words)
            if done:
                plans[txt] = (old, new)
                found += done
        missing = sorted(set(words or []) - set(found))
        print(f"{work_id}: {len(plans)} lehte, {len(found)} {'märki' if words is None else 'sõna'}"
              + (f"; loendist leidmata: {', '.join(missing)}" if missing else ""))
        if not plans:
            continue
        works, pages, count = works + 1, pages + len(plans), count + len(found)
        if args.apply:
            res = apply_work(work_dir, plans, MARKER_MESSAGE if words is None else MESSAGE)
            if res["written"]:
                from server.meilisearch_ops import sync_work_to_meilisearch
                sync_work_to_meilisearch(os.path.basename(work_dir))
            print(f"   kirjutatud {res['written']} lehte, commit {res['commit']}"
                  + (f", VAHELE (muutus vahepeal): {res['raced']}" if res["raced"] else ""))
    print(f"Kokku: {works} teost, {pages} lehte, {count} sõna või märki"
          + ("" if args.apply else " (kuivkäivitus, --apply kirjutab)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
