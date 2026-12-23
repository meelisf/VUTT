from ..work_dating import dating_updates
import json
import os
import subprocess
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from ..access_ops import require_catalog_access
from ..annotation_ops import (
    apply_restored_annotations, restore_annotation_as_comment, split_page_json,
)
from ..auth import has_agent_access, is_at_least
from ..cache import get_cached_suggestions
from ..cache_invalidation import invalidate_all_caches as _invalidate_all_caches
from ..comment_history_ops import (
    apply_comment_restore,
    build_comment_history,
    find_comment_in_content,
)
from ..config import BASE_DIR, get_logger
from ..deps import get_json_data, get_user, require_role
from ..entity_labels_ops import enrich_entity_labels_async, enrich_entity_labels_async_qcodes
from ..git_ops import (
    get_commit_diff,
    get_file_at_commit,
    get_file_git_history,
    get_recent_commits,
    save_with_git,
)
from ..meilisearch_ops import sync_work_to_meilisearch_async
from ..metadata_ops import bulk_update_works, save_work_metadata
from ..page_history import build_page_history
from ..page_locks import page_lock
from ..page_merge import PAGE_FIELDS, merge_page, read_page_view, text_conflict_chunks
from ..page_address import clean_page_numbering
from ..page_paths import check_page_filename, require_existing_page
from ..page_text import normalize_page_text
from ..work_exemplars import convolute_keys, derive_archive_refs
from .. import page_text_proposals
from ..people_ops import process_person_fields_metadata
from ..prosopography.indices import page_person_ids
from ..prosopography.relations import update_page_person_mentions
from ..save_diff import page_content_unchanged
from ..utils import find_directory_by_id
from ..work_sets_ops import load_work_set
from ..work_sets_access import can_view_set, search_visible_work_ids
from ..script_transition import incoming_to_absolute, restored_to_absolute, stale_premigration_base
logger = get_logger(__name__)
router = APIRouter()

# Võtmed, mille SERVER kirjutab ja mida klient ei saada tagasi. Ilma nendeta
# pühiks iga redaktori salvestus need vaikselt ära — miski ei kuku, andmed
# lihtsalt kaovad. Uus serveripoolne lehe-väli LISATAKSE SIIA.
SERVERIPOOLSED_LEHE_VALJAD = ("sequence", "source", "content_generation", "split_from")


def merge_serveripoolsed_valjad(olemasolev: dict, kliendilt: dict) -> dict:
    """Täidab kliendi meta_content'i augud kettal olevate serveriväljadega.

    Täidab AINULT augud: kui klient saatis välja, jääb kliendi oma peale.
    """
    tulemus = dict(kliendilt)
    wrapper = olemasolev.get("meta_content") if isinstance(olemasolev, dict) else None
    if not isinstance(wrapper, dict):
        wrapper = {}
    for vali in SERVERIPOOLSED_LEHE_VALJAD:
        vana = olemasolev.get(vali) if isinstance(olemasolev, dict) else None
        if vana is None:
            vana = wrapper.get(vali)
        if vana is not None and tulemus.get(vali) is None:
            tulemus[vali] = vana
    return tulemus


def _require_catalog_access(catalog: str, user: dict, *, write: bool = False) -> dict:
    """Õhuke wrapper jagatud helperi ümber — annab kaasa selle mooduli enda
    BASE_DIR-i (testid patchivad `editing.BASE_DIR`, mitte `access_ops`-i)."""
    return require_catalog_access(catalog, user, BASE_DIR, write=write)


def _catalog_from_filepath(filepath: str) -> tuple[str, str]:
    """Normaliseerib git-diffi tee kujule ``catalog/filename``."""
    parts = [part for part in str(filepath or "").replace("\\", "/").strip("/").split("/") if part]
    if len(parts) < 2 or any(part in (".", "..") for part in parts):
        raise HTTPException(status_code=400, detail="Vigane failitee")
    catalog, filename = parts[-2], parts[-1]
    if catalog != os.path.basename(catalog) or filename != os.path.basename(filename):
        raise HTTPException(status_code=400, detail="Vigane failitee")
    # Ligipääsuotsus kasutab teose kataloogi (eelviimane segment), kuid git-filter
    # peab säilitama kogu repo-suhtelise tee, sh config/prosopography prefiksi.
    return catalog, "/".join(parts)


# Kanooniline kuju elab `page_text`-is (jagatud tekstiettepanekutega, #641).
_normalize_page_text = normalize_page_text


class _PageConflict(Exception):
    """Kolmesuunalise liitmise kokkupõrge (#455): midagi ei kirjutatud."""

    def __init__(self, fields, current, text_chunks=None):
        super().__init__(", ".join(fields))
        self.fields = fields
        self.current = current
        self.text_chunks = text_chunks


