"""
Upload operatsioonid — teose lisamine PDF/piltidest OCR kaudu.

Etapp 1: staging haldus, state.json loogika, slug kontroll.
Etapp 2: SFTP transport, polling, thumbnailid, OCR jälgimine.
Etapp 4 lisab: import_as_work, cleanup_upload.
"""
from .work_dating import dating_updates
import json
import os
import shutil
import uuid
import threading
from datetime import datetime
from typing import Optional

from .config import BASE_DIR, UPLOADS_DIR, OCR_SERVER_HOST, OCR_SERVER_USER, OCR_SERVER_PATH, UPLOAD_ENABLED, get_logger
from .macron import work_is_manuscript, work_languages
from .upload import file_detection as _file_detection
from .upload import state as _upload_state
from .upload import ocr_client as _ocr_client
from .upload import thumbs as _thumbs
from .upload import import_work as _import_work
from .utils import generate_nanoid, derive_year_fields
from .heartbeat import mark_error, mark_success, register_job
from . import ocr_reaper
from .upload import page_status


def _normalize_txt_file(path: str, languages=None, manuscript=None):
    """Normaliseerib alla laetud OCR .txt marginaalia-tägid, lühendi (ADR 0062) ja
    üleminekuajal suhtelise <cs> → <f> (ADR 0077)."""
    return _import_work.normalize_txt_file(path, languages, manuscript)

logger = get_logger(__name__)

# OCR-serveri SSH-connecti timeout (s). Hoiab event-loopi/threadi blokeerumast
# minuteid, kui OCR-server on kättesaamatu (vt tests/test_upload_ssh_timeout.py).
OCR_CONNECT_TIMEOUT = _ocr_client.OCR_CONNECT_TIMEOUT

# Compatibility-konstandid: testid ja admin-konfiguratsioon võivad neid upload_ops peal monkeypatchida.
UPLOAD_IMAGE_MAX_PIXELS = _file_detection.UPLOAD_IMAGE_MAX_PIXELS
UPLOAD_IMAGE_MAX_DIMENSION = _file_detection.UPLOAD_IMAGE_MAX_DIMENSION
SLUG_MAX_LEN = _file_detection.SLUG_MAX_LEN

# Mälupõhine progress elab state-moodulis; nimi jääb siin compatibility jaoks alles.
upload_progress = _upload_state.upload_progress

# Püsivad SSH ühendused elavad ocr_client-moodulis; nimed jäävad testide jaoks alles.
_ssh_connections = _ocr_client.ssh_connections
_ssh_lock = _ocr_client.ssh_lock


_get_upload_lock = _upload_state.get_upload_lock


def _upload_dir(upload_id: str) -> str:
    """Tagastab upload staging kausta tee."""
    return _upload_state.upload_dir(upload_id)


def _state_path(upload_id: str) -> str:
    """Tagastab state.json faili tee."""
    return _upload_state.state_path(upload_id)


def _read_state(upload_id: str):
    """Loeb state.json (ei lukusta ise — kasuta _get_upload_lock)."""
    return _upload_state.read_state(upload_id)


def _write_state(upload_id: str, state: dict):
    """Kirjutab state.json atomaarse asendusega (ei lukusta ise — kasuta _get_upload_lock)."""
    return _upload_state.write_state(upload_id, state)


def _valid_upload_id(upload_id: str) -> bool:
    """Valideerib upload_id formaadi (ainult a-z0-9, max 20 märki)."""
    return _file_detection.valid_upload_id(upload_id)


def _valid_filename(filename: str) -> bool:
    """Valideerib failinime (ainult a-z0-9._-, keelatud .. ja /)."""
    return _file_detection.valid_filename(filename)


# =========================================================
# SSH / SFTP UTILIIDID (etapp 2)
# =========================================================

def _load_ssh_key():
    """Laeb SSH privaatvõtme tavalistest asukohtadest (~/.ssh/)."""
    return _ocr_client.load_ssh_key()


def get_or_create_ssh(upload_id: str):
    """
    Tagastab püsiva paramiko.Transport objekti antud upload_id jaoks.
    Loob uue ühenduse kui puudub või on katkine.
    """
    return _ocr_client.get_or_create_ssh(
        upload_id,
        host=OCR_SERVER_HOST,
        user=OCR_SERVER_USER,
        connect_timeout=OCR_CONNECT_TIMEOUT,
        load_key_func=_load_ssh_key,
    )


def close_ssh(upload_id: str):
    """Suleb ja eemaldab SSH ühenduse."""
    return _ocr_client.close_ssh(upload_id)


def _ssh_rm_rf(upload_id: str, remote_path: str):
    """Kustutab OCR serveris kausta rekursiivselt (`rm -rf`) SSH kanali kaudu."""
    return _ocr_client.ssh_rm_rf(upload_id, remote_path, get_ssh_func=get_or_create_ssh)


def _sftp_open(upload_id: str):
    """
    Loob SFTP seansi püsivalt SSH transpordilt.
    Proovib uuesti üks kord kui ühendus on katkine.
    """
    return _ocr_client.sftp_open(
        upload_id,
        get_ssh_func=get_or_create_ssh,
        close_ssh_func=close_ssh,
    )


def _extract_page_num(base: str) -> int:
    """
    Eraldab leheküljenumbri OCR failinimest.
    '{year}-{slug}_pg_001' → 1
    """
    return _file_detection.extract_page_num(base)


# =========================================================
# SLUG UTILIIDID
# =========================================================

def sanitize_slug(text: str) -> str:
    """Puhastab teksti, et see sobiks slug-iks (ainult a-z, 0-9, sidekriips, max 80 tähemärki)."""
    return _file_detection.sanitize_slug(text)


def _page_base_name(slug: str, work_id: str, pn: int) -> str:
    """Lehekülje failinime tüvi (ilma laiendita)."""
    return _file_detection.page_base_name(slug, work_id, pn)


def check_slug_conflict(year, slug: str) -> bool:
    """
    Tagastab True kui slug on juba kasutusel:
    1. data/{slug}/ eksisteerib (imporditud teos)
    2. mõni aktiivne upload kasutab sama slug-i (paralleelne üleslaadimine)
    """
    if os.path.isdir(os.path.join(BASE_DIR, slug)):
        return True
    for state in list_uploads():
        if state.get('meta', {}).get('slug') == slug:
            return True
    return False


# =========================================================
# PÕHIFUNKTSIOONID
# =========================================================

def remote_paths(ocr_model: str, upload_id: str, slug: str) -> tuple:
    """OCR-serveri staging- ja work-tee. ÜKS valem: create_upload ja
    mudelivahetus peavad andma sama vastuse."""
    staging = f"AUTO-OCR/{ocr_model}/{upload_id}"
    return staging, f"{staging}/{slug}"


