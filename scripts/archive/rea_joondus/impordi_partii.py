#!/usr/bin/env python3
"""Partii 1 import (#897): 1011 makstud Gemini joondust uude reakastide hoidlasse.

Kasutus (repo juurest, backend-konteineris):
    python3 scripts/archive/rea_joondus/impordi_partii.py <partii_kaust> [--apply] [--verbose]

Vaikimisi kuivkäivitus. Leht imporditakse ainult siis, kui TEKST (räsi meta järgi)
ja PILT (`image_matches`) on tõendatult samad, mis Geminile saadeti. Kastid
parsitakse `raw`-st sama parseriga kui live-töös; `boxes` võtit eiratakse.

Käivita AINULT siis, kui ükski „Tuvasta read" töö ei käi: skript on eraldi protsess
ja serveri lukud (`line_boxes` teosepõhine lukk, tööregister) teda ei kata.
"""
import argparse
import io
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from PIL import Image, ImageChops, ImageStat  # noqa: E402

USERNAME = "partii-1"


def image_matches(current_bytes: bytes, partii_jpg: bytes, threshold: float = 4.0) -> bool:
    """Sama eeltöötlus mõlemale → halltoon → võrdsed mõõdud → keskmine erinevus < lävi."""
    from server.ocr_providers import gemini

    def prep(b: bytes):
        scaled = gemini.scale_for_alignment(b)
        return Image.open(io.BytesIO(scaled)).convert("L")

    a, b = prep(current_bytes), prep(partii_jpg)
    if a.size != b.size:
        return False
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < threshold


def _read(path: str, mode: str = "rb"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def _find_work(base_dir: str, slug: str, work_id: str):
    d = os.path.join(base_dir, slug)
    try:
        meta = json.loads(_read(os.path.join(d, "_metadata.json"), "r"))
    except (OSError, ValueError):
        return None
    return d if meta.get("id") == work_id else None


def impordi(partii: str, apply: bool = False, verbose: bool = False) -> dict:
    """Käib partii läbi; tagastab loenduri põhjuste kaupa (`imporditav` = kirjutatav)."""
    from server import config, line_box_jobs, line_boxes
    from server.line_rows import rows_of
    from server.ocr_providers import gemini

    count: Counter = Counter()
    by_work: dict = {}
    in_dir = os.path.join(partii, "in")

    def skip(reason: str, stem: str, extra: str = "") -> None:
        count[reason] += 1
        if verbose:
            print(f"{stem}: {reason} {extra}".rstrip(), file=sys.stderr)

    for fn in sorted(os.listdir(in_dir)):
        if not fn.endswith(".meta.json"):
            continue
        stem = fn[:-len(".meta.json")]
        meta = json.loads(_read(os.path.join(in_dir, fn), "r"))
        out_path = os.path.join(partii, "out_gemini", stem + ".json")
        try:
            raw = json.loads(_read(out_path, "r")).get("raw") or ""
        except (OSError, ValueError):
            skip("gemini viga", stem, "(väljund puudub)")
            continue
        if raw.startswith("VIGA"):
            skip("gemini viga", stem)
            continue
        work_dir = _find_work(config.BASE_DIR, meta["slug"], meta["work_id"])
        if not work_dir:
            skip("teost pole", stem)
            continue
        filename = meta["file"]
        txt = os.path.join(work_dir, os.path.splitext(filename)[0] + ".txt")
        img = os.path.join(work_dir, filename)
        if not os.path.isfile(txt) or not os.path.isfile(img):
            skip("lehte pole", stem)
            continue
        text = _read(txt, "r")
        if line_boxes.text_sha256(text) != meta["text_sha256"]:
            skip("tekst muutunud", stem)
            continue
        img_bytes = _read(img)
        if not image_matches(img_bytes, _read(os.path.join(in_dir, stem + ".jpg"))):
            skip("pilt ei vasta", stem)
            continue
        sha = line_boxes.image_sha256(img_bytes)
        lines = _read(os.path.join(in_dir, stem + ".lines"), "r").split("\n")
        meta_rows = meta["rows"]
        if len(lines) != len(meta_rows) or len(rows_of(text)) != len(lines):
            skip("ridade arv ei klapi", stem)
            continue
        existing = line_boxes.load(work_dir)["pages"].get(filename)
        if existing and existing.get("image_sha256") == sha:
            skip("olemas", stem)
            continue
        rows = [{"text": t, "doc_line": m["doc_line"], "kind": m["kind"]}
                for t, m in zip(lines, meta_rows)]
        boxes, dropped = gemini.parse_alignment(raw, len(rows))
        entry = line_box_jobs.build_entry(sha, text, rows, boxes, dropped, USERNAME)
        by_work.setdefault(work_dir, {})[filename] = entry
        count["imporditav"] += 1
        if verbose:
            print(f"{stem}: imporditav", file=sys.stderr)

    if apply:
        for work_dir, entries in by_work.items():
            line_boxes.put_entries(work_dir, entries,
                                   f"Reakastid: Partii 1 import ({len(entries)} lehte)", USERNAME)
    return dict(count)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("partii")
    ap.add_argument("--apply", action="store_true", help="kirjuta (vaikimisi kuivkäivitus)")
    ap.add_argument("--verbose", action="store_true", help="lehe põhjused stderr-i")
    a = ap.parse_args()
    res = impordi(a.partii, apply=a.apply, verbose=a.verbose)
    print("KIRJUTATUD" if a.apply else "KUIVKÄIVITUS (--apply kirjutab)")
    for k in ("imporditav", "olemas", "tekst muutunud", "pilt ei vasta", "teost pole",
              "lehte pole", "ridade arv ei klapi", "gemini viga"):
        print(f"  {k}: {res.get(k, 0)}")


if __name__ == "__main__":
    main()