def _merge_with_base(txt_path, json_path, text, client_meta, base):
    """Liida kliendi seis baasseisu vastu kettal olevaga (ADR 0054). Kutsutakse
    lehe luku all. Tagastab (tekst, meta, liidetud_leht | None) — viimane on
    olemas, kui ketta seis panustas (klient peab selle üle võtma)."""
    theirs = read_page_view(txt_path, json_path)
    # Ketas võib olla mittekanooniline (vana fail, NFD): võrdle samal kujul kui
    # kliendi baasi, muidu annab muutmata ketas vale konflikti (#641).
    theirs["text_content"] = _normalize_page_text(theirs["text_content"])
    mine = {
        "text_content": text,
        **{k: client_meta.get(k) if client_meta.get(k) is not None else ([] if k != "status" else "Toores")
           for k in ("status", "page_tags", "comments", "text_annotations")},
    }
    base_view = {
        "text_content": _normalize_page_text(base.get("text_content") or ""),
        "status": base.get("status") or "Toores",
        **{k: base.get(k) or [] for k in ("page_tags", "comments", "text_annotations")},
    }
    merged, konfliktid = merge_page(base_view, mine, theirs)
    if konfliktid:
        tükid = (text_conflict_chunks(base_view["text_content"], text, theirs["text_content"])
                 if "text" in konfliktid else None)
        raise _PageConflict(konfliktid, theirs, tükid)
    # Ridade liitmine (#612) segab kahe poole ridu — kanooniline kuju uuesti.
    merged["text_content"] = _normalize_page_text(merged["text_content"])
    panustas = any(
        json.dumps(merged[k], sort_keys=True, ensure_ascii=False)
        != json.dumps(mine[k], sort_keys=True, ensure_ascii=False)
        for k in PAGE_FIELDS
    )
    meta = {**client_meta, **{k: merged[k] for k in PAGE_FIELDS if k != "text_content"}}
    return merged["text_content"], meta, (merged if panustas else None)


def _viimane_muutja(catalog, filename):
    """Lehe viimane commit dialoogi jaoks („Mari, 14:02", #612). Parim katse:
    git-tõrge ei tohi kokkupõrke vastust ära rikkuda."""
    stem = os.path.splitext(filename)[0]
    try:
        ajalugu = get_file_git_history(
            [f"{catalog}/{filename}", f"{catalog}/{stem}.json"], max_count=1)
    except Exception:
        return None
    if not ajalugu:
        return None
    return {"author": ajalugu[0]["author"], "date": ajalugu[0]["date"]}


_POLVKOND_PUUDUB = object()

LEHESTIK_ASENDATI = ("Teose lehestik asendati vahepeal — laadi leht uuesti. / "
                     "The work's pages were replaced in the meantime — please reload.")


def _disk_generation(json_path: str):
    try:
        j = _read_json_file(json_path)
    except Exception:
        return None
    if not isinstance(j, dict):
        return None
    inner = j.get("meta_content") if isinstance(j.get("meta_content"), dict) else {}
    return j.get("content_generation") or inner.get("content_generation")


def _save_page_locked(txt_path, text, client_meta, username, base=None, message=None,
                      client_generation=_POLVKOND_PUUDUB):
    """Lehe kirjutus lehe luku all (#416): serveripoolsete väljade liitmine,
    muutusteta kontroll ja kirjutus näevad sama seisu.

    `base` (kliendi baasseis, #455) → kolmesuunaline liitmine kettal olevaga;
    kokkupõrge viskab `_PageConflict`-i ja midagi ei kirjutata. `base`-ita
    (vana bundle) kirjutatakse kliendi seis nagu varem.

    Tagastab (save_with_git tulemus | None kui muutusteta, liidetud leht | None,
    kas lehe isikutägid muutusid). Viimane otsustab, kas teose mainimisi on vaja
    uuesti skannida (#420) — puhas tekstimuudatus seda ei vaja.
    """
    json_path = None
    meta_content = None
    merged_page = None
    additional = []
    isikud_enne = isikud_parast = set()
    with page_lock(txt_path):
        # Olemasolu ja põlvkond SAMA leheluku all (ADR 0089 p 4): asendus vahetab lehed
        # luku all; enne lukku tehtud kontroll võis näha vana lehte.
        work_dir = os.path.dirname(txt_path)
        require_existing_page(os.path.dirname(work_dir), os.path.basename(work_dir),
                              os.path.basename(txt_path))
        disk_gen = _disk_generation(os.path.splitext(txt_path)[0] + ".json")
        # Vana kimp (võtit pole) tohib salvestada ainult lehte, mida pole asendatud:
        # enne juurutust avatud redaktor ei tohi asendatud lehte üle kirjutada (PR #881).
        klient = None if client_generation is _POLVKOND_PUUDUB else client_generation
        if (klient or None) != (disk_gen or None):
            raise HTTPException(status_code=409, detail=LEHESTIK_ASENDATI)
        if client_meta:
            json_path = os.path.splitext(txt_path)[0] + ".json"
            meta_content = client_meta
            if isinstance(base, dict):
                text, meta_content, merged_page = _merge_with_base(
                    txt_path, json_path, text, client_meta, base)
            # Säilita serveripoolsed väljad (nt sequence, source), mida klient ei saada.
            if os.path.exists(json_path):
                try:
                    existing = _read_json_file(json_path)
                    isikud_enne = page_person_ids(existing)
                    meta_content = merge_serveripoolsed_valjad(existing, meta_content)
                except Exception:
                    pass
            isikud_parast = page_person_ids(meta_content)
            additional.append((json_path, json.dumps(meta_content, indent=2, ensure_ascii=False)))

        # Kliendi värske updated_at üksi ei ole muudatus — vt server/save_diff.py.
        if page_content_unchanged(txt_path, text, json_path, meta_content):
            return None, merged_page, False

        return save_with_git(
            txt_path,
            text,
            username,
            message=message,
            additional_files=additional if additional else None,
        ), merged_page, isikud_enne != isikud_parast


