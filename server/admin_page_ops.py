"""Lehekülgede järjestuse ja halduse utiliidid (admin).

Eraldatud main.py-st parema testitavuse ja hallatavuse jaoks.
"""

import bisect
import fcntl
import os
import json
import shutil
import io
import math
import re
import unicodedata
import uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime
from PIL import Image
from .config import BASE_DIR, get_logger
from .git_ops import save_with_git, delete_page_from_git, delete_pages_from_git, commit_add_and_remove
from .keyed_locks import KeyedLocks
from .meili_doc import enumerate_page_images, page_order_key, page_order_keys, page_sequence
from .utils import atomic_write_text, find_directory_by_id, generate_nanoid
from .meilisearch_ops import sync_work_to_meilisearch
from .prosopography.relations import refresh_work_mentions
from .trash_reason import SPLIT_COMMIT_PREFIX, DELETE_COMMIT_PREFIX

logger = get_logger(__name__)

# --- Teose-tasemel lukustus (lõimedevaheline + protsessidevaheline) ---
_work_thread_locks = KeyedLocks()
_get_thread_lock = _work_thread_locks.get


@contextmanager
def work_lock(work_id, work_dir):
    """Serialiseerib sama teose mutleerivad operatsioonid.

    threading.Lock = lõimedevaheline (üks worker); fcntl.flock = protsessidevaheline
    (tuleviku gunicorn mitme workeri jaoks). Lukufail {work_dir}/.vutt-lock.
    """
    # Asendusmärk (ADR 0089 p 2): võõras mutatsioon asendatava teose peal → 409.
    from .replace_marker import check_not_replacing
    slug = os.path.basename(os.path.normpath(work_dir))
    check_not_replacing(slug)
    tlock = _get_thread_lock(work_id)
    tlock.acquire()
    try:
        lockpath = os.path.join(work_dir, '.vutt-lock')
        f = open(lockpath, 'w')
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            check_not_replacing(slug)
            yield
        finally:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            finally:
                f.close()
    finally:
        tlock.release()


def natural_sort_key(name):
    """Kanooniline loomulik-sort võti (peab JS-poolega kokku langema).

    NFC-normaliseerimine, lower-case, numbri/teksti-plokid (numbrid arvuna).
    Viigi-katkestaja: originaalnimi (stabiilne determinism nt '02' vs '2').
    Tokeniseerimine: re.split(r'(\\d+)') → numbrist algav/lõppev string annab
    tühje elemente (nt '2.jpg' → ['', '2', '.jpg']) — JS peab käituma identselt.

    NB: kasutame .lower() (mitte .casefold()), et langeda kokku JS .toLowerCase()-iga
    (casefold on agressiivsem: 'ß'→'ss', mida JS-il pole). Eksootilise Unicode korral
    (nt lõpp-sigma) võivad järjekorrad ikka erineda — backend on autoriteetne, frontend
    sort on vaid eelvaate jaoks.
    """
    norm = unicodedata.normalize('NFC', name).lower()
    tokens = re.split(r'(\d+)', norm)
    key = []
    for i, tok in enumerate(tokens):
        if i % 2 == 1:           # paaritu indeks = numbriplokk
            key.append((1, int(tok), ''))
        else:                    # paaris indeks = tekst (sh tühjad)
            key.append((0, 0, tok))
    return (key, name)           # viigi-katkestaja: originaalnimi


def _validate_base_names(base_names):
    """Valideerib ja de-dupe'b base_names'id. Viskab ValueError vigase sisendi korral.

    Path-traversal kaitse: keela tee-eraldajad, '..' ja null-byte. TÕELINE kaitse on
    op-tasemel täpne kuuluvus get_sorted_images() hulgas — see on vaid esimene filter.

    Tõstetud main.py-st Faas 0 refaktoreiringus; loomulik kodu siin (admin lehe
    operatsioonide juures). main.py jätab backward-compat re-eksporti.
    """
    if not base_names or not isinstance(base_names, list):
        raise ValueError("base_names puudub või pole list")
    seen = set()
    out = []
    for b in base_names:
        if not isinstance(b, str) or not b:
            raise ValueError("vigane base_name")
        if '/' in b or '\\' in b or '..' in b or '\x00' in b:
            raise ValueError("lubamatu märk base_name'is")
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


# Piltide maksimaalne dimensioon (px) — kaitse pilllipommide vastu
MAX_DIMENSION = 10000


def detect_and_convert_image(content: bytes, filename: str = "") -> tuple:
    """Tuvastab pildi tüübi magic-byte'idega ja tagastab JPEG-baidid.

    JPG → tagastab sisu muutmata. PNG → teisendab JPEG-iks; läbipaistvus
    lamendatakse VALGELE taustale (mitte must, nagu convert('RGB') üksi annaks).
    Tagastab (bytes, '.jpg'). Viskab ValueError toetamata formaadi või liiga
    suure pildi korral.
    """
    if content[:3] == b'\xff\xd8\xff':
        kind = 'jpg'
    elif content[:8] == b'\x89PNG\r\n\x1a\n':
        kind = 'png'
    elif content[:4] == b'%PDF':
        raise ValueError(f"PDF pole toetatud (kasuta JPG/PNG): {filename}")
    else:
        raise ValueError(f"Toetamata formaat (lubatud JPG/PNG): {filename}")

    # Mõõtmete kontroll (.size loeb päisest, ei dekodeeri kogu pilti)
    with Image.open(io.BytesIO(content)) as probe:
        w, h = probe.size
        if w > MAX_DIMENSION or h > MAX_DIMENSION:
            raise ValueError(
                f"Pilt liiga suur ({w}x{h}px, max {MAX_DIMENSION}px): {filename}"
            )

    if kind == 'jpg':
        return content, '.jpg'

    # PNG → JPG, läbipaistvus valgele taustale
    with Image.open(io.BytesIO(content)) as img:
        if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
            alpha = img.convert('RGBA')
            background = Image.new('RGBA', alpha.size, (255, 255, 255, 255))
            flat = Image.alpha_composite(background, alpha).convert('RGB')
        else:
            flat = img.convert('RGB')
        buf = io.BytesIO()
        flat.save(buf, format='JPEG', quality=95)
    return buf.getvalue(), '.jpg'


def get_page_sequence(json_path: str) -> float:
    """Loeb sequence välja .json failist. Tagastab float('inf') kui puudub."""
    s = page_sequence(json_path)
    return float('inf') if s is None else s


def get_sorted_images(dir_path: str) -> list[str]:
    """Lehejärjekord — sama reegel mis indekseerijal (`meili_doc.enumerate_page_images`, N19-07)."""
    return enumerate_page_images(dir_path)


class PageSequenceError(Exception):
    """Lehe järjestusnumbrit ei saanud kirjutada; ühtki faili ei muudetud."""


