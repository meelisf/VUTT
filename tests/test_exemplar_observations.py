# tests/test_exemplar_observations.py
"""Vesimärgi vaatlused (#696 etapp 3, spets 2026-12-03-vesimargi-vaatlus-design)."""
import json
import os
import re
import subprocess

import pytest

from server import exemplar_observations as eo
from server import git_ops
from server.git_ops import uncommitted_paths

SRC = {"kind": "paber", "ref": "7/1", "db_id": 83, "url": "https://paber.ut.ee/ET/vesimargid/eksemplar/7"}


def _wm(db_id=83, ref="7/1", **kw):
    obs = {
        "kind": "watermark", "locus": "a2, a3",
        "iph": [{"code": "A", "label": "Inimene; mees"}, {"code": "W", "label": "Üksikud tähed"}],
        "description": "kaks seisvat figuuri", "text": "?", "placement": "keskel",
        "paper": {"type": "veržee", "quality": "hea", "laid_lines": "10-11"},
        "source": {**SRC, "db_id": db_id, "ref": ref},
    }
    obs.update(kw)
    return obs


def _commits(env) -> int:
    return int(env["repo"].git.rev_list("--count", "HEAD"))


@pytest.fixture
def env(exemplar_work):
    return exemplar_work


# ── clean_observation ────────────────────────────────────────────────────────

def test_clean_watermark_sailitab_valjad():
    out = eo.clean_observation({**_wm(), "comment": "", "paper": {"type": "veržee", "edge": " "}})
    assert out["kind"] == "watermark" and out["text"] == "?" and out["locus"] == "a2, a3"
    assert out["iph"][0] == {"code": "A", "label": "Inimene; mees"}
    assert "comment" not in out and out["paper"] == {"type": "veržee"}
    assert "source" not in out
    assert eo.clean_observation(_wm(text="-"))["text"] == "-"


def test_unmarked_keelab_vesimargi_valjad():
    with pytest.raises(eo.ObservationsError) as e:
        eo.clean_observation({"kind": "unmarked", "description": "x"})
    assert e.value.status == 400


def test_tuhi_vaatlus_400():
    with pytest.raises(eo.ObservationsError):
        eo.clean_observation({"kind": "watermark"})
    assert eo.clean_observation({"kind": "unmarked", "paper": {"quality": "hea"}})["paper"] == {"quality": "hea"}
    assert eo.clean_observation({"kind": "watermark", "text": "?"})["text"] == "?"


def test_pages_lukatakse_tagasi():
    with pytest.raises(eo.ObservationsError):
        eo.clean_observation(_wm(pages=["x-001"]))


def test_vigane_iph_kood():
    with pytest.raises(eo.ObservationsError):
        eo.clean_observation(_wm(iph=[{"code": "a1"}]))


def test_source_valideerimine():
    for bad in ({**SRC, "db_id": "83"}, {**SRC, "url": "javascript:x"}, {**SRC, "kind": "muu"}):
        with pytest.raises(eo.ObservationsError):
            eo.clean_source(bad)
    assert eo.clean_source(SRC) == SRC


# ── import ───────────────────────────────────────────────────────────────────

def test_import_lisab_ja_commitib(env):
    res = eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(84, "7/2")], "meelisf")
    assert len(res["added"]) == 2 and res["revision"] == 1 and res["skipped"] == []
    data = eo.read_observations(env["work_dir"], env["eid"])
    o = data["observations"][0]
    assert re.match(r"^[a-z0-9]{6}$", o["id"]) and o["added_by"] == "meelisf"
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", o["at"]) and o["source"]["db_id"] == 83
    assert uncommitted_paths([eo.observations_path(env["work_dir"], env["eid"])]) == []


def test_kordusimport_ei_muuda(env):
    eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(84, "7/2")], "meelisf")
    path = eo.observations_path(env["work_dir"], env["eid"])
    data = json.load(open(path, encoding="utf-8"))
    data["observations"][0]["description"] = "uurija parandus"
    git_ops.save_with_git(path, json.dumps(data, ensure_ascii=False, indent=2), "uurija", message="parandus")
    enne = _commits(env)
    res = eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(84, "7/2")], "meelisf")
    assert res["added"] == [] and res["skipped"] == [83, 84] and res["revision"] == 1
    assert _commits(env) == enne
    assert eo.read_observations(env["work_dir"], env["eid"])["observations"][0]["description"] == "uurija parandus"


def test_osaline_kordus_lisab_uue_loppu(env):
    eo.import_observations(env["work_dir"], env["eid"], [_wm(83)], "meelisf")
    res = eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(85, "7/3")], "meelisf")
    assert len(res["added"]) == 1 and res["skipped"] == [83] and res["revision"] == 2
    obs = eo.read_observations(env["work_dir"], env["eid"])["observations"]
    assert [o["source"]["db_id"] for o in obs] == [83, 85]


def test_duplikaat_paringus_400(env):
    with pytest.raises(eo.ObservationsError) as e:
        eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(83)], "u")
    assert e.value.status == 400
    assert not os.path.exists(eo.observations_path(env["work_dir"], env["eid"]))


def test_tuhi_items_400(env):
    with pytest.raises(eo.ObservationsError) as e:
        eo.import_observations(env["work_dir"], env["eid"], [], "u")
    assert e.value.status == 400


def test_commit_torge_taastab_ja_kordus_lisab(env, monkeypatch):
    paris_run = git_ops.subprocess.run

    def kukkuv(args, *a, **kw):
        if len(args) > 1 and args[1] == "commit":
            raise subprocess.CalledProcessError(1, args, stderr="katki")
        return paris_run(args, *a, **kw)

    monkeypatch.setattr(git_ops.subprocess, "run", kukkuv)
    with pytest.raises(eo.ObservationsError) as e:
        eo.import_observations(env["work_dir"], env["eid"], [_wm(83)], "u")
    assert e.value.status == 500
    assert not os.path.exists(eo.observations_path(env["work_dir"], env["eid"]))
    monkeypatch.setattr(git_ops.subprocess, "run", paris_run)
    res = eo.import_observations(env["work_dir"], env["eid"], [_wm(83)], "u")
    assert len(res["added"]) == 1


def test_puuduv_eksemplar_404(env):
    with pytest.raises(Exception) as e:
        eo.import_observations(env["work_dir"], "zzzzzz", [_wm()], "u")
    assert getattr(e.value, "status", None) == 404


def test_observation_counts_ainult_positiivsed(env):
    eo.import_observations(env["work_dir"], env["eid"], [_wm(83), _wm(84, "7/2")], "u")
    assert eo.observation_counts(env["work_dir"], [env["eid"], "bbbbbb"]) == {env["eid"]: 2}
