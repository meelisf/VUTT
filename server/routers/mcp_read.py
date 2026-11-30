"""MCP-serveri read-only teed (töökollektsioonid).

MCP-l ei ole sessiooni: ta käib VUTT-i vastu Meili otsinguvõtmega. Kutsujaid on
kaks liiki:

- **Serveri otsinguvõti** (`MEILI_SEARCH_KEY`) näeb Meilis niikuinii KÕIKI teoseid
  ja antakse ainult adminile (`mcp/README.md`). Selle esitaja on siin admini
  õigustes — kogude piiramine võtme taga ei lisaks turvalisust.
- **Kõik muud** (ka väline kasutaja avaliku tenant-tokeniga,
  `scripts/mcp_tenant_token.py`) on ANONÜÜMSED: näevad ainult avalikke kogusid ja
  neist ainult avalikke teoseid — täpselt sama, mis sisselogimata veebikasutaja
  `GET /work-sets` kaudu. Tenant-token on Meili oma; backend ei tea, kellele see
  kuulub, seega õigusi selle järgi ei anta.

Õigusloogikat siin EI kirjutata: kasutatakse samu predikaate mis
`routers/work_sets.py`-s (`can_view_set`, `search_visible_work_ids`).
Vastus ei kanna `access`-i ega auditivälju (kasutajanimed).

`server/cache.py` on siin keelatud (ADR 0042): ID-loend sõltub kutsujast.
`Authorization` päist EI kasutata — see on sessioonitokeni koht (`deps.py`).
"""
import hmac
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import config
from ..work_sets_access import can_view_set, search_visible_work_ids
from ..work_sets_ops import list_work_sets, load_work_set

router = APIRouter()

KEY_HEADER = "X-Vutt-Search-Key"
MCP_USER = {"username": "mcp", "role": "admin"}


def mcp_caller(request: Request) -> Optional[dict]:
    """Admin ainult serveri võtme täpse vaste korral, muidu anonüümne (`None`).

    Võti loetakse kutse ajal, mitte mooduli laadimisel (testid ja env-muutus).
    Tühi serverivõti ei tohi tühja päisega kokku langeda → mõlemad nõuavad sisu.
    """
    server_key = config.MEILI_SEARCH_KEY or ""
    given = request.headers.get(KEY_HEADER, "")
    if server_key and given and hmac.compare_digest(given.encode(), server_key.encode()):
        return dict(MCP_USER)
    return None


@router.get("/mcp/work-sets")
def mcp_list_work_sets(user=Depends(mcp_caller)):
    out = []
    for ws in list_work_sets():
        if not can_view_set(ws, user):
            continue
        out.append({
            "id": ws["id"],
            "name": ws.get("name"),
            "description": ws.get("description"),
            "status": ws.get("status", "active"),
            "visibility": ws.get("visibility"),
            "count": len(search_visible_work_ids(ws, user)),
        })
    return {"status": "success", "work_sets": out}


@router.get("/mcp/work-sets/{set_id}/works")
def mcp_work_set_works(set_id: str, user=Depends(mcp_caller)):
    ws = load_work_set(set_id)
    # Nähtamatu kogu = puuduv kogu: vastus ei tohi avaldada olemasolu (nagu veebis).
    if ws is None or not can_view_set(ws, user):
        raise HTTPException(status_code=404, detail="Töökollektsiooni ei leitud")
    ids = search_visible_work_ids(ws, user)
    return {"status": "success", "work_ids": ids, "count": len(ids)}
