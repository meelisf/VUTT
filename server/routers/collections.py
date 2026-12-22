import json
import os
import re

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from ..auth import delete_user_sessions, save_users, users_transaction
from ..archives_registry import build_entry, clean_aliases, find_conflict
from ..cache import get_cached_archives, get_cached_collections
from ..cache_invalidation import invalidate_all_caches as _invalidate_all_caches
from ..collection_tree import is_collection_public, is_work_public_in
from ..collections_file import read_collections
from ..config import ARCHIVES_FILE, BASE_DIR, COLLECTIONS_FILE, get_logger
from ..deps import get_json_data, require_role
from .. import visibility_sync
from ..git_ops import ConfigChangeRejected, mutate_config
from ..metadata_ops import BulkUpdateError, bulk_update_works

logger = get_logger(__name__)
router = APIRouter()


# Avalehe järjestused, mida kogu tohib vaikimisi kanda (ADR 0080). Peab
# kattuma frontendi `COLLECTION_DEFAULT_SORTS`-iga (`collectionService.ts`).
COLLECTION_DEFAULT_SORTS = ("year_asc", "year_desc", "az", "recent")


def _read_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


# `def`, mitte `async def`: vahemälu lukk ja TTL-järgne ketaslugemine (ADR 0002).
@router.get("/collections")
def collections(): return {"status": "success", "collections": get_cached_collections()}

@router.get("/config/archives")
def get_archives(): return {"status": "success", "archives": get_cached_archives()}

@router.post("/config/archives")
async def create_archive(request: Request, user=Depends(require_role("admin"))):
    body = await get_json_data(request)
    archive_id = " ".join(str(body.get("id") or "").split())
    name = str(body.get("name") or "").strip()
    url = str(body.get("url") or "").strip()
    if not archive_id or not name:
        raise HTTPException(status_code=400, detail="Lühend ja nimi on kohustuslikud")
    aliases = _aliases_from_body(body)
    entry = build_entry(name, url, aliases)

    def _lisa(archives):
        if archive_id in archives:
            raise HTTPException(status_code=409, detail=f"Arhiiv tähisega '{archive_id}' on juba olemas")
        _raise_on_conflict(archives, archive_id, aliases)
        archives[archive_id] = entry

    # Puuduv register = esimene kirje; loetamatu register → 503, mitte ülekirjutus (D11-02).
    await run_in_threadpool(mutate_config, ARCHIVES_FILE, _lisa, user["username"],
                            f"Arhiiv: lisa {archive_id}", missing_ok=True)
    _invalidate_all_caches()
    return {"status": "success", "id": archive_id, "archive": entry}

