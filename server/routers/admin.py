import json
import os
import shutil
import threading
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from ..auth import (
    apply_collection_rights_delta,
    can_manage_user,
    delete_user,
    get_all_users,
    set_agent_access,
    update_user_role,
)
from ..config import BASE_DIR, PUBLIC_BASE_URL, get_logger
from .. import image_tickets
from ..deps import admin_image_access, get_json_data, require_role
from ..git_ops import (
    clear_git_failures,
    delete_work_from_git,
    get_git_failures,
    get_user_activity,
    run_git_fsck,
)
from ..history_thumbs import ajaloo_pisipilt
from ..image_history import muudetud_pildid
from ..mail_templates import format_mail_date, render_mail
from ..mailer import send_mail
from ..meilisearch_ops import delete_work_from_meilisearch
from ..people_ops import get_refresh_status, refresh_all_people_safe
from ..registration import (
    INVITE_EXPIRY_HOURS,
    create_invite_token,
    get_registration_by_id,
    load_pending_registrations,
    update_registration_status,
)
from ..password_reset import RESET_TOKEN_TTL_HOURS, create_reset_token
from ..trash_ops import list_deleted_pages, list_deleted_works, restore_deleted_page, restore_deleted_work
from ..user_language import get_user_language, normalize_language
from ..utils import build_work_id_cache, find_directory_by_id

logger = get_logger(__name__)

router = APIRouter()


def _render_and_send(template: str, language: str, to: str, **context) -> dict:
    """Renderdab kirja ja üritab selle ära saata. EI VISKA.

    Tagastab vastuse-fragmendi (`mail_subject`, `mail_body`, `mail_sent`,
    `mail_error`). Mõlemad pooled on tahtlikult vigatolerantsed: kutse- või
    taastelink on selleks hetkeks juba loodud ja kettal, seega oleks katmata
    500 halvem kui kirjata vastus — admin kaotaks lingi, mis päriselt eksisteerib
    (ADR 0033 täiendus, ADR 0034).

    Mall renderdatakse ALATI, ka õnnestunud saatmise korral: `mail_body` on
    admini käsitsi-varutee (mailto/kopeeri), kui kiri jääb kuhugi kinni.

    Blokeeriv (faililugemine + SMTP) — kutsu `run_in_threadpool` kaudu.
    """
    try:
        subject, body = render_mail(template, language, **context)
    except (FileNotFoundError, ValueError, KeyError) as e:
        logger.error("Kirja renderdus ebaõnnestus (mall=%s, keel=%s): %s", template, language, e)
        return {"mail_sent": False, "mail_error": f"Kirjamalli renderdus ebaõnnestus: {e}"}

    ok, error = send_mail(to, subject, body)
    return {"mail_subject": subject, "mail_body": body, "mail_sent": ok, "mail_error": error}



@router.get("/admin/usage-stats")
def admin_usage_stats(days: int = 30, user=Depends(require_role("admin"))):
    """Kasutusstatistika (#855): nginxi logi päevakokkuvõtted, mille kirjutab
    hosti cron (`scripts/usage_stats.py`). Sync route — loeb kettalt (ADR 0002).
    """
    from .. import usage_stats as us
    return {"status": "success", **us.with_labels(us.aggregate(us.load_days(), days), user)}


@router.get("/admin/traffic")
def admin_traffic(user=Depends(require_role("superadmin"))):
    """Backendi liikluse minutigraafik (24 h, mälus) + häirete ajalugu (#786).

    Ainult superadmin: häired lähevad ainult talle, teistel pole sellega midagi
    peale hakata. Sync route — häirete ajalugu loetakse kettalt (ADR 0002).
    """
    from .. import traffic_monitor as tm
    return {
        "status": "success",
        "minutes": tm.snapshot(),
        "alerts": tm.list_alerts(),
        "thresholds": {
            "rps": tm.TRAFFIC_ALERT_RPS,
            "minutes": tm.TRAFFIC_ALERT_MINUTES,
            "min_minutes": tm.TRAFFIC_ALERT_MIN_MINUTES,
            "slow_share": tm.TRAFFIC_SLOW_SHARE,
            "slow_min": tm.TRAFFIC_SLOW_MIN,
            "slow_seconds": tm.SLOW_SECONDS,
            "error_share": tm.TRAFFIC_5XX_SHARE,
            "error_min": tm.TRAFFIC_5XX_MIN,
            "cooldown_hours": tm.TRAFFIC_ALERT_COOLDOWN // 3600,
        },
    }


