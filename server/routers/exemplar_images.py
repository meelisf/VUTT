# server/routers/exemplar_images.py
"""Eksemplari piltide otspunktid (ADR 0079). Nähtavus = teose nähtavus:
lugemine `can_read_work`, kirjutus `can_write_work` + admin (nagu eksemplarid)."""
import json
import mimetypes

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse

from ..access_ops import can_read_work, can_write_work
from ..deps import optional_user, require_role
from ..exemplar_image_files import MAX_UPLOAD_BYTES
from ..utils import find_directory_by_id
from ..work_sets_access import load_work_metadata_by_id
from .. import exemplar_images as ei
from .. import exemplar_import as eimp

router = APIRouter()

MAX_FILES_PER_REQUEST = 200


def _dir_and_meta(work_id: str):
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    meta = load_work_metadata_by_id(work_id)
    if meta is None:
        raise HTTPException(status_code=503, detail="Teose metaandmeid ei saa praegu lugeda")
    return path, meta


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ei.ExemplarImagesError as e:
        if e.status == 409 and e.current is not None:
            raise HTTPException(status_code=409, detail={"message": str(e), "current": e.current})
        raise HTTPException(status_code=e.status, detail=str(e))


def _readable(work_id: str, eid: str, user) -> str:
    path, meta = _dir_and_meta(work_id)
    if not can_read_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub ligipääs")
    if not any(x.get("id") == eid for x in meta.get("exemplars") or []):
        raise HTTPException(status_code=404, detail="Eksemplari ei leitud")
    return path


def _writable(work_id: str, user) -> str:
    path, meta = _dir_and_meta(work_id)
    if not can_write_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub õigus selle teose eksemplare muuta")
    return path


@router.get("/works/{work_id}/exemplars/{eid}/images")
def get_images(work_id: str, eid: str, user=Depends(optional_user)):
    """Manifest. Vastus sõltub lugemisõigusest → EI lähe `server/cache.py`-sse."""
    path = _readable(work_id, eid, user)
    return ei.clean_manifest(_call(ei.read_manifest, path, eid))


@router.post("/works/{work_id}/exemplars/{eid}/images")
def upload_images(work_id: str, eid: str, files: list[UploadFile] = File(...),
                  source: str = Form("{}"), user=Depends(require_role("admin"))):
    path = _writable(work_id, user)
    try:
        src = json.loads(source or "{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Vigane allikas")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(status_code=413, detail="Liiga palju faile korraga")
    items = []
    for f in files:
        content = f.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"Fail on liiga suur: {f.filename}")
        items.append((content, src))
    return _call(ei.add_uploads, path, eid, items, user["username"])


# Impordi teed enne `{image_id}`-teid: `import-ada` ei ole pildi ID.
@router.post("/works/{work_id}/exemplars/{eid}/images/import-ada")
def start_ada_import(work_id: str, eid: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    """`{handle, from?, to?}` — 1-põhine lehevahemik liidetud PDF-is. Taustatöö."""
    path = _writable(work_id, user)
    import_id = _call(eimp.start_import, path, eid, body.get("handle"), body.get("from"), body.get("to"),
                      user["username"], set_url=body.get("set_url", True) is not False)
    return {"import_id": import_id}


@router.get("/works/{work_id}/exemplars/{eid}/images/import-ada/{import_id}")
def ada_import_status(work_id: str, eid: str, import_id: str, user=Depends(require_role("admin"))):
    path = _writable(work_id, user)
    return _call(eimp.import_status, path, eid, import_id)


@router.patch("/works/{work_id}/exemplars/{eid}/images")
def patch_images(work_id: str, eid: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    path = _writable(work_id, user)
    return _call(ei.patch_images, path, eid, body.get("revision"), body.get("images"), user["username"])


@router.delete("/works/{work_id}/exemplars/{eid}/images/{image_id}")
def delete_image(work_id: str, eid: str, image_id: str, revision: int,
                 user=Depends(require_role("admin"))):
    path = _writable(work_id, user)
    return _call(ei.delete_image, path, eid, image_id, revision, user["username"])


@router.get("/works/{work_id}/exemplars/{eid}/images/{image_id}/original")
def get_original(work_id: str, eid: str, image_id: str, user=Depends(optional_user)):
    path = _readable(work_id, eid, user)
    file_path, url = _call(ei.original_path, path, eid, image_id)
    if url:
        return RedirectResponse(url, status_code=302)
    media = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    return FileResponse(file_path, media_type=media, filename=file_path.rsplit("/", 1)[-1])


# ── Vesimärgi vaatlused (#696 etapp 3, ADR 0091) ─────────────────────────────

def _obs_call(fn, *args, **kwargs):
    from .. import exemplar_observations as eo
    try:
        return fn(*args, **kwargs)
    except eo.ObservationsError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    except ei.ExemplarImagesError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.get("/works/{work_id}/exemplars/{eid}/observations")
def get_observations(work_id: str, eid: str, user=Depends(optional_user)):
    """Vaatlused. Vastus sõltub lugemisõigusest → EI lähe `server/cache.py`-sse."""
    from .. import exemplar_observations as eo
    path = _readable(work_id, eid, user)
    return _obs_call(eo.read_observations, path, eid)


@router.post("/works/{work_id}/exemplars/{eid}/observations/import")
def import_observations(work_id: str, eid: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    """Korduskindel import (paber.ut.ee): olemasolevat vaatlust ei muudeta."""
    from .. import exemplar_observations as eo
    path = _writable(work_id, user)
    return _obs_call(eo.import_observations, path, eid, body.get("items"), user["username"])