def _clean_work_sets(value) -> list:
    """Töökollektsioonide ID-d: ainult mittetühjad stringid, kordusteta."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(v for v in value if isinstance(v, str) and v))


def create_upload(meta: dict, username: Optional[str] = None) -> dict:
    """
    Loob uue upload staging'u ja tagastab state.json sisu.

    meta peab sisaldama: title, year, slug
    Valikulised: type, genre, creators, location, publisher,
                 collections, languages, tags
    username: kes uploadi lõi (ühtses OCR-vaates kuvamiseks)
    """
    upload_id, state = build_upload_state(meta, username)
    # Loo uploads/{id}/thumbs/ kaustad
    os.makedirs(os.path.join(_upload_dir(upload_id), 'thumbs'), exist_ok=True)
    lock = _get_upload_lock(upload_id)
    with lock:
        _write_state(upload_id, state)
    logger.info(f"Upload loodud: {upload_id} ({state['meta']['slug']})")
    return state


def build_upload_state(meta: dict, username: Optional[str] = None) -> tuple:
    """(upload_id, state) ilma midagi kirjutamata — aluse vahetus ehitab kausta
    `.staging` all ja avaldab selle ühe ümbernimetusega (ADR 0089 p 6)."""
    upload_id = generate_nanoid()
    while os.path.isdir(_upload_dir(upload_id)):
        upload_id = generate_nanoid()

    year = str(meta.get('year', ''))
    # Saniteeri slug alati — see jõuab failiteedesse (data/{slug}/, SFTP) → path traversal kaitse.
    # sanitize_slug on idempotentne: juba korrektne slug ei muutu.
    base_slug = sanitize_slug(meta.get('slug') or meta.get('title', ''))
    # Küpseta work_id slug'i → kaust = {slug}-{work_id} (unikaalne, jälgitav).
    work_id = generate_nanoid()
    slug = f"{base_slug}-{work_id}"
    work_type = meta.get('type') or {}
    ocr_model = 'hand' if work_type.get('id') == 'Q87167' else 'print'
    staging_path, work_path = remote_paths(ocr_model, upload_id, slug)

    state = {
        "id": upload_id,
        "status": "pending",
        "username": username,
        "meta": {
            "title": meta.get('title', ''),
            "year": year,
            "slug": slug,
            "work_id": work_id,
            "type": meta.get('type'),
            "genre": meta.get('genre'),
            "creators": meta.get('creators', []),
            "location": meta.get('location'),
            "publisher": meta.get('publisher'),
            "collections": meta.get('collections', []),
            "languages": meta.get('languages', []),
            "tags": meta.get('tags', []),
            # Sama väljad, mida update_upload_meta allow-list lubab — need tulevad
            # ADA lookup'ist juba loomispäringus (adaApi.ts buildAdaCreateExtras),
            # mitte ainult hilisemast PATCH-ist. external_url kadumine oleks eriti
            # halb: see on duplikaadihoiatuse ainus filtriväli.
            "year_display": meta.get('year_display'),
            "dating": meta.get('dating'),
            "ester_id": meta.get('ester_id'),
            "archive_refs": meta.get('archive_refs', []),
            "external_url": meta.get('external_url'),
            # Pealkirja tõlge, originaal, tekkeviis (ADR 0064)
            "title_en": meta.get('title_en'),
            "title_original": meta.get('title_original'),
            "title_devised": meta.get('title_devised') is True,
            # Töökollektsioonide valik (ADR 0042): rakendub impordil kogu
            # failidesse, `_metadata.json`-i EI jõua (import ehitab selle
            # nimekirja järgi).
            "work_sets": _clean_work_sets(meta.get('work_sets')),
        },
        "expected_pages": None,
        # Töötlusotsus, mitte bibliograafiline väide — vaikeväärtus tuletatakse
        # tüübist, aga edaspidi elab ta oma väljas ja meta.type ei muutu (§3).
        "ocr_model": ocr_model,
        "remote_staging_path": staging_path,
        "remote_work_path": work_path,
        "files": [],
        "created_at": datetime.now().isoformat(),
        "replace_work_id": meta.get('replace_work_id') or None,
        # ADA lähtekaart. `sources` lehepiirid (`first_src_page`, `page_count`)
        # täidab fetch alles pärast liitmist — siin on ainult nimed ja uuid-d.
        "ada": meta.get('ada') or None,
    }
    return upload_id, state


def update_upload_meta(upload_id: str, updates: dict) -> bool:
    """Uuendab staging uploadi metaandmeid. Slug ei muutu."""
    if not _valid_upload_id(upload_id):
        return False
    # NB: allow-list peab katma KÕIK väljad, mida UploadMetaForm PATCH-ib —
    # tundmatu väli visatakse vaikselt ära (vastus on ikka 200 OK) ja kaob
    # impordil. external_url ja ester_id jäid varem just nii salvestumata.
    allowed = {
        'title', 'year', 'year_display', 'dating', 'collections', 'languages',
        'type', 'genre',
        'creators', 'location',
        'publisher', 'tags',
        'ester_id', 'external_url',
        'archive_refs', 'work_sets',
        'title_en', 'title_original', 'title_devised',  # ADR 0064
    }
    updates = dating_updates(updates)
    if 'work_sets' in updates:
        updates = {**updates, 'work_sets': _clean_work_sets(updates['work_sets'])}
    lock = _get_upload_lock(upload_id)
    with lock:
        state = _read_state(upload_id)
        if not state:
            return False
        for key, val in updates.items():
            if key in allowed:
                state['meta'][key] = val
        _write_state(upload_id, state)
    return True


def list_uploads() -> list:
    """Tagastab kõik aktiivsed (mitte-imporditud) üleslaadimised, uuemad ees. Lisaks
    asendusmärgid, mille üleslaadimise kausta pole (`orphan`, ADR 0089 p 6) — et
    pooleli asenduse saaks lõpetada ka kadunud kausta korral."""
    from . import replace_marker
    states = _upload_state.list_upload_states()
    have = {s.get("id") for s in states}
    for slug, m in replace_marker.list_markers():
        if m.get("upload_id") not in have:
            try:
                with open(os.path.join(BASE_DIR, slug, "_metadata.json"), encoding="utf-8") as f:
                    wmeta = json.load(f) or {}
            except (OSError, ValueError):
                wmeta = {}
            states.append({"id": m.get("upload_id"), "orphan": True, "slug": slug,
                           "work_id": wmeta.get("id"), "title": wmeta.get("title") or slug,
                           "replace_phase": (m.get("progress") or {}).get("phase"),
                           "status": "replace_pending"})
    return states


def get_upload(upload_id: str):
    """Tagastab ühe upload state'i või None kui ei leidu."""
    if not _valid_upload_id(upload_id):
        return None
    lock = _get_upload_lock(upload_id)
    with lock:
        return _read_state(upload_id)


def mark_page_deleted(upload_id: str, filename: str, deleted: bool = True) -> bool:
    """
    Märgib lehe deleted=True/False state.json-is.
    Tagastab True kui õnnestus, False kui upload/leht ei leitud.
    """
    if not _valid_upload_id(upload_id) or not _valid_filename(filename):
        return False

    lock = _get_upload_lock(upload_id)
    with lock:
        state = _read_state(upload_id)
        if not state:
            return False

        found = False
        for file_entry in state.get('files', []):
            if file_entry.get('filename') == filename:
                file_entry['deleted'] = deleted
                found = True
                break

        if not found:
            return False

        _write_state(upload_id, state)
        return True


def _detect_file_type(path: str) -> str:
    """Tuvastab faili tüübi magic bytes alusel. Tagastab 'pdf', 'jpeg', 'png', 'tiff' või 'unknown'."""
    return _file_detection.detect_file_type(path)


def _validate_upload_image(path: str) -> tuple[int, int]:
    """Kontrollib pildi mõõtmeid enne OCR-serverisse saatmist."""
    # Hoia vanad upload_ops monkeypatchid ühilduvana.
    _file_detection.UPLOAD_IMAGE_MAX_PIXELS = UPLOAD_IMAGE_MAX_PIXELS
    _file_detection.UPLOAD_IMAGE_MAX_DIMENSION = UPLOAD_IMAGE_MAX_DIMENSION
    return _file_detection.validate_upload_image(path)


