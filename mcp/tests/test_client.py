"""HTTP-kihi testid — httpx MockTransport, päris võrku ei puututa."""
import httpx
import pytest

from vutt_mcp.client import VuttClient
from vutt_mcp.config import Settings
from vutt_mcp.errors import (
    VuttConfigError,
    VuttError,
    VuttNotFound,
    VuttTemporaryError,
)

SETTINGS = Settings(base_url="https://example.test", meili_key="k")


def _client(handler) -> VuttClient:
    return VuttClient(SETTINGS, transport=httpx.MockTransport(handler))


def test_meili_search_saadab_bearer_ja_oige_tee():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"hits": []})

    _client(handler).meili_search({"q": "x"})
    assert seen["url"] == "https://example.test/meili/indexes/teosed/search"
    assert seen["auth"] == "Bearer k"


def test_api_get_kasutab_api_files_prefiksit():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"ok": True})

    _client(handler).api_get("/prosopography", params={"q": "Luden"})
    assert seen["url"].startswith("https://example.test/api/files/prosopography")
    assert "q=Luden" in seen["url"]


def test_5xx_proovitakse_uuesti_uks_kord():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"hits": []})

    assert _client(handler).meili_search({"q": "x"}) == {"hits": []}
    assert calls["n"] == 2


def test_429_proovitakse_uuesti_ja_retry_after_loetakse():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    assert _client(handler).api_get("/prosopography") == {"ok": True}
    assert calls["n"] == 2


def test_timeout_proovitakse_uuesti():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("aegus", request=request)
        return httpx.Response(200, json={"ok": True})

    assert _client(handler).api_get("/x") == {"ok": True}
    assert calls["n"] == 2


def test_400_ei_proovita_uuesti():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(400, json={"message": "vale filter"})

    with pytest.raises(VuttError):
        _client(handler).meili_search({"q": "x"})
    assert calls["n"] == 1


def test_400_detail_jouab_agendini_terviklikult():
    """Ettepaneku veateade loetleb lubatud võtmed — 200 märgi lõige peitis selle."""
    detail = "items[0]: invalid_item: tundmatud võtmed ['note']; lubatud " + "x" * 400

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"detail": detail})

    with pytest.raises(VuttError) as exc:
        _client(handler).api_post_once("/prosopography/enrichment-proposals/submit", {})
    assert str(exc.value) == f"VUTT vastas veaga (HTTP 400): {detail}"


def test_ettepaneku_post_on_uhekordne_ja_ei_saada_otsinguvotit():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(503)

    with pytest.raises(VuttTemporaryError):
        _client(handler).api_post_once("/prosopography/enrichment-proposals/submit", {"code": "x"})
    assert len(seen) == 1
    assert seen[0].headers.get("authorization") is None


def test_404_annab_VuttNotFound():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "puudub"})

    with pytest.raises(VuttNotFound):
        _client(handler).api_get("/prosopography/puudub")


def test_kordusekatse_ammendumisel_ajutine_viga():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(VuttTemporaryError):
        _client(handler).meili_search({"q": "x"})


def test_401_on_fataalne_konfiviga():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": "invalid_api_key"})

    with pytest.raises(VuttConfigError):
        _client(handler).meili_search({"q": "x"})


def test_load_settings_ilma_votmeta_on_anonuumne(monkeypatch):
    from vutt_mcp.config import load_settings

    monkeypatch.setenv("VUTT_MEILI_SEARCH_KEY", "  ")
    assert load_settings().meili_key is None


def test_load_settings_vaikimisi_base_url(monkeypatch):
    from vutt_mcp.config import DEFAULT_BASE_URL, load_settings

    monkeypatch.setenv("VUTT_MEILI_SEARCH_KEY", "abc")
    monkeypatch.delenv("VUTT_BASE_URL", raising=False)
    assert load_settings().base_url == DEFAULT_BASE_URL