def _proposal_ref(proposal, catalog, filename, owner=None):
    """`/save` `proposal`-viide (#641): ülevaatust vajav leht SELLE teose SELLEL lehel.
    `owner` = admini puhul tema kasutajanimi: võõras pakk käitub nagu otsustatud (#869)."""
    if not isinstance(proposal, dict) or not isinstance(proposal.get("id"), str) \
            or not isinstance(proposal.get("stem"), str):
        raise HTTPException(status_code=400, detail="Vigane ettepaneku viide")
    if proposal["stem"] != os.path.splitext(filename)[0]:
        raise HTTPException(status_code=400, detail="Ettepanek on teise lehe kohta")
    try:
        row = page_text_proposals.page_ref(proposal["id"], proposal["stem"], owner)
    except page_text_proposals.ProposalError:
        # Ettepanek otsustati vahepeal mujal (agent esitas uuesti, teine superadmin,
        # aegumine): toimetaja salvestus EI tohi selle pärast kukkuda — muidu jääks
        # tema töö lõksu. Salvestus käib tavaliselt, ettepaneku olekut ei puututa.
        return None
    meta = _read_json_file(os.path.join(BASE_DIR, catalog, "_metadata.json"))
    if (meta or {}).get("id") != row["work_id"]:
        raise HTTPException(status_code=400, detail="Ettepanek on teise teose kohta")
    return proposal["id"], proposal["stem"]


def _save_with_proposal(ref, txt_path, text, client_meta, username, base,
                        client_generation=_POLVKOND_PUUDUB):
    """Lukujärjekord: ettepaneku lukk → lehe lukk (`_save_page_locked` sees) → git.
    Olek muutub ainult eduka salvestuse järel; 409 jätab ettepaneku ootele."""
    pid, stem = ref
    with page_text_proposals.proposal_lock(pid):
        with page_lock(txt_path):
            enne = normalize_page_text(page_text_proposals.read_raw(txt_path))
        tulemus = _save_page_locked(txt_path, text, client_meta, username, base,
                                    message=f"MCP-ettepanek {pid}: {os.path.relpath(txt_path, BASE_DIR)}",
                                    client_generation=client_generation)
        with page_lock(txt_path):
            parast = page_text_proposals.read_raw(txt_path)
        if tulemus[0] is None or parast == enne:
            # Tekst jäi samaks (nt toimetaja taastas ketta teksti; JSON-i muutus
            # üksi ei ole ettepaneku vastuvõtt) → ettepanekut ei võetud vastu.
            page_text_proposals.mark_rejected(pid, [stem], username)
            return tulemus, "rejected"
        page_text_proposals.mark_accepted(pid, [stem], username)
        return tulemus, "accepted"