# =========================================================
# SFTP TRANSFER (etapp 2): PDF/pildi edastamine OCR serverisse
#
# save_and_transfer_to_ocr dispatchib failitüübi järgi kahte haru:
#   - pilt (JPEG/PNG/TIFF) → _prepare_image_upload + _sftp_transfer_image
#   - PDF                  → _prepare_pdf_upload  + _sftp_transfer_pdf
# Ühised helperid (_set_upload_state, _init_upload_progress, _sftp_progress_cb,
# _ensure_remote_dirs, _close_sftp_and_unlink) jagavad state/progress ja SFTP
# raamistikku, mida mõlemad taustalõimed kasutavad.
# =========================================================

def _safe_unlink(path: str):
    """Kustutab faili, ignoreerides vigu (ajutised failid, juba kustutatud)."""
    return _file_detection.safe_unlink(path)


def _set_upload_state(upload_id: str, *, status: Optional[str] = None, **extra):
    """Uuendab state.json välju upload-i luku all (thread-turvaline)."""
    return _upload_state.set_upload_state(upload_id, status=status, **extra)


def _init_upload_progress(upload_id: str, tmp_path: str) -> int:
    """Lähtestab mälupõhise SFTP progressi (bytes_total = faili suurus)."""
    return _upload_state.init_upload_progress(upload_id, tmp_path)


def _sftp_progress_cb(upload_id: str):
    """Loob SFTP put() callback'i, mis uuendab upload_progress mäludikti."""
    return _upload_state.sftp_progress_cb(upload_id)


def _ensure_remote_dirs(sftp, remote_dirs):
    """Loob OCR-serveri kaustad kui need puuduvad (idempotentne)."""
    return _ocr_client.ensure_remote_dirs(sftp, remote_dirs)


def _close_sftp_and_unlink(sftp, tmp_path: str):
    """Taustalõime finally-puhastus: sulge SFTP seanss ja kustuta ajutine fail."""
    return _ocr_client.close_sftp_and_unlink(sftp, tmp_path)


def _count_pdf_pages(tmp_path: str) -> int:
    """Loeb PDF-i lehekülgede arvu pdfinfo abil."""
    return _file_detection.count_pdf_pages(tmp_path, logger)


def _prepare_image_upload(state: dict) -> tuple:
    """Arvutab pildi-upload'i (alati 1 leht) remote teed."""
    return _ocr_client.prepare_image_upload(state, ocr_server_path=OCR_SERVER_PATH)


def _prepare_pdf_upload(state: dict, tmp_path: str) -> tuple:
    """Arvutab PDF-upload'i remote teed (pärast pdfinfo lehekülgede loendust)."""
    return _ocr_client.prepare_pdf_upload(
        state,
        tmp_path,
        ocr_server_path=OCR_SERVER_PATH,
        count_pdf_pages_func=_count_pdf_pages,
    )


def _sftp_transfer_image(upload_id: str, tmp_path: str, file_type: str,
                          remote_dirs, remote_tmp: str, remote_dst: str,
                          remote_img_name: str):
    """Taustalõime sihtfunktsioon: edastab üksiku pildi OCR-serverisse."""
    return _ocr_client.transfer_image(
        upload_id,
        tmp_path,
        file_type,
        remote_dirs,
        remote_tmp,
        remote_dst,
        remote_img_name,
        sftp_open_func=_sftp_open,
        validate_upload_image_func=_validate_upload_image,
    )


def _sftp_transfer_pdf(upload_id: str, tmp_path: str,
                        remote_dirs, remote_tmp: str, remote_dst: str,
                        pages: int, file_size: int):
    """Taustalõime sihtfunktsioon: edastab PDF-i OCR-serverisse."""
    return _ocr_client.transfer_pdf(
        upload_id,
        tmp_path,
        remote_dirs,
        remote_tmp,
        remote_dst,
        pages,
        file_size,
        sftp_open_func=_sftp_open,
    )


def save_and_transfer_to_ocr(upload_id: str, tmp_path: str) -> int:
    """Salvestab üleslaaditud faili VUTT-i poolele.

    NIMI ON AJALOOLINE: fail EI lähe enam kohe OCR-serverisse (vt
    server/upload/store_source.py). Edastus toimub prepress/apply
    endpointist, kui admin on sammu 3 läbinud.

    JPG/PNG/TIFF üksikpilt käsitletakse ühelehelise pildikaustana.
    """
    from .upload import store_source

    with _get_upload_lock(upload_id):
        state = _read_state(upload_id)
    if not state:
        raise ValueError(f"Upload {upload_id} ei leitud")

    file_type = _detect_file_type(tmp_path)
    if file_type in ('jpeg', 'png', 'tiff'):
        return store_source.store_image_page(upload_id, tmp_path, 1, 1)
    return store_source.store_pdf(upload_id, tmp_path)


# Stall-indikaator: mitu sekundit ilma uue valmis leheta enne kui töö märgitakse
# UI-s "kinni jäänuks" (NÕUANDEV — staatust ei muudeta, töid ei katkestata).
# Kanooniline väärtus elab state-moodulis; siin compatibility-re-export (testid loevad).
UPLOAD_STALL_THRESHOLD = _upload_state.UPLOAD_STALL_THRESHOLD


def _is_stalled(ready_count: int, expected_pages, last_progress_at, now_ts: float) -> bool:
    """Kas OCR-töö paistab kinni jäänud."""
    return _upload_state.is_stalled(ready_count, expected_pages, last_progress_at, now_ts)


def poll_and_sync_thumbs(upload_id: str) -> dict:
    """
    Küsib SFTP kaudu OCR serveri kausta, tuvastab valmis JPG+TXT paarid,
    laeb alla uued pisipildid (Pillow thumbnail 400x600) ja uuendab state.json.
    """
    return _thumbs.poll_and_sync_thumbs(
        upload_id,
        sftp_open_func=_sftp_open,
        ocr_server_path=OCR_SERVER_PATH,
    )


def add_image_page(upload_id: str, tmp_path: str, page_number: int, total_pages: int) -> int:
    """Lisab ühe pildilehe multi-image üleslaadimisse.

    Pildid kogutakse uploads/{id}/source/ kausta, mitte enam otse
    OCR-serverisse — muidu oleks poolitamiseks hilja.
    """
    from .upload import store_source

    return store_source.store_image_page(upload_id, tmp_path, page_number, total_pages)


def get_ocr_status(upload_id: str) -> dict:
    """
    Tagastab state.json info + mälupõhise progressi (ilma SFTP-ta).
    Kasutatakse uploading-staatuses kui SFTP transfer on käimas.
    """
    lock = _get_upload_lock(upload_id)
    with lock:
        state = _read_state(upload_id)
    if not state:
        return {"error": "Upload ei leitud"}
    return {
        "status": state.get('status'),
        "expected_pages": state.get('expected_pages'),
        "files": state.get('files', []),
        "progress": upload_progress.get(upload_id, {}),
        "meta": state.get('meta', {}),
        "error": state.get('error_message'),
    }


