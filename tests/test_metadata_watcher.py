"""Metaandmete jälgija ei tohi puutuda kausta, mida import parasjagu täidab (D22-08)."""
import json
import os
import time

import pytest

from server import meilisearch_ops
from server.upload import state as upload_state


@pytest.fixture
def seis(tmp_path, monkeypatch):
    base, uploads = tmp_path / "data", tmp_path / "uploads"
    work = base / "1690-uus"
    work.mkdir(parents=True)
    (work / "a.jpg").write_bytes(b"x")
    vana = time.time() - 600
    os.utime(work, (vana, vana))
    (uploads / "u1").mkdir(parents=True)
    monkeypatch.setattr(meilisearch_ops, "BASE_DIR", str(base))
    monkeypatch.setattr(upload_state, "UPLOADS_DIR", str(uploads))
    monkeypatch.setattr(meilisearch_ops, "index_new_work", lambda *a: None)
    monkeypatch.setattr(meilisearch_ops, "commit_new_work_to_git", lambda *a: None)

    def upload(status):
        (uploads / "u1" / "state.json").write_text(
            json.dumps({"id": "u1", "status": status, "meta": {"slug": "1690-uus"}}), encoding="utf-8")
    return work, upload


def test_pooleli_import_jaetakse_vahele(seis):
    work, upload = seis
    upload("importing")
    meilisearch_ops._create_missing_metadata()
    assert not (work / "_metadata.json").exists()


def test_muu_seisev_kaust_saab_metaandmed(seis):
    work, upload = seis
    upload("reviewing")
    meilisearch_ops._create_missing_metadata()
    assert json.loads((work / "_metadata.json").read_text(encoding="utf-8"))


def test_varske_kaust_ootab(seis):
    work, upload = seis
    upload("reviewing")
    os.utime(work)
    meilisearch_ops._create_missing_metadata()
    assert not (work / "_metadata.json").exists()
