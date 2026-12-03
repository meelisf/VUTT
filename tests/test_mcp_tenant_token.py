"""Välise MCP-kasutaja avalik tenant-token (`scripts/mcp_tenant_token.py`).

Valvatakse kolme asja: token kannab SAMA reeglit kui sisselogimata kasutaja
(ainult avalik korpus, mõlemas indeksis), on allkirjastatud kasutaja OMA võtmega
(mitte serveri `MEILI_SEARCH_KEY`-ga) ja emavõti on kitsas + aegub tokeniga koos.
"""
import importlib.util
import os
from datetime import datetime, timezone

import jwt
import pytest

_PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "mcp_tenant_token.py")
_spec = importlib.util.spec_from_file_location("mcp_tenant_token", _PATH)
mtt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mtt)

AVALIK = {"filter": "is_public = true"}
OMA_VOTI = "kasutaja-oma-voti-32-marki-pikk-x"


def test_sign_tenant_token_anonuumne_reegel():
    from server.meilisearch_ops import sign_tenant_token
    until = datetime(2027, 6, 30, 23, 59, 59, tzinfo=timezone.utc)
    token = sign_tenant_token(OMA_VOTI, "uid-1", None, until)
    p = jwt.decode(token, OMA_VOTI, algorithms=["HS256"])
    assert p["searchRules"] == {"teosed": AVALIK, "kirjad": AVALIK}
    assert p["apiKeyUid"] == "uid-1"
    assert p["exp"] == int(until.timestamp())


def test_nimi_ja_kuupaev():
    assert mtt.key_name("doktorant-x") == "mcp-doktorant-x"
    for halb in ("", "X", "a b", "../x", "-x"):
        with pytest.raises(ValueError):
            mtt.key_name(halb)
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    assert mtt.parse_until("2027-06-30", now) == datetime(2027, 6, 30, 23, 59, 59, tzinfo=timezone.utc)
    for halb in ("2026-11-29", "30.06.2027", "homme"):
        with pytest.raises(ValueError):
            mtt.parse_until(halb, now)


def test_votme_kirjeldus_kitsas_ja_aegub():
    until = datetime(2027, 6, 30, 23, 59, 59, tzinfo=timezone.utc)
    body = mtt.key_body("doktorant-x", until, "test")
    assert body["actions"] == ["search"]
    assert sorted(body["indexes"]) == ["kirjad", "teosed"]
    assert body["expiresAt"] == "2027-06-30T23:59:59Z"
    assert body["name"] == "mcp-doktorant-x"


class FakeMeili:
    def __init__(self):
        self.loodud = []

    def find(self, name):
        return None

    def create(self, body):
        self.loodud.append(body)
        return {"key": OMA_VOTI, "uid": "uid-9", "name": body["name"]}


def test_create_allkirjastab_oma_votmega(monkeypatch, capsys):
    import server.config as cfg
    monkeypatch.setattr(cfg, "MEILI_SEARCH_KEY", "serveri-voti-mida-ei-tohi-kasutada")
    fake = FakeMeili()
    monkeypatch.setattr(mtt, "Meili", lambda: fake)
    assert mtt.main(["create", "--name", "doktorant-x", "--until", "2099-01-01"]) == 0
    token = capsys.readouterr().out.strip()
    assert "\n" not in token  # stdout = ainult token
    p = jwt.decode(token, OMA_VOTI, algorithms=["HS256"])
    assert p["apiKeyUid"] == "uid-9"
    assert p["searchRules"]["teosed"] == AVALIK
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, "serveri-voti-mida-ei-tohi-kasutada", algorithms=["HS256"])
    assert fake.loodud[0]["expiresAt"] == "2099-01-01T23:59:59Z"


def test_create_olemasoleva_nimega_keeldub(monkeypatch):
    fake = FakeMeili()
    fake.find = lambda name: {"name": "mcp-doktorant-x"}
    monkeypatch.setattr(mtt, "Meili", lambda: fake)
    assert mtt.main(["create", "--name", "doktorant-x", "--until", "2099-01-01"]) == 1
    assert fake.loodud == []