def import_as_work(upload_id: str, username: str = None) -> dict:
    """Impordib OCR-itud teose VUTT andmebaasi (compatibility-wrapper)."""
    return _import_work.import_as_work(
        upload_id,
        username=username,
        base_dir=BASE_DIR,
        ocr_server_path=OCR_SERVER_PATH,
        get_upload_lock_func=_get_upload_lock,
        read_state_func=_read_state,
        write_state_func=_write_state,
        sftp_open_func=_sftp_open,
        ssh_rm_rf_func=_ssh_rm_rf,
        close_ssh_func=close_ssh,
        page_base_name_func=_page_base_name,
        extract_page_num_func=_extract_page_num,
        generate_nanoid_func=generate_nanoid,
        normalize_txt_file_func=_normalize_txt_file,
    )

def replace_work_content(upload_id: str, target_work_id: str, metadata_updates: dict, username: str, background_tasks) -> dict:
    """Asendus teose luku all (#619): lehtede kustutamine + uute kirjutus ei tohi
    kattuda lehetoimingu, osade muudatuse ega teise asendusega samal teosel."""
    from .admin_page_ops import work_lock
    from .utils import find_directory_by_id

    from contextlib import ExitStack
    from .replace_marker import marker_owner

    work_dir = find_directory_by_id(target_work_id)
    # Selle lõime kirjutused kuuluvad asendusele: asendusmärk (ADR 0089 p 2) laseb läbi.
    # `page_locks`: vanade lehtede lukud (ADR 0089 p 4) vabanevad ka ootamatu erindi korral.
    try:
        with marker_owner(upload_id), ExitStack() as page_locks:
            if not work_dir:
                return _replace_work_content_locked(upload_id, target_work_id, metadata_updates,
                                                    username, background_tasks, page_locks=page_locks)
            with work_lock(os.path.basename(work_dir), work_dir):
                return _replace_work_content_locked(upload_id, target_work_id, metadata_updates,
                                                    username, background_tasks, page_locks=page_locks)
    except Exception:
        # Ootamatu erind väljaspool taasteteid (nt JPG liigutamine, järelsamm): märk jäi
        # alles → teos oleks 409-ga lukus kuni serveri käivituseni. Taasta/lõpeta kohe
        # (lukk on juba vaba; `recover` võtab selle ise).
        from . import replace_marker
        from .upload import replace_recovery
        slug = os.path.basename(work_dir) if work_dir else None
        m = replace_marker.read_marker(slug) if slug else None
        if m and m.get("upload_id") == upload_id:
            try:
                replace_recovery.recover(upload_id, slug)
            except Exception:
                logger.exception(f"replace {upload_id}: kohene taaste ebaõnnestus; märk jääb käivitusaegsele taastele")
        raise


from . import work_parts as _work_parts  # noqa: E402  (ADR 0089 p 5)
from .upload.store_source import write_source_image  # noqa: E402,F401  (ADR 0089 p 6)


def _update_replace_state(upload_id: str, fn) -> None:
    with _get_upload_lock(upload_id):
        s = _read_state(upload_id)
        if s is not None:
            fn(s)
            _write_state(upload_id, s)


def _write_replace_progress(upload_id: str, progress: dict, slug: str) -> None:
    """Taasteinfo (ADR 0089 p 3) — kirjutatakse ENNE esimest failimuutust. Koopia
    märgifaili: üleslaadimise kausta kadumine ei tohi taastet hävitada (PR #881)."""
    from . import replace_marker
    replace_marker.write_marker(slug, upload_id, progress)
    _update_replace_state(upload_id, lambda s: s.__setitem__('replace_progress', progress))


def _set_replace_phase(upload_id: str, phase: str, slug: str = None) -> None:
    from . import replace_marker
    def fn(s):
        if s.get('replace_progress'):
            s['replace_progress']['phase'] = phase
    _update_replace_state(upload_id, fn)
    m = replace_marker.read_marker(slug) if slug else None
    if m and m.get("upload_id") == upload_id and isinstance(m.get("progress"), dict):
        replace_marker.write_marker(slug, upload_id, {**m["progress"], "phase": phase})


def _clear_replace_progress(upload_id: str) -> None:
    _update_replace_state(upload_id, lambda s: s.pop('replace_progress', None))


