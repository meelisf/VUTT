"""AINUS moodul, mis räägib HTTP-d.

Ühekordse koodiga ettepaneku esitamine käib siit ilma editori sessioonita.
Autoriteetse isikukaardi kirjutust MCP ei tee.
"""
import base64
import json
import logging
import threading
import time
from urllib.parse import quote

import httpx

from .config import Settings
from .errors import VuttConfigError, VuttError, VuttNotFound, VuttTemporaryError

logger = logging.getLogger(__name__)

MEILI_INDEX = "teosed"
TIMEOUT_SECONDS = 20.0
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_SLEEP = 5.0
ANON_TOKEN_PATH = "/api/meili-token"
# Token uuendatakse enne aegumist; `exp`-ita tokenit hoitakse lühikest aega.
ANON_TOKEN_MARGIN = 120
ANON_TOKEN_FALLBACK_TTL = 600


class VuttClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._settings = settings
        self._http = httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport)
        # Anonüümse režiimi token (ADR 0090 täiendus 2026-12-04); lukk, sest
        # tööriistad võivad joosta paralleelsetes lõimedes.
        self._anon_token: str | None = None
        self._anon_valid_until = 0.0
        self._anon_lock = threading.Lock()

    # ── avalik pind ────────────────────────────────────────────────────────
    def meili_search(self, body: dict) -> dict:
        url = f"{self._settings.base_url}/meili/indexes/{MEILI_INDEX}/search"
        key = self._settings.meili_key
        if key:
            headers = {"Authorization": f"Bearer {key}"}
            return self._request("POST", url, headers=headers, json=body)
        # Anonüümne: 401/403 tähendab tavaliselt aegunud tokenit (nt arvuti
        # ärkas unest) — küsi üks kord uus ja korda.
        for attempt in (1, 2):
            headers = {"Authorization": f"Bearer {self._public_token(force=attempt == 2)}"}
            try:
                return self._request("POST", url, headers=headers, json=body)
            except VuttConfigError:
                if attempt == 2:
                    raise VuttTemporaryError(
                        "VUTT lükkas avaliku otsingutokeni tagasi ka pärast uuendust. "
                        "Proovi hiljem uuesti."
                    ) from None
        raise AssertionError("kättesaamatu")

    def api_get(self, path: str, params: dict | None = None) -> dict | list:
        url = f"{self._settings.base_url}/api/files{path}"
        return self._request("GET", url, params=params)

    def mcp_get(self, path: str) -> dict | list:
        """MCP read-only teed (töökollektsioonid): otsinguvõti OMA päises.

        `Authorization` on serveris sessioonitokeni koht — võti seal tähendaks
        surnud tokenit ja 401-t.
        """
        url = f"{self._settings.base_url}/api/files{path}"
        # Võtmeta päring = anonüümne vaade (avalikud kogud, ADR 0090 p 3).
        key = self._settings.meili_key
        headers = {"X-Vutt-Search-Key": key} if key else {}
        return self._request("GET", url, headers=headers)

    def api_post(self, path: str, json_body: dict) -> dict | list:
        url = f"{self._settings.base_url}/api/files{path}"
        return self._request("POST", url, json=json_body)

    def api_post_once(self, path: str, json_body: dict) -> dict | list:
        """Ühekordse koodiga kirjutus: katkestuse järel ei tohi pimesi korrata."""
        url = f"{self._settings.base_url}/api/files{path}"
        return self._request("POST", url, json=json_body, retry=False)

    # ── sisemine ───────────────────────────────────────────────────────────
    def _public_token(self, force: bool = False) -> str:
        """Sama avalik tenant-token, mille saab iga sisselogimata veebikülastaja."""
        with self._anon_lock:
            if not force and self._anon_token and time.time() < self._anon_valid_until:
                return self._anon_token
            data = self.api_get(ANON_TOKEN_PATH)
            token = data.get("token") if isinstance(data, dict) else None
            if not token:
                raise VuttTemporaryError(
                    "VUTT ei andnud avalikku otsingutokenit. Proovi hiljem uuesti."
                )
            exp = _jwt_exp(token)
            now = time.time()
            self._anon_valid_until = (
                exp - ANON_TOKEN_MARGIN if exp else now + ANON_TOKEN_FALLBACK_TTL
            )
            self._anon_token = token
            return token

    def image_get(self, path: str) -> tuple[bytes, str]:
        """Loeb indeksi pilditee samast VUTT-ist, ilma otsinguvõtit saatmata."""
        path = path.lstrip("/")
        if not path or any(part in (".", "..", "") for part in path.split("/")) or "\\" in path:
            raise VuttError("Vigane leheküljepildi tee indeksis.")
        url = f"{self._settings.base_url}/api/images/{quote(path, safe='/')}"
        response = self._request("GET", url, raw=True)
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
            raise VuttError(f"Pildiserver ei tagastanud toetatud pilti ({mime}).")
        if not response.content:
            raise VuttError("Pildiserver tagastas tühja pildi.")
        return response.content, mime

    def _request(self, method: str, url: str, *, raw: bool = False,
                 retry: bool = True, **kwargs):
        """Üks kordusekatse 5xx / 429 / timeout / ühendusvea korral."""
        last_exc: Exception | None = None
        for attempt in ((1, 2) if retry else (1,)):
            try:
                response = self._http.request(method, url, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt == 1 and retry:
                    logger.warning("Võrgutõrge (%s), proovin uuesti: %s", url, exc)
                    continue
                raise VuttTemporaryError(
                    f"VUTT ei vasta ({exc.__class__.__name__}). Proovi hiljem uuesti."
                ) from exc

            if response.status_code in RETRY_STATUSES and attempt == 1 and retry:
                self._sleep_for_retry(response)
                continue
            if raw and response.status_code == 200:
                return response
            if raw and response.status_code in (401, 403):
                raise VuttError("Leheküljepildile puudub avalik ligipääs.")
            return self._handle(response)

        raise VuttTemporaryError("VUTT ei vasta.") from last_exc

    @staticmethod
    def _sleep_for_retry(response: httpx.Response) -> None:
        """Austab Retry-After päist, kui see on olemas ja mõistlik."""
        raw = response.headers.get("Retry-After")
        delay = 0.5
        if raw:
            try:
                delay = min(float(raw), MAX_RETRY_SLEEP)
            except ValueError:
                pass
        if delay > 0:
            time.sleep(delay)

    @staticmethod
    def _handle(response: httpx.Response) -> dict | list:
        code = response.status_code
        if code == 200:
            return response.json()
        if code in (401, 403):
            # Anonüümne režiim püüab selle `meili_search`-is ja uuendab tokeni;
            # siia jõuab sõnum ainult seatud VUTT_MEILI_SEARCH_KEY korral.
            raise VuttConfigError(
                f"VUTT lükkas võtme tagasi (HTTP {code}). VUTT_MEILI_SEARCH_KEY on "
                f"kehtetu, aegunud või tühistatud. Avaliku korpuse jaoks võtit ei "
                f"vaja: registreeri server ilma selleta uuesti ja ava uus seanss. "
                f"Muidu kontrolli, kas võti on tootmisest ja kehtiv."
            )
        if code == 404:
            raise VuttNotFound(f"Ressurssi ei leitud: {response.request.url.path}")
        if code in RETRY_STATUSES:
            raise VuttTemporaryError(f"VUTT vastas ajutise veaga (HTTP {code}).")
        # FastAPI `detail` on agendile juhis (nt ettepaneku vale võti koos lubatud
        # loendiga) — anna see terviklikult edasi, mitte 200 märgi toorkehana.
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, str) and detail:
            raise VuttError(f"VUTT vastas veaga (HTTP {code}): {detail[:1000]}")
        raise VuttError(f"VUTT vastas veaga (HTTP {code}): {response.text[:200]}")


def _jwt_exp(token: str) -> float | None:
    """JWT `exp` (sekundid) ilma allkirja kontrollita — ainult uuenduse ajastuseks."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
        return float(exp) if isinstance(exp, (int, float)) else None
    except (IndexError, ValueError, AttributeError):
        return None