def _sequence_writes(targets):
    """[(json_path, seq)] → [(json_path, uus_sisu)] muutunud lehtede kohta.

    Loeb KÕIK failid enne esimest kirjutust: loetamatu JSON katkestab enne
    muutmist (`PageSequenceError`), mitte poole tee peal. Kutsuja hoiab nende
    lehtede `page_lock`-i lugemisest kirjutuseni.
    """
    writes = []
    for json_path, seq in targets:
        if os.path.exists(json_path):
            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    d = json.load(f)
            except (OSError, ValueError) as e:
                raise PageSequenceError(f"{os.path.basename(json_path)}: {e}") from e
            if not isinstance(d, dict):
                raise PageSequenceError(f"{os.path.basename(json_path)}: ei ole objekt")
            holder = d['meta_content'] if isinstance(d.get('meta_content'), dict) else d
            if holder.get('sequence') == seq:
                continue
            holder['sequence'] = seq
        else:
            # Puuduv JSON → minimaalne (nagu varem), et järjekord kehtiks.
            d = {'sequence': seq, 'status': 'Toores'}
        writes.append((json_path, json.dumps(d, indent=2, ensure_ascii=False)))
    return writes


def write_page_sequences(dir_path: str, seq_by_image, username: str, message: str) -> int:
    """ÜKS tee lehtede `sequence` kirjutamiseks (D11-05, #920).

    `seq_by_image`: [(pildifail, seq)]. Kõigi lehtede `page_lock` on käes lugemisest
    commitini (samaaegne kommentaar/`/save` ei kao), kõik loetakse enne esimest
    kirjutust ja kirjutus on ÜKS native commit tagasipöördega — osalist
    ümbernummerdust ei jää. Kutsuja hoiab `work_lock`-i. Tagastab muudetud lehtede arvu.
    """
    from .page_locks import pages_locked
    targets = [(os.path.join(dir_path, os.path.splitext(img)[0] + '.json'), seq)
               for img, seq in seq_by_image]
    with pages_locked([jp for jp, _ in targets]):
        writes = _sequence_writes(targets)
        if not writes:
            return 0
        (first_path, first_content), *rest = writes
        res = save_with_git(first_path, first_content, username, message=message,
                            additional_files=rest, rollback_on_error=True)
        if not res.get("success"):
            raise PageSequenceError(f"Git commit ebaõnnestus: {res.get('error')}")
    return len(writes)


def reorder_pages(dir_path: str, new_order: list, username: str) -> dict:
    """Muudab lehekülgede järjekorda: omistab sequence väärtused new_order järgi.

    Args:
        dir_path: Teose kausta absoluutne tee
        new_order: Failinimede nimekiri soovitud järjekorras
        username: Kasutajanimi git commit'i jaoks

    Returns:
        {"status": "success"} või {"error": "..."}
    """
    folder_name = os.path.basename(dir_path)
    with work_lock(folder_name, dir_path):
        return _reorder_pages_unlocked(dir_path, new_order, username, folder_name)


def _reorder_pages_unlocked(dir_path: str, new_order: list, username: str, folder_name: str) -> dict:
    current_images = [
        f for f in os.listdir(dir_path)
        if f.lower().endswith(('.jpg', '.jpeg', '.png')) and not f.startswith('_thumb_')
    ]

    # Valideeri: samad failid, sama arv
    if set(new_order) != set(current_images):
        return {"error": "Järjekorra nimekiri ei klapi teose failidega"}
    if len(new_order) != len(current_images):
        return {"error": "Järjekorra pikkus ei klapi"}

    try:
        write_page_sequences(
            dir_path, [(img, (i + 1) * 100) for i, img in enumerate(new_order)], username,
            f"Muuda lehekülgede järjekorda: {folder_name} [{username}]")
    except PageSequenceError as e:
        logger.error(f"Järjekorra muutmine ebaõnnestus ({folder_name}): {e}")
        return {"error": f"Järjekorra muutmine ebaõnnestus: {e}"}
    logger.info(f"Lehekülgede järjekord muudetud: {folder_name} ({len(new_order)} lehte)")
    return {"status": "success"}


def rebalance_sequences(dir_path: str, username: str = "Automaatne"):
    """Nummerdab kõigi lehtede sequence väärtused ümber sammuga 100 (commitib)."""
    images = get_sorted_images(dir_path)
    write_page_sequences(
        dir_path, [(img, (i + 1) * 100) for i, img in enumerate(images)], username,
        f"Tasakaalusta lehtede järjestus: {os.path.basename(dir_path)} [{username}]")


def split_text_at_pb(text: str) -> tuple:
    """Lõikab teksti esimese <pb/> tägi juures.
    Kui <pb/> puudub, tagastab mõlemale sama teksti.
    """
    if '<pb/>' in text:
        idx = text.index('<pb/>')
        return text[:idx].strip(), text[idx + 5:].strip()
    return text, text


def _right_half_sequence(path: str, images: list, page_num: int, orig_seq: int) -> int:
    """Parema poole jadanumber: +50, aga ALATI enne järgmist lehte.

    Pime +50 põrkas kokku, kui järgmise lehe jada oli ≤ 50 võrra suurem
    (nt varem poolitatud lehe paremast poolest järgmine) — kaks lehte sama
    jadaga ja järjekord sõltus failinimest. Pakk-poolitus (#431) teeb selle
    tavaliseks. Vahe < 2 korral jääb vana käitumine (ümbernummerdust ei tee).
    """
    right = orig_seq + 50
    if page_num < len(images):
        nxt = get_page_sequence(os.path.join(path, os.path.splitext(images[page_num])[0] + '.json'))
        if nxt != float('inf') and int(nxt) <= right and int(nxt) - orig_seq >= 2:
            right = orig_seq + (int(nxt) - orig_seq) // 2
    return right