@router.get("/admin/ocr/providers")
def admin_ocr_providers(user=Depends(require_role("superadmin"))):
    """Millised OCR-pakkujad on saadaval. VÕTIT EGA SELLE OSA EI TAGASTATA KUNAGI —
    ainult `enabled` ja mudeli nimi. Ilma selle endpointita ilmuks nupp ka siis, kui
    võtit pole, ja kukuks alles vajutusel."""
    from ..config import GEMINI_OCR_MODEL, gemini_enabled
    return {"status": "success",
            "gemini": {"enabled": gemini_enabled(), "model": GEMINI_OCR_MODEL}}


# sync def → Starlette jooksutab threadpool'is (faililugemine ei blokeeri event-loopi)
@router.post("/admin/registrations")
def admin_registrations(user=Depends(require_role("admin"))):
    return {"status": "success", "registrations": load_pending_registrations()["registrations"]}


@router.post("/admin/registrations/approve")
async def approve_registration(request: Request, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    reg = await run_in_threadpool(get_registration_by_id, data.get("registration_id"))
    if not reg or reg["status"] != "pending":
        raise HTTPException(status_code=400, detail="Vigane taotlus")
    # CAS: update muudab ainult `pending` kirjet — paralleelne teine admin saab 400,
    # mitte teist kutset.
    if not await run_in_threadpool(update_registration_status, reg["id"], "approved", user["username"]):
        raise HTTPException(status_code=400, detail="Vigane taotlus")
    # Roll ja kirjutamisulatus valitakse SIIN, mitte hiljem kaheastmeliselt —
    # create_invite_token piirab rolli sisemiselt (contributor, editor); admin
    # ei saa kutselingi kaudu tekitada admin- ega superadmin-kontot.
    # Keele valib taotleja; admin saab selle enne kutse loomist üle kirjutada
    # (nt väliskülaline, kes täitis vormi eestikeelsel lehel).
    language = normalize_language(data.get("language") or reg.get("language"))
    token_data = await run_in_threadpool(
        create_invite_token, reg["email"], reg["name"], user["username"],
        username=reg.get("username"),
        # `role` võtme PUUDUMINE (None) ja OLEMAS-AGA-TUNDMATU väärtus on
        # create_invite_token'ile erinev signaal (leid 5, ADR 0031) — ÄRA
        # anna siin vaikeväärtust "editor", muidu kaob see vahe juba enne
        # sinnajõudmist.
        role=data.get("role"),
        edit_collections=data.get("edit_collections", []),
        language=language,
    )
    # `lang` kannab saaja keele lehele: kiri on tema keeles, aga brauser, kus ta
    # lingi avab, võib olla kolmandas keeles ja sisse ta veel loginud ei ole
    # (`user_settings` keelt seega ei ole). Vt `utils/detectLanguage.ts`.
    # Kood FRAGMENDIS (D11-06, #921): fragment ei jõua serveri ligipääsulogisse ega
    # Referer'isse. `lang` jääb päringusse — see ei ole saladus ja keeletuvastus loeb seda.
    invite_url = f"/set-password?lang={language}#token={token_data['token']}"
    invite_absolute_url = f"{PUBLIC_BASE_URL}{invite_url}"
    response = {
        "status": "success",
        "invite_token": token_data["token"],
        "invite_url": invite_url,
        "invite_absolute_url": invite_absolute_url,
        "expires_at": token_data["expires_at"],
        "email": token_data["email"],
        "username": token_data["username"],
        "name": token_data["name"],
        "role": token_data["role"],
        "edit_collections": token_data["edit_collections"],
        "language": language,
    }
    # Kiri renderdatakse serveris ja saadetakse ära: üks tekstiallikas nii
    # saatjale kui admini mailto-varuteele. Mõlemad on blokeeriv I/O
    # (faililugemine + SMTP), seega threadpool'i (ADR 0002).
    #
    # Selleks ajaks on taotlus juba "approved" ja token kettal (ADR 0033
    # täiendus) — puuduv mall on programmeerimisviga ja render_mail PEAB
    # selle kohal viskama (nii käitub ka test_mail_templates.py), aga siin,
    # kutsuja poolel, oleks katmata 500 halvem kui kirjata vastus: klient
    # saaks vea, kuigi kutse on juba tekkinud, ja taotlus kaoks pending-
    # nimekirjast jäädavalt nähtamatuks (kordus annab 400). Sama loogika
    # kehtib saatmisvea kohta (ADR 0034) — degradeerume nähtavalt, kopeeritav
    # link jääb tööle.
    response.update(await run_in_threadpool(
        _render_and_send,
        "invite",
        language,
        token_data["email"],
        name=token_data["name"],
        username=token_data["username"],
        url=invite_absolute_url,
        expires_hours=INVITE_EXPIRY_HOURS,
        # Taotluse kuupäev on kontekst, mida massipostitajal ei ole: saaja saab
        # kirja seostada oma enda tegevusega. Vormindab KUTSUJA saaja keeles
        # (mail_templates docstring) — mall ei tohi `datetime`-i näha.
        submitted_on=format_mail_date(reg.get("submitted_at"), language),
    ))
    return response


# Tagasilükkamise põhjuse lagi: kiri, mitte essee. Varutee on kopeeritav tekst,
# mitte mailto: (vaba tekst ei mahuks kindlalt MAILTO_BUDGET-i).
REJECT_REASON_MAX = 1000


@router.post("/admin/registrations/reject")
async def reject_registration(request: Request, user=Depends(require_role("admin"))):
    """Lükkab taotluse tagasi; põhjuse korral saadab taotlejale kirja.

    Põhjus on valikuline. Tühi põhjus = vaikne tagasilükkamine (spämm — kirja
    ei saadeta). Põhjus on inimese kirjutatud tekst ja läheb kirja muutmata
    (ADR 0033 p 1); malli raam on taotleja keeles, admin võib keele üle
    kirjutada nagu kinnitamisel.
    """
    data = await get_json_data(request)
    reason = (data.get("reason") or "").strip()
    if len(reason) > REJECT_REASON_MAX:
        raise HTTPException(status_code=400, detail=f"Põhjus on liiga pikk (üle {REJECT_REASON_MAX} märgi)")
    reg = await run_in_threadpool(
        update_registration_status, data.get("registration_id"), "rejected", user["username"],
        reason or None,
    )
    if not reg:
        raise HTTPException(status_code=400, detail="Vigane taotlus")
    response = {"status": "success", "email": reg["email"], "name": reg["name"]}
    if not reason:
        return response
    language = normalize_language(data.get("language") or reg.get("language"))
    # Taotlus on juba „rejected" — kirja tõrge ei tohi seda 500-ks muuta;
    # admin saab kirjateksti kopeerimiseks (ADR 0034).
    response.update(await run_in_threadpool(
        _render_and_send,
        "registration_rejected",
        language,
        reg["email"],
        name=reg["name"],
        reason=reason,
        submitted_on=format_mail_date(reg.get("submitted_at"), language),
    ))
    return response


@router.post("/admin/users")
async def admin_users(user=Depends(require_role("admin"))):
    return {"status": "success", "users": get_all_users()}


@router.get("/admin/users/activity")
async def admin_users_activity(user=Depends(require_role("admin"))):
    """Iga kasutaja viimane muudatus (#318, spekk §1).

    Viimane MUUDATUS tähendab git-commit'i, mitte viimast sisselogimist.
    Blokeeriv git-töö käib threadpool'is (ADR 0002); vastus tuleb TTL-vahemälust,
    seega üks logiläbimine 300 s kohta, mitte üks päringu kohta.
    """
    usernames = [u["username"] for u in get_all_users()]
    activity = await run_in_threadpool(get_user_activity, usernames)
    return {"status": "success", "activity": activity}


@router.post("/admin/users/update-role")
async def admin_update_role(request: Request, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    success, message = await run_in_threadpool(
        update_user_role, data.get("username"), data.get("new_role"), user
    )
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"status": "success"}


@router.post("/admin/users/collection-rights")
async def admin_collection_rights(request: Request, user=Depends(require_role("admin"))):
    """Kollektsiooniõiguste delta (ADR 0043 p2).

    Mõlemad kliendivaated (kasutajadetail ja kogu ligipääsupaneel) kasutavad
    seda sama toimingut — paralleelset õiguste kirjutusteed ei looda.
    Vastuses on KINNITATUD lõppolek ainult puudutatud kasutajate kohta.
    """
    data = await get_json_data(request)
    success, message, users_state = await run_in_threadpool(
        apply_collection_rights_delta, data.get("changes"), user)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"status": "success", "users": users_state}


