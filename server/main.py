import threading
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from .client_errors import list_errors as load_client_errors
from .server_errors import install_http_handler, install_thread_excepthook

from .config import (
    PORT, ALLOWED_ORIGINS, BASE_DIR, UPLOAD_ENABLED, UPLOADS_DIR,
    check_render_concurrency, get_logger,
)
from .utils import build_work_id_cache

logger = get_logger(__name__)
from .meilisearch_ops import metadata_watcher_loop, _keepwarm_loop, _ensure_filterable_attributes, _ensure_letters_index, get_meilisearch_sync_status
from .upload_ops import start_upload_sync_loop
from .reocr_ops import start_reocr_background
from .git_ops import run_git_fsck, start_git_commit_graph_loop, warm_git_index
from .heartbeat import snapshot as heartbeat_snapshot
# NB: upload/re-OCR endpointid + nende ops-importid elavad nüüd routerites
# (server/routers/upload.py, reocr.py). Paketi-tasandi re-eksport käib
# server/__init__.py kaudu otse ops-moodulitest, seega main.py ei impordi neid.
from .prosopography.router import router as prosopography_router
from .prosopography.historical_regions import start_historical_regions_warm_loop
from .routers.notifications import router as notifications_router
from .routers.upload import router as upload_router
from .routers.reocr import router as reocr_router
from .routers.pages import router as pages_router
from .routers.auth import router as auth_router
from .routers.admin import router as admin_router
from .routers.user_settings import router as user_settings_router
from .routers.public_registries import router as public_registries_router
from .routers.public import router as public_router
from .routers.editing import router as editing_router
from .routers.tasks import router as tasks_router
from .routers.work_sets import router as work_sets_router
from .routers.mcp_read import router as mcp_read_router
from .routers.work_parts import router as work_parts_router
from .routers.work_relations import router as work_relations_router
from .routers.work_exemplars import router as work_exemplars_router
from .routers.exemplar_images import router as exemplar_images_router
from .routers.page_text_proposals import router as page_text_proposals_router
from .routers.work_metadata_proposals import router as work_metadata_proposals_router
from .routers.agent_proposals import router as agent_proposals_router
from .routers.collections import router as collections_router
from .routers.ocr_jobs import router as ocr_jobs_router
from .prosopography.indices import rebuild_indices

