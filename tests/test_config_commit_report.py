"""D19-01: konfi commiti tõrge jõuab kliendini päisena `X-Vutt-Git-Committed: false`.

`mutate_config` ei viska commiti veal (fail on kettal); varem said kõik kutsujad
eduvastuse ilma ühegi märgita.
"""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from server import git_ops
from server.config_commit_report import ConfigCommitReportMiddleware


def _lisa(data):
    data["x"] = {"n": len(data) + 1}


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "archives.json"
    path.write_text("{}", encoding="utf-8")
    state = {"success": True}

    def fake_save(filepath, data, username, message=None, indent=2):
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return {"success": state["success"], **({} if state["success"] else {"error": "boom"})}

    monkeypatch.setattr(git_ops, "save_config_with_git", fake_save)
    app = FastAPI()
    app.add_middleware(ConfigCommitReportMiddleware)

    @app.post("/sync")
    def sync_route():
        git_ops.mutate_config(str(path), _lisa, "ed", "m")
        return {"status": "success"}

    @app.post("/async")
    async def async_route():
        await run_in_threadpool(git_ops.mutate_config, str(path), _lisa, "ed", "m")
        return {"status": "success"}

    @app.post("/noop")
    def noop_route():
        git_ops.mutate_config(str(path), lambda d: None, "ed", "m")
        return {"status": "success"}

    c = TestClient(app)
    c.state = state
    c.path = path
    return c


@pytest.mark.parametrize("route", ["/sync", "/async"])
def test_commiti_torge_annab_paise_ja_fail_jaab_alles(client, route):
    client.state["success"] = False
    r = client.post(route)
    assert r.status_code == 200
    assert r.headers.get("x-vutt-git-committed") == "false"
    assert "x" in json.loads(client.path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("route", ["/sync", "/async", "/noop"])
def test_edukas_voi_muutusteta_salvestus_on_paiseta(client, route):
    r = client.post(route)
    assert r.status_code == 200 and "x-vutt-git-committed" not in r.headers


def test_tooge_ei_leki_jargmisse_paringusse(client):
    client.state["success"] = False
    assert client.post("/sync").headers.get("x-vutt-git-committed") == "false"
    assert "x-vutt-git-committed" not in client.post("/noop").headers


def test_paringuvalist_kutset_ei_murra():
    from server.config_commit_report import note_config_commit_failed
    note_config_commit_failed("/kuskil.json")  # taustalõim: ainult logi


def test_vahevara_ja_cors_on_rakenduses():
    from server.main import app
    from fastapi.middleware.cors import CORSMiddleware
    klassid = {m.cls for m in app.user_middleware}
    assert ConfigCommitReportMiddleware in klassid
    cors = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    assert "X-Vutt-Git-Committed" in cors.kwargs.get("expose_headers", [])
