from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..auth import (create_session, delete_session, is_at_least, load_users, normalize_email,
                    require_token, set_own_email, verify_user)
from .. import config
from ..config import get_logger
from ..deps import get_json_data, get_user
from ..rate_limit import (
    check_account_lockout,
    check_rate_limit,
    clear_login_failures,
    get_client_ip,
    record_login_failure,
    refund_rate_limit,
)
from ..registration import (
    add_registration,
    create_user_from_invite,
    suggest_username_for_email,
    validate_invite_token,
)
from ..password_reset import complete_password_reset, validate_reset_token

# TODO: server/routers/auth.py (HTTP endpointid) ja server/auth.py (auth core)
# on sarnase nimega. Pärast main.py routeriteks jagamist kaaluda eraldi cleanup'is
# server/auth.py ümbernimetamist nt auth_ops.py/auth_service.py-ks.
logger = get_logger(__name__)
router = APIRouter()

# Autenditud Meilisearchi tenant-token on LÜHIAJALINE (S27-03): üksikut tokenit ei
# saa tühistada, seega väljalogimise, konto kustutamise või õiguste vähendamise järel
# kehtib juba antud token oma aegumiseni. 15 min piirab seda akent. Klient uuendab
# tokenit JWT `exp` järgi 5 min ette ja fookusesse tulekul (meiliTokenRefresh.ts);
# uuendus kontrollib sessiooni (S27-04). Varasem 24 h (juuli) oli vana kliendi
# 55-minutilise kontrolli vea ümbertöötamine — see viga on ammu parandatud.
USER_MEILI_TOKEN_TTL_SECONDS = 15 * 60
ANON_MEILI_TOKEN_TTL_SECONDS = 3600


@router.post("/login")
async def login(request: Request):
    client_ip = get_client_ip(request)
    # IP-põhine rate-limit (kaitse ühelt IP-lt tuleva brute-force'i vastu)
    allowed, retry_after = check_rate_limit(client_ip, "/login")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "message": f"Proovi uuesti {retry_after}s pärast"})
    data = await request.json()
    username = data.get("username", "").strip()
    # Konto-põhine lockout (kaitse credential-stuffingu vastu — palju IP-sid, üks konto)
    locked, acc_retry = check_account_lockout(username, client_ip)
    if locked:
        logger.warning(f"Login blokeeritud (konto lukus): username={username!r} ip={client_ip} retry_after={acc_retry}s")
        return JSONResponse(status_code=429, content={"status": "error", "message": f"Liiga palju ebaõnnestunud katseid. Proovi uuesti {acc_retry}s pärast"})
    # bcrypt on CPU-raske (~100ms) — event-loopis blokeeriks kõiki teisi päringuid.
    user = await run_in_threadpool(verify_user, username, data.get("password", ""))
    if user:
        clear_login_failures(username)
        # Õnnestunud sisselogimine ei kuluta IP-eelarvet (#762).
        refund_rate_limit(client_ip, "/login")
        from ..meilisearch_ops import generate_meili_token
        try:
            meili_token = generate_meili_token(user=user, ttl_seconds=USER_MEILI_TOKEN_TTL_SECONDS)
        except Exception as e:
            logger.info(f"Meili token genereerimine ebaõnnestus (test env?): {e}")
            meili_token = None
        return {
            "status": "success",
            "user": user,
            # Kirjutab püsikihi (ADR 0081) → threadpool, mitte event-loop (ADR 0002).
            "token": await run_in_threadpool(create_session, user),
            "meili_token": meili_token,
        }
    record_login_failure(username, client_ip)
    logger.warning(f"Ebaõnnestunud login: username={username!r} ip={client_ip}")
    return {"status": "error", "message": "Vale kasutajanimi või parool"}


