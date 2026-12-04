# server/routers/work_exemplars.py
"""Teose eksemplaride otspunktid (ADR 0076). Eksemplarid muutuvad AINULT siin —
üldine /update-work-metadata lükkab `exemplars`-i ja `archive_refs`-i tagasi."""
import json
import os

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from ..access_ops import can_read_work, can_write_work
from ..deps import optional_user, proposal_scope, require_agent_access, require_role
from ..utils import find_directory_by_id
from ..work_sets_access import load_work_metadata_by_id
from .. import work_exemplars as we
from ..exemplar_images import image_previews
from ..exemplar_observations import observation_counts
from ..meili_doc import enumerate_page_images
from .. import exemplar_proposals as epp
from ..rate_limit import check_rate_limit, get_client_ip

router = APIRouter()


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
    except we.ExemplarError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


def _writable(work_id: str, user: dict) -> str:
    path, meta = _dir_and_meta(work_id)
    if not can_write_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub õigus selle teose eksemplare muuta")
    return path


def _exemplars_view(work_id: str, path: str, meta: dict, user) -> dict:
    """Ühe teose eksemplarivaade — üks tõde üksik- ja kogupäringule.

    Täielik leheloend KETTALT (mitte Meilist — selle sünk on asünkroonne, ADR 0013):
    eksemplari lehe teose lehtede võrk, kõrvutuse jada ja paari kehtivus loevad seda."""
    files = enumerate_page_images(path)
    stems = [os.path.splitext(f)[0] for f in files]
    exemplars = meta.get("exemplars") or []
    unknown = meta.get(we.UNKNOWN_FIELD) or []
    return {
        "exemplars": exemplars,
        "unknown_pages": unknown,
        "page_numbers": {s: i + 1 for i, s in enumerate(stems)},
        "page_files": files,
        "page_count": len(stems),
        "convolutes": we.resolve_convolutes(work_id, meta, user),
        # Eksemplari pildid (ADR 0079): kaardi pildiriba ilma eksemplari kohta eraldi päringuta.
        "images": image_previews(path, [x.get("id") for x in exemplars]),
        # Vaatlused (#696, ADR 0091): arv eksemplari kohta, ainult vaatlustega eksemplarid.
        "observations": observation_counts(path, [x.get("id") for x in exemplars]),
        # Pooleli lehestiku asendus (ADR 0089 p 6): „Lõpeta" nupp märgi põhjal.
        "replace_pending": _replace_pending(path),
    }


def _replace_pending(path: str):
    from ..replace_marker import read_marker
    m = read_marker(os.path.basename(os.path.normpath(path)))
    if not m:
        return None
    return {"upload_id": m.get("upload_id"), "phase": (m.get("progress") or {}).get("phase")}


def _promote_call(fn, *args, **kwargs):
    from .. import promote
    try:
        return fn(*args, **kwargs)
    except promote.PromoteError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "detail": e.detail})


@router.get("/admin/work/{work_id}/exemplars/{eid}/promote/preview")
def promote_preview(work_id: str, eid: str, user=Depends(require_role("admin"))):
    """Aluse vahetuse eelvaade (ADR 0089 p 6): lehtede päritolu, toimetatud lehed, salvestatavus."""
    from .. import promote
    path = _writable(work_id, user)
    return _promote_call(promote.preview, path, eid)


