"""Kogu nähtavuse kontrollitav jõustumine otsinguindeksis (#918, D11-03).

`collections.json` on nähtavuse autoriteet (ADR 0069), aga avalik otsing filtreerib
Meili `is_public` välja järgi. Kogu nähtavuse muutus on seega tehtud alles siis,
kui iga mõjutatud teos on mõlemas indeksis (`teosed`, `kirjad`) uuesti ehitatud.

Üks tee: mõjutatud teosed sünkroonitakse TAVALISE teosesünkiga
(`meilisearch_ops.sync_works_and_wait`, ADR 0013) — see ehitab dokumendid kettalt,
kontrollib Meili taskide tulemust ja katab kirjad. Eraldi `is_public`
massuuendust (oletatud dokumendi-ID-d, kontrollimata task) ei ole.

Olek on `state/visibility_sync.json`-is: kogu → {status, total, failed, …}.
`pending`/`running` jooksev töö, `succeeded` jõustunud, `failed` vajab kordust.
Restart ei kaota ebaõnnestunud jõustamist: `resume_unfinished` (lifespan) käivitab
kõik, mis ei ole `succeeded`.
"""

import json
import logging
import os
import threading
from typing import Optional
from datetime import datetime, timezone

from .collection_tree import collection_descendants
from .collections_file import CollectionsUnavailable
from .config import BASE_DIR, STATE_DIR
from .utils import atomic_write_json

logger = logging.getLogger(__name__)

STATE_FILE = os.path.join(STATE_DIR, "visibility_sync.json")
# Mitu ebaõnnestunud teost olekusse kirjutatakse (haldurile näitamiseks).
MAX_FAILED_LISTED = 50

_lock = threading.Lock()
_running: set[str] = set()   # kogud, mille jõustamine käib
_rerun: set[str] = set()     # käimise ajal tuli uus päring → üks järeljooks


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.error(f"visibility_sync olek loetamatu: {e}")
        return {}


def _set_state(collection_id: str, **fields) -> dict:
    """Uuendab ühe kogu kirjet (kutsuja hoiab `_lock`-i)."""
    state = _load_state()
    entry = {**state.get(collection_id, {}), **fields}
    state[collection_id] = entry
    try:
        atomic_write_json(STATE_FILE, state)
    except OSError as e:
        logger.error(f"visibility_sync oleku kirjutus ebaõnnestus: {e}")
    return entry


def get_status(collection_id: str) -> Optional[dict]:
    with _lock:
        return _load_state().get(collection_id)


def is_enforced(collection_id: str) -> bool:
    """Kas viimane jõustamine lõppes edukalt (või pole seda kunagi vaja olnud)."""
    entry = get_status(collection_id)
    return entry is None or entry.get("status") == "succeeded"


def affected_work_dirs(collection_id: str, collections: dict) -> list[str]:
    """Teosekaustad, mille mõni kogu on `collection_id` või tema järglane (ADR 0069 p 5).

    Autoriteet on `_metadata.json` (ADR 0031), mitte `work_collections_index.json`.
    Loetamatu `_metadata.json` jäetakse vahele — selle teose sünk ebaõnnestuks niikuinii.
    """
    targets = collection_descendants(collection_id, collections)
    dirs = []
    if not os.path.isdir(BASE_DIR):
        return dirs
    for entry in sorted(os.scandir(BASE_DIR), key=lambda e: e.name):
        if not entry.is_dir():
            continue
        meta_path = os.path.join(entry.path, "_metadata.json")
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        cols = meta.get("collections") if isinstance(meta, dict) else None
        if isinstance(cols, list) and targets.intersection(cols):
            dirs.append(entry.name)
    return dirs


def _run(collection_id: str) -> None:
    # Laisk import: meilisearch_ops on raske ja tsüklis cache'iga.
    from . import meilisearch_ops
    while True:
        with _lock:
            _rerun.discard(collection_id)
            _set_state(collection_id, status="running", started_at=_now())
        try:
            collections = meilisearch_ops.load_collections()
            dirs = affected_work_dirs(collection_id, collections)
            with _lock:
                _set_state(collection_id, total=len(dirs))
            failed = meilisearch_ops.sync_works_and_wait(dirs) if dirs else []
            error = None
        except CollectionsUnavailable as e:
            failed, error = None, str(e)
        except Exception as e:  # noqa: BLE001 — olek peab jõudma `failed`-i
            logger.exception(f"Kogu nähtavuse jõustamine ebaõnnestus ({collection_id})")
            failed, error = None, f"{type(e).__name__}: {e}"

        with _lock:
            ok = error is None and not failed
            _set_state(
                collection_id,
                status="succeeded" if ok else "failed",
                finished_at=_now(),
                failed_count=len(failed or []),
                failed=(failed or [])[:MAX_FAILED_LISTED],
                error=error,
            )
            if not ok:
                logger.error(f"Kogu {collection_id} nähtavus jõustamata: "
                             f"{error or f'{len(failed)} teost ebaõnnestus'}")
            if collection_id in _rerun:
                continue
            _running.discard(collection_id)
            return


def start(collection_id: str) -> dict:
    """Käivitab jõustamise taustalõimes. Käiva töö ajal → üks järeljooks.

    Järeljooks loeb konfiguratsiooni ja kettad uuesti, seega katab ta kõik
    vahepealsed muudatused (sama põhimõte nagu ADR 0013).
    """
    with _lock:
        if collection_id in _running:
            _rerun.add(collection_id)
            return _load_state().get(collection_id, {})
        _running.add(collection_id)
        entry = _set_state(collection_id, status="pending", requested_at=_now(),
                           failed_count=0, failed=[], error=None)
    threading.Thread(target=_run, args=(collection_id,), daemon=True,
                     name=f"visibility-sync-{collection_id}").start()
    return entry


def resume_unfinished() -> None:
    """Stardil: iga jõustamata (`pending`/`running`/`failed`) kogu uuesti."""
    with _lock:
        todo = [cid for cid, e in _load_state().items()
                if isinstance(e, dict) and e.get("status") != "succeeded"]
    for cid in todo:
        logger.info(f"Kogu nähtavuse jõustamine jätkub pärast restarti: {cid}")
        start(cid)
