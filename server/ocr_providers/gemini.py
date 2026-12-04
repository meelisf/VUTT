"""Google Gemini OCR-klient. OLEKUTA: sisse pildibaidid + juhis, välja tekst + usage.

Ei loe `_metadata.json`-it ega `state/`-i, ei tea `reocr_ops`-ist midagi — juhise
VALIK on kutsuja töö. Nii on klient testitav ilma failisüsteemita.

API kuju (tee, väljanimed) on TEOSTUSDETAIL. Leping on `transcribe()` signatuur ja
normaliseeritud usage-kuju — Google on API kuju vahetanud ja teeb seda uuesti.
"""
import base64
import io
import json
import re
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import requests
from PIL import Image

from ..config import (
    GEMINI_ALIGN_THINKING_LEVEL, GEMINI_API_KEY, GEMINI_MAX_INFLIGHT_REQUESTS,
    GEMINI_MAX_REQUEST_BYTES, GEMINI_MAX_RETRIES,
    GEMINI_OCR_MODEL, GEMINI_REQUEST_TIMEOUT, GEMINI_THINKING_LEVEL, GEMINI_TITLE_TIMEOUT,
    get_logger,
)
from ..ocr_prompts import strip_model_output

logger = get_logger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MAX_REQUEST_BYTES = GEMINI_MAX_REQUEST_BYTES
TARGET_MAX_PX = 4000        # sihtpildi skaleerimislagi
EXAMPLE_MAX_PX = 2000       # näited on kontekst, mitte transkribeeritav objekt
SCALED_QUALITY = 90
LOPUJUHIS = "Transkribeeri ülalolev sihtpilt. Tagasta ainult transkriptsioon."


class GeminiError(Exception):
    """Kasutajale näidatav viga. Sõnum EI TOHI sisaldada võtit ega vastuse keha."""


def _api_key() -> str:
    """Eraldi funktsioon, et testid saaksid seda patchida ilma configi laadimata."""
    if not GEMINI_API_KEY:
        raise GeminiError("Gemini API võti puudub (GEMINI_API_KEY)")
    return GEMINI_API_KEY


def _scale(image_bytes: bytes, max_px: int) -> bytes:
    """Skaleerib pildi nii, et pikem külg on kuni max_px. Alati JPEG."""
    im = Image.open(io.BytesIO(image_bytes))
    im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=SCALED_QUALITY)
    return buf.getvalue()


def _image_block(image_bytes: bytes) -> dict:
    return {"type": "image", "mime_type": "image/jpeg",
            "data": base64.b64encode(image_bytes).decode("ascii")}


def build_payload(image_bytes: bytes, instruction: str,
                  few_shot: Sequence[Tuple[bytes, str]],
                  model: str, thinking_level: str) -> dict:
    """Ehitab päringu keha. Järjekord on FIKSEERITUD (implicit caching sõltub sellest):
    juhis → näide 1 (pilt + tekst) → ... → sihtpilt → lõpujuhis.

    Näited on ÜHE user-inputi plokid, MITTE sünteetilised `model`-rolli sammud:
    stateless API nõuab, et mudeli sammud saadetaks tagasi täpselt sellisena, nagu
    need API-st tulid, ja meie `.txt` on inimese tekst, mitte Gemini varasem vastus.
    """
    blocks: List[dict] = [{"type": "text", "text": instruction}]
    for i, (naite_pilt, naite_tekst) in enumerate(few_shot, start=1):
        blocks.append({"type": "text", "text": "NÄIDE {}".format(i)})
        blocks.append(_image_block(naite_pilt))
        blocks.append({"type": "text",
                       "text": "Selle pildi korrektne transkriptsioon:\n{}\n"
                               "LÕPP NÄIDE {}".format(naite_tekst, i)})
    blocks.append({"type": "text", "text": "TRANSKRIBEERI JÄRGMINE PILT:"})
    blocks.append(_image_block(image_bytes))
    blocks.append({"type": "text", "text": LOPUJUHIS})
    return {
        "model": model,
        "store": False,                      # vaikimisi on True — vt ADR/spekk
        # `thinking_level` on `generation_config` SEES. Ülemisel tasemel annab API
        # 400 „Unknown parameter 'thinking_level'" (mõõdetud 2026-09-01).
        "generation_config": {"thinking_level": thinking_level},
        "input": blocks,
    }