@router.post("/admin/work/{work_id}/exemplars/{eid}/promote")
def promote_start(work_id: str, eid: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    """Aluse vahetuse algus (ADR 0089 p 6): asendusrežiimis üleslaadimine eksemplari piltidest."""
    from .. import promote
    path = _writable(work_id, user)
    uid = _promote_call(promote.start, path, work_id, eid, body.get("unknown_target"),
                        body.get("confirmed_edited") or {}, user["username"],
                        confirmed_noted=body.get("confirmed_noted") or [])
    return {"upload_id": uid}


@router.post("/admin/work/{work_id}/replace/finish")
def replace_finish(work_id: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    """Pooleli lehestiku asenduse lõpetamine teose märgi järgi (ADR 0089 p 6). `upload_id`
    peab olema vaates näidatud oma; tulemus eraldi (`replaced` / `restored` / `cleared`)."""
    from ..upload import replace_recovery
    path = _writable(work_id, user)
    tulemus = replace_recovery.finish_for_work(path, str(body.get("upload_id") or ""))
    if tulemus not in replace_recovery.OK_RESULTS:
        raise HTTPException(status_code=409, detail={"code": tulemus})
    return {"result": tulemus}


@router.post("/admin/upload/{upload_id}/promote/confirm")
def promote_confirm(upload_id: str, body: dict = Body(...), user=Depends(require_role("admin"))):
    """Lõppkontrolli 409 järel uus kinnitus sama üleslaadimise juures (ADR 0089 p 6)."""
    from .. import promote
    from ..upload import state as upload_state
    from ..upload_ops import _valid_upload_id
    st = upload_state.read_state(upload_id) if _valid_upload_id(upload_id) else None
    if not st or not st.get("promote") or not st.get("replace_work_id"):
        raise HTTPException(status_code=404, detail={"code": "no_promote"})
    # Kirjutusõigus sihtteosele (ADR 0031) — roll üksi ei piisa.
    _writable(st["replace_work_id"], user)
    _promote_call(promote.confirm, upload_id, body.get("unknown_target"), body.get("confirmed_edited") or {},
                  body.get("confirmed_noted") or [])
    return {"status": "ok"}


@router.get("/works/{work_id}/exemplars")
def list_exemplars(work_id: str, user=Depends(optional_user)):
    """Eksemplarid, lehtede päritolu ja konvoluudi kaaslased.

    Vastus sõltub kasutajast (kaaslase `readable`) → EI lähe `server/cache.py`-sse.
    """
    path, meta = _dir_and_meta(work_id)
    if not can_read_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub ligipääs")
    return _exemplars_view(work_id, path, meta, user)


# Kogupäringu lagi: iga teos on kettalugemine (metaandmed + lehtede loend + pildid).
BATCH_MAX_WORKS = 50


@router.get("/exemplars/batch")
def list_exemplars_batch(work_ids: str, user=Depends(optional_user)):
    """Mitme teose eksemplarid ühe päringuga (`?work_ids=a,b,c`, kuni 50).

    Iga teos käib läbi SAMA õiguskontrolli nagu `GET /works/{id}/exemplars`; ühe teose
    tõrge (404/403/503) ei kuku kogu vastust — see tuleb `results[id].error` all.
    Vastus sõltub kasutajast → EI lähe `server/cache.py`-sse.
    """
    ids = list(dict.fromkeys(i.strip() for i in work_ids.split(",") if i.strip()))
    if not ids:
        raise HTTPException(status_code=400, detail="work_ids on tühi")
    if len(ids) > BATCH_MAX_WORKS:
        raise HTTPException(status_code=400, detail=f"Kuni {BATCH_MAX_WORKS} teost päringu kohta")
    results: dict = {}
    for wid in ids:
        try:
            path, meta = _dir_and_meta(wid)
            if not can_read_work(meta, user):
                raise HTTPException(status_code=403, detail="Puudub ligipääs")
            results[wid] = _exemplars_view(wid, path, meta, user)
        except HTTPException as e:
            results[wid] = {"error": {"status": e.status_code, "detail": e.detail}}
    return {"results": results}


@router.post("/works/{work_id}/exemplars", status_code=201)
def create(work_id: str, background_tasks: BackgroundTasks, body: dict = Body(...),
           user=Depends(require_role("admin"))):
    return _call(we.create_exemplar, _writable(work_id, user), body, user["username"], background_tasks)


@router.post("/works/{work_id}/exemplars/order")
def reorder(work_id: str, background_tasks: BackgroundTasks, body: dict = Body(...),
            user=Depends(require_role("admin"))):
    return {"exemplars": _call(we.reorder_exemplars, _writable(work_id, user), body.get("ids"),
                               user["username"], background_tasks)}


@router.post("/works/{work_id}/exemplars/page-origin")
def page_origin(work_id: str, background_tasks: BackgroundTasks, body: dict = Body(...),
                user=Depends(require_role("admin"))):
    """Body: `{stems: [...], origin: "unknown" | eksemplari id}` (ADR 0076 p 4)."""
    return _call(we.set_page_origin, _writable(work_id, user), body.get("stems"), body.get("origin"),
                 user["username"], background_tasks)


@router.put("/works/{work_id}/exemplars/{exemplar_id}")
def update(work_id: str, exemplar_id: str, background_tasks: BackgroundTasks, body: dict = Body(...),
           user=Depends(require_role("admin"))):
    return _call(we.update_exemplar, _writable(work_id, user), exemplar_id, body, user["username"],
                 background_tasks)


@router.delete("/works/{work_id}/exemplars/{exemplar_id}", status_code=204)
def delete(work_id: str, exemplar_id: str, background_tasks: BackgroundTasks,
           user=Depends(require_role("admin"))):
    _call(we.delete_exemplar, _writable(work_id, user), exemplar_id, user["username"], background_tasks)
    return Response(status_code=204)


# ── Agendi ettepanekud (#703, ADR 0076 §7, ADR 0058) ────────────────────────
# Superadmin või agendi lipuga admin (#869; nagu osade ja tekstide ettepanekud). Submit on autentimata:
# õigus on agendikood, mis ei anna teose kirjutusõigust.

_SUBMIT_KEYS = {"code", "work_id", "rows", "note"}


def _epp(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except epp.ProposalError as e:
        conflict = str(e).startswith(("stale", "duplicate"))
        raise HTTPException(status_code=409 if conflict else 400, detail=str(e))


@router.post("/works/exemplar-proposals/submit")
async def exemplar_proposal_submit(request: Request):
    """MCP: ainult ootel ettepaneku talletamine; teost ei muudeta."""
    allowed, retry = check_rate_limit(get_client_ip(request), "/works/exemplar-proposals-submit")
    if not allowed:
        raise HTTPException(status_code=429, detail="Liiga palju katseid", headers={"Retry-After": str(retry)})
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > epp.MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Ettepanek on liiga suur")
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Vigane JSON")
    if not isinstance(data, dict) or not {"code", "work_id", "rows"} <= set(data) <= _SUBMIT_KEYS \
            or not isinstance(data["work_id"], str):
        raise HTTPException(status_code=400, detail="Vigane ettepaneku kuju")
    path = await run_in_threadpool(find_directory_by_id, data["work_id"])
    if not path:
        # Sama vastus mis vigase koodi korral: autentimata küsija ei saa teoste olemasolu kaardistada.
        raise HTTPException(status_code=400, detail="invalid_or_expired_handoff")
    return await run_in_threadpool(_epp, epp.submit, data["code"], data["work_id"], path,
                                   data["rows"], data.get("note"))


@router.get("/works/{work_id}/exemplar-proposals")
def exemplar_proposals(work_id: str, user=Depends(require_agent_access())):
    return _epp(epp.list_for_work, work_id, _writable(work_id, user), user["username"],
                see_all=proposal_scope(user))


@router.post("/works/{work_id}/exemplar-proposals/decide")
def exemplar_proposals_decide(work_id: str, background_tasks: BackgroundTasks,
                              body: dict = Body(...), user=Depends(require_agent_access())):
    """`{items: [{proposal_id, index}], action: "accept" | "reject"}` — partii = üks commit."""
    path = _writable(work_id, user)
    picks = [(i.get("proposal_id"), i.get("index")) if isinstance(i, dict) else None
             for i in (body or {}).get("items") or []]
    return _epp(epp.decide, work_id, path, user["username"], picks, (body or {}).get("action"),
                background_tasks=background_tasks)



@router.get("/works/{work_id}/exemplar-notes")
def list_exemplar_notes(work_id: str, user=Depends(optional_user)):
    """Paaris eksemplari piltide märkmed (töölaud) ja lehe kommentaarid (kõrvutus), #888.

    Sync `def` (ADR 0002: kettalt lugemine). Vastus sõltub lugemisõigusest → EI lähe
    `server/cache.py`-sse.
    """
    from ..exemplar_notes import collect_work_notes
    path, meta = _dir_and_meta(work_id)
    if not can_read_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub ligipääs")
    return collect_work_notes(path, meta)
