"""Reakastide endpointid (#897): tuvastuse haldus (admin) ja kastide lugemine töölauale.

Kõik teed on sync `def` (ADR 0002): hoidla lugemine ja pildiräsid on ketta-I/O.
Failinimi valideeritakse lehejärjekorra loendi vastu (`enumerate_page_images`) —
see välistab `..` ja muud nimed, mida teosel pole.
"""
import os
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel

from .. import config, line_box_jobs, line_boxes, page_ops_jobs, replace_marker
from ..access_ops import can_read_work
from ..auth import is_at_least
from ..deps import optional_user, require_role
from ..meili_doc import enumerate_page_images
from ..utils import find_directory_by_id
from ..work_sets_access import load_work_metadata_by_id

router = APIRouter()


class _RunBody(BaseModel):
    pages: Optional[list[str]] = None
    redo: bool = False


class _ReviewBody(BaseModel):
    file: str
    entry_id: str
    state: Optional[str] = None


def _work_dir(work_id: str) -> str:
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    return path


def _page_file(work_dir: str, filename: str) -> str:
    if filename not in enumerate_page_images(work_dir):
        raise HTTPException(status_code=404, detail="Lehte ei leitud")
    return filename


def _image_sha(work_dir: str, filename: str) -> str:
    with open(os.path.join(work_dir, filename), "rb") as f:
        return line_boxes.image_sha256(f.read())


def _not_replacing(work_dir: str) -> None:
    """Lehestiku asenduse ajal (ADR 0089) tuvastust ei alustata: asendus viib
    `_line_boxes.json`-i koos vanade lehtedega prügikasti ja töö tulemus oleks
    vanade lehtede kohta (makstud kutsed läheksid raisku)."""
    try:
        replace_marker.check_not_replacing(os.path.basename(os.path.normpath(work_dir)))
    except replace_marker.WorkReplacingError:
        raise HTTPException(status_code=409, detail="replacing")


def _need_gemini() -> None:
    if not config.gemini_enabled():
        raise HTTPException(status_code=400, detail="gemini_disabled")


@router.get("/admin/work/{work_id}/line-boxes")
def line_boxes_summary(work_id: str, user=Depends(require_role("admin"))):
    """Koondvaade: iga lehe olek, ridu, kaste. Räsib iga lehepildi (sync, igal päringul)."""
    work_dir = _work_dir(work_id)
    entries = line_boxes.load(work_dir)["pages"]
    pages = {}
    for name in enumerate_page_images(work_dir):
        entry = entries.get(name)
        rows = (entry or {}).get("rows") or []
        sha = _image_sha(work_dir, name) if entry else None
        pages[name] = {
            "state": line_boxes.page_state(entry, sha),
            "rows": len(rows),
            "boxes": sum(1 for r in rows if r.get("box") is not None),
        }
    return {"gemini_enabled": config.gemini_enabled(), "pages": pages}


@router.post("/admin/work/{work_id}/line-boxes/estimate")
def line_boxes_estimate(work_id: str, body: _RunBody = Body(default_factory=_RunBody),
                        user=Depends(require_role("admin"))):
    work_dir = _work_dir(work_id)
    _need_gemini()
    _not_replacing(work_dir)
    try:
        p = line_box_jobs.plan(work_dir, body.pages, body.redo)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"pages": len(p["pages"]), "empty": len(p["empty"]),
            "estimate_eur": p["estimate_eur"]}


@router.post("/admin/work/{work_id}/line-boxes")
def line_boxes_start(work_id: str, body: _RunBody = Body(default_factory=_RunBody),
                     user=Depends(require_role("admin"))):
    work_dir = _work_dir(work_id)
    _need_gemini()
    _not_replacing(work_dir)
    try:
        started = line_box_jobs.start(work_id, work_dir, body.pages, body.redo, user["username"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if started is None:
        raise HTTPException(status_code=409, detail="Selle teose taustatöö juba käib")
    return {"status": "started", "total": started["total"]}


@router.post("/admin/work/{work_id}/line-boxes/cancel")
def line_boxes_cancel(work_id: str, user=Depends(require_role("admin"))):
    """Katkestab AINULT reatuvastuse töö; teise liigi töö või idle → 409."""
    _work_dir(work_id)
    if not page_ops_jobs.cancel_job(work_id, line_box_jobs.KIND):
        raise HTTPException(status_code=409, detail="Reatuvastuse tööd ei käi")
    return {"status": "cancelling"}


@router.get("/admin/work/{work_id}/line-boxes/status")
def line_boxes_status(work_id: str, user=Depends(require_role("admin"))):
    _work_dir(work_id)
    return page_ops_jobs.get_status(work_id)


@router.put("/admin/work/{work_id}/line-boxes/review")
def line_boxes_review(work_id: str, body: _ReviewBody, user=Depends(require_role("admin"))):
    work_dir = _work_dir(work_id)
    if body.state not in ("ok", "bad", None):
        raise HTTPException(status_code=400, detail="state peab olema ok, bad või null")
    name = _page_file(work_dir, body.file)
    try:
        entry = line_boxes.set_review(work_dir, name, body.entry_id, body.state,
                                      user["username"], _image_sha(work_dir, name))
    except LookupError:
        raise HTTPException(status_code=404, detail="Lehel pole reakaste")
    except line_boxes.ConflictError as e:
        raise HTTPException(status_code=409, detail=e.code)
    return {"status": "ok", "review": entry.get("review")}


@router.get("/works/{work_id}/line-boxes/{filename}")
def get_line_boxes(work_id: str, filename: str, user=Depends(optional_user)):
    """Lehe reakastid töölauale. Roll < `LINE_FOLLOW_MIN_ROLE` või anonüümne → 403."""
    if user is None or not is_at_least(user.get("role", "contributor"), config.LINE_FOLLOW_MIN_ROLE):
        raise HTTPException(status_code=403, detail="Puudub õigus")
    work_dir = _work_dir(work_id)
    meta = load_work_metadata_by_id(work_id)
    if meta is None:
        raise HTTPException(status_code=503, detail="Teose metaandmeid ei saa praegu lugeda")
    if not can_read_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub õigus")
    name = _page_file(work_dir, filename)
    entry = line_boxes.load(work_dir)["pages"].get(name)
    if entry is None:
        raise HTTPException(status_code=404, detail="Lehel pole reakaste")
    # Vigaseks märgitud kirjet alla admini ei näidata: nagu poleks tuvastust.
    if (entry.get("review") or {}).get("state") == "bad" and not is_at_least(user.get("role", ""), "admin"):
        raise HTTPException(status_code=404, detail="Lehel pole reakaste")
    if line_boxes.page_state(entry, _image_sha(work_dir, name)) == "stale":
        return {"stale": True}
    return entry
