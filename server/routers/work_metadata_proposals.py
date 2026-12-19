# server/routers/work_metadata_proposals.py
"""Agendi teose metaandmete ettepanekud (#935, ADR 0094).

Koodiga otspunktid (`source`, `submit`) on autentimata — kood on ainus õigus ja see annab
ainult väljade lugemise + ootel ettepaneku. Koodita küsija saab sama vastuse olenemata
sellest, kas teos on olemas (N19-06). Ülevaatus: superadmin (kõik) või agendi lipuga admin
(ainult oma koodiga tulnud, #869); kirjutusõigus `can_write_work`.
"""
import json

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from ..access_ops import can_write_work
from ..deps import proposal_scope, require_agent_access
from ..rate_limit import check_rate_limit, get_client_ip
from ..utils import find_directory_by_id
from ..work_sets_access import load_work_metadata_by_id
from .. import work_metadata_proposals as wmp

router = APIRouter()

_SUBMIT_KEYS = {"code", "work_id", "rows", "note"}
_CONFLICT_PREFIXES = ("stale", "handoff_used_up", "duplicate_field", "no_change")


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except wmp.ProposalError as e:
        code = str(e)
        status = 404 if code == "proposal_not_found" else 409 if code.startswith(_CONFLICT_PREFIXES) else 400
        raise HTTPException(status_code=status, detail=code)


def _rate(request: Request, key: str) -> None:
    allowed, retry = check_rate_limit(get_client_ip(request), key)
    if not allowed:
        raise HTTPException(status_code=429, detail="Liiga palju katseid", headers={"Retry-After": str(retry)})


def _code_work_dir(work_id) -> str:
    path = find_directory_by_id(work_id) if isinstance(work_id, str) else None
    if not path:
        # Sama vastus mis vigase koodi korral: teoste olemasolu ei saa kaardistada.
        raise HTTPException(status_code=400, detail="invalid_or_expired_handoff")
    return path


def _writable(work_id: str, user: dict) -> str:
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    meta = load_work_metadata_by_id(work_id)
    if meta is None:
        raise HTTPException(status_code=503, detail="Teose metaandmeid ei saa praegu lugeda")
    if not can_write_work(meta, user):
        raise HTTPException(status_code=403, detail="Puudub kirjutusõigus")
    return path


@router.post("/works/metadata-proposals/source")
def metadata_proposal_source(request: Request, body: dict = Body(...)):
    """MCP: väljade praegune vaade koodiga (`seen` alus); lugemine kasutuskorda ei kuluta."""
    _rate(request, "/works/metadata-proposals-source")
    if not isinstance(body, dict) or set(body) != {"code", "work_id"}:
        raise HTTPException(status_code=400, detail="Vigane päring")
    path = _code_work_dir(body["work_id"])
    return _call(wmp.read_source, body["code"], body["work_id"], path)


@router.post("/works/metadata-proposals/submit")
async def metadata_proposal_submit(request: Request):
    """MCP: ainult ootel ettepaneku talletamine; teost ei muudeta."""
    _rate(request, "/works/metadata-proposals-submit")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > wmp.MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Ettepanek on liiga suur")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Vigane JSON")
    if not isinstance(data, dict) or not {"code", "work_id", "rows"} <= set(data) <= _SUBMIT_KEYS:
        raise HTTPException(status_code=400, detail="Vigane ettepaneku kuju")
    path = await run_in_threadpool(_code_work_dir, data["work_id"])
    return await run_in_threadpool(_call, wmp.submit, data["code"], data["work_id"], path,
                                   data["rows"], data.get("note"))


@router.get("/works/{work_id}/metadata-proposals")
def metadata_proposals(work_id: str, user=Depends(require_agent_access())):
    return _call(wmp.list_for_work, work_id, _writable(work_id, user), user["username"],
                 see_all=proposal_scope(user))


@router.post("/works/{work_id}/metadata-proposals/decide")
def metadata_proposals_decide(work_id: str, background_tasks: BackgroundTasks,
                              body: dict = Body(...), user=Depends(require_agent_access())):
    """`{items: [{proposal_id, index}], action: "accept" | "reject"}` — valitud `set`-read = üks commit."""
    path = _writable(work_id, user)
    items = body.get("items")
    # Mitte-loend läheb muutmata `_parse_picks`-i → 400 `invalid_decision`, mitte 500 (D19-02).
    picks = ([(i.get("proposal_id"), i.get("index")) if isinstance(i, dict) else None for i in items]
             if isinstance(items, list) else items)
    return _call(wmp.decide, work_id, path, user["username"], picks, body.get("action"),
                 background_tasks=background_tasks, see_all=proposal_scope(user))