def _split_page_locked(path: str, work_id: str, page_num: int, split_x: float,
                       username: str, images: list) -> tuple:
    """Poolituse tuum: eeldab, et work_lock on KUTSUJA käes ja split_x kontrollitud.

    Ei sünki Meilit — seda teeb kutsuja üks kord (pakk-rakendus teeks muidu
    iga lehe peale täisteose sünki). Tagastab (vasak, parem) failinime.
    """
    folder_name = os.path.basename(path)
    orig_filename = images[page_num - 1]
    orig_base = os.path.splitext(orig_filename)[0]
    orig_img_path = os.path.join(path, orig_filename)
    orig_txt_path = os.path.join(path, orig_base + '.txt')
    orig_json_path = os.path.join(path, orig_base + '.json')

    # Loe originaali sequence
    orig_seq = get_page_sequence(orig_json_path)
    if orig_seq == float('inf'):
        orig_seq = page_num * 100
    orig_seq = int(orig_seq)

    # Loe originaali metaandmed (staatus jne)
    orig_meta = {'status': 'Toores'}
    if os.path.exists(orig_json_path):
        try:
            with open(orig_json_path, 'r', encoding='utf-8') as f:
                orig_meta = json.load(f)
        except (OSError, ValueError) as e:
            # Vaikeväärtusega jätkamine jätaks kommentaarid mõlemalt poolelt välja (D22-05).
            raise ValueError(f"Lehe andmefail on loetamatu, poolitust ei tehtud: {e}") from e

    # Loe ja lõika tekst <pb/> juures
    orig_txt = ''
    if os.path.exists(orig_txt_path):
        with open(orig_txt_path, 'r', encoding='utf-8') as f:
            orig_txt = f.read()
    left_txt, right_txt = split_text_at_pb(orig_txt)

    # Lõika pilt Pillowiga
    try:
        from PIL import Image as PILImage, ImageOps
        with PILImage.open(orig_img_path) as raw:
            img = ImageOps.exif_transpose(raw)  # rakenda EXIF orientatsioon pikslitele
            width, height = img.size
            split_pixel = max(1, int(width * split_x))

            left_crop = img.crop((0, 0, split_pixel, height)).copy()
            right_crop = img.crop((split_pixel, 0, width, height)).copy()
    except ImportError:
        raise RuntimeError("Pillow pole paigaldatud")

    # Genereeri unikaalsed failinimed
    def _unique_name():
        nid = generate_nanoid()
        name = f"{folder_name}-{work_id}-{nid}.jpg"
        while os.path.exists(os.path.join(path, name)):
            nid = generate_nanoid()
            name = f"{folder_name}-{work_id}-{nid}.jpg"
        return name

    left_filename = _unique_name()
    right_filename = _unique_name()
    left_base = os.path.splitext(left_filename)[0]
    right_base = os.path.splitext(right_filename)[0]

    # Salvesta pildifailid kettale (ei ole git-tracked)
    left_img_path = os.path.join(path, left_filename)
    right_img_path = os.path.join(path, right_filename)
    left_crop.save(left_img_path, "JPEG", quality=95)
    right_crop.save(right_img_path, "JPEG", quality=95)
    os.chmod(left_img_path, 0o644)
    os.chmod(right_img_path, 0o644)

    # Koosta .json andmed mõlemale
    left_meta = {**orig_meta, 'sequence': orig_seq}
    right_meta = {**orig_meta, 'sequence': _right_half_sequence(path, images, page_num, orig_seq)}

    left_txt_path = os.path.join(path, left_base + '.txt')
    left_json_path = os.path.join(path, left_base + '.json')
    right_txt_path = os.path.join(path, right_base + '.txt')
    right_json_path = os.path.join(path, right_base + '.json')

    # Kirjuta tekstifailid ja JSON-id kettale enne git commiti
    for fpath, content in [
        (left_txt_path, left_txt),
        (left_json_path, json.dumps(left_meta, indent=2, ensure_ascii=False)),
        (right_txt_path, right_txt),
        (right_json_path, json.dumps(right_meta, indent=2, ensure_ascii=False)),
    ]:
        atomic_write_text(fpath, content)

    # Populeeri MÕLEMA poole ._originals poolituseelse topeltlehega, et
    # "Taasta originaal" tooks kummalt poolelt terve topeltlehe tagasi.
    # Eelista originaali enda ._originals-it (pristine enne kõike) kui olemas.
    orig_dir = os.path.join(BASE_DIR, '._originals', work_id)
    os.makedirs(orig_dir, exist_ok=True)
    existing_orig = os.path.join(orig_dir, orig_filename)
    src_original = existing_orig if os.path.exists(existing_orig) else orig_img_path
    created_originals = []
    for half in (left_filename, right_filename):
        dest = os.path.join(orig_dir, half)
        if not os.path.exists(dest):
            shutil.copy2(src_original, dest)
            created_originals.append(dest)

    # Liiguta originaali .jpg prügikasti (ei ole git-tracked)
    trash_dir = os.path.join(BASE_DIR, '._trash', work_id, 'pages')
    os.makedirs(trash_dir, exist_ok=True)
    trashed_img = os.path.join(trash_dir, orig_filename)
    moved_orig = os.path.exists(orig_img_path)
    if moved_orig:
        shutil.move(orig_img_path, trashed_img)

    # ÜKS native commit: lisa pooled + eemalda originaali .txt/.json (#431).
    # Varem kaks commitit, teine GitPythoni kaudu (~2 s) ja ilma git-lukuta.
    # Sõnum algab SPLIT_COMMIT_PREFIX-iga — prügikasti liigitus loeb seda.
    try:
        commit_add_and_remove(
            [
                (left_txt_path, left_txt),
                (left_json_path, json.dumps(left_meta, indent=2, ensure_ascii=False)),
                (right_txt_path, right_txt),
                (right_json_path, json.dumps(right_meta, indent=2, ensure_ascii=False)),
            ],
            [orig_txt_path, orig_json_path],
            f"{SPLIT_COMMIT_PREFIX} {page_num} ({folder_name}): pooled lisatud, originaal eemaldatud [{work_id}]",
            username,
        )
    except Exception:
        # commit_add_and_remove taastab ainult git-teed (originaali .txt/.json).
        # Pooled jääksid muidu jälgimata lehtedena kausta ja originaali pilt
        # prügikasti — leht oleks kettal poolitatud, gitis mitte (sy2y27, 2026-10-12).
        _rollback_split(
            [left_img_path, left_txt_path, left_json_path,
             right_img_path, right_txt_path, right_json_path, *created_originals],
            trashed_img if moved_orig else None, orig_img_path,
        )
        raise

    return left_filename, right_filename


def _rollback_split(created_paths, trashed_img, orig_img_path):
    """Poolituse tagasivõtt: kustuta loodud failid, too originaali pilt tagasi.

    Iga samm eraldi — üks tõrge ei tohi ülejäänud koristust ära jätta.
    """
    for p in created_paths:
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError as e:
            logger.error(f"SPLIT rollback: ei saanud kustutada {p}: {e}")
    if trashed_img:
        try:
            shutil.move(trashed_img, orig_img_path)
        except OSError as e:
            logger.error(f"SPLIT rollback: originaali pilt jäi prügikasti {trashed_img}: {e}")


def split_page(work_id: str, page_num: int, split_x: float, username: str) -> dict:
    """Lõikab topeltlehekülje kaheks vertikaalse lõikejoone alusel.

    Args:
        work_id: Teose ID
        page_num: Lehekülje number (1-indekseeritud)
        split_x: Lõikejoone asukoht (0.0–1.0), nt 0.47 = 47% laiusest
        username: Admin kasutajanimi git commitile

    Returns:
        {"success": True, "new_page_count": int} või {"found": False}

    Raises:
        ValueError: kui split_x on väljaspool [0.05, 0.95]
    """
    if not (0.05 <= split_x <= 0.95):
        raise ValueError(f"split_x peab olema vahemikus [0.05, 0.95], sain {split_x}")

    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}

    folder_name = os.path.basename(path)
    with work_lock(folder_name, path):
        images = get_sorted_images(path)
        if page_num < 1 or page_num > len(images):
            return {"found": False}

        orig_stem = os.path.splitext(images[page_num - 1])[0]
        halves = _split_page_locked(path, work_id, page_num, split_x, username, images)

        # Meilisearch sync
        sync_work_to_meilisearch(folder_name)
        # Poolitus nihutab järgmiste lehtede numbreid (#420); osades asendub algne
        # tüvi mõlema poolega (#464).
        renamed = {orig_stem: [os.path.splitext(h)[0] for h in halves]} if halves else None
        sync = refresh_work_mentions(path, work_id, renamed=renamed) or {}

        new_page_count = len(get_sorted_images(path))
        # Poolitus EI jaota pildipaare pooltele — algse tüve paar eemaldatakse (ADR 0079 p 3).
        return {"success": True, "new_page_count": new_page_count,
                "pairs_removed": sync.get("pairs_removed", 0)}


