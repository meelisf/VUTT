"""
Ühised FastAPI dependency'd autentimiseks ja JSON-body lugemiseks.

Need on tõstetud ``server/main.py``-st Faas 0 refaktoreeringus
(``docs/_archive/REFACTOR_main_py_2026-06-25.md``), et luua üks tõene allikas
auth-dependency'dele, mida kõik domeeni-routerid saavad jagada.

Semantika (main.py päritolu):
- ``get_user``: loeb tokeni AINULT ``Authorization: Bearer`` headerist.
  Sessioonitoken ei käi URL-is (jääks access-logi, #764); ``<img src>`` tüüpi
  admini-GET-id kasutavad ``admin_image_access``-i (lühiajaline pilet).
- ``optional_user``: loeb tokeni ``Authorization`` headerist; tagastab ``None``
  anonüümsele. Ei nõua autentimist. Kasutaja on sama mis ``get_user``-il.
- ``optional_user_or_401``: nagu eelmine, aga kaasa antud surnud token → 401
  (töökollektsioonid: anonüümne 404 näitas „ligipääs kadus").

Need on AINSAD kutsuja-lugejad (#356). Prosopograafia routeri oma ``_get_user``
(luges tokeni ka JSON-kehast) ja ``_optional_user`` (ainult ``?token=``) on
kustutatud. Valvur: ``tests/test_token_lugeja_uks_reegel.py``.
"""

from fastapi import HTTPException, Request

from . import image_tickets
from .auth import has_agent_access, is_at_least, require_token, session_is_valid, token_key


async def get_user(request: Request, min_role: str = "contributor"):
    """Ühtne autentimine: Authorization: Bearer <token> header."""
    token = None

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()

    if not token:
        raise HTTPException(status_code=401, detail="Autentimine nõutud")

    user, error = require_token({"auth_token": token}, min_role=min_role)
    if error:
        raise HTTPException(status_code=401, detail=error["message"])
    # Piiratud agendi üleandmine seotakse just selle sessiooniga; toortoken
    # jääb deps.py-sse ega jõua domeeni endpointi või ajutisse andmebaasi.
    # Sama võti, millega sessioon on hoidlas (ADR 0081).
    request.state.session_fingerprint = token_key(token)
    return user


def require_role(role: str):
    """FastAPI dependency factory: nõuab vähemalt antud rolli."""
    async def role_dependency(request: Request):
        return await get_user(request, min_role=role)
    return role_dependency


def require_agent_access():
    """Agendikood ja ettepanekute ülevaatus (ADR 0058, #869): superadmin või
    agendi lipuga admin (`auth.has_agent_access`). Liputa admin → 403."""
    async def dependency(request: Request):
        user = await get_user(request, min_role="admin")
        if not has_agent_access(user):
            raise HTTPException(status_code=403, detail="agent_access_required")
        return user
    return dependency


def proposal_scope(user: dict) -> bool:
    """`see_all` ettepanekuhoidlatele: superadmin näeb kõigi kasutajate ettepanekuid,
    admin ainult enda koodiga tulnuid (#869)."""
    return is_at_least(user.get("role") or "contributor", "superadmin")


def admin_image_access(kind: str, param: str):
    """Dependency admini `<img src>` otspunktile: kehtiv pilet SELLE ulatuse
    kohta (`{kind}:{tee-parameeter}`, vt `image_tickets.py`) VÕI admini päis."""
    async def dependency(request: Request):
        scope = f"{kind}:{request.path_params.get(param, '')}"
        q = request.query_params
        if image_tickets.is_valid(scope, q.get("exp"), q.get("sig")):
            return None
        return await get_user(request, min_role="admin")
    return dependency


async def get_json_data(request: Request) -> dict:
    """Päringu keha JSON-objektina; vigane JSON või muu tüüp → 400.

    Ruuter ei kutsu `request.json()`-it otse: käsitlemata viga annaks 500 ja kirje
    admini vealogisse, ka sisselogimata päringu peale (D22-02). Erandid, mis vigast
    keha ise käsitlevad, on loetletud valvuris `tests/test_vigane_json_keha.py`.
    """
    try:
        data = await request.json()
    except (ValueError, RecursionError):   # sh JSONDecodeError, UnicodeDecodeError
        raise HTTPException(status_code=400, detail="Vigane JSON")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Vigane JSON")
    return data


def json_str(data: dict, key: str) -> str:
    """Tekstiväli kehast; puuduv või null → "", muu tüüp → 400."""
    value = data.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail=f"Vigane väli: {key}")
    return value


def optional_user(request: Request):
    """
    Tagastab autentitud kasutaja või ``None`` anonüümsele päringule. Erinevalt
    ``get_user``-st ei tõsta 401.

    Kasutaja on SAMA mis ``get_user``-il (``require_token``: sessiooni
    hetktõmmis + aegumine, ADR 0081) — ainult puudumise käitumine erineb. Varem
    kirjutas see ``allowed_collections``-i üle värskest ``users.json``-ist ega
    kontrollinud aegumist: kaks lugejat andsid sama tokeni peale eri vastuse.
    Sessioon on õiguste ainus tõde, sest iga õigusvälja kirjutus katkestab
    sessiooni (ADR 0046, valvur ``test_oigusvalja_kirjutus_katkestab_sessiooni``).

    NB: on teadlikult SYNC (mitte async) — osa callereid (viewer-token,
    download, SEO meta) kutsub seda otse, ilma ``await``-ta.
    """
    token_str = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token_str:
        return None
    user, error = require_token({"auth_token": token_str})
    if error:
        return None
    return dict(user)


def optional_user_or_401(request: Request):
    """
    Nagu ``optional_user``, aga KAASA ANTUD surnud tokeniga tõstab 401.

    Tokenita päring on anonüümne (``None``). Surnud sessioon ei ole anonüümne
    kasutaja: privaatse ressursi „ei leitud" (404) näitaks kasutajale
    „ligipääs kadus", aga klient avab sisselogimise ainult 401 peale
    (``apiClient.ts``). Kasuta seda seal, kus anonüümne vastus erineb
    sisselogitu omast ja viga oleks muidu vaikne (töökollektsioonid).

    ``optional_user`` jääb leebeks: avalikud teed (viewer-token, allalaadimine,
    SEO meta) peavad aegunud tokeniga ka edasi anonüümselt töötama.
    """
    token_str = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token_str:
        return None
    user, error = require_token({"auth_token": token_str})
    if error:
        raise HTTPException(status_code=401, detail=error["message"])
    return dict(user)


def has_valid_session(headers: dict) -> bool:
    """ASGI päiste (baidid) põhjal: kas päringul on KEHTIV sessioon? (#786)

    Liikluse vahevara jaoks: tokenit loeb ainult see moodul. Ainult lugev —
    sessiooni ei pikendata. Puuduv, vigane või aegunud token = väär.
    """
    raw = (headers.get(b"authorization") or b"").decode("latin-1")
    token = raw.removeprefix("Bearer ").strip()
    return session_is_valid(token)


def parse_items(body: dict):
    """Ettepanekuotsuse `items: [{proposal_id, index}]` → paarid hoidlale.

    Ühine kolmele ettepanekuliigile (D22-03). Mitte-loend läheb muutmata edasi:
    hoidla vastab `invalid_decision` (400), mitte 500 (D19-02).
    """
    items = body.get("items")
    if not isinstance(items, list):
        return items
    return [(i.get("proposal_id"), i.get("index")) if isinstance(i, dict) else None for i in items]