@router.get("/account")
def get_account(user=Depends(get_user)):
    """Kasutaja enda konto andmed seadete jaoks. E-post ei ole sessioonis."""
    andmed = load_users().get(user["username"], {})
    return {"username": user["username"], "name": andmed.get("name", ""),
            "email": andmed.get("email", ""),
            # Server annab valmis tõeväärtuse — klient ei dubleeri rollireeglit (#897).
            "line_follow_enabled": is_at_least(user.get("role", "contributor"), config.LINE_FOLLOW_MIN_ROLE)}


@router.post("/account/email")
async def change_own_email(request: Request, user=Depends(get_user)):
    """Oma e-posti muutmine, kinnitus praeguse parooliga.

    E-post on parooli taastamise kanal — varastatud sessiooniga vahetus annaks
    konto üle. Vale parool läbib SAMA konto-lukustuse nagu sisselogimine,
    muidu oleks see lukustusest mööda viiv parooliarvamise tee.
    Vale parool = 403, MITTE 401: klient loeb tokeniga 401 sessiooni surmaks.
    """
    username = user["username"]
    client_ip = get_client_ip(request)
    locked, retry = check_account_lockout(username, client_ip)
    if locked:
        return JSONResponse(status_code=429, content={"detail": "locked", "retry_after": retry})
    data = await get_json_data(request)
    email = normalize_email(data.get("email"))
    if email is None:
        raise HTTPException(status_code=400, detail="invalid_email")
    # bcrypt ~100 ms → threadpool (ADR 0002).
    if not await run_in_threadpool(verify_user, username, data.get("password") or ""):
        record_login_failure(username, client_ip)
        logger.warning(f"E-posti muutmine: vale parool username={username!r} ip={client_ip}")
        raise HTTPException(status_code=403, detail="wrong_password")
    clear_login_failures(username)
    viga = await run_in_threadpool(set_own_email, username, email)
    if viga == "email_taken":
        raise HTTPException(status_code=409, detail="email_taken")
    if viga:
        raise HTTPException(status_code=400, detail=viga)
    logger.info(f"Kasutaja {username!r} muutis oma e-posti")
    return {"status": "success", "email": email}


@router.post("/verify-token")
async def verify_token(request: Request):
    # NB: See endpoint kasutab tahtlikult POST body tokenit, mitte Bearer päist.
    # Põhjus: endpoint verifitseerib tokenit iseennast — get_user() dependency
    # nõuaks kehtivat tokenit, mida me just kontrollima hakkame.
    data = await request.json()
    token = data.get("token", "").strip()
    user, error = require_token({"auth_token": token})
    if error:
        return {"status": "error", "valid": False, "message": error["message"]}
    return {"status": "success", "user": user, "valid": True}


@router.post("/logout")
async def logout(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            await run_in_threadpool(delete_session, token)   # püsikiht (ADR 0081)
    return {"status": "success"}


@router.get("/api/meili-token")
async def public_meili_token():
    """Anonüümne Meilisearchi tenant token — filter: is_public = true."""
    from ..meilisearch_ops import generate_meili_token
    try:
        token = generate_meili_token(user=None, ttl_seconds=ANON_MEILI_TOKEN_TTL_SECONDS)
        return {"token": token}
    except Exception as e:
        logger.info(f"Meili token genereerimine ebaõnnestus (test env?): {e}")
        return {"token": ""}


@router.post("/api/meili-token/refresh")
async def refresh_meili_token(request: Request):
    """Uuendab autentitud kasutaja Meilisearchi tokeni."""
    from ..meilisearch_ops import generate_meili_token
    # Sama aegumine ja õiguste hetktõmmis nagu muul API-l (ADR 0046).
    # Pelk get_session jätaks aegunud sessiooni taustapuhastuseni kehtima.
    user = await get_user(request)
    try:
        new_token = generate_meili_token(user=user, ttl_seconds=USER_MEILI_TOKEN_TTL_SECONDS)
        return {"token": new_token}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Token refresh ebaõnnestus: {e}")


@router.post("/register")
async def register(request: Request):
    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, "/register")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "message": "Liiga palju päringuid"})
    data = await request.json()
    if data.get("website"):
        return {"status": "success"}
    registration, error = await run_in_threadpool(
        add_registration,
        data.get("name", ""),
        data.get("email", ""),
        data.get("affiliation"),
        data.get("motivation", ""),
        gdpr_consent=bool(data.get("gdpr_consent")),
        language=data.get("language"),
        interest_collections=data.get("interest_collections"),
    )
    if not registration:
        raise HTTPException(status_code=400, detail=error)
    return {"status": "success", "id": registration["id"], "username": registration.get("username")}