# Teisenduse geomeetria elab puhtas moodulis, mida kasutab ka upload'i
# prepress (#431). Nimed jäävad siia re-eksporditud — testid ja vanad
# kutsujad impordivad neid admin_page_ops-ist.
from .image_transform import (  # noqa: E402,F401
    ANGLE_EPS, MIN_CROP_PX, QUAD_MIN_EDGE, QUAD_MIN_OUT_PX, dist,
    validate_quad as _validate_quad, compute_crop_box as _compute_crop_box,
    apply_transform, apply_adjust, normalize_adjust, rgb_or_gray,
)


def _transform_locked(path: str, work_id: str, filename: str, angle: float,
                      crop, quad_pts, quad, username: str) -> dict:
    """Teisenduse tuum: eeldab, et work_lock on KUTSUJA käes ja fail olemas."""
    folder_name = os.path.basename(path)
    img_path = os.path.join(path, filename)
    ext_l = os.path.splitext(filename)[1].lower()

    # 1) Pristine originaal — ainult esimesel korral.
    # Vahesamme EI varundata (#325): iga kärbe/pööre kirjutas varem uue faili
    # ._trash/{work_id}/replaced_images/ alla, mis kasvas piiramatult, kuigi
    # taastamiseks kasutatakse ainult siinset pristine originaali.
    orig_dir = os.path.join(BASE_DIR, '._originals', work_id)
    os.makedirs(orig_dir, exist_ok=True)
    orig_backup = os.path.join(orig_dir, filename)
    if not os.path.exists(orig_backup):
        shutil.copy2(img_path, orig_backup)  # enne exif_transpose'i → 100% muutumatu

    # 2) Teisendus Pillow'ga
    from PIL import Image as PILImage, ImageOps
    with PILImage.open(img_path) as raw:
        img = ImageOps.exif_transpose(raw)
        is_jpeg = ext_l in ('.jpg', '.jpeg')
        if is_jpeg and img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGB')
        img = apply_transform(img, angle=angle, crop=crop, quad_pts=quad_pts)
        out_w, out_h = img.size

        # 3) Salvesta tmp-faili SAMAS kaustas (EXDEV kaitse), siis atomaarne replace
        tmp_path = img_path + '.tmp'
        if is_jpeg:
            img.save(tmp_path, "JPEG", quality=95)
        else:
            img.save(tmp_path, "PNG")
    os.replace(tmp_path, img_path)
    os.chmod(img_path, 0o644)

    # 4) Regenereeri thumbnail — vea korral ei rollback'i
    thumbnail_warning = False
    try:
        from .image_server import generate_thumbnail, invalidate_cover
        thumbs_dir = os.path.join(path, '_thumbs')
        os.makedirs(thumbs_dir, exist_ok=True)
        thumb_path = os.path.join(thumbs_dir, f"_thumb_{filename}")
        if os.path.exists(thumb_path):
            os.remove(thumb_path)
        generate_thumbnail(img_path, thumb_path)
        invalidate_cover(path, filename)  # dashboardi kaas on eraldi variant (#178)
    except Exception as e:
        logger.error(f"TRANSFORM: thumbnaili regen ebaõnnestus {filename}: {e}")
        thumbnail_warning = True

    # 5) Logi (struktureeritud). NB: Meilit EI sünki — failinimi/tekst/sequence ei muutu.
    log_path = os.path.join(BASE_DIR, 'transform_image.log')
    with open(log_path, 'a', encoding='utf-8') as lf:
        lf.write(
            f"{datetime.now().isoformat()} | {username} | {work_id} | {filename} | "
            f"angle={angle} crop={crop} quad={quad} | -> {out_w}x{out_h}\n"
        )

    logger.info(f"TRANSFORM: {folder_name}/{filename} ({username})")
    return {
        "success": True, "changed": True, "filename": filename,
        "size": [out_w, out_h], "thumbnail_warning": thumbnail_warning,
    }


def transform_page_image(work_id, filename, angle=0.0, crop=None, quad=None, username="admin"):
    """Pöörab, kärbib ja/või sirgestab lehepilti kohapeal (failinimi/tekst/JSON/sequence säilivad).

    Varundab ENNE ülekirjutust esmase pristine originaali (._originals), kasutab
    atomaarset os.replace'i. Vahesamme ei varundata — vt #325.
    Tagastab no-op / changed / found:False sõnastiku; raise ValueError vigaste parameetrite korral.
    """
    angle = float(angle)

    if quad is not None and crop is not None:
        raise ValueError("quad ja crop ei saa olla korraga")
    quad_pts = _validate_quad(quad) if quad is not None else None

    # No-op kaitse (float-tolerantsiga)
    if abs(angle) < ANGLE_EPS and crop is None and quad is None:
        return {"success": True, "changed": False, "reason": "no_transform"}

    # Path-traversal kaitse
    if os.path.basename(filename) != filename or "/" in filename or "\\" in filename:
        raise ValueError("vigane failinimi")

    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}

    folder_name = os.path.basename(path)
    with work_lock(folder_name, path):
        if filename not in get_sorted_images(path):
            return {"found": False}

        return _transform_locked(path, work_id, filename, angle, crop, quad_pts, quad, username)


MAX_PAGE_OPS = 500           # pakk-rakenduse lagi (üks päring, üks lukk)
VALID_PAGE_ROTATIONS = (0, 90, 180, 270)


def _normalize_page_ops(ops) -> list:
    """Valideerib pakk-toimingute nimekirja ENNE ühegi faili puudutamist.

    Kirje: {"filename": str, "rotate": 0|90|180|270, "adjust": {angle, crop|quad}|None,
    "split_x": float|None}. `adjust` on pööratud lehe raamis (ADR 0049, 0061).
    Tühi kirje (pööre 0, adjust puudub, poolitust ei ole) visatakse vaikselt ära.
    """
    if not isinstance(ops, list):
        raise ValueError("ops peab olema list")
    if len(ops) > MAX_PAGE_OPS:
        raise ValueError(f"Korraga kuni {MAX_PAGE_OPS} lehte")
    clean, seen = [], set()
    for op in ops:
        if not isinstance(op, dict):
            raise ValueError("Vigane toiming")
        fn = op.get("filename")
        if not isinstance(fn, str) or os.path.basename(fn) != fn or "/" in fn or "\\" in fn:
            raise ValueError("vigane failinimi")
        if fn in seen:
            raise ValueError(f"Leht kordub: {fn}")
        seen.add(fn)
        rotate = _normalize_rotate(op.get("rotate", 0))
        adjust = normalize_adjust(op.get("adjust"))
        split_x = op.get("split_x")
        if split_x is not None:
            split_x = float(split_x)
            if not (0.05 <= split_x <= 0.95):
                raise ValueError(f"split_x peab olema vahemikus [0.05, 0.95], sain {split_x}")
        if rotate == 0 and adjust is None and split_x is None:
            continue
        clean.append({"filename": fn, "rotate": rotate, "adjust": adjust, "split_x": split_x})
    return clean


def _normalize_rotate(rotate) -> int:
    rotate = rotate or 0
    if isinstance(rotate, bool) or not isinstance(rotate, int) or rotate % 360 not in VALID_PAGE_ROTATIONS:
        raise ValueError("Pööre peab olema 90° kordne")
    return rotate % 360


