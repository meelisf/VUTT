import json
import os
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from ..access_ops import can_read_work, can_write_work, is_work_public
from ..admin_page_ops import get_sorted_images
from ..cache import get_cached_collections
from ..client_errors import (
    MAX_ERRORS as CLIENT_ERRORS_MAX,
    clear_errors as clear_client_errors,
    list_errors as list_client_errors,
    record_error as record_client_error,
)
from ..cache_invalidation import _sitemap_cache, _home_cache
from ..config import BASE_DIR
from ..deps import get_json_data, optional_user as _get_optional_user, require_role
from ..metadata_handler import build_home_meta_html, build_meta_html, build_person_meta_html, build_persons_meta_html, build_sitemap_xml, cached_person_meta_html, cached_work_meta_html
from ..metadata_ops import save_work_metadata
from ..prosopography.indices import _load_index_readonly, _load_work_collections
from ..prosopography.relations import get_person_with_works, get_persons_for_work
from ..rate_limit import check_rate_limit, get_client_ip
from ..utils import find_directory_by_id
from ..work_meta import load_work_metadata as _load_work_metadata

router = APIRouter()


@router.post("/work/{work_id}/shareable")
async def toggle_shareable(work_id: str, request: Request, background_tasks: BackgroundTasks, user=Depends(require_role("editor"))):
    """Seab teose shareable lipu. Body: {shareable: bool}. Nähtav editorile ja adminile."""
    body = await get_json_data(request)
    shareable = bool(body.get("shareable", False))

    folder = await run_in_threadpool(find_directory_by_id, work_id)
    if not folder:
        return {"status": "error", "message": "Teos ei leitud"}

    meta_path = os.path.join(folder, '_metadata.json')
    # Ligipääsukontroll on fail-closed: vigane või puuduv meta ei tähenda avalikku teost.
    _cur_meta = await run_in_threadpool(_load_work_metadata, work_id)
    if _cur_meta is None:
        raise HTTPException(status_code=503, detail="Teose metaandmeid ei saa praegu lugeda")
    if not can_write_work(_cur_meta, user):
        raise HTTPException(status_code=403, detail="Puudub õigus selle teose jagamist muuta")
    slug = os.path.basename(folder)
    await run_in_threadpool(
        save_work_metadata,
        meta_path,
        {"shareable": shareable},
        user["username"],
        f"{'Aktiveeri' if shareable else 'Deaktiveeri'} jagamine: {slug}",
        background_tasks=background_tasks,
        sync_meili=True,
        call_ptw=False,
    )
    return {"status": "success", "shareable": shareable}


