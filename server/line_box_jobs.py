"""Reatuvastuse taustatöö (#897): leheread → Gemini reakastid → `_line_boxes.json`.

Töö elab `page_ops_jobs` registris liigiga `line_boxes`: teose kohta üks töö
sõltumata liigist, seega tuvastus ja lehetoimingud välistavad teineteist.
Tuvastus EI hoia `work_lock`-i (kestab minuteid); kirjutuse jadastab
`line_boxes.put_entries` oma teosepõhise lukuga ja kõik commitid tehakse töö
põhilõimest (vahekommit iga `COMMIT_EVERY` valmis lehe järel + lõpus).

Lehe pildibaidid loetakse ÜKS kord: räsi ja Geminile saadetud skaleeritud pilt
tulevad samast puhvrist, et `image_sha256` kirjeldaks täpselt seda, mida saadeti.
"""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Optional

from . import config, line_boxes, page_ops_jobs
from .config import get_logger
from .line_rows import rows_of
from .meili_doc import enumerate_page_images
from .ocr_providers import gemini

logger = get_logger(__name__)

KIND = "line_boxes"
COMMIT_EVERY = 20

# Keskmine lehe kulu partii 1-st (spets §3): sisend + väljund/mõtlemine tokenit.
AVG_INPUT_TOKENS = 1845
AVG_OUTPUT_TOKENS = 1773


def _read_text(work_dir: str, filename: str) -> str:
    """Lehe tekst `{tüvi}.txt`; puuduv fail = tühi leht (0 rida)."""
    path = os.path.join(work_dir, os.path.splitext(filename)[0] + ".txt")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def _read_image(work_dir: str, filename: str) -> bytes:
    with open(os.path.join(work_dir, filename), "rb") as f:
        return f.read()


def _estimate_eur(n_calls: int) -> float:
    usd = n_calls * (AVG_INPUT_TOKENS * config.GEMINI_PRICE_INPUT_PER_M
                     + AVG_OUTPUT_TOKENS * config.GEMINI_PRICE_OUTPUT_PER_M) / 1e6
    return usd * config.GEMINI_EUR_PER_USD


def plan(work_dir: str, pages: Optional[list[str]], redo: bool) -> dict:
    """Mis lehti tuvastus puudutaks: `{"pages", "empty", "estimate_eur"}`.

    `pages=None` → kõik teose lehed. Ilma `redo`-ta jäetakse alles ainult lehed,
    mis vajavad tuvastust (`needs_detection`) — ka valitud lehtede puhul.
    Tundmatu failinimi → ValueError. Järjekord = lehejärjekord.
    """
    all_pages = enumerate_page_images(work_dir)
    if pages is None:
        candidates = all_pages
    else:
        known = set(all_pages)
        unknown = [p for p in pages if p not in known]
        if unknown:
            raise ValueError(f"tundmatud lehed: {', '.join(unknown)}")
        wanted = set(pages)
        candidates = [p for p in all_pages if p in wanted]

    entries = line_boxes.load(work_dir)["pages"]
    selected: list[str] = []
    empty: list[str] = []
    for name in candidates:
        n_rows = len(rows_of(_read_text(work_dir, name)))
        if not redo:
            sha = line_boxes.image_sha256(_read_image(work_dir, name))
            if not line_boxes.needs_detection(entries.get(name), sha, n_rows):
                continue
        selected.append(name)
        if n_rows == 0:
            empty.append(name)
    return {"pages": selected, "empty": empty,
            "estimate_eur": _estimate_eur(len(selected) - len(empty))}


def _box_count(boxes: list) -> int:
    return sum(1 for b in boxes if b is not None)


def _add_usage(total: dict, usage: dict) -> None:
    """`gemini._normalize_usage` kuju → töö kokkuvõte. Mõtlemine arveldub väljundi
    hinnaga, seepärast `thought_tokens` liitub väljundile."""
    total["input"] += int(usage.get("input_tokens", 0) or 0)
    total["output"] += (int(usage.get("output_tokens", 0) or 0)
                        + int(usage.get("thought_tokens", 0) or 0))


class _Cancelled(Exception):
    """Töö katkestati selle lehe ajal — leht jääb vahele (ei ole viga)."""