def _replace_work_content_locked(upload_id: str, target_work_id: str, metadata_updates: dict,
                                 username: str, background_tasks, page_locks=None) -> dict:
    """
    Asendab olemasoleva teose sisu uue OCR-itud materjaliga.

    1. Laeb upload state, valideerib staatust
    2. Leiab sihtteose kausta (target_work_id järgi)
    3. Arhiveerib vanad JPG-d prügikasti
    4. Git rm vanad lehed (txt + json, v.a. _metadata.json)
    5. Laeb alla uued lehed SFTP kaudu (samasugune loogika nagu import_as_work)
    6. Uuendab metaandmeid (kui metadata_updates pole tühi)
    7. Git commit uuendatud sisuga
    8. Meilisearch sünk
    9. Märgib upload 'imported'-ks

    Tagastab: {"work_id": target_work_id, "slug": slug}
    """
    from fastapi import HTTPException
    from .utils import find_directory_by_id

    # 0. Pooleli asendus (ka sama üleslaadimise varasem katse) taastatakse või lõpetatakse
    # SAMA teose luku all enne uut katset — enne lukku tehtud kontroll laskis lukku ootava
    # korduskatse märgi ja taasteinfo üle kirjutada (PR #881).
    from . import replace_marker as _rm
    from .upload import replace_recovery as _rr
    _wd = find_directory_by_id(target_work_id)
    if _wd:
        _slug = os.path.basename(_wd)
        _m = _rm.read_marker(_slug)
        if _m:
            with _rm.marker_owner(_m.get("upload_id")):
                tulemus = _rr.recover_locked(_m.get("upload_id"), _slug, _wd)
            if tulemus not in _rr.OK_RESULTS:
                raise HTTPException(status_code=409, detail=(
                    "Teose eelmine lehestiku asendus on pooleli ja seda ei õnnestunud lõpetada. / "
                    "A previous page replacement is unfinished and could not be completed."))

    # 1. Lae upload state
    state_lock = _get_upload_lock(upload_id)
    with state_lock:
        state = _read_state(upload_id)
    if not state:
        raise HTTPException(status_code=404, detail="Upload ei leitud")

    current_status = state.get('status')
    if current_status not in ('done', 'reviewing'):
        raise HTTPException(
            status_code=400,
            detail=f"Upload peab olema 'done' või 'reviewing' olekus, praegu: '{current_status}'"
        )
    # Sidumine (ADR 0089 p 1): URL-i teos peab olema see, mille jaoks üleslaadimine loodi.
    # Puuduv `replace_work_id` = vana üleslaadimine enne välja tulekut → lase edasi.
    bound = state.get('replace_work_id')
    if bound and bound != target_work_id:
        raise HTTPException(
            status_code=409,
            detail=f"Üleslaadimine on loodud teose {bound} asendamiseks, mitte {target_work_id}",
        )

    # 2. Leia sihtteose kaust
    work_dir = find_directory_by_id(target_work_id)
    if not work_dir:
        raise HTTPException(status_code=404, detail=f"Teos work_id='{target_work_id}' ei leitud")

    # 3. Slug kaustnimest
    slug = os.path.basename(work_dir)
    # Lühendi teisenduse keelevalvur (ADR 0062) — asendus säilitab teose metaandmed
    languages = work_languages(work_dir)
    manuscript = work_is_manuscript(work_dir)   # käsikirja ei teisendata (ADR 0062 täiendus)

    # 4. Loe _metadata.json et saada originaalne work_id
    meta_path = os.path.join(work_dir, '_metadata.json')
    with open(meta_path, 'r', encoding='utf-8') as f:
        existing_meta = json.load(f)
    work_id = existing_meta.get('id', target_work_id)

    # Täielikkuse preflight ENNE vana sisu puutumist. Hiljem kontrollime remote
    # loendit uuesti, et katta ka preflight'i ja downloadi vaheline muutus.
    # `is_importable`, MITTE `has_ocr`: mudeli veaga leht kuulub teosesse
    # (ADR 0025). `has_ocr` jättis ta vaikselt välja ja järgnevad lehed
    # nihkusid — import_work.py-s oli reegel õige, siin mitte (#261).
    importable = [f for f in state.get('files', [])
                  if not f.get('deleted') and page_status.is_importable(f)]
    if not importable:
        raise HTTPException(status_code=400, detail="Imporditavaid lehekülgi pole (kõik kustutatud või OCR puudub)")
    importable.sort(key=lambda f: f['page'])
    remote_work = f"{OCR_SERVER_PATH}/{state['remote_work_path']}"
    preflight_sftp = None
    try:
        preflight_sftp = _sftp_open(upload_id)
        remote_items = preflight_sftp.listdir(remote_work)
        _import_work.validate_remote_ocr_files(importable, remote_items, _extract_page_num)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OCR kausta kontroll ebaõnnestus: {e}")
    finally:
        if preflight_sftp:
            try:
                preflight_sftp.close()
            except Exception:
                pass

    # Salvesta git HEAD rollback'i jaoks
    from .git_ops import get_or_init_repo, git_write_lock
    repo = get_or_init_repo()

    # Asendus kasutab tüved uuesti → eksemplaride pildipaarid osutaksid vaikselt uutele
    # lehtedele. Eemalda KÕIK paarid enne ühegi faili liigutamist (sama work_lock);
    # ebaõnnestumisel katkesta (ADR 0079 p 3 täiendus).
    # Asendusmärk enne esimest failimuutust (ADR 0089 p 2): katkestuse järel ei tohi
    # keegi teise asendamisel teose lehti kirjutada, kuni taaste on teinud oma töö.
    from . import replace_marker
    from .upload import replace_recovery
    replace_marker.write_marker(slug, upload_id)

    # Vanade lehtede lukud (ADR 0089 p 4) KOHE märgi järel ja ENNE taastepunkti: salvestus,
    # mis juba hoidis lehelukku, jõuab commit'ini enne `old_head`-i lugemist ega jää
    # rollback'iga tagasi pööratuks (PR #881 ülevaatus). Lukud vabanevad pärast uute
    # lehtede JSON-ide kirjutust või vana seisu taastamist (`page_locks` välimises
    # funktsioonis vabastab ka ootamatu erindi korral).
    from contextlib import ExitStack
    from .page_locks import page_lock
    if page_locks is None:
        page_locks = ExitStack()
    for fname in sorted(f for f in os.listdir(work_dir) if f.endswith('.txt')):
        page_locks.enter_context(page_lock(os.path.join(work_dir, fname)))

    # Aluse vahetus (ADR 0089 p 6): lõppkontroll lukkude all, ENNE ühtki muutust.
    if state.get('promote'):
        from . import promote as _promote
        try:
            _promote.recheck_locked(work_dir, state['promote'],
                                    _promote.removable_source_ids(state, importable))
        except _promote.PromoteError as pe:
            replace_marker.remove_marker(slug)
            page_locks.close()
            raise HTTPException(status_code=pe.status, detail={"code": pe.code, "detail": pe.detail})

    try:
        from . import exemplar_images
        exemplar_images.clear_all_pairs(work_dir, username)
    except Exception as e:
        logger.error(f"replace {upload_id}: pildipaaride eemaldamine ebaõnnestus: {e}")
        replace_marker.remove_marker(slug)
        page_locks.close()
        raise HTTPException(status_code=500,
                            detail="Eksemplaride pildipaaride eemaldamine ebaõnnestus; teose sisu ei asendatud")

    # Rollback'i punkt ALLES paaride eemalduse järel: `checkout old_head -- slug` peab
    # langema kokku HEAD-iga. Enne eemaldust võetud punkt taastaks manifestid paaridega
    # töökausta ja indeksisse, HEAD-is oleks paarideta seis → stage'itud commitimata
    # muudatus, mis sõidaks järgmise manifesti kirjutuse commitiga kaasa. Paarideta
    # vana sisu on kooskõlaline (paari puudumine ≠ vale paar).
    old_head = repo.head.commit.hexsha

    # Lipp: kas destruktiivsed sammud on alanud (arhiveerimine/git rm)
    destructive_started = False

    # 5. Arhiveeri vanad JPG-d prügikasti
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # Kanooniline id (mitte päringu parameeter): prügikast on teose id järgi.
    # Igal katsel OMA tühi kaust (PR #881, 4. voor): sama sekundi teine asendus kasutas
    # eelmise kausta ja rollback tõi tagasi eelmise asenduse varukoopia.
    trash_dir = os.path.join(BASE_DIR, '._trash', work_id, 'replaced_content',
                             f"{timestamp}-{upload_id}-{uuid.uuid4().hex[:8]}")
    os.makedirs(trash_dir, exist_ok=False)

    # Taasteinfo enne esimest faili liigutamist (ADR 0089 p 3).
    new_files = [f"{_page_base_name(slug, work_id, f['page'])}.{ext}"
                 for f in importable for ext in ("jpg", "txt", "json")]
    progress = {
        "phase": "replacing",
        "old_head": old_head,
        "trash_dir": trash_dir,
        # KÕIK vanad lehefailid (txt, json, jpg; mitte `_metadata.json`) liiguvad prügikasti
        # ja taastamine toob need sealt tagasi — kettal olev seis, mitte git (PR #881:
        # commitimata salvestatud tekst ei tohi rollback'is kaduda).
        # Pildid sama reegliga mis leheloend (`meili_doc.page_order_keys`: .jpg/.jpeg/.png
        # suurtähtedega ja ilma) + `_thumb_`-id — muidu jäid .JPG/.png vanad lehed alles.
        "old_files": sorted(f for f in os.listdir(work_dir)
                            if f != '_metadata.json'
                            and (f.endswith(('.txt', '.json')) or f.lower().endswith(('.jpg', '.jpeg', '.png')))
                            and os.path.isfile(os.path.join(work_dir, f))),
        "new_files": new_files,
        # Osade vihje (ADR 0089 p 5): vana tüvi → lehenumber, enne failide liigutamist.
        "old_numbers": {stem: i + 1 for i, stem in enumerate(_work_parts.page_stems(work_dir))},
    }
    if state.get('promote'):
        from . import promote as _promote
        progress.update(_promote.progress_extras(work_dir, state, importable, upload_id))
    _write_replace_progress(upload_id, progress, slug)

    def _rollback(syy: str):
        """Taasta vana seis ja viska 500. Taastamise tõrke korral jäävad märk ja
        taasteinfo alles (teos jääb lukku kuni käivitusaegse taasteni, PR #881)."""
        try:
            replace_recovery.restore_replace(work_dir, progress, repo)
        except replace_recovery.RestoreError as re_err:
            logger.error(f"replace {upload_id}: taastamine ebaõnnestus ({re_err}); märk jääb")
            page_locks.close()
            raise HTTPException(status_code=500, detail=(
                f"{syy}. Vana sisu taastamine ebaõnnestus — teos on lukus, kuni taaste "
                f"õnnestub (serveri käivitusel või admin)."))
        _clear_replace_progress(upload_id)
        replace_marker.remove_marker(slug)
        page_locks.close()
        logger.info(f"replace {upload_id}: vana sisu taastatud (head={old_head[:8]})")
        raise HTTPException(status_code=500, detail=syy)

    destructive_started = True
    # 5–6. Vanad lehefailid prügikasti (rename faili kaupa). Ühist git-indeksit EI puudutata
    # — see muutub alles lõpliku commit'iga (teised commitivad indeksit `repo.index.commit`-iga).
    try:
        for fname in progress["old_files"]:
            fpath = os.path.join(work_dir, fname)
            if os.path.lexists(fpath):
                shutil.move(fpath, os.path.join(trash_dir, fname))
        logger.info(f"replace {upload_id}: {len(progress['old_files'])} vana lehefaili → {trash_dir}")
    except Exception as e:
        logger.error(f"replace {upload_id}: vanade lehtede liigutamine ebaõnnestus, taastan: {e}")
        _rollback(f"Vana sisu eemaldamine ebaõnnestus: {e}")

    # 7. Lae alla uued lehed SFTP kaudu. Remote loend valideeritakse uuesti,
    # sest fail võis preflight'i järel kaduda; sellisel juhul käivitub rollback.
    sftp = None
    downloaded = 0
    try:
        sftp = _sftp_open(upload_id)

        try:
            remote_items = sftp.listdir(remote_work)
        except Exception as e:
            raise ValueError(f"Ei saa lugeda OCR kausta: {e}")

        # Sama täielikkuse invariant mis uue teose impordil: osalist asendust
        # ei tohi edukaks lugeda ega selle staging'ut hiljem kustutada.
        jpg_map = _import_work.validate_remote_ocr_files(
            importable, remote_items, _extract_page_num
        )

        for entry in importable:
            pn = entry['page']
            jpg_name = jpg_map[pn]
            txt_name = jpg_name.replace('.jpg', '.txt')

            base_name = _page_base_name(slug, work_id, pn)
            local_jpg = os.path.join(work_dir, f"{base_name}.jpg")
            local_txt = os.path.join(work_dir, f"{base_name}.txt")
            local_json = os.path.join(work_dir, f"{base_name}.json")

            sftp.get(f"{remote_work}/{jpg_name}", local_jpg)
            os.chmod(local_jpg, 0o644)

            try:
                sftp.get(f"{remote_work}/{txt_name}", local_txt)
                _normalize_txt_file(local_txt, languages, manuscript)
            except FileNotFoundError:
                raise ValueError(f"OCR TXT kadus allalaadimise ajal (lk {pn}); asendus katkestati")
            os.chmod(local_txt, 0o644)

            # `content_generation` (ADR 0089 p 4): vana lehe pealt avatud redaktor saab 409.
            page_json = {"sequence": pn * 100, "status": "Toores", "page_tags": [], "comments": [], "history": [],
                         "content_generation": upload_id}
            with open(local_json, 'w', encoding='utf-8') as fh:
                json.dump(page_json, fh, ensure_ascii=False, indent=2)
            os.chmod(local_json, 0o644)
            downloaded += 1

        sftp.close()
        sftp = None

        if downloaded == 0:
            raise ValueError("Ühtegi lehekülge ei õnnestunud alla laadida")
        # Uued lehed koos põlvkonnaga kettal → vanade lehtede lukud vabaks.
        page_locks.close()

    except (ValueError, Exception) as e:
        # Rollback: taasta git-jälgitud failid ja JPG-d kui destruktiivsed sammud alustasid
        error_detail = str(e) if isinstance(e, ValueError) else f"Failide allalaadimine ebaõnnestus: {e}"
        logger.error(f"replace_work_content: rollback after error: {e}")
        _rollback(error_detail)
    finally:
        if sftp:
            try:
                sftp.close()
            except Exception:
                pass

    # 9. Git commit uuendatud sisuga
    # Commit AJUTISE indeksiga (`GIT_INDEX_FILE`, PR #881 5. voor): ühine indeks ei näe
    # asenduse ettevalmistust ka tõrke ega katkestuse korral — teised commitivad seda
    # `repo.index.commit`-iga tervikuna. read-tree HEAD → add slug → write-tree →
    # commit-tree → update-ref (CAS vana HEAD-iga). Alles siis sünkroonitakse ühise indeksi
    # teose kaust HEAD-iga; selle akna katab käivitusaegne taaste (indeks esimese sammuna).
    try:
        from .git_ops import (get_or_init_repo, git_write_lock, mark_index_sync_pending,
                              clear_index_sync_pending)
        repo = get_or_init_repo()
        author_name = username if username else "Automaatne"
        author_email = f"{author_name}@vutt.local"
        tmp_index = os.path.join(repo.git_dir, f"vutt-replace-{upload_id}.index")
        idx_env = {"GIT_INDEX_FILE": tmp_index}
        with git_write_lock:
            try:
                parent = repo.git.rev_parse("HEAD")
                repo.git.read_tree(parent, env=idx_env)
                repo.git.add("-A", "--", slug, env=idx_env)
                tree = repo.git.write_tree(env=idx_env)
                dirty = tree != repo.git.rev_parse(f"{parent}^{{tree}}")
                if dirty:
                    new_commit = repo.git.commit_tree(
                        tree, "-p", parent,
                        "-m", f"Asenda sisu: {slug} ({work_id})\n\n{replace_recovery.commit_trailer(upload_id)}",
                        env={"GIT_AUTHOR_NAME": author_name, "GIT_AUTHOR_EMAIL": author_email,
                             "GIT_COMMITTER_NAME": author_name, "GIT_COMMITTER_EMAIL": author_email},
                    )
                    # HEAD-i uuendus = avaldamise piir. Ootel sünk ENNE seda: kui protsess sureb
                    # või sünk kukub, proovib iga järgmine git-kirjutus (ja käivitus) sünki
                    # ning keeldub, kui see ei õnnestu (vananenud indeks pööraks asenduse tagasi).
                    mark_index_sync_pending(slug)
                    repo.git.update_ref("HEAD", new_commit, parent)
            finally:
                for f in (tmp_index, tmp_index + ".lock"):
                    try:
                        os.remove(f)
                    except FileNotFoundError:
                        pass
                    except OSError as rm_err:
                        # Pärast update-ref'i EI tohi see viia rollback'ini (asendus on avaldatud).
                        logger.warning(f"replace {upload_id}: ajutise indeksi eemaldus ebaõnnestus: {rm_err}")
            if dirty:
                # Ühise indeksi teose kaust → HEAD. Tõrkel jääb ootel märge alles.
                try:
                    repo.git.reset("-q", "HEAD", "--", slug)
                    clear_index_sync_pending(slug)
                except Exception as sync_err:
                    logger.critical(f"replace {upload_id}: ühise indeksi sünk pärast commit'i ebaõnnestus "
                                    f"(jääb ootele, järgmine git-kirjutus proovib uuesti): {sync_err}")
        if dirty:
            logger.info(f"replace {upload_id}: git commit OK ({slug})")
        else:
            logger.info(f"replace {upload_id}: git — muutusi pole, commit vahele jäetud")
    except Exception as e:
        # Commit'i tõrge EI OLE edu (PR #881): kettal uus lehestik, HEAD-is vana →
        # taasta vana seis (sh juba stage'itud uued failid) ja kuku.
        logger.error(f"replace {upload_id}: git commit ebaõnnestus, taastan: {e}")
        _rollback(f"Asenduse commit ebaõnnestus: {e}")

    # Commit tehtud: edasi on asendus „tehtud" (katkestuse järel lõpetatakse, mitte ei taastata).
    _set_replace_phase(upload_id, "replaced", slug=slug)

    try:
        work_sets_skipped = _after_replace_commit(upload_id, state, work_dir, slug, target_work_id, username)
    except replace_recovery.AfterStepError as e:
        # Lehestik on asendatud, aga osade leheviited mitte: märk jääb (kirjutused 409),
        # taaste kordab sammu (kohe välimises funktsioonis ja serveri käivitusel).
        page_locks.close()
        raise HTTPException(status_code=500, detail=(
            f"Lehestik asendati, aga {e} ebaõnnestus — teos on lukus, kuni samm õnnestub."))
    replace_marker.remove_marker(slug)

    logger.info(f"replace {upload_id}: valmis → work_id={target_work_id}, slug={slug}, lehed={downloaded}")
    result = {"work_id": target_work_id, "slug": slug}
    if work_sets_skipped is not None:
        result["work_sets_skipped"] = work_sets_skipped
    return result