@router.post("/save")
# NB: contributor tohib salvestada, aga ainult oma edit_collections'i teostesse —
# ulatuse kontrollib _require_catalog_access(write=True) allpool (ADR 0031).
async def save(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    # NFC + marginaalia-tägid kanoonilisele kujule (<m> välimiseks) — hoiab failid
    # puhtana ja teeb editori/otsingu usaldusväärseks (vt server/marginalia_normalize.py).
    text = _normalize_page_text(data.get('text_content', ''))
    catalog, filename = os.path.basename(data.get('original_path', '')), os.path.basename(data.get('file_name', ''))
    if not catalog or not filename: raise HTTPException(status_code=400, detail="Vigased teed")
    check_page_filename(filename)
    # ADR 0077: vahelehe avas enne <cs> → <f> migratsiooni — kolmesuunaline
    # liitmine tooks muudetud read vanas märgenduses tagasi. Laadi uuesti.
    base = data.get('base')
    if isinstance(base, dict) and await run_in_threadpool(
            stale_premigration_base, catalog, filename, base.get('text_content') or ''):
        raise HTTPException(status_code=409, detail=(
            "Leht on vahepeal teisendatud (fraktuur <f>, ADR 0077) — laadi leht uuesti. "
            "The page was converted in the meantime — please reload."))
    # Vana JS-kimp (Ctrl+K enne uuendust) saadab veel <cs>-i.
    text = await run_in_threadpool(incoming_to_absolute, catalog, text)

    # Puuduv/vigane meta ei tohi muuta piiratud teose kontrolli fail-open'iks.
    await run_in_threadpool(_require_catalog_access, catalog, user, write=True)
    await run_in_threadpool(require_existing_page, BASE_DIR, catalog, filename)

    txt_path = os.path.join(BASE_DIR, catalog, filename)
    proposal_ref = None
    proposal_state = None
    if data.get('proposal') is not None:
        # Agendi tekstiettepaneku kinnitus (#641): superadmin (kõik pakid) või agendi
        # lipuga admin (ainult oma koodiga tulnud, #869).
        if not has_agent_access(user):
            raise HTTPException(status_code=403, detail="Ettepanekuid kinnitab ainult agendi õigusega toimetaja")
        owner = None if is_at_least(user.get('role'), 'superadmin') else user['username']
        proposal_ref = await run_in_threadpool(_proposal_ref, data['proposal'], catalog, filename, owner)
        if proposal_ref is None:
            proposal_state = "already_decided"
    # Lehe põlvkond (ADR 0089 p 4): ainult siis, kui klient võtme saatis (vana kimp ei saada).
    client_generation = data['content_generation'] if 'content_generation' in data else _POLVKOND_PUUDUB
    try:
        if proposal_ref:
            (git_result, merged_page, isikud_muutusid), proposal_state = await run_in_threadpool(
                _save_with_proposal, proposal_ref, txt_path, text, data.get('meta_content'),
                user['username'], data.get('base'), client_generation,
            )
        else:
            git_result, merged_page, isikud_muutusid = await run_in_threadpool(
                _save_page_locked, txt_path, text, data.get('meta_content'), user['username'],
                data.get('base'), None, client_generation,
            )
    except _PageConflict as e:
        # Ketas puutumata; klient näitab konfliktidialoogi (#455).
        theirs_last = await run_in_threadpool(_viimane_muutja, catalog, filename)
        raise HTTPException(status_code=409, detail={
            "conflict": True, "fields": e.fields, "current": e.current,
            **({"text_chunks": e.text_chunks} if e.text_chunks else {}),
            **({"theirs_last": theirs_last} if theirs_last else {}),
        })
    # Liidetud seis tagasi kliendile: ketta panus peab redaktorisse jõudma.
    merged_extra = {"merged": True, "page": merged_page} if merged_page is not None else {}
    # Muutusteta Ctrl+S: ei kirjuta kettale, ei commiti ega indekseeri (#173).
    proposal_extra = {"proposal_state": proposal_state} if proposal_state else {}
    if git_result is None:
        return {"status": "success", "changed": False, "git_committed": True, "commit_hash": "",
                **merged_extra, **proposal_extra}

    background_tasks.add_task(sync_work_to_meilisearch_async, catalog)
    work_id = (data.get('meta_content') or {}).get('work_id')
    # Teose täisskann ainult isikutägide muutusel (#420); lehenumbreid nihutavad
    # teed kutsuvad `refresh_work_mentions`-it ise.
    if work_id and isikud_muutusid:
        work_dir = os.path.join(BASE_DIR, catalog)
        background_tasks.add_task(update_page_person_mentions, work_id, work_dir)
    page_tag_qcodes = {
        t['id'] for t in (data.get('meta_content') or {}).get('page_tags', [])
        if isinstance(t, dict) and isinstance(t.get('id'), str) and t['id'].startswith('Q')
    }
    if page_tag_qcodes:
        background_tasks.add_task(enrich_entity_labels_async_qcodes, page_tag_qcodes)

    response = {"status": "success", "changed": True, "commit_hash": git_result.get("commit_hash", "")[:8], "git_committed": True, **merged_extra, **proposal_extra}
    if git_result.get("success") is False:
        response["git_committed"] = False
        response["warning"] = "Tekst salvestati kettale, aga Git versioonihalduse commit ebaõnnestus."
        if git_result.get("error"):
            response["git_error"] = git_result.get("error")
    return response



@router.post("/update-work-metadata")
async def update_work_metadata(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    # Osad muutuvad AINULT /works/{id}/parts otspunktidega (#464): üldine salvestus
    # saadab terve objekti ja kirjutaks samaaegse toimetaja osad üle.
    if 'parts' in (data.get('metadata') or {}):
        raise HTTPException(status_code=400, detail="Osi muudetakse /works/{id}/parts kaudu")
    # Seosed muutuvad AINULT /works/{id}/relations kaudu (ADR 0075): see kirjutab
    # mõlemad pooled korraga, üldine salvestus jätaks seose ühepoolseks.
    if 'relations' in (data.get('metadata') or {}):
        raise HTTPException(status_code=400, detail="Seoseid muudetakse /works/{id}/relations kaudu")
    # Eksemplarid muutuvad AINULT /works/{id}/exemplars kaudu (ADR 0076); `archive_refs`
    # on neist tuletatud lugemiskuju ja vana klient ei tohi seda tagasi kirjutada.
    if {'exemplars', 'exemplar_unknown_pages', 'archive_refs'} & set(data.get('metadata') or {}):
        raise HTTPException(status_code=400, detail="Eksemplare muudetakse /works/{id}/exemplars kaudu")
    try:
        data['metadata'] = dating_updates(data.get('metadata', {}))
        # Käsikirja lehenummerduse skeem (#630 spekk 2): ainult foliation | pagination | null.
        if 'page_numbering' in data['metadata']:
            data['metadata']['page_numbering'] = clean_page_numbering(data['metadata']['page_numbering'])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    path = await run_in_threadpool(find_directory_by_id, data.get('work_id')) or os.path.join(BASE_DIR, os.path.basename(data.get('original_path', '')))
    meta_path = os.path.join(path, '_metadata.json')
    slug = os.path.basename(path)

    tulemus = await run_in_threadpool(
        save_work_metadata,
        meta_path,
        data.get('metadata', {}),
        user['username'],
        f"Meta: {slug}",
        background_tasks=background_tasks,
        # Fail + Git peavad enne vastust valmis olema; Meilisearchi tuletatud
        # indeks võib uueneda taustal nagu lehekülje salvestamisel.
        sync_meili=False,
        call_ptw=True,
    )
    meta, changed = tulemus
    # Muutusteta salvestus ei vaja rikastamist ega cache'ide tühjendamist (#173).
    if changed:
        background_tasks.add_task(process_person_fields_metadata, meta)
        background_tasks.add_task(enrich_entity_labels_async, meta)
        _invalidate_all_caches()
    response = {"status": "success", "changed": changed, "git_committed": True}
    # Sama leping nagu /save-il (#418): fail on kettal, ajalugu võib puududa.
    if getattr(tulemus, "git_committed", True) is False:
        response["git_committed"] = False
        response["warning"] = "Metaandmed salvestati, aga Git versioonihalduse commit ebaõnnestus."
    return response

@router.post("/get-work-metadata")
async def get_work_meta_direct(request: Request, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    path = await run_in_threadpool(find_directory_by_id, data.get("work_id"))
    if path is None:
        raw_path = data.get("original_path", "")
        catalog = os.path.basename(raw_path) if raw_path else ""
    else:
        catalog = os.path.basename(path)
    metadata = await run_in_threadpool(_require_catalog_access, catalog, user)
    # Lugemiskuju (ADR 0076 p 1): vorm kuvab arhiiviviiteid eksemplaridest.
    metadata = {**metadata, "archive_refs": derive_archive_refs(metadata),
                "convolute_count": len(convolute_keys(metadata))}
    return {"status": "success", "metadata": metadata}

@router.post("/get-metadata-suggestions")
async def metadata_suggestions(request: Request, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    # Cache-miss skannib kõik `_metadata.json`-id ja küsib Meilit (ADR 0002, N19-02).
    suggestions = await run_in_threadpool(get_cached_suggestions, data.get('lang', 'et'))
    return {"status": "success", **suggestions}

# =========================================================
# GIT AJALUGU JA BULK
# =========================================================

def _resolve_bulk_items(work_ids, transform):
    """Lahendab work_id-d meta-teedeks. Tagastab (items, tundmatud_arv).

    Failisüsteemi skaneering (`find_directory_by_id`) käib threadpoolis, mitte
    event-loopis (ADR 0002).
    """
    items = []
    unknown = 0
    for work_id in work_ids or []:
        path = find_directory_by_id(work_id)
        meta_path = os.path.join(path, '_metadata.json') if path else None
        if meta_path and os.path.exists(meta_path):
            items.append((meta_path, transform))
        else:
            unknown += 1
    return items, unknown


async def _run_bulk(work_ids, transform, username, label, background_tasks, *, call_ptw=False):
    """Ühine bulk-tee: üks commit, garanteeritud Meili sünk, loendurid (#175)."""
    items, unknown = await run_in_threadpool(_resolve_bulk_items, work_ids, transform)
    counts = await run_in_threadpool(
        bulk_update_works,
        items,
        username,
        f"{label}: {len(items)} teost",
        background_tasks=background_tasks,
        call_ptw=call_ptw,
    )
    counts["failed"] += unknown
    _invalidate_all_caches()
    response = {"status": "success", **counts}
    # Commitimata salvestused ei ole täielik edu (#418).
    if counts.get("git_committed") is False:
        response["warning"] = "Muudatused salvestati, aga Git versioonihalduse commit ebaõnnestus."
    return response


@router.get("/recent-edits")
async def recent_edits(request: Request, user=Depends(get_user)):
    f_user = request.query_params.get('user') if is_at_least(user['role'], 'admin') else user['username']
    # Kollektsioonifilter ainult kitsendab; isikukaardid jäävad filtriga välja.
    f_collection = request.query_params.get('collection') or None
    work_ids = None
    set_id = request.query_params.get("set")
    if set_id:
        ws = await run_in_threadpool(load_work_set, set_id)
        if ws is None or not can_view_set(ws, user):
            raise HTTPException(status_code=404, detail="Töökollektsiooni ei leitud")
        work_ids = await run_in_threadpool(search_visible_work_ids, ws, user)
    res = await run_in_threadpool(
        get_recent_commits,
        username=f_user,
        limit=int(request.query_params.get('limit', 30)),
        skip=int(request.query_params.get('offset', 0)),
        collection=f_collection,
        work_ids=work_ids,
    )
    return {"status": "success", "commits": res["commits"], "has_more": res["has_more"], "is_admin": is_at_least(user['role'], 'admin')}

@router.post("/git-history")
async def git_history(request: Request, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    catalog = os.path.basename(data.get('original_path', ''))
    filename = os.path.basename(data.get('file_name', ''))
    if not catalog or not filename:
        raise HTTPException(status_code=400, detail="Vigane failitee")
    await run_in_threadpool(_require_catalog_access, catalog, user)
    # Lehe `.txt` JA `.json` ühes loendis (#375): toimetajakiht (märkused,
    # märkmed, märksõnad) elab JSON-is ja ainult seda muutnud commit jäi
    # varem nimekirjast välja. Iga kirje kannab `changes`-i.
    json_filename = os.path.splitext(filename)[0] + ".json"
    try:
        res = await run_in_threadpool(
            build_page_history, BASE_DIR,
            os.path.join(catalog, filename), os.path.join(catalog, json_filename),
        )
    except subprocess.CalledProcessError as e:
        logger.error("Lehe ajaloo lugemine ebaõnnestus (%s/%s): %s", catalog, filename,
                     (e.stderr or b"").decode("utf-8", "replace").strip())
        return {"status": "success", "history": [], "has_more": False}
    return {"status": "success", **res}

@router.post("/commit-diff")
async def commit_diff(request: Request, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    commit_hash = data.get('commit_hash')
    catalog, clean_path = _catalog_from_filepath(data.get('filepath', ''))
    try:
        await run_in_threadpool(_require_catalog_access, catalog, user)
    except HTTPException as exc:
        # Admini Review-vaade peab jätkuvalt nägema config/prosopography committe;
        # editorile on mitte-teose tee alati keelatud.
        if not (exc.status_code == 404 and is_at_least(user['role'], 'admin')):
            raise
    diff_res = await run_in_threadpool(get_commit_diff, commit_hash, filepaths=clean_path)
    return {"status": "success", **diff_res} if diff_res else {"status": "error"}

def _validate_page_paths(data):
    """Tuletab + valideerib catalog/filename/json-teed (ühine history+restore).

    Returns (catalog, filename, json_relpath, json_path, txt_path) või tõstab 400.
    """
    raw_file = data.get('file_name', '')
    if not raw_file or os.path.basename(raw_file) != raw_file:
        raise HTTPException(status_code=400, detail="Vigane failinimi")
    check_page_filename(raw_file)
    catalog = os.path.basename(data.get('original_path', ''))
    if not catalog:
        raise HTTPException(status_code=400, detail="Vigane tee")
    json_filename = os.path.splitext(raw_file)[0] + ".json"
    json_relpath = os.path.join(catalog, json_filename)
    json_path = os.path.join(BASE_DIR, catalog, json_filename)
    txt_path = os.path.join(BASE_DIR, catalog, raw_file)
    # Path traversal kaitse: tulemus peab jääma BASE_DIR-i
    base_real = os.path.realpath(BASE_DIR)
    if not os.path.realpath(json_path).startswith(base_real + os.sep):
        raise HTTPException(status_code=400, detail="Tee väljaspool lubatud kataloogi")
    return catalog, raw_file, json_relpath, json_path, txt_path


def _read_json_file(path: str):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _read_text_file(path: str):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def _read_current_comments(json_path):
    """Loeb praeguse comments-massiivi kettalt (toetab meta_content wrapperit)."""
    if not os.path.exists(json_path):
        return []
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    source = data.get('meta_content', data) if isinstance(data, dict) else {}
    comments = source.get('comments', []) if isinstance(source, dict) else []
    return comments or []


@router.post("/page-comments/history")
async def page_comments_history(request: Request, user=Depends(require_role("contributor"))):
    data = await get_json_data(request)
    _catalog, _filename, json_relpath, json_path, _txt = _validate_page_paths(data)
    await run_in_threadpool(_require_catalog_access, _catalog, user)
    current = await run_in_threadpool(_read_current_comments, json_path)
    result = await run_in_threadpool(build_comment_history, json_relpath, current)
    return {"status": "success", **result}


@router.post("/page-comments/restore")
async def page_comments_restore(
    request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("contributor"))
):
    data = await get_json_data(request)
    mode = data.get('mode')
    comment_id = data.get('comment_id')
    commit_hash = data.get('commit_hash')
    if mode not in ("version", "deleted") or not comment_id or not commit_hash:
        raise HTTPException(status_code=400, detail="Vigased parameetrid")

    catalog, filename, _json_relpath, _json_path, _txt_path = _validate_page_paths(data)
    await run_in_threadpool(_require_catalog_access, catalog, user, write=True)

    response = await run_in_threadpool(
        _restore_comment_sync, catalog, filename, mode, comment_id, commit_hash, user
    )
    background_tasks.add_task(sync_work_to_meilisearch_async, catalog)
    return response


def _restore_comment_sync(catalog, filename, mode, comment_id, commit_hash, user):
    """Kommentaari taaste: ajaloo valideerimine + lehe luku all JSON-i muutmine (#416).

    Kirjutatakse AINULT `.json`: `.txt`-i tagasikirjutus kaotas vahepeal
    salvestatud teksti. Kutsuja on juba ligipääsu kontrollinud.
    """
    _catalog, _filename, json_relpath, json_path, _txt = _validate_page_paths(
        {"original_path": catalog, "file_name": filename}
    )
    # commit_hash peab kuuluma SELLE faili ajalukku (mitte suvaline git-objekt)
    history = get_file_git_history(json_relpath, max_count=500)
    valid = {h['full_hash'] for h in history} | {h['hash'] for h in history}
    if commit_hash not in valid:
        raise HTTPException(status_code=400, detail="Commit ei kuulu selle faili ajalukku")

    content = get_file_at_commit(json_relpath, commit_hash)
    if content is None:
        raise HTTPException(status_code=400, detail="Commitist ei leitud faili")
    restored = find_comment_in_content(content, comment_id)
    if restored is None:
        raise HTTPException(status_code=404, detail="Kommentaari ei leitud sellest commitist")

    with page_lock(json_path):
        if not os.path.exists(json_path):
            raise HTTPException(status_code=404, detail="Lehe metaandmeid ei leitud")
        cur_data = _read_json_file(json_path)
        source = cur_data['meta_content'] if (
            isinstance(cur_data, dict) and isinstance(cur_data.get('meta_content'), dict)
        ) else cur_data
        current = source.get('comments', []) or []

        new_comments, error = apply_comment_restore(current, restored, mode)
        if error is not None:
            raise HTTPException(status_code=error[0], detail=error[1])
        source['comments'] = new_comments

        git_result = save_with_git(
            json_path,
            json.dumps(cur_data, indent=2, ensure_ascii=False),
            user['username'],
            message=f"Restore comment {comment_id}: {commit_hash[:8]}",
        )
    # Sama leping nagu /save-il: fail on kettal, aga commit võis ebaõnnestuda (#412 p1).
    response = {"status": "success", "comments": new_comments, "git_committed": True}
    if git_result.get("success") is False:
        response["git_committed"] = False
        response["warning"] = "Kommentaar taastati, aga Git versioonihalduse commit ebaõnnestus."
    return response


@router.post("/page-annotations/restore-as-comment")
async def page_annotation_restore_as_comment(
    request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("contributor"))
):
    """Eemaldatud tekst-annotatsioon lehe märkmena tagasi (#375 punkt 4).

    `commit_hash` = commit, mis märkuse EEMALDAS (ajaloo kirje); märkus loetakse
    tema vanemast. Teksti ei puututa ega eemaldata midagi — ankru uuesti
    valimist ei ole, toimetaja seob märkme vajadusel käsitsi.
    """
    data = await get_json_data(request)
    commit_hash = data.get('commit_hash')
    annotation_id = data.get('annotation_id')
    if not isinstance(commit_hash, str) or not commit_hash or not isinstance(annotation_id, int):
        raise HTTPException(status_code=400, detail="Vigased parameetrid")

    catalog, _filename, json_relpath, json_path, _txt = _validate_page_paths(data)
    await run_in_threadpool(_require_catalog_access, catalog, user, write=True)

    # commit_hash peab kuuluma SELLE lehe JSON-i ajalukku (mitte suvaline git-objekt).
    history = await run_in_threadpool(get_file_git_history, json_relpath, max_count=500)
    if commit_hash not in {h['full_hash'] for h in history}:
        raise HTTPException(status_code=400, detail="Commit ei kuulu selle lehe ajalukku")
    if not os.path.exists(json_path):
        raise HTTPException(status_code=404, detail="Lehe metaandmeid ei leitud")

    vanem = await run_in_threadpool(get_file_at_commit, json_relpath, f"{commit_hash}^")
    git_result, uus = await run_in_threadpool(
        _restore_annotation_locked, json_path, vanem, annotation_id, commit_hash, user['username']
    )
    background_tasks.add_task(sync_work_to_meilisearch_async, catalog)
    meta, _ = split_page_json(uus)
    response = {"status": "success", "comments": meta.get('comments', []), "git_committed": True}
    # Sama leping mis `/save`-il ja `/git-restore`-il: fail on kettal, commit puudub.
    if git_result.get("success") is False:
        response["git_committed"] = False
        response["warning"] = "Märge salvestati, aga Git versioonihalduse commit ebaõnnestus."
    return response


def _restore_annotation_locked(json_path, vanem, annotation_id, commit_hash, username):
    """Lehe luku all: praegune JSON → märge lisatud → kirjutus (#416)."""
    with page_lock(json_path):
        praegu = _read_json_file(json_path)
        try:
            uus, _kommentaar = restore_annotation_as_comment(praegu, vanem, annotation_id)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except FileExistsError as e:
            raise HTTPException(status_code=409, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        uus['updated_at'] = datetime.now().isoformat()
        git_result = save_with_git(
            json_path, json.dumps(uus, indent=2, ensure_ascii=False),
            username, message=f"Restore annotation {annotation_id} as comment: {commit_hash[:8]}",
        )
    return git_result, uus


def _git_restore_locked(path, json_path, content, restored_json, username, message):
    """Versiooni taaste lehe luku all (#416): praegune JSON loetakse ja
    lepitatakse samas kriitilises sektsioonis, kus kirjutatakse."""
    additional = None
    restored_text_annotations = None
    restored_comments = None
    with page_lock(path):
        if os.path.exists(json_path):
            current_meta = _read_json_file(json_path)
            # Tekst tuleb ühest commitist, kirjed teisest failist — lepitus hoiab
            # nad ühes tõdes (ADR 0041). Ilma selleta jättis taaste ankruid ilma
            # kirjeta ja kirjeid ilma ankruta.
            content, uus_page_json, changed = apply_restored_annotations(
                content, restored_json, current_meta
            )
            restored_meta, _ = split_page_json(uus_page_json)
            restored_text_annotations = restored_meta.get('text_annotations', [])
            # Lepitus võib ankru kaotanud kirje muuta LEHE KOMMENTAARIKS. Klient
            # peab selle saama, muidu kirjutab järgmine Ctrl+S ta vana
            # kliendiseisuga üle (#375).
            restored_comments = restored_meta.get('comments', [])
            if changed:
                uus_page_json['updated_at'] = datetime.now().isoformat()
                additional = [(json_path, json.dumps(uus_page_json, indent=2, ensure_ascii=False))]

        git_result = save_with_git(
            path,
            content,
            username,
            message=message,
            additional_files=additional,
        )
    return git_result, content, restored_text_annotations, restored_comments


# Lehe versiooni taaste on admini toiming (UI näitab nuppu samuti ainult adminile).
# Ulatuse kontroll (write=True) jääb alles kaitsekihina.
@router.post("/git-restore")
async def git_restore(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    catalog, filename = os.path.basename(data.get('original_path', '')), os.path.basename(data.get('file_name', ''))
    if not catalog or not filename:
        raise HTTPException(status_code=400, detail="Vigane failitee")
    check_page_filename(filename)
    await run_in_threadpool(_require_catalog_access, catalog, user, write=True)
    await run_in_threadpool(require_existing_page, BASE_DIR, catalog, filename)
    path = os.path.join(BASE_DIR, catalog, filename)
    content = await run_in_threadpool(
        get_file_at_commit, os.path.join(catalog, filename), data.get('commit_hash')
    )
    if content is None: raise HTTPException(status_code=400, detail="Ei leitud")
    # ADR 0077: migratsioonieelne versioon (<cs> või märgendamata fraktuur) → <f>.
    content = await run_in_threadpool(restored_to_absolute, catalog, content, data.get('commit_hash'))

    json_filename = os.path.splitext(filename)[0] + ".json"
    json_path = os.path.join(BASE_DIR, catalog, json_filename)
    restored_json = await run_in_threadpool(
        get_file_at_commit, os.path.join(catalog, json_filename), data.get('commit_hash')
    )
    git_result, content, restored_text_annotations, restored_comments = await run_in_threadpool(
        _git_restore_locked, path, json_path, content, restored_json,
        user['username'], f"Restore: {data.get('commit_hash')[:8]}",
    )
    background_tasks.add_task(sync_work_to_meilisearch_async, catalog)
    # Taaste on SALVESTATUD: klient joondab nende väljadega oma salvestatud
    # võrdlusseisu ega vaja uut Ctrl+S-i (#375).
    response = {
        "status": "success",
        "restored_content": content,
        "restored_text_annotations": restored_text_annotations,
        "restored_comments": restored_comments,
        "git_committed": True,
    }
    # Sama leping mis `/save`-il: failid on kettal, aga ajaloo commit puudub.
    if git_result.get("success") is False:
        response["git_committed"] = False
        response["warning"] = "Versioon taastati kettale, aga Git versioonihalduse commit ebaõnnestus."
        if git_result.get("error"):
            response["git_error"] = git_result.get("error")
    return response

@router.post("/works/bulk-collection")
async def bulk_collection(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    """Määrab mitme teose kollektsioonid korraga.

    Body: { work_ids: [...], mode: "add"|"set"|"remove", collection_id: "..." }
    - add: lisab kollektsiooni (kui pole juba)
    - set: asendab kõik kollektsioonid üheainsaga
    - remove: eemaldab konkreetse kollektsiooni
    - set + collection_id null/puudub: tühjendab kõik kollektsioonid
    """
    data = await get_json_data(request)
    mode = data.get('mode', 'set')
    collection_id = data.get('collection_id') or data.get('collection')

    def make_transform(coll_id=collection_id, m=mode):
        def transform(meta):
            current = meta.get('collections', [])
            if m == 'add':
                if coll_id and coll_id not in current:
                    return {'collections': current + [coll_id]}
                return {'collections': current}
            elif m == 'remove':
                return {'collections': [c for c in current if c != coll_id]}
            else:  # set
                return {'collections': [coll_id] if coll_id else []}
        return transform

    return await _run_bulk(
        data.get('work_ids', []), make_transform(), user['username'],
        "Bulk collection", background_tasks,
    )

@router.post("/works/bulk-tags")
async def bulk_tags(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    tags_to_update = data.get('tags', [])
    tag_mode = data.get('mode', 'set')

    def make_transform(mode=tag_mode, new_tags=tags_to_update):
        def transform(meta):
            cur = list(meta.get('tags', []))
            if mode == 'add':
                for t in new_tags:
                    if t not in cur:
                        cur.append(t)
            elif mode == 'remove':
                remove_ids = {t['id'] for t in new_tags if t.get('id')}
                remove_labels = {t.get('label', '').lower() for t in new_tags if not t.get('id')}
                cur = [t for t in cur if not (
                    (t.get('id') and t['id'] in remove_ids) or
                    (not t.get('id') and t.get('label', '').lower() in remove_labels)
                )]
            else:
                cur = list(new_tags)
            return {'tags': cur}
        return transform

    return await _run_bulk(
        data.get('work_ids', []), make_transform(), user['username'],
        "Bulk tags", background_tasks, call_ptw=True,
    )

@router.post("/works/bulk-genre")
async def bulk_genre(request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    """Määrab žanri mitmele teosele korraga.

    Body: { work_ids: [...], genre: LinkedEntity|null, mode: "add"|"set"|"remove" }
    - add: lisab žanri olemasolevate hulka (vaikimisi)
    - set: asendab kõik žanrid [genre]-ga (genre=null → tühjendab)
    - remove: eemaldab konkreetse žanri
    """
    data = await get_json_data(request)
    genre = data.get('genre')
    mode = data.get('mode', 'add')

    def make_transform(g=genre, m=mode):
        def transform(meta):
            current = meta.get('genre', [])
            if not isinstance(current, list):
                current = [current] if current else []
            if m == 'add':
                if g and g not in current:
                    current = current + [g]
            elif m == 'remove':
                current = [x for x in current if x != g]
            else:  # set
                current = [g] if g else []
            return {'genre': current}
        return transform

    return await _run_bulk(
        data.get('work_ids', []), make_transform(), user['username'],
        "Bulk genre", background_tasks,
    )