def precheck_page_ops(work_id: str, ops) -> dict:
    """Kiire kontroll ENNE taustatöö käivitamist: vigane sisend või puuduv leht
    → ValueError (endpoint annab 400 kohe). Lõplik kontroll kordub
    `apply_page_ops`-is luku all — vahepeal võib leht kaduda.
    Tagastab {"found": False} või {"total": n}.
    """
    clean = _normalize_page_ops(ops)
    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}
    images = set(get_sorted_images(path))
    missing = [op["filename"] for op in clean if op["filename"] not in images]
    if missing:
        raise ValueError("Lehti ei leitud (leht muutus vahepeal): " + ", ".join(missing))
    return {"total": len(clean)}


class PageOpsPartialError(RuntimeError):
    """Pakk katkes keset tööd. `applied` = täielikult tehtud lehed, `transformed`
    = leht, mille pööre/kärbe jõudis kettale, aga poolitus mitte. Klient
    eemaldab need plaanist ja ülejäänud märgistus jääb kordamiseks alles."""

    def __init__(self, message: str, applied: list, transformed: list):
        super().__init__(message)
        self.applied = applied
        self.transformed = transformed


def apply_page_ops(work_id: str, ops, username: str, progress=None) -> dict:
    """Rakendab teose halduse ootel pöörded, kärped ja poolitused ÜHE luku all
    (#431, ADR 0050, ADR 0061).

    Järjekord lehe sees on sama mis upload'is: pööre → adjust → poolitus (joon
    on kohandatud lehe laiuses). Pööre ja adjust on ÜKS teisendus ja üks
    JPEG-kodeering: 90° kordne pööre `expand`-iga annab telgjoondatud
    ristküliku, seega pööre(r) + pööre(a) = pööre(r + a) samas raamis. Lehed töödeldakse lehejärjekorras; poolitus
    kasutab iga kord VÄRSKET lehenumbrit, sest eelmised poolitused nihutavad
    numbreid. Iga poolitus teeb oma git-commitid (prügikasti rühmitus loeb
    SPLIT_COMMIT_PREFIX-it), Meili sünk on üks kord lõpus.

    Puuduv leht (vahepeal kustutatud/poolitatud) → ValueError ENNE muutmist.
    Viga keset pakki → PageOpsPartialError (RuntimeError), mille sõnum ütleb,
    mitu lehte jõuti teha, ja mis kannab tehtud lehtede failinimesid;
    Meili sünkitakse ka siis, et indeks vastaks kettale.

    `progress(tehtud, kokku)` kutsutakse iga lehe järel (taustatöö olek, #431).
    """
    clean = _normalize_page_ops(ops)
    if not clean:
        return {"success": True, "rotated": 0, "adjusted": 0, "split": 0, "changed": False}

    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}

    folder_name = os.path.basename(path)
    rotated = adjusted = split = pairs_removed = 0
    with work_lock(folder_name, path):
        # Lehejärjekord mälus (N19-12): sama võti mis `get_sorted_images`-il. Poolitus
        # vahetab ühe lehe kaheks — varem luges iga poolitus kõigi lehtede JSON-id uuesti
        # (O(N²) pika teose „Poolita kõik" peal). Pooled sisestatakse oma jada järgi,
        # mitte originaali kohale: vahe < 2 korral jääb parem pool järgmise lehe taha.
        keys = page_order_keys(path)
        images = [f for _, f in keys]
        missing = [op["filename"] for op in clean if op["filename"] not in images]
        if missing:
            raise ValueError("Lehti ei leitud (leht muutus vahepeal): " + ", ".join(missing))
        order = {fn: i for i, fn in enumerate(images)}
        clean.sort(key=lambda op: order[op["filename"]])

        if progress:
            progress(0, len(clean))
        renamed: dict = {}   # osade sünk (#464): {algne_tüvi: [vasak, parem]}
        applied: list = []   # täielikult tehtud lehed (kliendile: mis plaanist maha)
        transformed = None   # leht, mille pööre/kärbe tehti, aga poolitus kukkus
        try:
            for op in clean:
                fn = op["filename"]
                adj = op["adjust"]
                transformed = None
                if op["rotate"] or adj:
                    quad = adj["quad"] if adj else None
                    _transform_locked(path, work_id, fn,
                                      float(op["rotate"]) + (adj["angle"] if adj else 0.0),
                                      adj["crop"] if adj else None,
                                      [tuple(p) for p in quad] if quad else None,
                                      quad, username)
                    rotated += 1 if op["rotate"] else 0
                    adjusted += 1 if adj else 0
                    transformed = fn
                if op["split_x"] is not None:
                    idx = images.index(fn)
                    halves = _split_page_locked(path, work_id, idx + 1,
                                                op["split_x"], username, images)
                    if halves:
                        renamed[os.path.splitext(fn)[0]] = [os.path.splitext(h)[0] for h in halves]
                        del keys[idx]
                        for half in halves:
                            bisect.insort(keys, page_order_key(path, half))
                        images = [f for _, f in keys]
                    split += 1
                applied.append(fn)
                transformed = None
                if progress:
                    progress(clean.index(op) + 1, len(clean))
        except Exception as e:
            logger.error(f"PAGE-OPS {folder_name}: katkes pärast {rotated} pööret / "
                         f"{adjusted} kärbet / {split} poolitust: {e}")
            raise PageOpsPartialError(
                f"Katkes: tehtud {rotated} pööret, {adjusted} kärbet ja {split} poolitust "
                f"{len(clean)} lehest. Viga: {e}",
                applied, [transformed] if transformed else [],
            )
        finally:
            if split:
                sync_work_to_meilisearch(folder_name)
                pairs_removed = (refresh_work_mentions(path, work_id, renamed=renamed) or {}).get("pairs_removed", 0)

        new_page_count = len(get_sorted_images(path))
    logger.info(f"PAGE-OPS {folder_name}: {rotated} pööret, {adjusted} kärbet, "
                f"{split} poolitust ({username})")
    return {"success": True, "changed": True, "rotated": rotated, "adjusted": adjusted,
            "split": split, "new_page_count": new_page_count, "pairs_removed": pairs_removed}


PREVIEW_VIEW_MAX = 1600     # redaktori eelvaate pikem külg (px)


