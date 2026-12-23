#!/usr/bin/env python3
"""Teose osade isikud, kellel on ID, aga nime pole: nimi isikukaardilt.

Agendi ettepanekud andsid isiku ainult ID-ga ja server salvestas ta nimeta
(2026-12-23: 99 isikut 6 teoses). Uued kirjutused täidab `work_parts._write` ise;
see skript käivitab sama kirjutuse vigastel teostel. Teine jooks ei muuda midagi.

Indeksifaile kirjutab ka töötav backend: käivita siis, kui keegi ei salvesta.

  docker exec vutt-backend python3 scripts/archive/osade_isikute_nimed.py            # kuivkäivitus
  docker exec vutt-backend python3 scripts/archive/osade_isikute_nimed.py --apply
"""
import argparse
import copy
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

MESSAGE = "Osade isikute puuduvad nimed isikukaardilt"


def nameless(parts: list) -> list:
    return [c for p in parts for c in p.get("creators") or [] if c.get("id") and not c.get("name")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="kirjuta (vaikimisi kuivkäivitus)")
    args = ap.parse_args()

    from server import work_parts as wp
    from server.config import BASE_DIR

    def read(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    total = left = 0
    for path in sorted(glob.glob(os.path.join(BASE_DIR, "*", "_metadata.json"))):
        meta = read(path)
        parts = meta.get("parts") or []
        before = nameless(parts)
        if not before:
            continue
        total += len(before)
        filled = wp.fill_creator_names(copy.deepcopy(parts))
        names = {c["id"]: c.get("name") for p in filled for c in p.get("creators") or [] if c.get("id")}
        print(f"{meta.get('id')}: {len(before)} nimeta")
        for pid in sorted({c["id"] for c in before}):
            print(f"   {pid} → {names.get(pid) or 'KAART PUUDUB'}")
        if args.apply:
            wp._write(os.path.dirname(path), "Automaatne", MESSAGE, lambda current, _stems: (current, True))
            parts = read(path).get("parts") or []
        else:
            parts = filled
        left += len(nameless(parts))
    print(f"Kokku {total} nimeta isikut, {'pärast' if args.apply else 'jääks'} {left}"
          + ("" if args.apply else " — kuivkäivitus, midagi ei kirjutatud"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