@router.put("/config/archives/{archive_id}")
async def update_archive(archive_id: str, request: Request, user=Depends(require_role("admin"))):
    body = await get_json_data(request)
    name = str(body.get("name") or "").strip()
    url = str(body.get("url") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nimi on kohustuslik")
    aliases_antud = "aliases" in body
    aliases_uued = _aliases_from_body(body) if aliases_antud else None

    def _muuda(archives):
        if archive_id not in archives:
            raise HTTPException(status_code=404, detail=f"Arhiivi '{archive_id}' ei leitud")
        # Puuduv `aliases` = ära puutu: vana (vahemälus) klient saadab ainult nime ja URL-i
        # ega tohi aliaseid kustutada. Tühi loend eemaldab.
        aliases = aliases_uued if aliases_antud else list((archives[archive_id] or {}).get("aliases") or [])
        _raise_on_conflict(archives, archive_id, aliases)
        entry = build_entry(name, url, aliases)
        archives[archive_id] = entry
        return entry

    entry = await run_in_threadpool(mutate_config, ARCHIVES_FILE, _muuda, user["username"],
                                    f"Arhiiv: uuenda {archive_id}", missing_ok=True)
    _invalidate_all_caches()
    return {"status": "success", "id": archive_id, "archive": entry}


def _aliases_from_body(body: dict) -> list[str]:
    try:
        return clean_aliases(body.get("aliases"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _raise_on_conflict(archives: dict, archive_id: str, aliases: list[str]) -> None:
    """Sama nimekuju kahel kirjel tähendaks topelthoidjat (ADR 0076 täiendus 2026-11-02)."""
    hit = find_conflict(archives, archive_id, aliases)
    if hit:
        form, owner = hit
        raise HTTPException(status_code=409,
                            detail=f"Nimekuju '{form}' kuulub juba hoidjale '{owner}'")

# sync def → threadpool: arhiivi kustutus skannib kõiki teoseid (_find_works_with_archive)
@router.delete("/config/archives/{archive_id}")
def delete_archive(archive_id: str, force: bool = False, user=Depends(require_role("admin"))):
    def _kustuta(archives):
        if archive_id not in archives:
            raise HTTPException(status_code=404, detail=f"Arhiivi '{archive_id}' ei leitud")
        if not force:
            in_use = _find_works_with_archive(archive_id)
            if in_use:
                work_titles = [meta.get('title', 'Pealkirjata') for _, meta in in_use[:3]]
                extra = f" ja {len(in_use) - 3} rohkem" if len(in_use) > 3 else ""
                raise HTTPException(
                    status_code=409,
                    detail=f"Arhiiv '{archive_id}' on kasutusel {len(in_use)} teoses: {', '.join(work_titles)}{extra}",
                )
        del archives[archive_id]

    mutate_config(ARCHIVES_FILE, _kustuta, user["username"], f"Arhiiv: kustuta {archive_id}", missing_ok=True)
    _invalidate_all_caches()
    return {"status": "success"}

@router.put("/admin/collections/{collection_id}")
async def admin_update_collection(collection_id: str, request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("superadmin"))):
    """Uuendab kollektsiooni name, description, description_long, color, visibility ja default_sort välju."""
    body = await get_json_data(request)

    # Õigused liikusid eraldi delta-toimingule (ADR 0043 p2):
    # POST /admin/users/collection-rights. Vana väli lükatakse tagasi ENNE
    # kõrvalmõjusid, et vana klient ei saaks vaikset eduvastust.
    if "allowed_users" in body:
        raise HTTPException(
            status_code=400,
            detail="allowed_users ei ole enam selle endpoint'i osa — "
                   "kasuta POST /admin/users/collection-rights")

    # Kogu vaikejärjestus (ADR 0080). Kontroll ENNE ühtki muutust: vale väärtus
    # ei tohi lasta paketi ülejäänud välju vaikselt salvestada. `relevance` ei
    # kuulu siia — ilma päringuta pole tal tähendust.
    sort_antud = "default_sort" in body
    default_sort = body.get("default_sort")
    if sort_antud and default_sort not in (None, "") and default_sort not in COLLECTION_DEFAULT_SORTS:
        return {"status": "error",
                "message": f"default_sort peab olema üks järgmistest: {', '.join(COLLECTION_DEFAULT_SORTS)}"}

    # Nimi { et, en }: puuduv võti = ära puutu. Kontroll ENNE ühtki muutust.
    # Identiteet on id — Meili nimesid ei hoia, nimevahetus reindeksit ei vaja.
    uus_nimi = None
    if "name" in body:
        nimi = body.get("name")
        name_et = str(nimi.get("et") or "").strip() if isinstance(nimi, dict) else ""
        if not name_et:
            return {"status": "error", "message": "Eestikeelne nimi on kohustuslik"}
        # Sama reegel mis loomisel: tühi ingliskeelne võtab eestikeelse.
        uus_nimi = {"et": name_et, "en": str(nimi.get("en") or "").strip() or name_et}

    visibility = body.get("visibility")
    if visibility is not None and visibility not in ("public", "restricted"):
        return {"status": "error", "message": "visibility peab olema 'public' või 'restricted'"}
    description = body.get("description")      # { et, en }
    description_long = body.get("description_long")  # { et, en }
    color = body.get("color")  # string või None

    def _muuda(data):
        """Luku all värskel seisul (D11-02): teise kogu samaaegne muudatus jääb alles."""
        if collection_id not in data:
            raise ConfigChangeRejected(f"Kollektsioon '{collection_id}' ei leitud")
        col = data[collection_id]
        if uus_nimi is not None:
            col["name"] = uus_nimi
        # Uuenda description, description_long ja color väljad (mitte hierarhia)
        for key, value in (("description", description), ("description_long", description_long)):
            if value is None:
                continue
            if value.get("et") or value.get("en"):
                col[key] = {"et": value.get("et", ""), "en": value.get("en", "")}
            else:
                col.pop(key, None)
        if color is not None:
            if color.strip():
                col["color"] = color.strip()
            else:
                col.pop("color", None)
        # Puuduv võti = ära puutu (vana klient); tühi/None = eemalda.
        if sort_antud:
            if default_sort:
                col["default_sort"] = default_sort
            else:
                col.pop("default_sort", None)
        old = col.get("visibility", "public")
        if visibility:
            col["visibility"] = visibility
        return old, col.get("visibility", "public")

    try:
        old_visibility, new_visibility = await run_in_threadpool(
            mutate_config, COLLECTIONS_FILE, _muuda, user["username"],
            f"Kollektsioon: uuenda {collection_id}")
    except ConfigChangeRejected as e:
        return {"status": "error", "message": str(e)}

    # Invalideerib cache → järgmine /collections päring laeb uued andmed
    _invalidate_all_caches()

    # Nähtavuse jõustamine otsingus (#918): muutusel JA siis, kui eelmine
    # jõustamine ei lõppenud edukalt — sama nähtavuse uuesti salvestamine on
    # nii ka kordus. Vastus ütleb oleku; „success" tähendab faili salvestust.
    response = {"status": "success"}
    if visibility and (old_visibility != new_visibility
                       or not await run_in_threadpool(visibility_sync.is_enforced, collection_id)):
        response["visibility_sync"] = await run_in_threadpool(visibility_sync.start, collection_id)
    return response


@router.get("/admin/collections/{collection_id}/visibility-sync")
def admin_collection_visibility_sync_status(collection_id: str, user=Depends(require_role("admin"))):
    """Kogu nähtavuse jõustumise olek otsingus (#918). `null` = jõustamist pole olnud."""
    return {"status": "success", "visibility_sync": visibility_sync.get_status(collection_id)}


@router.post("/admin/collections/{collection_id}/visibility-sync")
def admin_collection_visibility_sync_retry(collection_id: str, user=Depends(require_role("superadmin"))):
    """Käivitab kogu nähtavuse jõustamise uuesti (nt pärast Meili tõrget)."""
    if collection_id not in read_collections(COLLECTIONS_FILE):
        raise HTTPException(status_code=404, detail="Kollektsiooni ei leitud")
    return {"status": "success", "visibility_sync": visibility_sync.start(collection_id)}

@router.get("/admin/collections/{collection_id}/users")
def admin_collection_users(collection_id: str, user=Depends(require_role("admin"))):
    """Kollektsiooni metaandmed koos MÕLEMA õiguste telje salvestatud määrangutega.

    Vastus kannab SALVESTATUD määranguid, mitte kehtivat õigust: `visibility`
    ütleb, kas lugemismäärang üldse mõjub, ja `edit_users` sisaldab ka
    editor/admin kirjeid, kelle ulatus tuleb niikuinii rollist. Paneel märgib
    need inertseks — peitmine kaotaks salvestatud andmed lugeja filtri taha
    ja teeks nende eemaldamise võimatuks (ADR 0043 p2).
    """
    if not os.path.exists(COLLECTIONS_FILE):
        return {"status": "error", "message": "collections.json ei leitud"}
    data = _read_json(COLLECTIONS_FILE)
    if collection_id not in data:
        return {"status": "error", "message": f"Kollektsioon '{collection_id}' ei leitud"}
    col = data[collection_id]

    # Hetktõmmis luku all: vastust ei koostata muutuvast jagatud cache-objektist.
    with users_transaction() as users_data:
        allowed_usernames = [
            uname for uname, udata in users_data.items()
            if collection_id in (udata.get("allowed_collections") or [])
        ]
        edit_usernames = [
            uname for uname, udata in users_data.items()
            if collection_id in (udata.get("edit_collections") or [])
        ]

    return {
        "status": "success",
        "collection": col,
        "allowed_users": allowed_usernames,
        "edit_users": edit_usernames,
        # KEHTIV nähtavus (#617): avaliku määranguga alamkogu privaatse vanema
        # all on privaatne ja lugemismäärang mõjub talle.
        "visibility": "public" if is_collection_public(collection_id, data) else "restricted",
        "is_virtual": col.get("type") == "virtual_group",
    }

@router.post("/admin/collections")
async def admin_create_collection(request: Request, user=Depends(require_role("superadmin"))):
    """Loob uue kollektsiooni. Body: {id, name_et, name_en, parent?, color?, is_virtual?}"""
    body = await get_json_data(request)
    collection_id = body.get("id", "").strip()
    name_et = body.get("name_et", "").strip()
    name_en = body.get("name_en", "").strip()
    parent = (body.get("parent") or "").strip() or None
    color = (body.get("color") or "").strip() or None
    is_virtual = bool(body.get("is_virtual", False))

    if not collection_id or not re.match(r'^[a-z0-9-]+$', collection_id):
        return {"status": "error", "message": "ID peab koosnema ainult väiketähtedest, numbritest ja sidekriipsudest"}
    if not name_et:
        return {"status": "error", "message": "Eestikeelne nimi on kohustuslik"}

    new_col: dict = {"name": {"et": name_et, "en": name_en or name_et}}
    if parent:
        new_col["parent"] = parent
    if color:
        new_col["color"] = color
    if is_virtual:
        new_col["type"] = "virtual_group"

    def _lisa(data):
        # Kontroll luku all värskel seisul (D11-02): kaks samaaegset loomist ei kirjuta teineteist üle.
        if collection_id in data:
            raise ConfigChangeRejected(f"ID '{collection_id}' on juba kasutusel")
        if parent and parent not in data:
            raise ConfigChangeRejected(f"Vanemkollektsioon '{parent}' ei leitud")
        data[collection_id] = new_col

    try:
        await run_in_threadpool(mutate_config, COLLECTIONS_FILE, _lisa, user["username"],
                                f"Kollektsioon: lisa {collection_id}")
    except ConfigChangeRejected as e:
        return {"status": "error", "message": str(e)}

    _invalidate_all_caches()
    return {"status": "success"}

def _cleanup_collection_from_users(collection_id: str) -> list:
    """Eemaldab kustutatud kogu ID MÕLEMALT väljalt ühe luku all (ADR 0043).

    Lugemisõigus (`allowed_collections`) ja kirjutamisulatus (`edit_collections`)
    on eri teljed, aga kustutatud kogu ID ei ole kummalgi kehtiv õigus.
    Tagastab muutunud kasutajanimed — sessioonid invalideerib KUTSUJA
    (luku väljas, üks kord kasutaja kohta).
    """
    muutunud = []
    with users_transaction() as users_data:
        for uname, udata in users_data.items():
            kasutaja_muutus = False
            for vali in ("allowed_collections", "edit_collections"):
                praegu = udata.get(vali, [])
                if collection_id in praegu:
                    users_data[uname][vali] = [c for c in praegu if c != collection_id]
                    kasutaja_muutus = True
            if kasutaja_muutus:
                muutunud.append(uname)
        if muutunud:
            save_users(users_data)
    return muutunud


def _find_works_with_collection(collection_id: str):
    """Leiab kõik teoste _metadata.json failid mis sisaldavad antud kollektsiooni ID-d."""
    results = []
    if not os.path.isdir(BASE_DIR):
        return results
    for folder in os.listdir(BASE_DIR):
        meta_path = os.path.join(BASE_DIR, folder, '_metadata.json')
        if not os.path.exists(meta_path):
            continue
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                meta = json.load(f)
            if collection_id in meta.get('collections', []):
                results.append((meta_path, meta))
        except Exception:
            continue
    return results

def _find_works_with_archive(archive_id: str):
    """Leiab kõik teoste _metadata.json failid mis sisaldavad antud arhiivi ID-d."""
    results = []
    if not os.path.isdir(BASE_DIR):
        return results
    for folder in os.listdir(BASE_DIR):
        meta_path = os.path.join(BASE_DIR, folder, '_metadata.json')
        if not os.path.exists(meta_path):
            continue
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                meta = json.load(f)
            # Hoidja on eksemplari väli (ADR 0076).
            if any(isinstance(x, dict) and x.get('holder') == archive_id
                   for x in meta.get('exemplars') or []):
                results.append((meta_path, meta))
        except Exception:
            continue
    return results

def _becomes_public(collection_id: str, collections: dict, affected) -> list:
    """Teosed, mis praegu ei ole avalikud ja muutuksid kogu kustutamisel avalikuks (D11-07).

    Ainult sellesse (piiratud) kogusse kuulunud teos jääb kogudeta ja kogudeta teos
    on avalik (`collection_tree`). See on kustutamise tagajärg, mis vajab teadlikku
    otsust — kinnitus näitab need ära ja server kontrollib kinnitusel uuesti.
    """
    out = []
    for meta_path, meta in affected:
        cols = meta.get("collections") or []
        rest = [c for c in cols if c != collection_id]
        if not is_work_public_in(cols, collections) and is_work_public_in(rest, collections):
            out.append({"id": meta.get("id"),
                        "title": meta.get("title") or os.path.basename(os.path.dirname(meta_path))})
    return out


@router.get("/admin/collections/{collection_id}/works-count")
def admin_collection_works_count(collection_id: str, user=Depends(require_role("admin"))):
    """Mitu teost on kogus ja millised neist muutuksid kustutamisel avalikuks (D11-07).

    Tavaline (mitte-async) endpoint: FastAPI jooksutab selle threadpoolis, nii et
    _find_works_with_collection sync faililugemine ei blokeeri event loopi.
    """
    affected = _find_works_with_collection(collection_id)
    becomes_public = _becomes_public(collection_id, read_collections(COLLECTIONS_FILE), affected)
    return {"status": "success", "count": len(affected), "becomes_public": becomes_public}


class _DeleteRejected(Exception):
    def __init__(self, response: dict):
        super().__init__(response.get("message", ""))
        self.response = response


# sync def → threadpool: skannib ja kirjutab kõiki mõjutatud teoseid + git commit
@router.delete("/admin/collections/{collection_id}")
def admin_delete_collection(collection_id: str, background_tasks: BackgroundTasks,
                            confirm_public: Optional[int] = None,
                            user=Depends(require_role("superadmin"))):
    """Kustutab kollektsiooni ja eemaldab selle ID kõigi teoste metaandmetest. Keeldub kui on alamkollektsioone.

    `confirm_public` = kinnitusdialoogis näidatud avalikuks muutuvate teoste arv
    (D11-07). Kui server leiab luku all teise arvu (või kinnitus puudub, aga
    selliseid teoseid on), ei kustutata midagi ja vastus kannab värske loendi.

    Kõik käib kogude faili luku all (D11-02): värske lugemine, teoste uuendus
    `bulk_update_works(all_or_nothing=True)` kaudu (värske seis `metadata_lock`
    all, üks commit, Meili sünk), kasutajate õiguste koristus, faili salvestus.
    """
    affected_count = 0

    def _kustuta(data):
        nonlocal affected_count
        if collection_id not in data:
            raise _DeleteRejected({"status": "error", "message": f"Kollektsioon '{collection_id}' ei leitud"})
        children = [k for k, v in data.items() if isinstance(v, dict) and v.get("parent") == collection_id]
        if children:
            raise _DeleteRejected({"status": "error", "message": f"Kollektsioonil on alamkollektsioonid ({', '.join(children)}). Kustuta need esmalt."})

        affected = _find_works_with_collection(collection_id)
        becomes_public = _becomes_public(collection_id, data, affected)
        if becomes_public and confirm_public != len(becomes_public):
            raise _DeleteRejected({
                "status": "error", "code": "becomes_public",
                "message": f"{len(becomes_public)} teost muutuks avalikuks — kinnita uuesti.",
                "becomes_public": becomes_public,
            })

        if affected:
            col_name = (data[collection_id].get("name") or {}).get("et", collection_id)
            try:
                bulk_update_works(
                    [(meta_path, lambda m: {"collections": [c for c in (m.get("collections") or [])
                                                            if c != collection_id]})
                     for meta_path, _ in affected],
                    user["username"],
                    f"Kustuta kollektsioon '{col_name}': eemaldatud {len(affected)} teosest",
                    background_tasks=background_tasks,
                    all_or_nothing=True,
                )
            except BulkUpdateError as e:
                logger.error(f"Kogu kustutamine katkes, teoseid ei muudetud: {e}")
                raise _DeleteRejected({"status": "error",
                                       "message": "Teoste uuendamine ebaõnnestus — midagi ei kustutatud."})
        affected_count = len(affected)
        del data[collection_id]

    try:
        mutate_config(COLLECTIONS_FILE, _kustuta, user["username"], f"Kollektsioon: kustuta {collection_id}")
    except _DeleteRejected as e:
        return e.response
    # Õiguste koristus pärast edukat kustutust (kogu ID ei ole enam kehtiv õigus).
    for _uname in _cleanup_collection_from_users(collection_id):
        # Sessioon kannab kasutajaobjekti hetktõmmist — ilma invalideerimiseta
        # jääks kustutatud kogu ID 24h ulatusse alles.
        delete_user_sessions(_uname)

    _invalidate_all_caches()
    return {"status": "success", "affected_works": affected_count}