@router.get("/work/{work_id}/viewer-token")
def get_viewer_token(work_id: str, request: Request):
    """Tagastab Meilisearch tokeni + pildi HMAC andmed juurdepääsuks ühele teosele.
    Kasutatakse shareable ja restricted teoste otselinkide jaoks."""
    import hashlib as _hashlib
    import hmac as _hmac
    import time as _time
    from ..config import IMAGE_TOKEN_SECRET
    from ..meilisearch_ops import generate_work_scoped_meili_token
    
    meta = _load_work_metadata(work_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    user = _get_optional_user(request)
    if not can_read_work(meta, user):
        raise HTTPException(status_code=403, detail="Ligipääs keelatud")
    # Kanooniline id, mitte URL-i parameeter: `_load_work_metadata` leiab teose ka
    # kaustanime järgi, aga Meili `work_id` ja pildiserveri allkiri on `meta["id"]` (#617).
    canonical_id = meta.get("id") or work_id
    meili_token = generate_work_scoped_meili_token(canonical_id)
    # Avalik/jagatud teos ei vaja pildiallkirja — pildiserver laseb ta niikuinii läbi
    # (`image_server._check_image_access`, SAMA predikaat). Allkiri muutis pildi URL-i:
    # töölaud laadis esimese lehe kaks korda (enne ja pärast allkirja) ja iga uus
    # `exp` lõhkus brauseri vahemälu (N19-01). Nähtavuse muutuse järel võib
    # pildiserveri kogude vahemälu (TTL 5 min, eraldi protsess) korraks maha jääda.
    if is_work_public(meta) or meta.get("shareable", False):
        return {"token": meili_token, "image_exp": None, "image_sig": None}
    image_exp = int(_time.time()) + 3600
    image_sig = _hmac.new(
        IMAGE_TOKEN_SECRET.encode(),
        f"image:{canonical_id}:{image_exp}".encode(),
        _hashlib.sha256,
    ).hexdigest()
    return {"token": meili_token, "image_exp": image_exp, "image_sig": image_sig}


# Allalaadimine on brauseri navigeerimine (<a href>), mis ei kanna
# Authorization-päist — piiratud teose puhul oleks kutsuja alati anonüümne.
# Seepärast annab /ticket sessiooni järgi lühiajalise, teosega seotud
# HMAC-allkirja (sama muster mis pildiserveri `image:`-allkiri, eri prefiks).
# Sessioonitokenit URL-i EI panda: see jääks nginx-i logidesse.
DOWNLOAD_TICKET_TTL = 120


def _download_sig(work_id: str, exp: int) -> str:
    import hashlib as _hashlib
    import hmac as _hmac
    from ..config import IMAGE_TOKEN_SECRET
    return _hmac.new(
        IMAGE_TOKEN_SECRET.encode(),
        f"download:{work_id}:{exp}".encode(),
        _hashlib.sha256,
    ).hexdigest()


def _valid_download_ticket(work_id: str, exp: Optional[str], sig: Optional[str]) -> bool:
    import hmac as _hmac
    import time as _time
    if not exp or not sig:
        return False
    try:
        exp_int = int(exp)
    except ValueError:
        return False
    if exp_int < int(_time.time()):
        return False
    return _hmac.compare_digest(_download_sig(work_id, exp_int), sig)


@router.get("/download/{work_id}/ticket")
def download_ticket(request: Request, work_id: str):
    """Annab lugemisõigusega kutsujale lühiajalise allalaadimisallkirja."""
    import time as _time
    meta = _load_work_metadata(work_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    if not can_read_work(meta, _get_optional_user(request)):
        raise HTTPException(status_code=403, detail="Ligipääs keelatud")
    exp = int(_time.time()) + DOWNLOAD_TICKET_TTL
    return {"exp": exp, "sig": _download_sig(work_id, exp)}


@router.get("/download/{work_id}")
def download_work(request: Request, work_id: str, content: str = "both",
                  exp: Optional[str] = None, sig: Optional[str] = None):
    """Laeb alla teose failid.
    content:
      'text'   → üks kokku liidetud .txt fail (sequence järjekorras)
      'images' → ZIP kõigi piltidega
      'both'   → ZIP piltide + kokku liidetud tekstifailiga
    """
    import zipfile

    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, '/download')
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Liiga palju päringuid. Proovi uuesti {retry_after}s pärast.")

    folder = find_directory_by_id(work_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Teos ei leitud")

    # Ligipääsukontroll
    meta_for_access = _load_work_metadata(work_id)
    if meta_for_access is None:
        raise HTTPException(status_code=503, detail="Teose metaandmeid ei saa praegu lugeda")
    if not _valid_download_ticket(work_id, exp, sig):
        user = _get_optional_user(request)
        if not can_read_work(meta_for_access, user):
            raise HTTPException(status_code=403, detail="Ligipääs keelatud")

    slug = os.path.basename(folder)

    # Loe metaandmed päise jaoks (tekst) ja failinimeks kasutame slug-i otse
    meta_path = os.path.join(folder, '_metadata.json')
    title = slug
    author = ''
    year = ''
    try:
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        title = meta.get('title', slug)
        year = str(meta.get('year', ''))
        creators = meta.get('creators', [])
        if creators:
            author = creators[0].get('name', '') if isinstance(creators[0], dict) else str(creators[0])
    except Exception:
        pass

    # Failinimeks: slug eesliitega aastaarv kui see seal juba pole
    file_slug = slug if (not year or slug.startswith(year)) else f"{year}-{slug}"

    # Sequence järgi sorteeritud pildid
    sorted_images = get_sorted_images(folder)

    if content == 'text':
        import re
        def _strip_tags(text: str) -> str:
            """Eemaldab XML/HTML tagid tekstist."""
            return re.sub(r'<[^>]+>', '', text)

        def _build_full_text() -> str:
            """Koostab kokku liidetud tekstifaili sisu (tagideta)."""
            parts = [title]
            if author: parts.append(f'\n{author}')
            if year: parts.append(f', {year}')
            parts.append('\n\n')
            for i, img_fname in enumerate(sorted_images, start=1):
                base = os.path.splitext(img_fname)[0]
                txt_path = os.path.join(folder, base + '.txt')
                if os.path.exists(txt_path):
                    parts.append(f'---- lk {i} ----\n')
                    with open(txt_path, 'r', encoding='utf-8') as f:
                        parts.append(_strip_tags(f.read()))
                    parts.append('\n')
            return ''.join(parts)
            
        buf = _build_full_text().encode('utf-8')
        return StreamingResponse(
            iter([buf]),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{file_slug}.txt"'}
        )

    # ZIP (images või both) — failid nimetatud {file_slug}_pg_NNN.ext sequence järjekorras
    import tempfile

    tmp = tempfile.NamedTemporaryFile(suffix='.zip', delete=False)
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zf:
            if os.path.exists(meta_path):
                zf.write(meta_path, f"{file_slug}/_metadata.json")

            for i, img_fname in enumerate(sorted_images, start=1):
                base = os.path.splitext(img_fname)[0]
                ext = img_fname.rsplit('.', 1)[-1].lower()

                # Lisa pilt
                img_path = os.path.join(folder, img_fname)
                if os.path.isfile(img_path):
                    zf.write(img_path, f"{file_slug}/{file_slug}_pg_{i:03d}.{ext}")

                # Lisa tekst eraldi failina (ainult 'both' puhul)
                if content == 'both':
                    txt_path = os.path.join(folder, base + '.txt')
                    if os.path.exists(txt_path):
                        zf.write(txt_path, f"{file_slug}/{file_slug}_pg_{i:03d}.txt")

        tmp.seek(0)

        def _stream_and_cleanup():
            try:
                with open(tmp.name, 'rb') as f:
                    while chunk := f.read(65536):
                        yield chunk
            finally:
                try:
                    os.unlink(tmp.name)
                except OSError:
                    pass

        return StreamingResponse(
            _stream_and_cleanup(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{file_slug}.zip"'}
        )
    except Exception:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise

@router.get("/meta/home")
def home_meta(request: Request):
    """Bot-koduleht: kollektsioonide kaupa grupeeritud teosed + isikute-hub.
    Linkgraafi peamine jaotuspunkt (iga avalik teos 1 hüppe kaugusel /-st)."""
    import time
    from .. import utils as utils_module
    now = time.time()
    if _home_cache["html"] is None or now > _home_cache["expires"]:
        _home_cache["html"] = build_home_meta_html(
            dict(utils_module.WORK_ID_CACHE),
            is_work_public,
            _load_work_metadata,
            _load_work_collections(),
            get_cached_collections() or {},
        )
        _home_cache["expires"] = now + 3600
    return HTMLResponse(content=_home_cache["html"])


@router.get("/meta/persons")
def persons_meta(request: Request):
    entries = _load_index_readonly().get("entries", [])
    return HTMLResponse(content=build_persons_meta_html(entries))


@router.get("/meta/person/{person_id:path}")
def person_meta(person_id: str, request: Request):
    # Resolvi isiku AVALIKUD teosed ristviidete jaoks (linkgraaf isik↔teos)
    work_links = []
    person = get_person_with_works(person_id)
    if person:
        seen = set()
        for w in person.get("works", []):
            wid = w.get("work_id")
            if not wid or wid in seen:
                continue
            seen.add(wid)
            meta = _load_work_metadata(wid)
            if meta is None or not is_work_public(meta):
                continue
            work_links.append({"work_id": wid, "title": meta.get("title") or wid, "role": w.get("role")})
    cache_key = (
        person.get("updated_at") if person else None,
        tuple((w.get("work_id"), w.get("title"), w.get("role")) for w in work_links),
    )
    html = cached_person_meta_html(
        person_id,
        cache_key,
        lambda: build_person_meta_html(person_id, work_links=work_links),
    )
    if html is None:
        return HTMLResponse(content="<html><body>Isikut ei leitud</body></html>", status_code=404)
    return HTMLResponse(content=html)


@router.get("/meta/work/{work_id}")
def work_meta(work_id: str, request: Request):
    meta = _load_work_metadata(work_id)
    if meta is not None:
        user = _get_optional_user(request)
        if not can_read_work(meta, user):
            return HTMLResponse(content="<html><body>Ligipääs keelatud</body></html>", status_code=403)
    found_path = find_directory_by_id(work_id)
    if found_path and meta is not None:
        # Avalik/lubatud teos → cache mtime-võtmega.
        html = cached_work_meta_html(
            work_id,
            found_path,
            lambda: build_meta_html(work_id, creator_persons=get_persons_for_work(work_id)),
        )
        return HTMLResponse(content=html)
    # Ligipääsu ei õnnestunud hinnata (meta laadimata / tundmatu teos) → fallback
    # HTML ILMA täistekstita: piiratud teose tekst ei tohi veateel lekkida.
    return HTMLResponse(content=build_meta_html(work_id, creator_persons=get_persons_for_work(work_id), include_text=False))

@router.get("/sitemap.xml")
def sitemap_xml():
    import time
    from .. import utils as utils_module
    now = time.time()
    if _sitemap_cache["xml"] is None or now > _sitemap_cache["expires"]:
        person_index = _load_index_readonly()
        _sitemap_cache["xml"] = build_sitemap_xml(
            dict(utils_module.WORK_ID_CACHE),
            is_work_public,
            _load_work_metadata,
            person_index.get("entries", []),
        )
        _sitemap_cache["expires"] = now + 3600
    return Response(content=_sitemap_cache["xml"], media_type="application/xml")




@router.post("/client-error")
async def report_client_error(request: Request):
    """Võtab vastu kliendipoolse vea (#133).

    **Avalik TAHTLIKULT.** Kaardiviga, mis selle endpointi tingis, tabas
    `/persons` lehel ka välja logimata kasutajaid — autentimise taha pandud
    raportöör oleks pime just seal, kus enamik liiklust on.

    Lugemine EI OLE siin: `/admin/client-errors` + `require_role("admin")`.
    nginx proksib `/api/files/` kõik teed avalikult, seega see ei ole valikuline.

    Vastus on ALATI 200 „vastu võetud" kujuga, ka siis, kui kirje kõrvale
    visati: raportöör ei tohi ise vigu tekitada ega kliendile põhjust anda
    uuesti proovida.
    """
    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, "/client-error")
    if not allowed:
        # 429 on siin aus: klient tohib teada, et ta trummeldab.
        raise HTTPException(status_code=429, detail=f"Liiga palju päringuid ({retry_after}s)")

    try:
        payload = await request.json()
    except Exception:
        return {"status": "ok"}

    user = _get_optional_user(request)
    await run_in_threadpool(
        record_client_error, payload,
        ip=client_ip,
        username=(user or {}).get("username"),
    )
    return {"status": "ok"}


@router.get("/admin/client-errors")
def admin_client_errors(user=Depends(require_role("admin"))):
    """Kogutud kliendivead, uusim ees. Ainult admin (vt `report_client_error`)."""
    return {"errors": list_client_errors(), "max": CLIENT_ERRORS_MAX}


@router.delete("/admin/client-errors")
def admin_clear_client_errors(user=Depends(require_role("admin"))):
    """Tühjendab logi. Parandatud vead ei tohi uusi varjata."""
    clear_client_errors()
    return {"status": "success"}