@router.post("/admin/users/agent-access")
async def admin_agent_access(request: Request, user=Depends(require_role("superadmin"))):
    """Superadmin annab adminile agendi ligipääsu või võtab selle (#869, ADR 0058)."""
    data = await get_json_data(request)
    success, message = await run_in_threadpool(
        set_agent_access, data.get("username"), data.get("enabled"), user)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"status": "success"}


@router.post("/admin/users/delete")
async def admin_delete_user(request: Request, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    success, message = await run_in_threadpool(delete_user, data.get("username"), user)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"status": "success"}


@router.post("/admin/users/reset-password")
async def admin_reset_password(request: Request, user=Depends(require_role("admin"))):
    """Genereerib olemasolevale kasutajale ühekordse parooli-taastamise lingi.

    Privileegide eskaleerumise kaitse: admin ei tohi lähtestada võrdse/kõrgema
    õigusega kasutajat (sh teist admini), v.a iseennast.
    """
    from ..auth import load_users
    data = await get_json_data(request)
    target = (data.get("username") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Kasutajanimi puudub")

    users = load_users()
    if target not in users:
        raise HTTPException(status_code=404, detail="Kasutajat ei leitud")

    if target != user["username"] and not can_manage_user(user["role"], users[target].get("role", "contributor")):
        raise HTTPException(status_code=403, detail="Ei saa lähtestada võrdse või kõrgema õigusega kasutajat")

    token_data, error = await run_in_threadpool(create_reset_token, target, user["username"])
    if not token_data:
        raise HTTPException(status_code=400, detail=error)

    # Keel tuleb `get_user_language`-ist, MITTE `users.json`-i väljalt otse:
    # kasutaja, kes on Seadetes keelt vahetanud, saab kirja selles keeles
    # (ADR 0033). Sama keel läheb `lang`-iga lehele kaasa.
    language = await run_in_threadpool(get_user_language, target)
    reset_url = f"/set-password?reset=1&lang={language}#token={token_data['token']}"  # D11-06
    reset_absolute_url = f"{PUBLIC_BASE_URL}{reset_url}"
    response = {
        "status": "success",
        "reset_url": reset_url,
        "reset_absolute_url": reset_absolute_url,
        "expires_at": token_data["expires_at"],
        "username": token_data["username"],
        "name": token_data["name"],
    }

    email = (users[target].get("email") or "").strip()
    if not email:
        # Vana kirje ilma e-postita: link on olemas, kanalit ei ole. Vaikselt
        # "saatmata" jätmine näeks admini ekraanil välja nagu saatmisviga.
        response.update({"mail_sent": False,
                         "mail_error": "Kasutajal ei ole e-posti aadressi"})
        return response

    response.update(await run_in_threadpool(
        _render_and_send,
        "password_reset",
        language,
        email,
        name=token_data["name"] or target,
        username=token_data["username"],
        url=reset_absolute_url,
        expires_hours=RESET_TOKEN_TTL_HOURS,
        # Parooli taastamine on ainus meie kiri, mille tegevust saaja ISE ei
        # algatanud — seega peab kirjas seisma, kes ja millal. Ilma selleta on
        # see kiri saaja jaoks eristamatu ründest.
        initiated_by=user["username"],
        initiated_on=format_mail_date(datetime.now(), language),
    ))
    return response


@router.post("/admin/trash")
def admin_trash(user=Depends(require_role("admin"))):
    return {"status": "success", "items": list_deleted_works()}


@router.post("/admin/trash/{work_id}/restore")
def admin_trash_restore(work_id: str, user=Depends(require_role("admin"))):
    res = restore_deleted_work(work_id, username=user["username"])
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res["error"])
    return {"status": "success", "title": res.get("title")}


