# server/exemplar_notes.py
"""Eksemplari märkmete lugemine (#888, spets 2026-11-27-eksemplari-pildi-marge).

Töölaud näitab lehe juures selle lehega PAARIS olevate eksemplari piltide märkmeid;
kõrvutuse teose lehtede pool näitab lehe kommentaare. Mõlemad loetakse kettalt
(mitte Meilist — eksemplari pilte seal pole ja sünk on asünkroonne). Vastus sõltub
lugemisõigusest → EI lähe `server/cache.py`-sse.
"""
from __future__ import annotations

import json
import os

from . import exemplar_images
from .meili_doc import enumerate_page_images


def _page_comments(work_dir: str, stem: str) -> list:
    try:
        with open(os.path.join(work_dir, f"{stem}.json"), "r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except (OSError, ValueError):
        return []
    comments = data.get("comments") if isinstance(data, dict) else None
    return comments if isinstance(comments, list) else []


def collect_work_notes(work_dir: str, meta: dict) -> dict:
    """`{"image_notes": {tüvi: [...]}, "page_comments": {tüvi: [kommentaar]}}`.

    Pildi märge tuleb ainult siis, kui paari tüvi on teose praeguses leheloendis
    (sama reegel mis eksemplari lehel): rippuv paar ei anna linki olematule lehele.
    """
    stems = [os.path.splitext(f)[0] for f in enumerate_page_images(work_dir)]
    valid = set(stems)
    image_notes: dict = {}
    for x in meta.get("exemplars") or []:
        eid = x.get("id")
        if not isinstance(eid, str) or not exemplar_images.ID_RE.match(eid):
            continue
        for img in exemplar_images.read_manifest(work_dir, eid)["images"]:
            page, note = img.get("page"), img.get("note")
            if not note or page not in valid:
                continue
            image_notes.setdefault(page, []).append({
                "eid": eid, "holder": x.get("holder"), "shelfmark": x.get("shelfmark"),
                "image_id": img.get("id"), "label": img.get("label"), "note": note,
            })
    page_comments = {}
    for stem in stems:
        comments = _page_comments(work_dir, stem)
        if comments:
            page_comments[stem] = comments
    return {"image_notes": image_notes, "page_comments": page_comments}