def _payload_size(payload: dict) -> int:
    return len(json.dumps(payload).encode("utf-8"))


def _fit_payload(image_bytes: bytes, instruction: str,
                 few_shot: Sequence[Tuple[bytes, str]],
                 model: str, thinking_level: str) -> dict:
    """Mahutab päringu eelarvesse. Kolm astet: nagu on → näited alla → sihtpilt alla.

    Mõõdetakse VALMIS serialiseeritud payload'i, mitte pildibaitide summat: API 20 MB
    lagi katab kogu request'i (pildid + juhis + näidete tekstid + JSON overhead).
    """
    payload = build_payload(image_bytes, instruction, few_shot, model, thinking_level)
    if _payload_size(payload) <= MAX_REQUEST_BYTES:
        return payload

    if few_shot:
        few_shot = [(_scale(p, EXAMPLE_MAX_PX), t) for p, t in few_shot]
        payload = build_payload(image_bytes, instruction, few_shot, model, thinking_level)
        logger.info("Gemini: näited skaleeritud (%d px)", EXAMPLE_MAX_PX)
        if _payload_size(payload) <= MAX_REQUEST_BYTES:
            return payload

    scaled = _scale(image_bytes, TARGET_MAX_PX)
    payload = build_payload(scaled, instruction, few_shot, model, thinking_level)
    logger.info("Gemini: sihtpilt skaleeritud %d → %d baiti",
                len(image_bytes), len(scaled))
    if _payload_size(payload) <= MAX_REQUEST_BYTES:
        return payload

    raise GeminiError(
        "request_too_large: päring ei mahu {} baiti ka pärast skaleerimist".format(
            MAX_REQUEST_BYTES))


# Google'i sisufilter keeldub osast varauusaegsest materjalist (meditsiin, anatoomia,
# alkeemia, usupoleemika, kohtuprotsessid). Eristav info tuleb `error.status` väljas,
# `code` välja ei ole — mõõdetud tootmises (#292).
CONTENT_BLOCKED = "content_blocked"


def _error_status(response) -> str:
    """API veakood (`error.status`) või tühi string. Ei viska.

    Eraldi `_error_summary`-st: too koostab inimloetava kokkuvõtte LOGISSE,
    see annab masinloetava koodi OTSUSTAMISEKS. Kokkuvõttest koodi otsimine
    (`"content_blocked" in summary`) sobitaks ka API vabateksti sõnumi.
    """
    try:
        return str(((response.json() or {}).get("error") or {}).get("status") or "")
    except (ValueError, AttributeError):
        return ""


def _error_summary(response) -> str:
    """Vea kokkuvõte LOGIMISEKS ja kasutajale. Vastuse keha EI dumbita.

    200-vastus ootamatu kujuga võib sisaldada transkribeeritud teksti; veakeha
    lõikamine logisse muutub aastatega vaikselt sisulekkeks.
    """
    try:
        err = (response.json() or {}).get("error") or {}
        osad = [str(err.get(k)) for k in ("code", "status", "message") if err.get(k)]
        if osad:
            return "HTTP {}: {}".format(response.status_code, " ".join(osad))
    except (ValueError, AttributeError):
        pass
    return "HTTP {} (vastus ei ole parsitav JSON, {} baiti)".format(
        response.status_code, len(getattr(response, "text", "") or ""))


