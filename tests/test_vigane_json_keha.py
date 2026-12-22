"""Vigane päringukeha on 400, mitte 500 (koodiülevaade 22.12.2026, D22-02/03).

500 läheb admini vealogisse ja liikluse häiresse; autentimata otspunktil saaks
robot sellega tekitada müra, mis varjab päris vigu.
"""
import re
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1] / "server"

AVALIKUD = ["/login", "/verify-token", "/register", "/invite/validate", "/invite/set-password",
            "/reset/validate", "/reset/set-password", "/prosopography/query",
            "/prosopography/facets", "/prosopography/work-titles"]


@pytest.fixture
def klient(monkeypatch):
    from fastapi.testclient import TestClient
    import server.main as main
    from server.routers import auth as r
    # Paljud päringud samalt „IP-lt": rate-limit ei ole siin kontrollitav.
    monkeypatch.setattr(r, "check_rate_limit", lambda *a: (True, 0))
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.mark.parametrize("tee", AVALIKUD)
@pytest.mark.parametrize("keha", [b"{katki", b"[]", b'"x"', b"\xff", b"", b"null"])
def test_vigane_keha_on_400(klient, tee, keha):
    r = klient.post(tee, content=keha, headers={"content-type": "application/json"})
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("tee, keha", [
    ("/login", {"username": 123, "password": "x"}),
    ("/login", {"username": "a", "password": ["x"]}),
    ("/verify-token", {"token": {}}),
    ("/register", {"name": "A", "email": 5}),
    ("/invite/validate", {"token": 1}),
    ("/reset/set-password", {"token": "t", "password": 1}),
])
def test_vale_tyybiga_tekstivali_on_400(klient, tee, keha):
    assert klient.post(tee, json=keha).status_code == 400


def test_ruuterid_ei_loe_keha_otse():
    """Uus otspunkt kasutab `get_json_data`-t. Erandid käsitlevad vigast keha ise."""
    erandid = {"deps.py", "pages.py", "public.py", "upload.py"}
    leiud = {}
    for p in SERVER.rglob("*.py"):
        n = len(re.findall(r"await request\.json\(\)", p.read_text(encoding="utf-8")))
        if n:
            leiud[p.name] = n
    assert set(leiud) <= erandid and all(n == 1 for n in leiud.values()), leiud


def test_normaliseerimise_torge_logitakse(tmp_path, monkeypatch):
    from server.upload import import_work
    txt = tmp_path / "lk.txt"
    txt.write_text("tekst", encoding="utf-8")

    def katki(*a, **k):
        raise RuntimeError("katki")
    logitud = []
    monkeypatch.setattr(import_work, "convert_ocr_text", katki)
    monkeypatch.setattr(import_work.logger, "error", lambda *a, **k: logitud.append(a))
    import_work.normalize_txt_file(str(txt), ["lat"])     # importi ei katkesta
    assert txt.read_text(encoding="utf-8") == "tekst"
    assert logitud and str(txt) in logitud[0]