def _align_once(image: bytes, texts: list[str], should_cancel) -> tuple:
    """Üks katkestatav `align_lines` kutse jagatud Gemini semafori all."""
    if not gemini.acquire_slot(should_cancel):
        raise _Cancelled()
    try:
        return gemini.align_lines(image, texts, should_cancel=should_cancel)
    except gemini.GeminiError as e:
        if str(e) == gemini.CANCELLED_MSG:
            raise _Cancelled() from e
        raise
    finally:
        gemini.release_slot()


def build_entry(image_sha: str, text: str, rows: list[dict], boxes: list,
                dropped: int, username: str, created_at: Optional[str] = None) -> dict:
    """Lehe kirje `_line_boxes.json` jaoks (jagatud live-töö ja partii-impordi vahel).

    `rows` = [{text, doc_line, kind}], `boxes` võib olla ridadest lühem (puuduv = None).
    """
    out_rows = [{"text": r["text"], "doc_line": r["doc_line"], "kind": r["kind"],
                 "box": boxes[i] if i < len(boxes) else None}
                for i, r in enumerate(rows)]
    return {
        "image_sha256": image_sha,
        "text_sha256": line_boxes.text_sha256(text),
        "entry_id": secrets.token_urlsafe(8),
        "model": config.GEMINI_OCR_MODEL,
        "prompt_version": gemini.ALIGN_PROMPT_VERSION,
        "created_at": created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "created_by": username,
        "rows": out_rows,
        "complete": all(r["box"] is not None for r in out_rows),
        "dropped": dropped,
        "review": None,
    }


def _detect_page(work_dir: str, filename: str, username: str, should_cancel) -> dict:
    """Ühe lehe tuvastus → `{"status", "entry"?, "usage"}`.

    status: done | empty | incomplete | blocked | failed | cancelled.
    """
    usage = {"input": 0, "output": 0}
    if should_cancel():
        return {"status": "cancelled", "usage": usage}
    try:
        raw = _read_image(work_dir, filename)          # ÜKS lugemine
        image_sha = line_boxes.image_sha256(raw)
        text = _read_text(work_dir, filename)
        rows = rows_of(text)
        dropped = 0
        if rows:
            scaled = gemini.scale_for_alignment(raw)   # samad baidid, mis räsiti
            texts = [r["text"] for r in rows]
            try:
                boxes, dropped, u = _align_once(scaled, texts, should_cancel)
                _add_usage(usage, u)
            except gemini.GeminiError as e:
                # Ebaõnnestunud leht → üks kordus (spets §3); sisufilter ei kordu.
                if str(e).startswith(gemini.CONTENT_BLOCKED):
                    raise
                logger.warning("line_boxes: Gemini viga, kordan (%s): %s", filename, e)
                boxes, dropped, u = _align_once(scaled, texts, should_cancel)
                _add_usage(usage, u)
            else:
                if _box_count(boxes) < len(rows):
                    # Mittetäielik → üks kordus; alles jääb rohkemate kastidega tulemus.
                    # Katkestus või viga korduse ajal ei kaota esimest (makstud) tulemust.
                    try:
                        boxes2, dropped2, u2 = _align_once(scaled, texts, should_cancel)
                        _add_usage(usage, u2)
                        if _box_count(boxes2) > _box_count(boxes):
                            boxes, dropped = boxes2, dropped2
                    except _Cancelled:
                        pass
                    except gemini.GeminiError as e:
                        logger.warning("line_boxes: kordus ebaõnnestus (%s): %s", filename, e)
        else:
            boxes = []
    except _Cancelled:
        return {"status": "cancelled", "usage": usage}
    except gemini.GeminiError as e:
        blocked = str(e).startswith(gemini.CONTENT_BLOCKED)
        if not blocked:
            logger.warning("line_boxes: Gemini viga (%s): %s", filename, e)
        return {"status": "blocked" if blocked else "failed", "usage": usage}
    except Exception:
        logger.exception("line_boxes: lehe tuvastus kukkus (%s)", filename)
        return {"status": "failed", "usage": usage}

    entry = build_entry(image_sha, text, rows, boxes, dropped, username)
    complete = entry["complete"]
    status = "empty" if not rows else ("done" if complete else "incomplete")
    return {"status": status, "entry": entry, "usage": usage}