def _normalize_usage(raw: Optional[dict]) -> Dict[str, int]:
    """API usage → VUTT-i kuju. reocr_ops ei tohi API väljanimesid kunagi näha."""
    raw = raw or {}
    return {
        "input_tokens": int(raw.get("total_input_tokens") or 0),
        "output_tokens": int(raw.get("total_output_tokens") or 0),
        "thought_tokens": int(raw.get("total_thought_tokens") or 0),
        "cached_tokens": int(raw.get("total_cached_tokens") or 0),
        "total_tokens": int(raw.get("total_tokens") or 0),
    }


def _extract_text(data: dict) -> str:
    """Ekstraheerib teksti 200-vastusest.

    Vastuse kuju (mõõdetud elava API vastu 2026-09-01): ülemisel tasemel on
    `steps` (MITTE `output`), milles iga samm kannab `type`-i. Transkriptsioon on
    `type == "model_output"` sammu `content`-is. `type == "thought"` sammud
    kannavad `signature` välja — krüpteeritud mõttekäiku, mis EI TOHI kunagi
    transkripti sattuda (vt `reference_stolen_thoughts_paper`); seepärast on
    filter positiivne (ainult `model_output`), mitte välistav.

    Piir on TÄHTIS: tekstiplokk OLEMAS, aga sisu tühi string — see on ADR 0025
    mõttes KEHTIV tulemus (mudel tagastas tühja transkriptsiooni) ja tagastatakse
    vaikselt `""`-na. Aga kui vastuses ei ole ühtki `model_output` tekstiplokki,
    on tegu protokolliveaga (API kuju muutus vms) — see EI TOHI vaikimisi
    tühjaks tööks muutuda, sest hulgi-`apply` kirjutaks tühja teksti üle olemasoleva.
    """
    osad = []
    leidus_tekstiplokk = False
    for step in data.get("steps") or []:
        if step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if block.get("type") == "text":
                leidus_tekstiplokk = True
                if block.get("text"):
                    osad.append(block["text"])
    if not leidus_tekstiplokk:
        raise GeminiError(
            "Gemini vastuse kuju ei klapi (tekstiplokke ei leitud); "
            "ülemise taseme võtmed: {}".format(sorted(data.keys())))
    return "\n".join(osad)


CANCELLED_MSG = "katkestatud"


def _cancelled(should_cancel: Optional[Callable[[], bool]]) -> bool:
    """Kas kutsuja on töö katkestanud? Puuduv tagasikutse = ei ole."""
    return should_cancel is not None and should_cancel()


def _post_with_retries(payload: dict,
                       should_cancel: Optional[Callable[[], bool]] = None) -> dict:
    """POST + korduste tsükkel → 200-vastuse JSON. Ühine `transcribe`-le ja
    `align_lines`-ile. Katkestuslippu kontrollitakse iga katse ees ja iga
    tagasilöögi-une järel (vt `transcribe`)."""
    headers = {"x-goog-api-key": _api_key(), "Content-Type": "application/json"}

    viimane = ""
    for katse in range(GEMINI_MAX_RETRIES + 1):
        if _cancelled(should_cancel):
            raise GeminiError(CANCELLED_MSG)
        try:
            response = requests.post(API_URL, json=payload, headers=headers,
                                     timeout=GEMINI_REQUEST_TIMEOUT)
        except requests.RequestException as e:
            viimane = "ühenduse viga: {}".format(type(e).__name__)
            logger.warning("Gemini päring ebaõnnestus: %s", viimane)
        else:
            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError as e:
                    # 200 + vigane JSON keha — praegu lekiks toores JSONDecodeError
                    # kutsujani; mähime GeminiError'isse (ei dumbi keha).
                    raise GeminiError(
                        "Gemini vastus (200) ei ole loetav JSON: {}".format(
                            type(e).__name__))
                return data
            viimane = _error_summary(response)
            logger.warning("Gemini päring ebaõnnestus: %s", viimane)
            if _error_status(response) == CONTENT_BLOCKED:
                # Masinloetav prefiks (nagu `request_too_large`) — UI renderdab
                # selle põhjal lugeja keeles suunava lause (ADR 0033). Google'i
                # oma selgitus („safe coding, security, or biology") saadab meie
                # kasutaja valele jäljele ja jääb ainult logisse.
                raise GeminiError(
                    "{}: Gemini sisufilter keeldus sellest lehest".format(
                        CONTENT_BLOCKED))
            if response.status_code not in (429, 500, 502, 503, 504):
                break
        if katse < GEMINI_MAX_RETRIES:
            time.sleep(2 ** katse)
            if _cancelled(should_cancel):
                raise GeminiError(CANCELLED_MSG)
    raise GeminiError("Gemini päring ebaõnnestus: {}".format(viimane))


