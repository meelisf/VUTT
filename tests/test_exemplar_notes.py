# tests/test_exemplar_notes.py
"""Eksemplari märkmete lugemine (#888): paaris piltide märkmed töölauale, lehe kommentaarid kõrvutusele."""
import json
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import exemplar_images as ei
from server.exemplar_notes import collect_work_notes

STEM = "1640-test-w1-001"


def _meta(env):
    with open(env["meta_path"], encoding="utf-8") as f:
        return json.load(f)


def _manifest(env, images):
    m = {"revision": 1, "imports": {}, "images": images}
    with ei.exemplar_locks(env["work_dir"]):
        ei.write_manifest_locked(env["work_dir"], env["eid"], m, "t", "test")


def _img(iid, **kw):
    return {"id": iid, "source": {"kind": "photo"}, **kw}


def test_paaris_pildi_marge_tuleb_tuve_alla(exemplar_work):
    _manifest(exemplar_work, [_img("aaaaaa", page=STEM, note="x", label="A1")])
    out = collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))
    assert out["image_notes"] == {STEM: [{"eid": "a1b2c3", "holder": "TÜR", "shelfmark": None,
                                          "image_id": "aaaaaa", "label": "A1", "note": "x"}]}


def test_paarita_pildi_marge_ei_tule(exemplar_work):
    _manifest(exemplar_work, [_img("aaaaaa", note="x")])
    assert collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))["image_notes"] == {}


def test_rippuva_paari_marge_ei_tule(exemplar_work):
    _manifest(exemplar_work, [_img("aaaaaa", page="olematu", note="x")])
    assert collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))["image_notes"] == {}


def test_marketa_paaris_pilt_ei_tule(exemplar_work):
    _manifest(exemplar_work, [_img("aaaaaa", page=STEM)])
    assert collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))["image_notes"] == {}


def test_lehe_kommentaarid(exemplar_work):
    c = {"id": "c1", "text": "t", "author": "A", "created_at": "2026-12-03T10:00:00"}
    with open(os.path.join(exemplar_work["work_dir"], f"{STEM}.json"), "w", encoding="utf-8") as f:
        json.dump({"status": "Toores", "comments": [c]}, f)
    out = collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))
    assert out["page_comments"] == {STEM: [c]}


def test_kommentaarideta_leht_puudub(exemplar_work):
    assert collect_work_notes(exemplar_work["work_dir"], _meta(exemplar_work))["page_comments"] == {}


@pytest.fixture
def client(exemplar_work, monkeypatch):
    from server.routers import work_exemplars as r
    from server import deps
    env = exemplar_work
    lubatud = {"value": True}
    monkeypatch.setattr(r, "find_directory_by_id", lambda wid: env["work_dir"] if wid == "w1" else None)
    monkeypatch.setattr(r, "load_work_metadata_by_id", lambda wid: _meta(env) if wid == "w1" else None)
    monkeypatch.setattr(r, "can_read_work", lambda m, u: lubatud["value"])
    app = FastAPI()
    app.include_router(r.router)
    app.dependency_overrides[deps.optional_user] = lambda: None
    c = TestClient(app)
    c.lubatud = lubatud
    return c


def test_api_lugeja_saab_200(client, exemplar_work):
    _manifest(exemplar_work, [_img("aaaaaa", page=STEM, note="x")])
    r = client.get("/works/w1/exemplar-notes")
    assert r.status_code == 200 and r.json()["image_notes"][STEM][0]["note"] == "x"


def test_api_privaatne_teos_valjalogitule_403(client):
    client.lubatud["value"] = False
    assert client.get("/works/w1/exemplar-notes").status_code == 403