def _run(work_id: str, work_dir: str, pages: list[str], username: str, progress) -> dict:
    """Töö keha: paralleelne tuvastus, kirjutused ainult sellest lõimest."""
    def should_cancel() -> bool:
        return page_ops_jobs.is_cancelled(work_id)

    result = {"done": 0, "empty": 0, "incomplete": 0, "blocked": [], "failed": [],
              "usage": {"input": 0, "output": 0}}
    pending: dict[str, dict] = {}
    total = len(pages)
    finished = 0

    def flush(drop_orphans=frozenset()) -> None:
        line_boxes.put_entries(work_dir, dict(pending), f"Reakastid: {len(pending)} lehte",
                               username, drop_orphans=drop_orphans)
        pending.clear()

    # Vahekommit ei tohi tööd kukutada: erind väljuks `with ThreadPoolExecutor`
    # plokist, `shutdown(wait=True)` jooksutaks kõik järjekorras lehed (makstud
    # Gemini kutsed) ja nende tulemused läheksid kaduma koos `pending`-uga.
    # Ebaõnnestunud vahekommit jätab `pending`-u alles ja proovib uuesti alles
    # järgmise `COMMIT_EVERY` lehe järel (mitte iga lehe järel).
    next_flush_at = COMMIT_EVERY

    def try_intermediate_flush() -> None:
        nonlocal next_flush_at
        try:
            flush()
            next_flush_at = COMMIT_EVERY
        except Exception:
            logger.exception("line_boxes: vahekommit ebaõnnestus (%s), %d lehte ootel",
                             work_id, len(pending))
            next_flush_at = len(pending) + COMMIT_EVERY

    workers = max(1, int(config.GEMINI_ALIGN_PARALLEL))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"line-boxes-{work_id}") as ex:
        futures = {ex.submit(_detect_page, work_dir, name, username, should_cancel): name
                   for name in pages}
        for fut in as_completed(futures):
            name = futures[fut]
            r = fut.result()
            for k in ("input", "output"):          # lehe kokkuvõte on juba töö kujul
                result["usage"][k] += r["usage"][k]
            status = r["status"]
            if "entry" in r:
                pending[name] = r["entry"]
                result["done"] += 1
                if status == "empty":
                    result["empty"] += 1
                elif status == "incomplete":
                    result["incomplete"] += 1
            elif status in ("blocked", "failed"):
                result[status].append(name)
            finished += 1
            progress(finished, total)
            if len(pending) >= next_flush_at:
                try_intermediate_flush()

    # Lõppkommit eemaldab ka orvud (lehed, mida teoses enam ei ole).
    current = set(enumerate_page_images(work_dir))
    for name in [n for n in pending if n not in current]:
        del pending[name]   # leht kadus töö ajal (nt teine tee kustutas)
    orphans = {n for n in line_boxes.load(work_dir)["pages"] if n not in current}
    unsaved = len(pending)
    try:
        flush(drop_orphans=orphans)
    except Exception as e:
        # Lõppkommit on viimane võimalus: tõrge = töö viga, sõnumis salvestamata lehtede arv.
        logger.exception("line_boxes: lõppkommit ebaõnnestus (%s)", work_id)
        raise RuntimeError(
            f"Reakastide salvestus ebaõnnestus, {unsaved} lehte jäi salvestamata: {e}") from e
    result["blocked"].sort()
    result["failed"].sort()
    return result


def start(work_id: str, work_dir: str, pages: Optional[list[str]], redo: bool,
          username: str) -> Optional[dict]:
    """Käivitab tuvastuse. None = teose töö (mistahes liik) juba käib.

    ValueError (tundmatu leht) tuleb plaanist enne käivitust.
    """
    selected = plan(work_dir, pages, redo)["pages"]
    total = len(selected)
    started = page_ops_jobs.start_job(
        work_id, KIND, total, username,
        lambda progress: _run(work_id, work_dir, selected, username, progress),
    )
    return {"total": total} if started else None