@router.get("/register/username-preview")
async def register_username_preview(request: Request, email: str = ""):
    allowed, retry_after = check_rate_limit(get_client_ip(request), "/register/username-preview")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "message": "Liiga palju päringuid"},
                            headers={"Retry-After": str(retry_after)})
    email = email.strip().lower()
    if not email or "@" not in email:
        return {"status": "success", "username": ""}
    username = await run_in_threadpool(suggest_username_for_email, email)
    return {"status": "success", "username": username}


def _invite_info(token_data, error):
    if token_data:
        return {
            "status": "success",
            "valid": True,
            "email": token_data["email"],
            "username": token_data.get("username"),
            "name": token_data["name"],
            "expires_at": token_data["expires_at"],
        }
    return {"status": "error", "valid": False, "message": error}


@router.post("/invite/validate")
async def invite_validate(request: Request):
    """Valideerib kutsekoodi POST-i kehas (D11-06) — kood ei jõua URL-i ega logisse."""
    allowed, retry_after = check_rate_limit(get_client_ip(request), "/invite/validate")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "valid": False, "message": "Liiga palju päringuid"},
                            headers={"Retry-After": str(retry_after)})
    data = await request.json()
    token_data, error = await run_in_threadpool(validate_invite_token, (data.get("token") or "").strip())
    return _invite_info(token_data, error)


@router.get("/invite/{token}")
async def check_invite(token: str):
    """Üleminek: vahemälust laaditud vana kliendi jaoks. Uus klient kasutab
    `POST /invite/validate` (kood teerajas jõuab ligipääsulogisse, D11-06)."""
    token_data, error = await run_in_threadpool(validate_invite_token, token)
    return _invite_info(token_data, error)


@router.post("/invite/set-password")
async def set_password(request: Request):
    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, "/invite/set-password")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "message": "Liiga palju päringuid"})
    data = await request.json()
    new_user, error = await run_in_threadpool(
        create_user_from_invite, data.get("token", ""), data.get("password", "")
    )
    if not new_user:
        raise HTTPException(status_code=400, detail=error)
    return {"status": "success", "username": new_user["username"]}


@router.post("/reset/validate")
async def reset_validate(request: Request):
    """Valideerib parooli-reset tokeni (POST body, MITTE URL — token logidest väljas)."""
    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, "/reset/validate")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "valid": False, "message": "Liiga palju päringuid"})
    data = await request.json()
    token_data, error = await run_in_threadpool(
        validate_reset_token, (data.get("token") or "").strip()
    )
    if token_data:
        return {
            "status": "success",
            "valid": True,
            "username": token_data["username"],
            "name": token_data["name"],
            "expires_at": token_data["expires_at"],
        }
    return {"status": "error", "valid": False, "message": error}


@router.post("/reset/set-password")
async def reset_set_password(request: Request):
    """Seab reset-tokeni põhjal olemasolevale kasutajale uue parooli."""
    client_ip = get_client_ip(request)
    allowed, retry_after = check_rate_limit(client_ip, "/reset/set-password")
    if not allowed:
        return JSONResponse(status_code=429, content={"status": "error", "message": "Liiga palju päringuid"})
    data = await request.json()
    result, error = await run_in_threadpool(
        complete_password_reset, (data.get("token") or "").strip(), data.get("password", "")
    )
    if not result:
        raise HTTPException(status_code=400, detail=error)
    return {"status": "success", "username": result["username"]}
