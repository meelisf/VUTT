"""Isikute ja teoste vahelised seosed ning relation-helperid."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Optional

from . import state
from .indices import _load_index_readonly, _load_person_to_works, _load_person_to_works_readonly, mention_entries
from .network import _cards_signature
from ..config import get_logger
from .person_crud import get_person

logger = get_logger(__name__)

_work_to_persons_cache = {"map": None, "expires": 0.0}
_WORK_TO_PERSONS_TTL = 300  # sekundit


def get_person_with_works(person_id: str) -> Optional[dict]:
    """Laeb isiku + tema teosed pöördindeksist (O(1))."""
    person = get_person(person_id)
    if person is None:
        return None
    works = _load_person_to_works_readonly()
    # Koopia: loend on jagatud vahemäluga (N19-10), vastus ei tohi seda muuta.
    person["works"] = _with_part_facts(list(works.get(person_id, [])))
    return person


def _with_part_facts(entries: list) -> list:
    """Osa-kirjele (#464) osa kokkuvõte teose faktidest: liik, pealkiri, aasta, lehed.

    Sama poliitika mis teose pealkirjal (POST /work-titles): pealkiri ei ole salajane,
    piiratud teose lingi keelab klient. Faktides puuduv osa jääb andmeteta.
    """
    if not any(e.get("part_id") for e in entries):
        return entries
    from .work_relations_ops import _load_creators_index_readonly
    facts = _load_creators_index_readonly()
    out = []
    for e in entries:
        part = ((facts.get(e.get("work_id")) or {}).get("parts") or {}).get(e.get("part_id") or "")
        if part:
            e = {**e, "part": {k: part.get(k) for k in ("kind", "title", "year", "first_page", "pages")}}
        out.append(e)
    return out


def _build_work_to_persons() -> dict:
    """Pöörab person_to_works → {work_id: [{id, label}]}, label isikuindeksist."""
    ptw = _load_person_to_works_readonly()
    index = _load_index_readonly()
    labels = {e.get("id"): (e.get("label") or e.get("name") or e.get("id"))
              for e in index.get("entries", [])}
    result: dict = {}
    for person_id, entries in ptw.items():
        label = labels.get(person_id, person_id)
        seen_works = set()
        for entry in entries or []:
            wid = entry.get("work_id")
            if not wid or wid in seen_works:
                continue
            seen_works.add(wid)
            result.setdefault(wid, []).append({"id": person_id, "label": label})
    return result


def get_persons_for_work(work_id: str) -> list:
    """Tagastab teose loojate isikukaardid [{id, label}] (cache'itud pöördindeks)."""
    now = time.time()
    cache = _work_to_persons_cache
    if cache["map"] is None or now > cache["expires"]:
        cache["map"] = _build_work_to_persons()
        cache["expires"] = now + _WORK_TO_PERSONS_TTL
    return cache["map"].get(work_id, [])


def _structured_relation_ids(person: Optional[dict]) -> list[str]:
    if not person:
        return []
    result: list[str] = []
    for relation in person.get("relations") or []:
        target_id = relation.get("target_id") if isinstance(relation, dict) else None
        if isinstance(target_id, str) and target_id.startswith("vutt:P"):
            result.append(target_id)
    return result


def get_person_relation_network_ids(person_id: str, collection: Optional[str] = None) -> list[str]:
    """Seoste kaardi isikud: fookus + seotud isikud sama ehitajaga nagu isikulehel (#461).

    Välja jäävad isikud, kelle kõik servad on `printer` (trükkal on vaikimisi peidus).
    `collection` filtreerib ühiseid teoseid (alamkogudega); pereseosed jäävad alles.
    """
    from .network import build_person_network
    res = build_person_network(person_id, collection=collection)
    if res is None:
        return [person_id]
    others = {x for e in res["edges"] if e["kind"] != "printer" for x in (e["from"], e["to"])}
    others.discard(person_id)
    return [person_id, *sorted(others)]


# Avalik otspunkt parsis igal päringul kõik ~2350 kaarti (N19-03). Ehitatakse
# uuesti ainult kaardikausta allkirja muutusel — sama muster mis `network._reverse_relations`.
_type_suggestions_lock = threading.Lock()
_type_suggestions_cache: dict = {"sig": None, "value": []}


def get_relation_type_suggestions() -> list:
    """Kogub kõigist isikukaartidest unikaalsed seose tüübid (vahemälust)."""
    sig = _cards_signature(state.PROSOPOGRAPHY_DIR)
    with _type_suggestions_lock:
        if _type_suggestions_cache["sig"] != sig:
            _type_suggestions_cache["value"] = _collect_relation_types()
            _type_suggestions_cache["sig"] = sig
        return list(_type_suggestions_cache["value"])


def _collect_relation_types() -> list:
    seen: dict[str, dict] = {}
    pattern = os.path.join(state.PROSOPOGRAPHY_DIR, "*.json")
    for path in state._glob.glob(pattern):
        try:
            with open(path, "r", encoding="utf-8") as f:
                person = json.load(f)
        except Exception:
            continue
        for rel in person.get("relations", []):
            type_label = (rel.get("type") or "").strip()
            type_id = rel.get("type_id") or None
            type_labels = rel.get("type_labels") or None
            if not type_label:
                continue
            key = type_id or f"manual:{type_label.lower()}"
            if key not in seen:
                seen[key] = {"label": type_label, "id": type_id, "labels": type_labels}
    return sorted(seen.values(), key=lambda x: (x["label"] or "").lower())


def update_page_person_mentions(work_id: str, work_dir: str):
    """Uuendab person_to_works 'mentioned' rolle antud teose lehekülje page_tags põhjal."""
    if not work_id:
        return

    try:
        parts = []
        meta_path = os.path.join(work_dir, '_metadata.json')
        if os.path.exists(meta_path):
            with open(meta_path, 'r', encoding='utf-8') as f:
                parts = (json.load(f) or {}).get('parts') or []
        mentions = mention_entries(work_id, work_dir, parts)
    except Exception:
        logger.exception("update_page_person_mentions viga")
        return

    with state._works_lock:
        data = _load_person_to_works()
        # Eemalda ainult 'mentioned' viited sellele teosele.
        for pid_entries in data.values():
            pid_entries[:] = [
                e for e in pid_entries
                if not (e.get('work_id') == work_id and e.get('role') == 'mentioned')
            ]
        # Lisa uued.
        for pid, entry in mentions.items():
            data.setdefault(pid, []).append(entry)
        state.atomic_write_json(state.PERSON_TO_WORKS_FILE, data)


def refresh_work_mentions(work_dir: str, work_id: Optional[str] = None,
                          renamed: Optional[dict] = None) -> dict:
    """Teose 'mentioned' seosed uuesti pärast lehtede hulga või järjekorra
    muutust (#420). Salvestus skannib ainult isikutägide muutusel, seega PEAB
    iga lehenumbreid nihutav tee selle ise kutsuma — muidu jäävad numbrid vanaks.

    Enne mainimisi ühtlustatakse teose osad (#464, ADR 0057) ja eksemplaride lehed
    (ADR 0076): osade lehed ja mainimiste osa-viited sõltuvad samast lehehulgast. Poolitus annab `renamed`
    = {algne_tüvi: [vasak, parem]}.

    Viimasena koristatakse eksemplaride pildipaarid, mille tüve teosel enam ei ole
    (ADR 0079 p 3 täiendus). Tagastab {"pairs_removed": N}.

    Viga logitakse, ei visata: lehetoiming on juba kettal ja commititud.
    """
    pairs_removed = 0
    try:
        # Moodulile viitamine (mitte funktsioonile), et testide patch jõuaks kohale.
        from .. import work_parts
        work_parts.sync_work_parts(work_dir, work_id, renamed=renamed)
    except Exception:
        logger.exception(f"Osade ühtlustus ebaõnnestus ({work_id or work_dir})")
    try:
        # Eksemplaride lehed samast lehehulgast (ADR 0076 p 4).
        from .. import work_exemplars
        work_exemplars.sync_work_exemplars(work_dir, work_id, renamed=renamed)
    except Exception:
        logger.exception(f"Eksemplaride ühtlustus ebaõnnestus ({work_id or work_dir})")
    try:
        if not work_id:
            with open(os.path.join(work_dir, '_metadata.json'), 'r', encoding='utf-8') as f:
                work_id = (json.load(f) or {}).get('id')
        update_page_person_mentions(work_id, work_dir)
    except Exception:
        logger.exception(f"Mainimiste indeksi uuendus ebaõnnestus ({work_id or work_dir})")
    try:
        # Ülesannete leheviited (ADR 0095 p 7): olekupõhine, `renamed`-it ei kasuta.
        from .. import tasks
        if work_id:
            tasks.sync_pages(work_dir, work_id)
    except Exception:
        logger.exception(f"Ülesannete leheviidete sünk ebaõnnestus ({work_id or work_dir})")
    try:
        # Olekupõhine ja idempotentne: ebaõnnestunud käivituse töö teeb ära järgmine.
        # Võtab ainult metadata_lock-i — kutsuja võib hoida work_lock-i.
        from .. import exemplar_images
        pairs_removed = exemplar_images.prune_dangling_pairs(work_dir)
    except Exception as exc:
        logger.exception(f"Eksemplaride pildipaaride koristus ebaõnnestus ({work_id or work_dir})")
        # Nähtav kliendivigade vaates (#133); record_server_error ei viska.
        from .. import client_errors
        client_errors.record_server_error("server:thread", exc)
    return {"pairs_removed": pairs_removed}


__all__ = ['get_person_with_works', '_build_work_to_persons', 'get_persons_for_work', '_structured_relation_ids', 'get_person_relation_network_ids', 'get_relation_type_suggestions', 'update_page_person_mentions', 'refresh_work_mentions']