def _apply_replace_metadata(upload_id: str, state: dict, meta_path: str, username: str) -> None:
    """Üleslaadimise vormi metaandmed teosele (id ja slug jäävad originaalist)."""
    try:
        upload_meta = state.get('meta', {})
        OPTIONAL_META_FIELDS = [
            "creators", "genre", "type", "tags",
            "location", "publisher",
            "ester_id", "external_url", "year_display", "dating",
            # `archive_refs` EI ole siin (ADR 0076 p 5): sisu asendus ei kirjuta eksemplare.
        ]
        updates = {}
        if upload_meta.get('title'):
            updates['title'] = upload_meta['title']
        year_val, year_display_val = derive_year_fields(
            upload_meta.get('year'), upload_meta.get('year_display')
        )
        if year_val is not None:
            updates['year'] = year_val
        if year_display_val:
            updates['year_display'] = year_display_val
        if upload_meta.get('collections') is not None:
            updates['collections'] = upload_meta.get('collections') or []
        if upload_meta.get('languages') is not None:
            updates['languages'] = upload_meta.get('languages') or []
        for field in OPTIONAL_META_FIELDS:
            if field in upload_meta:
                updates[field] = upload_meta[field]
        # Kirjuta otse (säilita id ja slug originaalist)
        if updates:
            from .metadata_ops import save_work_metadata
            save_work_metadata(
                meta_path,
                updates,
                username,
                "Uuenda metadata asendusel",
                background_tasks=None,
                sync_meili=False,
                call_ptw=False,
            )
            logger.info(f"replace {upload_id}: metadata uuendatud ({len(updates)} välja)")
    except Exception as e:
        logger.warning(f"replace {upload_id}: metadata uuendamine ebaõnnestus: {e}")