def render_page_preview(work_id: str, filename: str, rotate=0, adjust=None,
                        size: str = "thumb"):
    """Ootel pöörde + kärpe eelvaade JPEG-baitidena (ADR 0061). Kettal midagi ei muutu.

    Sama põhimõte nagu upload'i `adjusted_preview_path`-il: teisendus on
    RENDERDUSPARAMEETER, brauser saab valmis pildi ja poolitusjoon asetub
    kohandatud pildi laiuse järgi, täpselt nagu `apply_page_ops` lõikab.
    Koordinaadid on 0..1, seega pisipildist (`thumb`) ja täispildist (`view`)
    tuleb sama lõige. Vahemälu ei ole: pisipilt on väike, `view` on üks leht.
    Tagastab baidid või None (teost/lehte ei leitud); vigane sisend → ValueError.
    """
    if os.path.basename(filename) != filename or "/" in filename or "\\" in filename:
        raise ValueError("vigane failinimi")
    if size not in ("thumb", "view"):
        raise ValueError("size peab olema thumb või view")
    rotate = _normalize_rotate(rotate)
    adjust = normalize_adjust(adjust)
    path = find_directory_by_id(work_id)
    if not path or filename not in get_sorted_images(path):
        return None
    src = os.path.join(path, filename)
    thumb = os.path.join(path, '_thumbs', f"_thumb_{filename}")
    if size == "thumb" and os.path.isfile(thumb):
        src = thumb

    import io
    from PIL import Image as PILImage, ImageOps
    with PILImage.open(src) as raw:
        if src != thumb:
            # draft: suure JPEG-i dekodeerimine kohe vähendatult (kiire)
            raw.draft('RGB', (PREVIEW_VIEW_MAX, PREVIEW_VIEW_MAX))
        img = rgb_or_gray(ImageOps.exif_transpose(raw))
        img.thumbnail((PREVIEW_VIEW_MAX, PREVIEW_VIEW_MAX))
        if rotate:
            img = img.rotate(-rotate, expand=True)
        img = apply_adjust(img, adjust)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def clear_original_backup(work_id, filename):
    """Kustutab pristine originaali (._originals) — kutsub replace-image, sest asendatud
    pilt on lehe uus algolek (vt spec: replace-image ↔ originals loogikaauk)."""
    if os.path.basename(filename) != filename or "/" in filename or "\\" in filename:
        return
    orig_backup = os.path.join(BASE_DIR, '._originals', work_id, filename)
    if os.path.exists(orig_backup):
        os.remove(orig_backup)


def restore_original_page_image(work_id, filename, username="admin"):
    """Taastab lehe ._originals pristine pildi praeguse faili kohale (ainult .jpg).

    Tekst/JSON/sequence/failinimi muutumatud. ._originals JÄÄB alles → korduvalt
    taastatav. Tagastab no_original kui originaali pole; found:False tundmatu töö korral.
    """
    # Path-traversal kaitse
    if os.path.basename(filename) != filename or "/" in filename or "\\" in filename:
        raise ValueError("vigane failinimi")

    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}

    orig_backup = os.path.join(BASE_DIR, '._originals', work_id, filename)
    if not os.path.exists(orig_backup):
        return {"success": True, "restored": False, "reason": "no_original"}

    folder_name = os.path.basename(path)
    with work_lock(folder_name, path):
        img_path = os.path.join(path, filename)
        if filename not in get_sorted_images(path):
            return {"found": False}

        # 1) Kopeeri originaal tmp → atomaarne replace (._originals JÄÄB).
        # Praegust (tuletatud) pilti ei varundata (#325): ._originals on tema
        # allikas ja jääb alles, seega taastus on korduvalt korratav.
        tmp_path = img_path + '.tmp'
        # `copyfile`, MITTE `copy2`: taastatud fail peab saama UUE mtime'i. Pildiserver
        # vastab If-Modified-Since'ile 304, kui mtime <= vahemälu oma — originaali vana
        # mtime jättis kärbitud pildi brauseri vahemällu ka pärast värskendust.
        shutil.copyfile(orig_backup, tmp_path)
        os.replace(tmp_path, img_path)
        os.chmod(img_path, 0o644)

        # 2) Regenereeri thumbnail
        thumbnail_warning = False
        try:
            from .image_server import generate_thumbnail, invalidate_cover
            thumbs_dir = os.path.join(path, '_thumbs')
            os.makedirs(thumbs_dir, exist_ok=True)
            thumb_path = os.path.join(thumbs_dir, f"_thumb_{filename}")
            if os.path.exists(thumb_path):
                os.remove(thumb_path)
            generate_thumbnail(img_path, thumb_path)
            invalidate_cover(path, filename)  # dashboardi kaas on eraldi variant (#178)
        except Exception as e:
            logger.error(f"RESTORE: thumbnaili regen ebaõnnestus {filename}: {e}")
            thumbnail_warning = True

        # 3) Logi
        log_path = os.path.join(BASE_DIR, 'transform_image.log')
        with open(log_path, 'a', encoding='utf-8') as lf:
            lf.write(
                f"{datetime.now().isoformat()} | {username} | {work_id} | {filename} | "
                f"restore_original | -> restored\n"
            )

        logger.info(f"RESTORE: {folder_name}/{filename} ({username})")
        return {
            "success": True, "restored": True, "filename": filename,
            "thumbnail_warning": thumbnail_warning,
        }


def write_new_page(work_dir, staging_dir, folder_name, work_id, content, ext, seq, src_path=None):
    """Kirjutab uue lehe pildi + tühja .txt + minimaalse .json kausta staging_dir.

    `src_path` antud → pilt liigutatakse sealt (`os.replace`, sama FS), `content`
    jäetakse kõrvale; nii ei pea suuri renderdusi mällu lugema.
    Nimekollisiooni kontroll käib nii work_dir kui staging_dir suhtes. EI committi.
    """
    new_id = generate_nanoid()
    filename = f"{folder_name}-{work_id}-{new_id}{ext}"
    while os.path.exists(os.path.join(work_dir, filename)) or \
            os.path.exists(os.path.join(staging_dir, filename)):
        new_id = generate_nanoid()
        filename = f"{folder_name}-{work_id}-{new_id}{ext}"

    base = os.path.splitext(filename)[0]
    img_path = os.path.join(staging_dir, filename)
    txt_path = os.path.join(staging_dir, base + '.txt')
    json_path = os.path.join(staging_dir, base + '.json')
    page_meta = {'sequence': seq, 'status': 'Toores'}
    json_str = json.dumps(page_meta, indent=2, ensure_ascii=False)

    if src_path is not None:
        os.replace(src_path, img_path)
    else:
        with open(img_path, 'wb') as f:
            f.write(content)
    os.chmod(img_path, 0o644)
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write('')
    os.chmod(txt_path, 0o644)
    with open(json_path, 'w', encoding='utf-8') as f:
        f.write(json_str)
    os.chmod(json_path, 0o644)

    return {
        "filename": filename, "base": base,
        "img_path": img_path, "txt_path": txt_path, "json_path": json_path,
        "json_str": json_str, "page_meta": dict(page_meta),
    }