def transcribe(image_bytes: bytes, instruction: str,
               few_shot: Sequence[Tuple[bytes, str]] = (),
               should_cancel: Optional[Callable[[], bool]] = None
               ) -> Tuple[str, Dict[str, int]]:
    """Pilt + juhis (+ (pilt, tekst) näited) → (tekst, normaliseeritud usage).

    `should_cancel` on kutsuja katkestuslipp. Üksik HTTP-kutse EI OLE katkestatav
    (requests ei paku selleks pidet), aga KORDUSED on: lippu kontrollitakse iga
    katse ees ja iga tagasilöögi-une järel. Ilma selleta võtab kordustega päring
    kuni `(GEMINI_MAX_RETRIES + 1) * GEMINI_REQUEST_TIMEOUT` + tagasilöögid, mis
    on kordi rohkem kui katkestamise 30 s join-aken (ADR 0018) — ja just 429-de
    ajal, mil admin katkestamise nupule vajutabki.

    Vaikimisi `None` = senine käitumine muutumatult.
    """
    payload = _fit_payload(image_bytes, instruction, few_shot,
                           GEMINI_OCR_MODEL, GEMINI_THINKING_LEVEL)
    data = _post_with_retries(payload, should_cancel)
    return (strip_model_output(_extract_text(data)),
            _normalize_usage(data.get("usage")))


# Kindlad vasted, mis on pärisnimede reeglist tähtsamad. Ilma selleta jättis
# mudel „Tartu Ülikooli" pärisnimena tõlkimata (ja käänas: „Tartu Ülikool").
TOLKE_SONASTIK = (
    ("Tartu Ülikool (mis tahes käändes)", "University of Tartu"),
    ("Ingerimaa (mis tahes käändes)", "Ingria"),
    ("Liivimaa (mis tahes käändes)", "Livonia"),
)

TOLKE_JUHIS = (
    "Tõlgi järgnev raamatukogukirje pealkiri eesti keelest inglise keelde. "
    "Pärisnimesid (isikunimed, kohanimed) EI tõlgita — need jäävad muutmata. "
    "Erand: järgmistel nimedel on kindel ingliskeelne vaste, kasuta seda: "
    + "; ".join(f"{et} → {en}" for et, en in TOLKE_SONASTIK) + ". "
    "Tagasta AINULT tõlge, ilma selgituste ja jutumärkideta."
)