def _after_replace_commit(upload_id: str, state: dict, work_dir: str, slug: str,
                          target_work_id: str, username: str, progress: dict = None):
    """Asenduse commit'i järgsed sammud — idempotentsed, sest katkestuse järel kordab
    neid `replace_recovery.recover` (ADR 0089 p 3). Tagastab `work_sets_skipped`."""
    meta_path = os.path.join(work_dir, '_metadata.json')
    try:
        with open(meta_path, 'r', encoding='utf-8') as f:
            work_id = (json.load(f) or {}).get('id', target_work_id)
    except (OSError, ValueError):
        work_id = target_work_id
    state_lock = _get_upload_lock(upload_id)
    with state_lock:
        fresh = _read_state(upload_id)
    if fresh:
        state = fresh
    if progress is None:
        with state_lock:
            progress = (_read_state(upload_id) or {}).get('replace_progress') or {}
    is_promote = bool(progress.get('promote'))
    # 8. Üleslaadimise metaandmed (pärast lehestiku commit'i; korratav — muutusteta
    # salvestus on no-op, ADR 0012). Järelsammus, et ka taaste neid rakendaks (PR #881).
    # Aluse vahetus EI muuda teose metaandmeid (ADR 0089 p 6).
    if not is_promote:
        _apply_replace_metadata(upload_id, state, meta_path, username)
    # 9a. Osad (ADR 0089 p 5): leheviited nulli ENNE `refresh_work_mentions`-it, mis
    # muidu jätaks samanimelised (aga teise sisuga) tüved osadesse alles.
    # KOHUSTUSLIK (PR #881): tõrge jätab märgi alles, taaste kordab sammu.
    from .upload.replace_recovery import AfterStepError
    try:
        if progress is None:
            with state_lock:
                progress = (_read_state(upload_id) or {}).get('replace_progress') or {}
        _work_parts.reset_parts_for_replace(work_dir, progress.get('old_numbers') or {}, username)
    except Exception as e:
        logger.exception(f"replace {upload_id}: osade leheviidete nullimine ebaõnnestus")
        raise AfterStepError(f"osade leheviited: {e}") from e
    # 9b. Lehehulk vahetus tervikuna (#626, ADR 0055): vanade lehtede `mentioned`-kirjed
    # ja osade lehetüved tuleb uute lehtede järgi ühtlustada. Enne Meili sünki, et
    # sünk kannaks ühtlustatud osi. Viga logitakse funktsiooni sees, ei visata.
    # Uus skaneering võib olla teisest eksemplarist ja failinimed korduvad: vana
    # päritolu ei tohi pärida (ADR 0076 p 3). Enne sünki, mis tüvede järgi remapiks.
    try:
        from . import work_exemplars as _we
        ok_origins = _we.reset_page_origins(work_dir, username)
    except Exception as e:
        logger.exception(f"replace {upload_id}: eksemplaride päritolu nullimine ebaõnnestus")
        if is_promote:
            raise AfterStepError(f"lehtede päritolu: {e}") from e
        ok_origins = True
    if is_promote:
        # Kohustuslik (ADR 0089 p 6): päritolu → vanad lehed eksemplaride alla → tunnistaja →
        # imporditud lähtepildid ära. Tõrge → märk jääb, taaste kordab (korratavad sammud).
        if not ok_origins:
            raise AfterStepError("lehtede päritolu nullimine ebaõnnestus")
        from . import promote as _promote
        try:
            _promote.finish_locked(upload_id, work_dir, progress, username)
        except Exception as e:
            logger.exception(f"replace {upload_id}: aluse vahetuse lõpetamine ebaõnnestus")
            raise AfterStepError(f"aluse vahetuse lõpetamine: {e}") from e
    from .prosopography import relations as _relations
    _relations.refresh_work_mentions(work_dir, work_id)

    # 10. Meilisearch sünk
    try:
        from .meilisearch_ops import sync_work_to_meilisearch
        ok = sync_work_to_meilisearch(slug)
        if ok:
            logger.info(f"replace {upload_id}: meilisearch sync OK ({slug})")
        else:
            logger.warning(f"replace {upload_id}: meilisearch sync ebaõnnestus ({slug})")
    except Exception as e:
        logger.warning(f"replace {upload_id}: meilisearch sync viga: {e}")

    # 11. Koristame OCR serveri (mitte kriitiline)
    remote_staging = f"{OCR_SERVER_PATH}/{state.get('remote_staging_path')}"
    try:
        if not state.get('remote_staging_path'):
            raise ValueError("remote_staging_path puudub")
        _ssh_rm_rf(upload_id, remote_staging)
        close_ssh(upload_id)
        logger.info(f"replace {upload_id}: OCR serveri kaust koristatud: {remote_staging}")
    except Exception as e:
        logger.warning(f"replace {upload_id}: OCR koristamine ebaõnnestus: {e}")

    # 12. Töökollektsioonid — sama leping nagu uue teose impordil: ei kukuta.
    work_sets_skipped = None
    valitud_kogud = None if is_promote else (state.get('meta') or {}).get('work_sets')
    if valitud_kogud:
        from .work_sets_ops import add_work_to_sets
        work_sets_skipped = add_work_to_sets(target_work_id, valitud_kogud, username or "Automaatne")
        if work_sets_skipped:
            logger.warning(f"replace {upload_id}: töökollektsioonid vahele jäetud: {work_sets_skipped}")

    # 13. Märgi upload 'imported'-ks
    with state_lock:
        s = _read_state(upload_id)
        if s:
            s['status'] = 'imported'
            s['replace_work_id'] = target_work_id
            _write_state(upload_id, s)
    return work_sets_skipped