@router.get("/admin/work/{work_id}/metadata")
def admin_work_metadata(work_id: str, user=Depends(require_role("admin"))):
    """Tagastab teose _metadata.json sisu."""
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    meta_path = os.path.join(path, "_metadata.json")
    if not os.path.exists(meta_path):
        raise HTTPException(status_code=404, detail="Metaandmete fail puudub")
    with open(meta_path, "r", encoding="utf-8") as f:
        return json.load(f)


@router.get("/admin/image-ticket")
def admin_image_ticket(scope: str, user=Depends(require_role("admin"))):
    """Lühiajaline pilet admini `<img src>` piltidele ühe ulatuse piires
    (`upload:<id>` | `work:<id>`). Sessioonitoken ei käi URL-is (#764)."""
    if not image_tickets.is_valid_scope(scope):
        raise HTTPException(status_code=400, detail="Vigane ulatus")
    return image_tickets.issue(scope)


@router.get("/admin/work/{work_id}/history-thumb/{kind}/{filename}")
def admin_history_thumb(work_id: str, kind: str, filename: str,
                        _=Depends(admin_image_access("work", "work_id"))):
    """Pisipilt prügikasti või originaalide kaustast.

    `<img src>` ei saa saata Authorization päist — klient lisab pileti
    (`?exp=&sig=`, `GET /admin/image-ticket`), mitte sessioonitokenit (#764).
    """
    try:
        # ALGNE failinimi, mitte basename: valideerimine kuulub abifunktsiooni,
        # ja basename siin peidaks vigase sisendi tema eest ära.
        tee = ajaloo_pisipilt(work_id, kind, filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not tee:
        raise HTTPException(status_code=404)
    return FileResponse(tee, media_type="image/jpeg", headers={
        "Cache-Control": "private, max-age=86400, immutable",
    })


@router.get("/admin/work/{work_id}/modified-images")
def admin_modified_images(work_id: str, user=Depends(require_role("admin"))):
    """Lehed, mille pilti on muudetud ja mille originaal on alles."""
    return {"status": "success", "images": muudetud_pildid(work_id)}


@router.get("/admin/work/{work_id}/trash-pages")
def admin_trash_pages(work_id: str, user=Depends(require_role("admin"))):
    """Loetleb teose kustutatud leheküljed."""
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    return {"status": "success", "pages": list_deleted_pages(work_id, os.path.basename(path))}


@router.post("/admin/work/{work_id}/trash-pages/{filename}/restore")
def admin_restore_page(work_id: str, filename: str, user=Depends(require_role("admin"))):
    """Taastab kustutatud lehekülje prügikastist."""
    path = find_directory_by_id(work_id)
    if not path:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    res = restore_deleted_page(work_id, os.path.basename(path), filename, username=user["username"])
    if not res["ok"]:
        # 409 = päring on korrektne, aga selle kirje LIIGIGA see operatsioon ei käi.
        # Muud vead (fail puudub, git ei anna) jäävad 400-ks nagu enne.
        kood = 409 if res.get("reason") in ("split", "unknown") else 400
        raise HTTPException(status_code=kood, detail=res["error"])
    return {"status": "success"}


@router.post("/admin/git-failures")
async def admin_git_failures(request: Request, user=Depends(require_role("admin"))):
    data = await get_json_data(request)
    if data.get("action") == "clear":
        clear_git_failures()
        return {"status": "success"}
    return {"status": "success", "failures": get_git_failures()}


@router.post("/admin/git-health")
def admin_git_health(user=Depends(require_role("admin"))):
    return {"status": "success", "git_ok": run_git_fsck()["ok"]}


@router.post("/admin/people-refresh")
async def admin_people_refresh(user=Depends(require_role("admin"))):
    threading.Thread(target=refresh_all_people_safe, daemon=True).start()
    return {"status": "success"}


@router.post("/admin/people-refresh-status")
async def admin_people_refresh_status(user=Depends(require_role("admin"))):
    return {"status": "success", **get_refresh_status()}


@router.delete("/admin/work/{work_id}")
def admin_work_delete(work_id: str, background_tasks: BackgroundTasks, user=Depends(require_role("admin"))):
    from ..metadata_ops import BulkUpdateError
    from ..utils import metadata_lock
    from ..work_relations import cleanup_for_deletion

    # Seoste lugemine, koristus ja kausta eemaldamine ÜHE metadata_lock-i all
    # (ADR 0075): muidu jõuaks samaaegne PUT lisada seose, mida keegi ei koristaks.
    # Meili sünk käib background_tasks-iga, väljaspool lukku.
    # Teose lukk ENNE metadata_lock-i (ADR 0089): pooleli lehestiku asendus annab 409
    # (asendusmärk) — muidu kustutataks teos koos prügikastis ootava taastekoopiaga.
    from ..admin_page_ops import work_lock
    first = find_directory_by_id(work_id)
    if not first:
        raise HTTPException(status_code=404, detail="Teost ei leitud")
    with work_lock(os.path.basename(first), first), metadata_lock:
        path = find_directory_by_id(work_id)
        if not path:
            raise HTTPException(status_code=404, detail="Teost ei leitud")
        folder_name = os.path.basename(path)
        meta_path = os.path.join(path, "_metadata.json")
        title = work_id
        try:
            if os.path.exists(meta_path):
                with open(meta_path, "r", encoding="utf-8") as f:
                    title = json.load(f).get("title", work_id)
        except Exception:
            pass

        try:
            cleanup_for_deletion(work_id, meta_path, user["username"], background_tasks)
        except BulkUpdateError as e:
            logger.error("Teose %s seoste koristus ebaõnnestus, kustutus katkestatud: %s", work_id, e)
            raise HTTPException(status_code=500, detail="Seoste koristus ebaõnnestus, teost ei kustutatud")

        trash_dir = os.path.join(BASE_DIR, "._trash", work_id)
        os.makedirs(trash_dir, exist_ok=True)
        # Eksemplari pildid (ADR 0079): gitist väljas olevad failid prügikasti,
        # manifest tuleb taastamisel gitist. Pooleli impordid katkevad.
        from ..exemplar_images import trash_all_exemplar_files
        trash_all_exemplar_files(path, work_id)
        for fname in os.listdir(path):
            if fname.lower().endswith((".jpg", ".jpeg", ".png")):
                shutil.move(os.path.join(path, fname), os.path.join(trash_dir, fname))

        shutil.rmtree(path)
    delete_work_from_git(folder_name, title, work_id, username=user["username"])
    delete_work_from_meilisearch(work_id)
    from ..prosopography.indices import update_work_collections
    update_work_collections(work_id, [])
    from ..prosopography.work_relations_ops import remove_work_facts
    remove_work_facts(work_id)
    build_work_id_cache()
    return {"status": "success"}
