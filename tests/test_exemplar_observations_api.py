# tests/test_exemplar_observations_api.py
"""Vaatluste otspunktid (#696, ADR 0091): õigused, 404, import, arv eksemplarivaates."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_exemplar_images_api import client  # noqa: F401  (fikstuur)

ITEM = {"kind": "watermark", "description": "kroon", "locus": "b2",
        "source": {"kind": "paber", "ref": "7/3", "db_id": 85, "url": "https://paber.ut.ee/ET/vesimargid/eksemplar/7"}}
URL = "/works/w1/exemplars/a1b2c3/observations"


def test_lugeja_saab_200(client):
    r = client.get(URL)
    assert r.status_code == 200 and r.json() == {"revision": 0, "observations": []}


def test_privaatne_teos_403(client):
    client.state["read"] = False
    assert client.get(URL).status_code == 403


def test_puuduv_eksemplar_404(client):
    assert client.get("/works/w1/exemplars/zzzzzz/observations").status_code == 404
    r = client.post("/works/w1/exemplars/zzzzzz/observations/import", json={"items": [ITEM]})
    assert r.status_code == 404


def test_import_adminile(client):
    r = client.post(URL + "/import", json={"items": [ITEM]})
    assert r.status_code == 200 and len(r.json()["added"]) == 1
    assert client.get(URL).json()["observations"][0]["description"] == "kroon"


def test_import_toimetajale_403(client, monkeypatch):
    # Jagatud fikstuur eirab rolli → siin päris rollikontrolliga get_user.
    from fastapi import HTTPException
    from server import deps
    from server.auth import is_at_least

    async def rolliga(request, min_role="contributor"):
        user = client.state["user"]
        if not is_at_least(user["role"], min_role):
            raise HTTPException(status_code=403, detail="Puudub õigus")
        return user
    monkeypatch.setattr(deps, "get_user", rolliga)
    client.state["user"] = {"username": "ed", "role": "editor"}
    assert client.post(URL + "/import", json={"items": [ITEM]}).status_code == 403
    client.state["user"] = {"username": "ad", "role": "admin"}
    assert client.post(URL + "/import", json={"items": [ITEM]}).status_code == 200


def test_import_kirjutusoiguseta_403(client):
    client.state["write"] = False
    assert client.post(URL + "/import", json={"items": [ITEM]}).status_code == 403


def test_vigane_kirje_400(client):
    r = client.post(URL + "/import", json={"items": [{**ITEM, "kind": "muu"}]})
    assert r.status_code == 400


@pytest.fixture
def ex_client(exemplar_work, monkeypatch):
    from server.routers import work_exemplars as r
    from server import deps
    env = exemplar_work

    def meta():
        with open(env["meta_path"], encoding="utf-8") as f:
            return json.load(f)

    monkeypatch.setattr(r, "find_directory_by_id", lambda wid: env["work_dir"] if wid == "w1" else None)
    monkeypatch.setattr(r, "load_work_metadata_by_id", lambda wid: meta() if wid == "w1" else None)
    monkeypatch.setattr(r, "can_read_work", lambda m, u: True)
    monkeypatch.setattr(r.we, "resolve_convolutes", lambda *a, **k: [])
    app = FastAPI()
    app.include_router(r.router)
    app.dependency_overrides[deps.optional_user] = lambda: None
    c = TestClient(app)
    c.env = env
    return c


def test_eksemplarivaates_vaatluste_arv(ex_client):
    from server import exemplar_observations as eo
    env = ex_client.env
    assert ex_client.get("/works/w1/exemplars").json()["observations"] == {}
    eo.import_observations(env["work_dir"], env["eid"], [ITEM, {**ITEM, "source": {**ITEM["source"], "db_id": 86}}], "u")
    assert ex_client.get("/works/w1/exemplars").json()["observations"] == {"a1b2c3": 2}