def cancel_upload(upload_id: str) -> bool:
    """
    Tühistab upload'i: suleb SSH, koristab OCR serveri staging kausta ja
    kustutab lokaalse staging kausta.
    Tagastab True kui õnnestus.
    """
    if not _valid_upload_id(upload_id):
        return False

    upload_path = _upload_dir(upload_id)
    if not os.path.isdir(upload_path):
        return False

    # Loe state et teada remote_staging_path ja staatus
    lock = _get_upload_lock(upload_id)
    with lock:
        state = _read_state(upload_id)

    # SSH koristus OCR serveris (kui oli juba kaugemale jõutud kui 'pending')
    if state and state.get('status') not in ('pending', 'error'):
        remote_staging = f"{OCR_SERVER_PATH}/{state['remote_staging_path']}"
        remote_work = state.get('remote_work_path')
        remote_work_abs = f"{OCR_SERVER_PATH}/{remote_work}" if remote_work else ""
        try:
            # Failid kohe, kataloog hiljem reaperiga (#225): `rm -rf` lennusoleva
            # batchi alt kukutab OCR-teenuse (.txt kirjutus on veakäsitluseta).
            sftp = _sftp_open(upload_id)
            try:
                if remote_work_abs:
                    _ocr_client.cleanup_run_files(sftp, remote_work_abs)
                _ocr_client.cleanup_run_files(sftp, remote_staging)
            finally:
                try:
                    sftp.close()
                except Exception:
                    pass
            if remote_work_abs:
                ocr_reaper.schedule_reap(remote_work_abs)
            ocr_reaper.schedule_reap(remote_staging)
            logger.info(f"OCR serveri kausta failid koristatud: {remote_staging}")
        except Exception as e:
            logger.warning(f"cancel_upload kaugkoristus ebaõnnestus {upload_id}: {e}")

    close_ssh(upload_id)

    try:
        shutil.rmtree(upload_path)
        _upload_state.remove_upload_lock(upload_id)
        upload_progress.pop(upload_id, None)
        logger.info(f"Upload tühistatud: {upload_id}")
        return True
    except Exception as e:
        logger.error(f"cancel_upload {upload_id}: {e}")
        return False



# =========================================================
# TAUSTASÜNK — proaktiivne OCR-progressi uuendamine
# =========================================================
# Probleem: poll_and_sync_thumbs (state.json sünk) käivitus AINULT kui frontend
# päris /admin/upload/{id}/status, ja frontend pollis ainult parajasti avatud
# uploadi. Öösel lehe lahti jättes (taustatab/uni → setInterval throttle) ükski
# päring ei käinud → state.json jäi õhtusesse seisu → hommikul "pooleli" ka hard
# refreshi järel; alles uploadi avamine käivitas aeglase sünki. Lahendus (sama
# muster nagu re-OCR _reocr_poll_loop): daemon-thread, mis pollib perioodiliselt
# KÕIKI aktiivseid uploade, nii et state.json on alati värske ja öised tööd
# jõuavad ise 'done'-ni — kasutaja ei pea olema Upload lehel.

# Sünki vajavad ainult need staatused, mille puhul poll_and_sync_thumbs teeb
# tegelikku SFTP-tööd. Ülejäänud short-circuitivad (pending/uploading/error/
# imported/collecting_images) või on lõppseis (done) — neid pole mõtet pollida.

# Taustasünki intervall (s). Pikem kui re-OCR oma (10s), sest upload-poll laeb
# SFTP kaudu pisipilte (raskem) ja töid on tüüpiliselt vähe. Env-st ülekirjutatav.
UPLOAD_SYNC_INTERVAL = int(os.getenv("UPLOAD_SYNC_INTERVAL", "60"))
register_job("upload_sync", interval_seconds=UPLOAD_SYNC_INTERVAL, description="Aktiivsete uploadide OCR-progressi taustasünk")


def _uploads_needing_sync(states: list) -> list:
    """Tagastab aktiivsete uploadide id-d, mille OCR-progressi tuleb taustal sünkida."""
    return _upload_state.uploads_needing_sync(states)


def _upload_sync_loop():
    """Daemon-thread: pollib perioodiliselt kõiki aktiivseid uploade, et OCR-progress
    uueneks ka siis kui keegi pole Upload lehel. Iga viga (OCR-server maas vms) on
    isoleeritud per-upload — poll_and_sync_thumbs püüab oma erandid ise kinni."""
    import time
    while True:
        time.sleep(UPLOAD_SYNC_INTERVAL)
        try:
            ids = _uploads_needing_sync(list_uploads())
        except Exception as e:
            mark_error("upload_sync", e)
            logger.warning(f"upload-sync: aktiivsete uploadide lugemine ebaõnnestus: {e}")
            continue
        errors = 0
        for uid in ids:
            try:
                poll_and_sync_thumbs(uid)
            except Exception as e:
                errors += 1
                logger.warning(f"upload-sync taustapoll viga ({uid}): {e}")
        if errors:
            mark_error("upload_sync", f"{errors} uploadi poll ebaõnnestus", detail={"active_uploads": len(ids), "errors": errors})
        else:
            mark_success("upload_sync", detail={"active_uploads": len(ids)})

        # Katkestamisel alles jäetud kaugkataloogid (#225): eemalda need, kui
        # armuaeg on täis ja ükski batch ei saa enam lennus olla.
        try:
            reaped = ocr_reaper.reap_due(lambda p: _ssh_rm_rf("reaper", p))
            if reaped:
                close_ssh("reaper")
        except Exception as e:
            logger.warning(f"OCR-kataloogide reaper: {e}")


def start_upload_sync_loop():
    """Käivita upload taustasünk daemon-thread. Kutsutakse main.py lifespan'ist,
    et see jookseks AINULT API-protsessis (uvicorn server.main).

    NB: EI käivita seda import-kõrvalmõjuna. `python3 -m server.image_server`
    impordib enne `server` paketi (server/__init__.py → upload_ops), nii et
    moodulitaseme käivitus tekitaks teise, asjatu upload-sync threadi ka
    pildiserveri protsessis (topelt SFTP-poll iga 60s + state.json võistlus).

    Käivitatakse ainult kui upload-funktsionaalsus on lubatud (testides/ilma
    OCR-serverita UPLOAD_ENABLED=false → ei tekita asjatut SFTP-koormust)."""
    if not UPLOAD_ENABLED:
        return
    threading.Thread(target=_upload_sync_loop, daemon=True, name="upload-sync").start()
    logger.info(f"Upload taustasünk käivitatud (intervall {UPLOAD_SYNC_INTERVAL}s)")