def test_mcp_get_saadab_votme_paises():
    """Töökollektsioonide tee: võti oma päises, MITTE Authorization-is
    (see on serveris sessioonitokeni koht)."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-vutt-search-key")
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"work_sets": []})

    _client(handler).mcp_get("/mcp/work-sets")
    assert seen["url"] == "https://example.test/api/files/mcp/work-sets"
    assert seen["key"] == "k"
    assert seen["auth"] is None


# ── anonüümne režiim (ADR 0090 täiendus 2026-12-04) ─────────────────────────
import base64 as _b64
import json as _json

ANON = Settings(base_url="https://example.test", meili_key=None)


def _jwt(exp: float | None) -> str:
    body = {"searchRules": {}} if exp is None else {"exp": exp}
    payload = _b64.urlsafe_b64encode(_json.dumps(body).encode()).decode().rstrip("=")
    return f"h.{payload}.sig"


class _AnonServer:
    """Annab järjest tokeneid ja lükkab tagasi need, mis on `rejected`-is."""

    def __init__(self, tokens, rejected=()):
        self.tokens = list(tokens)
        self.rejected = set(rejected)
        self.token_calls = 0
        self.search_auth = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/files/api/meili-token":
            self.token_calls += 1
            return httpx.Response(200, json={"token": self.tokens.pop(0)})
        auth = request.headers.get("authorization")
        self.search_auth.append(auth)
        if auth.removeprefix("Bearer ") in self.rejected:
            return httpx.Response(401, json={"code": "invalid_api_key"})
        return httpx.Response(200, json={"hits": []})


def test_anon_kusib_avaliku_tokeni_ja_hoiab_seda():
    import time

    t1 = _jwt(time.time() + 3600)
    srv = _AnonServer([t1])
    client = VuttClient(ANON, transport=httpx.MockTransport(srv))
    client.meili_search({"q": "x"})
    client.meili_search({"q": "y"})
    assert srv.token_calls == 1
    assert srv.search_auth == [f"Bearer {t1}", f"Bearer {t1}"]


def test_anon_uuendab_aeguva_tokeni_ette():
    import time

    t1, t2 = _jwt(time.time() + 30), _jwt(time.time() + 3600)
    srv = _AnonServer([t1, t2])
    client = VuttClient(ANON, transport=httpx.MockTransport(srv))
    client.meili_search({"q": "x"})
    client.meili_search({"q": "y"})
    assert srv.token_calls == 2
    assert srv.search_auth[-1] == f"Bearer {t2}"


def test_anon_401_jarel_uus_token_ja_kordus():
    import time

    t1, t2 = _jwt(time.time() + 3600), _jwt(time.time() + 3600) + "b"
    srv = _AnonServer([t1, t2], rejected={t1})
    client = VuttClient(ANON, transport=httpx.MockTransport(srv))
    assert client.meili_search({"q": "x"}) == {"hits": []}
    assert srv.search_auth == [f"Bearer {t1}", f"Bearer {t2}"]


def test_anon_korduv_401_on_ajutine_viga_mitte_votmeviga():
    t1, t2 = _jwt(None), _jwt(None) + "b"
    srv = _AnonServer([t1, t2], rejected={t1, t2})
    client = VuttClient(ANON, transport=httpx.MockTransport(srv))
    with pytest.raises(VuttTemporaryError):
        client.meili_search({"q": "x"})
    assert srv.token_calls == 2


def test_anon_tuhi_token_on_ajutine_viga():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"token": ""})

    with pytest.raises(VuttTemporaryError):
        VuttClient(ANON, transport=httpx.MockTransport(handler)).meili_search({"q": "x"})


def test_anon_mcp_get_ei_saada_votmepaist():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers.get("x-vutt-search-key")
        return httpx.Response(200, json=[])

    VuttClient(ANON, transport=httpx.MockTransport(handler)).mcp_get("/mcp/work-sets")
    assert seen["key"] is None