def _kaivitustaasted() -> None:
    """Rippuvate olekute taaste pärast restarti; üks samm ei peata teisi."""
    # Rippuv ada_fetching → ada_error. Ilma selleta blokeeriks CAS „Laen uuesti"
    # nupu igaveseks, sest upload_progress kadus restardiga.
    from .ada.fetch import taasta_rippuvad_fetchid
    # Rippuv `applying` → awaiting_split või error (#256). Restart tapab
    # apply-lõime enne, kui ta staatust muuta jõuab; ilma taasteta jääb upload
    # igaveseks „OCR server töötleb…" alla.
    from .upload.apply_recovery import taasta_rippuvad_applyd
    # Rippuv `importing` → eelmine staatus. Sama põhjus: restart tapab
    # impordi-lõime enne except-haru ja CAS keelaks iga uue katse.
    from .upload.import_work import taasta_rippuvad_impordid
    # Rippuv `preview_status="rendering"` → `cancelled`. Ilma selleta on
    # viisard umbteel: `start_preview` väljub idempotentsuse tõttu kohe ja
    # „Rakenda" on `rendering` ajal disabled — kasutaja näeb külmunud
    # edenemisnumbrit, ilma vea ja väljapääsuta.
    from .upload.prepress import taasta_rippuvad_eelvaated
    # Pooleli eksemplari piltide ADA import (ADR 0079): jätka failidest.
    from .exemplar_import import recover_imports as taasta_eksemplari_impordid
    # `data/.gitignore` eksemplari piltide read ENNE impordi taastajat (ADR 0079).
    from .git_ops import ensure_data_gitignore
    for taaste in (ensure_data_gitignore, taasta_rippuvad_fetchid, taasta_rippuvad_applyd,
                   taasta_rippuvad_impordid, taasta_rippuvad_eelvaated,
                   taasta_eksemplari_impordid):
        # Erand EI TOHI käivitust peatada: taasteta server on parem kui
        # server, mis ei tõuse. Iga taaste püüab ka ise upload'i kaupa.
        try:
            taaste()
        except Exception:
            logger.error("Käivitustaaste ebaõnnestus: %s", taaste.__name__,
                         exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"VUTT FastAPI käivitus.")
    # Enne ühegi taustalõime starti: surnud lõim jõuab admini vealogisse (#133).
    install_thread_excepthook()
    # Puhasta varasemad vealogid enne päringute vastuvõtmist, I/O eraldi lõimes.
    await run_in_threadpool(load_client_errors)
    # Ei blokeeri käivitust — RENDER_SEMAPHORE on protsessi-lokaalne ja seda
    # ei saa siit parandada; hoiatus on selleks, et põhjus oleks logis olemas,
    # kui keegi workerite arvu tõstab (ADR 0028).
    _render_hoiatus = check_render_concurrency()
    if _render_hoiatus:
        logger.warning(_render_hoiatus)
    from .prosopography.places_ops import validate_places_config
    try:
        validate_places_config()
        logger.info("places.json + origin_groups.json valideeritud")
    except ValueError as e:
        logger.error("places.json konfiguratsiooniviga: %s", e)
        raise SystemExit(1)
    build_work_id_cache()
    # Pooleli lehestiku asendused (ADR 0089 p 3) ENNE päringute vastuvõtmist: pärast
    # katkestust võib ühises indeksis olla asenduse `git add` — ükski teine commit ei tohi
    # seda kaasa võtta enne taastet (PR #881). Tavaliselt märke pole → kohe edasi.
    from .upload import replace_recovery
    await run_in_threadpool(replace_recovery.recover_all)
    from . import promote as _promote
    await run_in_threadpool(_promote.cleanup_staging)
    # Tervikluse kontroll ja ajalooindeksi hooldus ei pea API käivitumist blokeerima.
    threading.Thread(target=run_git_fsck, daemon=True, name="git-fsck").start()
    # Esimene commit pärast buuti maksis 14,7 s (külm dentry-cache, 60k faili
    # indeksis) ja klient katkestas 10 s pealt — vt warm_git_index.
    threading.Thread(target=warm_git_index, daemon=True, name="git-warm").start()
    start_git_commit_graph_loop()
    from .auth import start_background as start_auth_background, warn_if_no_superadmin
    await run_in_threadpool(start_auth_background)
    warn_if_no_superadmin()
    threading.Thread(target=rebuild_indices, daemon=True).start()
    from .work_exemplars import check_unmigrated
    threading.Thread(target=check_unmigrated, daemon=True, name="exemplars-check").start()
    # Isikukaartide automaatrikastus (ADR 0048): planeerija + pooleliolevate taaste.
    from .prosopography import auto_enrich_runner
    auto_enrich_runner.start()
    threading.Thread(target=metadata_watcher_loop, daemon=True).start()
    threading.Thread(target=_keepwarm_loop, daemon=True).start()
    threading.Thread(target=_ensure_filterable_attributes, daemon=True).start()
    threading.Thread(target=_ensure_letters_index, daemon=True).start()  # kirjade indeks (#526)
    # Kogu nähtavuse jõustamine, mis jäi enne restarti lõpetamata või ebaõnnestus (#918).
    from .visibility_sync import resume_unfinished as resume_visibility_sync
    threading.Thread(target=resume_visibility_sync, daemon=True, name="visibility-sync-resume").start()
    # Ülesannete viited, mille sünk enne restarti ebaõnnestus (ADR 0095).
    from .tasks import catch_up as tasks_catch_up
    threading.Thread(target=tasks_catch_up, daemon=True, name="tasks-catch-up").start()
    start_historical_regions_warm_loop()
    # Liikluse häire superadminile (#786); mõõtmine ise on vahevaras.
    from .traffic_monitor import start_background as start_traffic_monitor
    start_traffic_monitor()
    start_upload_sync_loop()  # upload taustasünk — AINULT API-protsessis (mitte image_server import)
    start_reocr_background()  # re-OCR restardi-jätkamine (AINULT API-protsessis); orbude
                              # taaste + reaper käivad taustalõimes, et maas OCR-server ei
                              # blokeeriks API käivitumist (#181)
    # Käivitustaasted lõpevad ENNE `yield`-i ehk enne, kui server päringuid
    # vastu võtab (#389). Iga taaste otsustab lokaalse state'i hetktõmmise
    # põhjal; daemon-lõimes jooksis ta paralleelselt uute päringutega ja
    # „Rakenda" CAS võis jõuda taaste lugemise ja kirjutuse vahele — taaste
    # lähtestanuks siis päriselt käimasoleva töö. Kõik neli on ainult lokaalne
    # failisüsteem, SSH-d EI OLE (ADR 0002); tootmises 68 upload'i peal kokku
    # ~66 ms (mõõdetud 2026-09-22). Threadpoolis, et I/O ei blokeeriks silmust.
    await run_in_threadpool(_kaivitustaasted)
    yield
    print("VUTT FastAPI sulgemine.")
    # Ootel last_seen-id kettale (ADR 0081): deploy ei lühenda kellegi sessiooni.
    from .auth import flush_sessions
    await run_in_threadpool(flush_sessions)

app = FastAPI(title="VUTT API", version="1.0.0", lifespan=lifespan)
# Käsitlemata erind (500) → admini vealogi (#133); vastus jääb samaks.
install_http_handler(app)


# Asendusmärk (ADR 0089 p 2): lukk lükkas kirjutuse tagasi → 409, mitte 500.
from fastapi.responses import JSONResponse as _JSONResponse
from .replace_marker import WorkReplacingError as _WorkReplacingError


@app.exception_handler(_WorkReplacingError)
async def _work_replacing_handler(_request, _exc):
    return _JSONResponse(status_code=409, content={"detail": (
        "Teose lehestik on asendamisel, proovi hetke pärast uuesti. / "
        "The work's pages are being replaced, try again shortly.")})