def allocate_sequences(existing_seqs: list, after_page_num: int, n: int) -> dict:
    """Jaotab n uut sequence-väärtust valitud positsioonile.

    Sisestus:
        existing_seqs: olemasolevate lehtede sequence'id sorteeritud järjekorras (M tk).
        after_page_num: -1=lõppu, 0=algusesse, 1..M=selle lehe järele.
        n: kui palju uusi lehti lisa.

    Väljund:
        {"new_seqs": [n], "renumber": None|[M]}.
        new_seqs: uute lehtede rangelt kasvavad sequence'id.
        renumber: kui pesa mahutab, None. Kui ei mahuta,
                  olemasolevate lehtede uued sequence'id ühendatud järjestuses.
    """
    m = len(existing_seqs)
    # Sisestuspunkt P = mitu olemasolevat lehte jääb ette
    p = m if after_page_num == -1 else after_page_num

    def renumber_all():
        """Ühendatud järjestus: ette p olemasolevat, siis n uut, siis ülejäänud."""
        existing_new = [(i + 1) * 100 if i < p else (i + 1 + n) * 100
                        for i in range(m)]
        new_seqs = [(p + k) * 100 for k in range(1, n + 1)]
        return {"new_seqs": new_seqs, "renumber": existing_new}

    # Lõppu või tühja teosesse
    if p >= m:
        seq_before = existing_seqs[-1] if m else 0
        return {"new_seqs": [seq_before + 100 * k for k in range(1, n + 1)],
                "renumber": None}

    # Algusesse
    if p == 0:
        seq_after = existing_seqs[0]
        gap = seq_after  # alumine piir 0 (eksklusiivne)
        if gap > n:
            return {"new_seqs": [gap * k // (n + 1) for k in range(1, n + 1)],
                    "renumber": None}
        return renumber_all()

    # Vahele
    seq_before = existing_seqs[p - 1]
    seq_after = existing_seqs[p]
    gap = seq_after - seq_before
    if gap > n:
        return {"new_seqs": [seq_before + gap * k // (n + 1) for k in range(1, n + 1)],
                "renumber": None}
    return renumber_all()


# --- Bulk-lehe lisamise limiidid ---
MAX_FILES_PER_REQUEST = 20
MAX_REQUEST_BYTES = 200 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 50 * 1024 * 1024


class AnchorMissing(ValueError):
    """Sisestuskoha ankrut (lehe failinime) ei ole enam teoses — keegi kustutas
    või poolitas selle lehe sel ajal, kui sisestatavad lehed valmisid."""

    code = "anchor_missing"


def add_pages(work_id, files, after_page_num, username, origin=None):
    """Lisab mitu pildifaili teosele valitud positsioonile (nimejärgi sorteeritud).

    files: list of (filename, bytes). Tagastab dict (vt Interfaces). Viskab
    ValueError valideerimisvigade korral; found=False kui teost pole.

    See on pildi-HTTP tee VÄLISKIHT: piirid + teisendus. Teisendatud JPEG-id
    kirjutatakse teose kausta ajutisse alamkausta ja sisestus käib
    `insert_prepared_pages` kaudu (sama sisekiht mis PDF-i teel).

    Atomaarsus: üks väljakutse = ÜKS git-commit. NB: frontend tükeldab suured
    partiid (>MAX_FILES_PER_REQUEST / >MAX_REQUEST_BYTES) mitmeks päringuks — iga
    tükk on eraldi commit, seega tükkide-ülest atomaarsust EI ole (vahepealse tüki
    viga jätab varasemad tükid sisse). Vt WorkManage.tsx handleAddPage.
    """
    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}

    # --- Limiidi-kontroll ---
    if not files:
        raise ValueError("Faile pole")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise ValueError(f"Liiga palju faile (max {MAX_FILES_PER_REQUEST})")
    total = 0
    for name, content in files:
        if len(content) > MAX_SINGLE_FILE_BYTES:
            raise ValueError(f"Fail liiga suur: {name}")
        total += len(content)
    if total > MAX_REQUEST_BYTES:
        raise ValueError("Partii kogumaht liiga suur")

    # --- Valideeri + teisenda KÕIK enne kirjutamist ---
    converted = []  # (orig_name, jpeg_bytes, ext)
    for name, content in files:
        jpeg, ext = detect_and_convert_image(content, name)   # ValueError → katki
        converted.append((name, jpeg, ext))

    # --- Sorteeri nimejärgi (backend autoriteetne) ---
    converted.sort(key=lambda t: natural_sort_key(t[0]))

    prepared_dir = os.path.join(path, f".tmp-prep-{uuid.uuid4().hex[:8]}")
    os.makedirs(prepared_dir, exist_ok=True)
    try:
        prepared = []
        for i, (_name, jpeg, ext) in enumerate(converted):
            p = os.path.join(prepared_dir, f"{i:04d}{ext}")
            with open(p, "wb") as f:
                f.write(jpeg)
            prepared.append(p)
        del converted
        return insert_prepared_pages(work_id, prepared, after_page_num, username, origin=origin)
    finally:
        shutil.rmtree(prepared_dir, ignore_errors=True)


def insert_prepared_pages(work_id, jpeg_paths, after, username, origin=None):
    """Sisestab kettal olevad valmis pildid teosele ühe git-commit'iga.

    jpeg_paths: failiteed sisestusjärjekorras (EI sorteerita). Failid LIIGUTATAKSE
    (`os.replace`), seega peavad nad olema teose kaustaga samal failisüsteemil.
    after: int = vana `after_page_num` (-1 lõppu, 0 algusesse, 1..M lehe järele);
    str = "start" | "end" | olemasoleva pildifaili nimi, mille järele sisestada.
    Mõlemad lahendatakse `work_lock`-i all — sisestatavad lehed võivad olla
    valminud minuteid (PDF-i renderdus) ja lehtede loend vahepeal muutunud.
    Puuduv ankur → AnchorMissing, midagi ei kirjutata.

    Osalise vea korral teeb `_cleanup_bulk` täieliku tagasipööramise.

    origin: uute lehtede eksemplari päritolu (ADR 0076 p 4) — kutsuja on selle
    `work_exemplars.check_origin`-iga juba kontrollinud.
    """
    path = find_directory_by_id(work_id)
    if not path:
        return {"found": False}
    folder_name = os.path.basename(path)
    if not jpeg_paths:
        raise ValueError("Faile pole")
    n = len(jpeg_paths)

    with work_lock(folder_name, path):
        images = get_sorted_images(path)
        page_count = len(images)
        if isinstance(after, str):
            if after == "start":
                after_page_num = 0
            elif after == "end":
                after_page_num = -1
            elif after in images:
                after_page_num = images.index(after) + 1
            else:
                raise AnchorMissing(f"Lehte, mille järele sisestada, ei ole enam teoses: {after}")
        else:
            after_page_num = after
        # --- Vahemikukontroll (lukus — sequence loeb värsket olekut) ---
        if not (after_page_num == -1 or 0 <= after_page_num <= page_count):
            raise ValueError(f"Vigane positsioon: {after_page_num}")

        # --- Jaota sequence'id ---
        existing_seqs = []
        for i, im in enumerate(images):
            jp = os.path.join(path, os.path.splitext(im)[0] + '.json')
            s = get_page_sequence(jp)
            if s == float('inf'):
                existing_seqs.append((i + 1) * 100)
            else:
                existing_seqs.append(int(s))
        alloc = allocate_sequences(existing_seqs, after_page_num, n)
        new_seqs = alloc["new_seqs"]
        renumber = alloc["renumber"]

        # --- Temp-staging ---
        staging = os.path.join(path, f".tmp-bulk-{uuid.uuid4().hex[:8]}")
        os.makedirs(staging, exist_ok=True)
        written_pages = []        # write_new_page dictid (staging-teedega)
        moved_final = []          # lõppasukohta liigutatud teed (cleanup jaoks)
        json_backups = {}         # olemasoleva json_path -> originaalsisu (restore jaoks)

        # Ümbernummerdatavate lehtede lukud lugemisest commitini (D11-05): samaaegne
        # kommentaar ei tohi ümbernummerduse alla kaduda.
        from .page_locks import pages_locked
        renumber_targets = ([(os.path.join(path, os.path.splitext(im)[0] + '.json'), new_seq)
                             for im, new_seq in zip(images, renumber)]
                            if renumber is not None else [])
        page_locks_held = ExitStack()
        page_locks_held.enter_context(pages_locked([jp for jp, _ in renumber_targets]))

        try:
            # Kirjuta uued lehed staging-kausta (pilt liigutatakse, mitte ei loeta mällu)
            for src, seq in zip(jpeg_paths, new_seqs):
                ext = os.path.splitext(src)[1].lower() or ".jpg"
                page = write_new_page(path, staging, folder_name, work_id, None, ext, seq,
                                      src_path=src)
                written_pages.append(page)

            # Liiguta uued failid (img+txt+json) lõppasukohta (os.replace = atomaarne/FS)
            for page in written_pages:
                for src in (page["img_path"], page["txt_path"], page["json_path"]):
                    dst = os.path.join(path, os.path.basename(src))
                    os.replace(src, dst)
                    moved_final.append(dst)

            # Renumberdamisel: uuenda olemasolevate lehtede json sequence (säilita ülejäänu)
            # Sama lugeja kui `write_page_sequences`: kõik loetakse enne kirjutust.
            renumber_files = _sequence_writes(renumber_targets)  # (json_path, new_content)
            for jp, new_content in renumber_files:
                orig = ''
                if os.path.exists(jp):
                    with open(jp, 'r', encoding='utf-8') as f:
                        orig = f.read()
                json_backups[jp] = orig
                atomic_write_text(jp, new_content)

            # --- ÜKS git-commit ---
            # primary = esimese uue lehe .txt; additional = ülejäänud txt + kõik json
            first = written_pages[0]
            first_txt_final = os.path.join(path, first["base"] + '.txt')
            additional = []
            for page in written_pages:
                base = page["base"]
                if page is not first:
                    additional.append((os.path.join(path, base + '.txt'), ''))
                additional.append((os.path.join(path, base + '.json'), page["json_str"]))
            additional.extend(renumber_files)

            res = save_with_git(
                first_txt_final, '', username,
                message=f"Lisa {n} lehte: {folder_name} [after={after_page_num}]",
                additional_files=additional,
            )
            if not res.get("success"):
                raise RuntimeError(f"Git commit ebaõnnestus: {res.get('error')}")
        except Exception:
            _cleanup_bulk(staging, moved_final, json_backups)
            raise
        finally:
            page_locks_held.close()
            # Eemalda staging-kaust igal juhul (kui veel alles)
            if os.path.isdir(staging):
                try:
                    shutil.rmtree(staging, ignore_errors=True)
                except Exception:
                    logger.critical(f"Bulk staging cleanup ebaõnnestus: {staging}")

        # --- Meili sync (viga ei tühista juba salvestatut) ---
        meili_warning = None
        try:
            sync_work_to_meilisearch(folder_name)
        except Exception as e:
            meili_warning = str(e)
            logger.error(f"add_pages meili sync ebaõnnestus ({folder_name}): {e}")
        # Lisatud lehed nihutavad järgmiste lehtede numbreid (#420).
        refresh_work_mentions(path, work_id)
        if origin and origin != "same":
            # Pildid on juba kettal ja commititud: viga logitakse, leht jääb vaikimisi
            # päritoluga (toimetaja parandab eksemplaride vaates).
            try:
                from .work_exemplars import set_page_origin
                set_page_origin(path, [p["base"] for p in written_pages], origin, username, locked=True)
            except Exception:
                logger.exception(f"Lisatud lehtede päritolu märkimine ebaõnnestus ({folder_name})")

        inserted = [{"filename": p["filename"], "sequence": s}
                    for p, s in zip(written_pages, new_seqs)]
        return {
            "found": True,
            "new_page_count": len(get_sorted_images(path)),
            "inserted": inserted,
            "meili_warning": meili_warning,
        }


def _cleanup_bulk(staging, moved_final, json_backups):
    """Robustne cleanup: kustuta staging + lõppasukohta liigutatud uued failid,
    taasta olemasolevad .json-id. Cleanup-viga logitakse critical-ina."""
    try:
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
    except Exception:
        logger.critical(f"Bulk cleanup: staging eemaldamine ebaõnnestus: {staging}")
    for dst in moved_final:
        try:
            if os.path.exists(dst):
                os.remove(dst)
        except Exception:
            logger.critical(f"Bulk cleanup: uue faili eemaldamine ebaõnnestus: {dst}")
    for jp, orig in json_backups.items():
        try:
            atomic_write_text(jp, orig)
        except Exception:
            logger.critical(f"Bulk cleanup: json taastamine ebaõnnestus: {jp}")


def delete_pages(work_id, base_names, username):
    """Kustutab mitu lehekülge korraga (kõik-või-mitte-midagi).

    Lahendab base_names'id praeguste failide vastu; kui osa puudub → conflict,
    midagi ei kustutata. Liigutab pildid prügikasti, kutsub batch git-kustutuse
    ühe commitiga ja ühe Meilisearch-sünki. Git-tõrkel taastab pildid (rollback).
    """
    path = find_directory_by_id(work_id)
    if not path:
        return {"status": "not_found", "missing": list(base_names)}
    folder_name = os.path.basename(path)

    with work_lock(folder_name, path):
        images = get_sorted_images(path)
        # base_name → tegelik pildifaili nimi (säilitab laiendi)
        by_base = {os.path.splitext(img)[0]: img for img in images}

        missing = [b for b in base_names if b not in by_base]
        if len(missing) == len(base_names):
            return {"status": "not_found", "missing": missing}
        if missing:
            return {"status": "conflict", "missing": missing}

        trash_dir = os.path.join(BASE_DIR, '._trash', work_id, 'pages')
        os.makedirs(trash_dir, exist_ok=True)

        # Logi enne mutatsiooni (käsitsi taastamiseks kui protsess krahhib)
        logger.info(f"delete_pages: {folder_name} kustutab {base_names}")

        moved = []  # (orig_path, trash_path) rollbackiks
        for base in base_names:
            img_name = by_base[base]
            src = os.path.join(path, img_name)
            dst = os.path.join(trash_dir, img_name)
            if os.path.exists(src):
                shutil.move(src, dst)
                moved.append((src, dst))

        try:
            commit_msg = f"{DELETE_COMMIT_PREFIX} {len(base_names)} lehte: {folder_name} [{work_id}]"
            delete_pages_from_git(folder_name, base_names, commit_msg, username=username)
        except Exception:
            # Rollback: pildid prügikastist tagasi
            for src, dst in moved:
                if os.path.exists(dst):
                    shutil.move(dst, src)
            raise

        sync_work_to_meilisearch(folder_name)
        # Kustutatud lehe isiku-tägid ei tohi 'mentioned' indeksisse rippuma jääda ja
        # kustutatud leht peab osadest kaduma (#464) — refresh_work_mentions teeb mõlemat
        # ega viska (vead logitakse).
        sync = refresh_work_mentions(path, work_id) or {}
        new_page_count = len(get_sorted_images(path))
        return {"status": "success", "deleted": list(base_names), "new_page_count": new_page_count,
                "pairs_removed": sync.get("pairs_removed", 0)}