def translate_title(eestikeelne: str) -> Optional[str]:
    """Eestikeelne pealkiri → ingliskeelne. None = ei õnnestunud.

    EI VISKA erandit: tõlge on mugavus, mitte impordi eeltingimus. Ebaõnnestunud
    tõlke korral jääb pealkiri eestikeelseks ja admin kirjutab ise.

    Taaskasutab sama API_URL-i, võtit ja `_extract_text`-i mis `transcribe()` —
    erinevus on ainult selles, et sisendiks on tekst, mitte pilt.
    """
    tekst = (eestikeelne or "").strip()
    if not tekst or not GEMINI_API_KEY:
        return None  # `GEMINI_API_KEY` on moodulitasandi konstant — test patchib selle
    # `input` on LAME plokkide list, mitte role/content-struktuur — sama kuju
    # nagu `build_payload` (gemini.py:69). `store: False` väldib skannide ja
    # pealkirjade Google'isse seisma jäämist; `thinking_level` PEAB olema
    # `generation_config` sees, ülemisel tasemel annab API 400.
    payload = {
        "model": GEMINI_OCR_MODEL,
        "store": False,
        "generation_config": {"thinking_level": GEMINI_THINKING_LEVEL},
        "input": [
            {"type": "text", "text": TOLKE_JUHIS},
            {"type": "text", "text": tekst},
        ],
    }
    try:
        vastus = requests.post(
            API_URL, json=payload,
            headers={"x-goog-api-key": _api_key(), "Content-Type": "application/json"},
            timeout=GEMINI_TITLE_TIMEOUT,  # lühike: kasutaja ootab lookup'i vastust
        )
        if vastus.status_code != 200:
            logger.warning("Pealkirja tõlge: %s", _error_summary(vastus))
            return None
        tolge = (_extract_text(vastus.json()) or "").strip()
        return tolge or None
    except Exception as e:
        # Ainult erandi TÜÜP, mitte erandi sõnum — `_api_key()` kutsutakse
        # ülal päise ehitamiseks ja vigane võti annab `requests.InvalidHeader`'i,
        # mille sõnum kannab päise väärtust (võtit ennast). Sama reegel mis
        # transcribe()-s (vt rida 221, 232) pärast 2026-07-14 võtme leket.
        logger.warning("Pealkirja tõlge kukkus: %s", type(e).__name__)
        return None


# =========================================================
# REA JÄRGIMINE (#897): Gemini joondab transkriptsiooniread lehe pildil kastidega
# =========================================================

ALIGN_PROMPT_VERSION = 1
ALIGN_MAX_PX = 1600

# Spike `vlm_lines.py` PROMPT_STD sõna-sõnalt. Muutmisel tõsta ALIGN_PROMPT_VERSION.
ALIGN_PROMPT = """This is a scanned page of an early modern book or manuscript. Below is the diplomatic transcription of the page, one physical line per numbered row (marginal notes, headers, catchwords and signatures may be included as separate rows).

For EVERY numbered row, locate that line of writing on the image and return its bounding box.
Ignore ornaments, initials, show-through from the other side of the paper and anything that is not in the transcription.
If several rows lie on the same physical line (e.g. a table row), give each row the box of its own part.

Return ONLY a JSON array, one object per row, in row order:
[{{"i": <row number>, "box": [ymin, xmin, ymax, xmax]}}, ...]
Coordinates are normalized to 0-1000 relative to the image (0,0 = top-left).

Transcription:
{lines}"""

# Semafor on OCR-iga JAGATUD (üks piir Google'i poole kutsete arvule). Lagi kehtib
# TÖÖDE ÜLESELT; protsessi-lokaalne, nagu RENDER_SEMAPHORE. `max(1, ...)`: seade
# tuleb valideerimata env-int'ist, 0 lukustaks iga Gemini-töö vaikselt igaveseks.
_GEMINI_SEMAPHORE = threading.Semaphore(max(1, GEMINI_MAX_INFLIGHT_REQUESTS))

# Kui tihti kontrollida katkestuslippu semafori järjekorras seistes.
_GEMINI_SLOT_POLL = 1.0


def acquire_slot(should_cancel: Optional[Callable[[], bool]]) -> bool:
    """Võtab semafori KATKESTATAVALT. Tagastab False, kui töö katkestati ootel.

    `Semaphore.acquire()` ilma timeout'ita ei ole katkestatav: täis semafori taga
    ootav töö ei reageeriks katkestuslipule enne, kui mõni eelnev lõpeb —
    `_quiesce_upload` 30 s join aeguks ja töö jääks igavesti `cancelling`-uks
    (ADR 0018). Seepärast lühike timeout + lipu kontroll ringi peal.
    """
    while True:
        if _cancelled(should_cancel):
            return False
        if _GEMINI_SEMAPHORE.acquire(timeout=_GEMINI_SLOT_POLL):
            return True


