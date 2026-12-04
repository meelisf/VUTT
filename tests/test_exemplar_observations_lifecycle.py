# tests/test_exemplar_observations_lifecycle.py
"""Vaatluste fail eksemplari ja teose kustutusel/taastamisel (#696, ADR 0091)."""
import os

import pytest
from fastapi import BackgroundTasks

from server import exemplar_images as ei
from server import exemplar_observations as eo
from server import work_exemplars as we
from test_exemplar_images_lifecycle import _png, _tracked

ITEM = {"kind": "watermark", "description": "kroon",
        "source": {"kind": "paber", "ref": "7/3", "db_id": 85}}


def _obs(env):
    eo.import_observations(env["work_dir"], env["eid"], [ITEM], "u")


def _rel(env):
    return f"1640-test-w1/_exemplars/{env['eid']}/observations.json"


def test_eksemplari_kustutus_eemaldab_vaatlused_gitist(exemplar_work):
    env = exemplar_work
    _obs(env)
    assert _rel(env) in _tracked(env)
    we.delete_exemplar(env["work_dir"], env["eid"], "u")
    assert _rel(env) not in _tracked(env)
    assert not os.path.exists(eo.observations_path(env["work_dir"], env["eid"]))
    trash = env["data"] / "._trash" / "w1" / "_exemplars" / env["eid"]
    assert not (trash / "observations.json").exists()
    assert not env["repo"].is_dirty(untracked_files=False)


def test_eksemplari_kustutus_piltide_ja_vaatlustega(exemplar_work):
    env = exemplar_work
    ei.add_uploads(env["work_dir"], env["eid"], [(_png(), {"kind": "photo"})], "u")
    _obs(env)
    we.delete_exemplar(env["work_dir"], env["eid"], "u")
    tracked = _tracked(env)
    assert _rel(env) not in tracked
    assert f"1640-test-w1/_exemplars/{env['eid']}/images.json" not in tracked
    assert not env["repo"].is_dirty(untracked_files=False)


def _delete_and_restore(env, monkeypatch):
    from server import trash_ops, utils
    from server.routers import admin
    monkeypatch.setattr(admin, "BASE_DIR", str(env["data"]))
    monkeypatch.setattr(admin, "find_directory_by_id", lambda wid: env["work_dir"] if wid == "w1" else None)
    for name in ("delete_work_from_meilisearch", "build_work_id_cache"):
        monkeypatch.setattr(admin, name, lambda *a, **k: None)
    monkeypatch.setattr("server.work_relations.cleanup_for_deletion", lambda *a, **k: None)
    monkeypatch.setattr("server.prosopography.indices.update_work_collections", lambda *a, **k: None)
    monkeypatch.setattr("server.prosopography.work_relations_ops.remove_work_facts", lambda *a, **k: None)
    admin.admin_work_delete("w1", BackgroundTasks(), user={"username": "u", "role": "admin"})
    assert not os.path.exists(env["work_dir"])
    monkeypatch.setattr(trash_ops, "BASE_DIR", str(env["data"]))
    monkeypatch.setattr(trash_ops, "TRASH_DIR", str(env["data"] / "._trash"))
    monkeypatch.setattr(trash_ops, "sync_work_to_meilisearch", lambda *a, **k: None)
    monkeypatch.setattr(trash_ops, "refresh_work_mentions", lambda *a, **k: None)
    monkeypatch.setattr(utils, "WORK_ID_CACHE", {})
    res = trash_ops.restore_deleted_work("w1", "u")
    assert res["ok"], res


def test_teose_kustutus_ja_taastamine_sailitab_vaatlused(exemplar_work, monkeypatch):
    env = exemplar_work
    m = ei.add_uploads(env["work_dir"], env["eid"], [(_png(), {"kind": "photo"})], "u")
    _obs(env)
    _delete_and_restore(env, monkeypatch)
    assert eo.read_observations(env["work_dir"], env["eid"])["observations"][0]["description"] == "kroon"
    assert ei.read_manifest(env["work_dir"], env["eid"])["images"][0]["id"] == m["images"][0]["id"]
    assert not (env["data"] / "._trash" / "w1" / "_exemplars" / env["eid"] / "observations.json").exists()


def test_teose_taastamine_ainult_vaatlustega(exemplar_work, monkeypatch):
    env = exemplar_work
    _obs(env)
    _delete_and_restore(env, monkeypatch)
    assert eo.read_observations(env["work_dir"], env["eid"])["observations"][0]["source"]["db_id"] == 85