# Kogude konfiguratsioon loetamatu (#916): ligipääsu ei saa kindlaks teha → 503,
# mitte vaikne „kõik avalik". Kirje admini vealogisse, sest see vajab sekkumist.
from .collections_file import CollectionsUnavailable as _CollectionsUnavailable


@app.exception_handler(_CollectionsUnavailable)
async def _collections_unavailable_handler(_request, exc):
    from .client_errors import record_server_error
    await run_in_threadpool(record_server_error, "server:http", exc)  # kirjutab faili (ADR 0002)
    return _JSONResponse(status_code=503, content={"detail": (
        "Kogude seadistus ei ole hetkel loetav, proovi hetke pärast uuesti. / "
        "Collection settings are temporarily unreadable, try again shortly.")})


# Autoriteetne konfiguratsioon loetamatu (D11-02): muudatust ei tehta (tühja
# registri salvestus pühiks faili) → 503.
from .git_ops import ConfigUnreadable as _ConfigUnreadable


@app.exception_handler(_ConfigUnreadable)
async def _config_unreadable_handler(_request, exc):
    from .client_errors import record_server_error
    await run_in_threadpool(record_server_error, "server:http", exc)
    return _JSONResponse(status_code=503, content={"detail": (
        "Seadistusfail ei ole hetkel loetav, muudatust ei salvestatud. / "
        "The settings file is temporarily unreadable, the change was not saved.")})


app.include_router(prosopography_router, prefix="/prosopography")
app.include_router(notifications_router)
app.include_router(upload_router)
app.include_router(reocr_router)
app.include_router(ocr_jobs_router)
app.include_router(pages_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(user_settings_router)
app.include_router(public_registries_router)
app.include_router(public_router)
app.include_router(editing_router)
app.include_router(collections_router)
app.include_router(work_sets_router)
app.include_router(tasks_router)
app.include_router(mcp_read_router)
app.include_router(work_parts_router)
app.include_router(work_relations_router)
app.include_router(work_exemplars_router)
app.include_router(exemplar_images_router)
app.include_router(page_text_proposals_router)
app.include_router(work_metadata_proposals_router)
app.include_router(agent_proposals_router)

# Liikluse mõõtmine (#786). Lisatud enne CORS-i = sisemine kiht; puhas ASGI.
from .traffic_monitor import TrafficMiddleware
app.add_middleware(TrafficMiddleware)

# Konfi commiti tõrke päis (D19-01). Puhas ASGI, CORS-i sees: päis peab läbima expose_headers'i.
from .config_commit_report import ConfigCommitReportMiddleware
app.add_middleware(ConfigCommitReportMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Vutt-Git-Committed"],
)

# =========================================================
# AUTENTIMISE DEPENDENCY
# =========================================================

# =========================================================
# AUTENTIMISE DEPENDENCY (ühine — server/deps.py)
# =========================================================
# Refaktoreeringu Faas 0: funktsioonid on tõstetud server/deps.py-sse, et
# luua üks tõene allikas kõigile domeeni-routeritele (vt
# docs/_archive/REFACTOR_main_py_2026-06-25.md). Siin jäetakse backward-compat
# re-eksport, sest osa main.py endpointe ja teste viitab neile nimedele.
from .deps import get_user, require_role, get_json_data

# Teose _metadata.json lugemine (ühine — server/work_meta.py). Kasutatakse
# viewer-token, shareable, download, SEO meta ja collections ligipääsukontrollis.

# =========================================================
# TOIMETAMINE JA SALVESTAMINE
# =========================================================

# =========================================================
# TEAVITUSED (notifications) — tõstetud Faas 1 server/routers/notifications.py +
# server/notifications_ops.py. Siin backward-compat re-eksport, sest osa main.py
# endpointe ja teste võivad viidata vanadele ``_``-nimedele.
# =========================================================
from .notifications_ops import (
    safe_username as _safe_username,
    get_notifications_path as _get_notifications_path,
    load_notifications as _load_notifications,
    save_notifications as _save_notifications,
    append_notification as _append_notification,
    create_notification as _create_notification,
    find_username_by_display_name as _find_username_by_display_name,
    _notifications_lock,
)


# =========================================================
# AVALIKUD ANDMED JA SEO
# =========================================================

@app.get("/health")
async def health(): return {"status": "ok"}


# NB: admin-only — lekitab sisemist operatiivinfot (last_error stringid, dir_name'id).
# Avalik /health (üleval) jääb liveness-checkiks. Tee on /admin/ all, et nginx
# proksiks selle /api/files/admin/ kaudu; auth jõustub app-tasandil (require_role).
@app.get("/admin/health/background")
async def background_health(user=Depends(require_role("admin"))):
    """Taustatööde heartbeat ja Meilisearch async queue seis (ainult admin)."""
    data = heartbeat_snapshot()
    data["meilisearch_sync"] = get_meilisearch_sync_status()
    return data

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