def release_slot() -> None:
    _GEMINI_SEMAPHORE.release()


def scale_for_alignment(image_bytes: bytes) -> bytes:
    """Joonduspilt: RGB, pikem külg <= ALIGN_MAX_PX (LANCZOS), JPEG q90.

    PEAB andma täpselt samad pikslid kui varasem partii-eksport — hilisem
    impordiskript võrdleb pilte piksli kaupa.
    """
    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = im.size
    if max(w, h) > ALIGN_MAX_PX:
        s = ALIGN_MAX_PX / max(w, h)
        im = im.resize((round(w * s), round(h * s)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


_OBJ_RE = re.compile(r"\{[^{}]*\}")
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _to_box(ymin: float, xmin: float, ymax: float, xmax: float) -> List[float]:
    """[ymin,xmin,ymax,xmax]/1000 → [x0,y0,x1,y1] vahemikus 0–1, 3 kohta."""
    def c(v: float) -> float:
        return round(min(1.0, max(0.0, v / 1000.0)), 3)
    return [c(xmin), c(ymin), c(xmax), c(ymax)]


def parse_alignment(raw: str, n_rows: int) -> Tuple[List[Optional[List[float]]], int]:
    """Mudeli toorvastus → (kastid pikkusega n_rows, dropped).

    Tolerantne: mudel jätab vahel `"box":` ära (`{"i": 96, 387, 122, 914]}`) või
    lekitab ymin-i `i` kohale (`{"i": 98, "box": [98, 82, 126, 610]}`). Seepärast
    loetakse objektist ARVUD, mitte JSON-it:
    - 5 arvu = i + kast; kui i on vahemikust väljas või juba nähtud, kasutatakse
      varuindeksit (viimane vastu võetud i)+1, kui see on vahemikus ja tühi;
      muidu objekt kukub maha (`dropped`);
    - 4 arvu = kast, i = viimane vastu võetud i + 1 (sama varureegel);
    - muu arv arve = maha (`dropped`); arvudeta objekt ei loe.
    """
    boxes: List[Optional[List[float]]] = [None] * n_rows
    dropped = 0
    prev = 0

    def vaba(j: int) -> bool:
        return 1 <= j <= n_rows and boxes[j - 1] is None

    for m in _OBJ_RE.finditer(raw or ""):
        nums = [float(x) for x in _NUM_RE.findall(m.group(0))]
        if not nums:
            continue
        if len(nums) == 5:
            i, kast = int(nums[0]), nums[1:]
            if not vaba(i):
                i = prev + 1
        elif len(nums) == 4:
            i, kast = prev + 1, nums
        else:
            dropped += 1
            continue
        if not vaba(i):
            dropped += 1
            continue
        boxes[i - 1] = _to_box(*kast)
        prev = i
    return boxes, dropped


def align_lines(image_bytes: bytes, rows: List[str],
                should_cancel: Optional[Callable[[], bool]] = None
                ) -> Tuple[List[Optional[List[float]]], int, Dict[str, int]]:
    """Pilt (juba `scale_for_alignment`-iga skaleeritud) + read → (kastid, dropped, usage).

    Semafori hoiab KUTSUJA (`acquire_slot`/`release_slot`), nagu OCR-is.
    """
    lines = "\n".join("{}. {}".format(i, t) for i, t in enumerate(rows, start=1))
    payload = {
        "model": GEMINI_OCR_MODEL,
        "store": False,
        "generation_config": {"thinking_level": GEMINI_ALIGN_THINKING_LEVEL},
        "input": [_image_block(image_bytes),
                  {"type": "text", "text": ALIGN_PROMPT.format(lines=lines)}],
    }
    data = _post_with_retries(payload, should_cancel)
    boxes, dropped = parse_alignment(_extract_text(data), len(rows))
    return boxes, dropped, _normalize_usage(data.get("usage"))
