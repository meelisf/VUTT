"""Reakastide endpointid (#897): admin-teed, lugemistee ja `line_follow_enabled`."""
import json
import os

import pytest
from git import Actor

from server import config, line_boxes


def _entry(sha, complete=True, review=None, entry_id="e1", box=(0.1, 0.1, 0.9, 0.2)):
    return {
        "image_sha256": sha, "text_sha256": "t", "entry_id": entry_id,
        "model": "m", "prompt_version": 1, "created_at": "2026-12-04T00:00:00Z",
        "created_by": "test", "dropped": 0,
        "rows": [{"text": "a", "doc_line": 1, "kind": "main", "box": list(box)},
                 {"text": "b", "doc_line": 2, "kind": "main", "box": None}],
        "complete": complete, "review": review,
    }


@pytest.fixture
def env(backend_env, tmp_path, monkeypatch):
    """Päris git-repoga teos `w1`, kaks lehte; marsruudi leidmine suunatud sellele."""
    from server import git_ops
    from server.routers import line_boxes as r

    data = tmp_path / "data"
    data.mkdir()
    work = data / "1640-test-w1"
    work.mkdir()
    for n in ("001", "002"):
        (work / f"p-{n}.jpg").write_bytes(b"jpg" + n.encode())
        (work / f"p-{n}.txt").write_text("tekst", encoding="utf-8")
    monkeypatch.setattr(config, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "_git_repo", None)
    repo = git_ops.get_or_init_repo()
    actor = Actor("test", "test@vutt.local")
    repo.git.add(A=True)
    repo.index.commit("init", author=actor, committer=actor)

    wd = str(work)
    monkeypatch.setattr(r, "find_directory_by_id", lambda wid: wd if wid == "w1" else None)
    monkeypatch.setattr(r, "load_work_metadata_by_id", lambda wid: {"id": wid} if wid == "w1" else None)
    monkeypatch.setattr(r, "can_read_work", lambda m, u: True)
    sha1 = line_boxes.image_sha256(b"jpg001")
    return {"client": backend_env["client"], "work_dir": wd, "sha1": sha1, "router": r}


def _hdr(login, user, pw):
    return {"Authorization": f"Bearer {login(user, pw)}"}


@pytest.fixture
def admin(login):
    return _hdr(login, "admin", "adminpass")


@pytest.fixture
def editor(login):
    return _hdr(login, "editor", "editorpass")


def _put(env, entries):
    line_boxes.put_entries(env["work_dir"], entries, "Reakastid: test", "tester")


def test_koondvaade_olekud(env, admin, monkeypatch):
    _put(env, {"p-001.jpg": _entry(env["sha1"]), "p-002.jpg": _entry("vana")})
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    r = env["client"].get("/admin/work/w1/line-boxes", headers=admin)
    assert r.status_code == 200
    body = r.json()
    assert body["gemini_enabled"] is True
    assert body["pages"]["p-001.jpg"] == {"state": "unreviewed", "rows": 2, "boxes": 1}
    assert body["pages"]["p-002.jpg"]["state"] == "stale"


def test_koondvaade_puuduv_leht_ja_tundmatu_teos(env, admin):
    r = env["client"].get("/admin/work/w1/line-boxes", headers=admin).json()
    assert r["pages"]["p-001.jpg"] == {"state": "missing", "rows": 0, "boxes": 0}
    assert env["client"].get("/admin/work/zz/line-boxes", headers=admin).status_code == 404


def test_estimate_gemini_valjas_400(env, admin, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    r = env["client"].post("/admin/work/w1/line-boxes/estimate", json={}, headers=admin)
    assert r.status_code == 400 and r.json()["detail"] == "gemini_disabled"


def test_estimate_ok(env, admin, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    r = env["client"].post("/admin/work/w1/line-boxes/estimate", json={"redo": True}, headers=admin)
    assert r.status_code == 200
    assert r.json()["pages"] == 2 and r.json()["estimate_usd"] > 0


def test_start_ok(env, admin, monkeypatch):
    from server import line_box_jobs
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    monkeypatch.setattr(line_box_jobs, "start", lambda *a, **k: {"total": 2})
    r = env["client"].post("/admin/work/w1/line-boxes", json={}, headers=admin)
    assert r.json() == {"status": "started", "total": 2}


def test_start_tundmatu_fail_400(env, admin, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    r = env["client"].post("/admin/work/w1/line-boxes", json={"pages": ["x.jpg"]}, headers=admin)
    assert r.status_code == 400


def test_start_409_kui_too_kaib(env, admin, monkeypatch):
    from server import line_box_jobs
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    monkeypatch.setattr(line_box_jobs, "start", lambda *a, **k: None)
    r = env["client"].post("/admin/work/w1/line-boxes", json={}, headers=admin)
    assert r.status_code == 409


def test_start_ja_estimate_asenduse_ajal_409(env, admin, monkeypatch):
    from server import line_box_jobs, replace_marker
    monkeypatch.setattr(config, "GEMINI_API_KEY", "x")
    kaivitatud = []
    monkeypatch.setattr(line_box_jobs, "start", lambda *a, **k: kaivitatud.append(1) or {"total": 2})
    replace_marker.write_marker("1640-test-w1", "u1")
    try:
        r = env["client"].post("/admin/work/w1/line-boxes", json={}, headers=admin)
        assert r.status_code == 409 and r.json()["detail"] == "replacing"
        r = env["client"].post("/admin/work/w1/line-boxes/estimate", json={}, headers=admin)
        assert r.status_code == 409 and r.json()["detail"] == "replacing"
        assert kaivitatud == []
    finally:
        replace_marker.remove_marker("1640-test-w1")
    r = env["client"].post("/admin/work/w1/line-boxes", json={}, headers=admin)
    assert r.status_code == 200


def test_start_gemini_valjas_400(env, admin, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert env["client"].post("/admin/work/w1/line-boxes", json={}, headers=admin).status_code == 400


def test_cancel_teise_liigi_too_409(env, admin, monkeypatch):
    from server import page_ops_jobs
    seen = []
    monkeypatch.setattr(page_ops_jobs, "cancel_job", lambda wid, kind: seen.append(kind) or False)
    r = env["client"].post("/admin/work/w1/line-boxes/cancel", headers=admin)
    assert r.status_code == 409 and seen == ["line_boxes"]
    monkeypatch.setattr(page_ops_jobs, "cancel_job", lambda wid, kind: True)
    r = env["client"].post("/admin/work/w1/line-boxes/cancel", headers=admin)
    assert r.json() == {"status": "cancelling"}


def test_status(env, admin):
    r = env["client"].get("/admin/work/w1/line-boxes/status", headers=admin)
    assert r.status_code == 200 and r.json()["state"] == "idle"


def _review(env, admin, **kw):
    body = {"file": "p-001.jpg", "entry_id": "e1", "state": "ok"}
    body.update(kw)
    return env["client"].put("/admin/work/w1/line-boxes/review", json=body, headers=admin)


def test_review_ok(env, admin):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    r = _review(env, admin)
    assert r.status_code == 200 and r.json()["review"]["state"] == "ok"
    assert line_boxes.load(env["work_dir"])["pages"]["p-001.jpg"]["review"]["by"] == "admin"


def test_review_vana_entry_id_409(env, admin):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    r = _review(env, admin, entry_id="muu")
    assert r.status_code == 409 and r.json()["detail"] == "entry_changed"


def test_review_aegunud_409(env, admin):
    _put(env, {"p-001.jpg": _entry("vana")})
    r = _review(env, admin)
    assert r.status_code == 409 and r.json()["detail"] == "stale"


def test_review_mittetaielik_ok_409(env, admin):
    _put(env, {"p-001.jpg": _entry(env["sha1"], complete=False)})
    r = _review(env, admin)
    assert r.status_code == 409 and r.json()["detail"] == "incomplete"


def test_review_puuduv_404(env, admin):
    assert _review(env, admin).status_code == 404


def test_vigane_failinimi_404(env, admin, editor):
    assert _review(env, admin, file="../x.jpg").status_code == 404
    assert env["client"].get("/works/w1/line-boxes/..%2Fx.jpg", headers=admin).status_code == 404
    assert env["client"].get("/works/w1/line-boxes/zz.jpg", headers=admin).status_code == 404


def test_lugemine_editor_403(env, editor):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=editor).status_code == 403


def test_lugemine_anonuumne_403(env):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg").status_code == 403


def test_lugemine_admin_ok_sisaldab_rasi(env, admin):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    r = env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=admin)
    assert r.status_code == 200
    assert r.json()["image_sha256"] == env["sha1"] and r.json()["rows"][0]["box"]


def test_lugemine_aegunud_stale(env, admin):
    _put(env, {"p-001.jpg": _entry("vana")})
    r = env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=admin)
    assert r.json() == {"stale": True}


def test_lugemine_puudub_404(env, admin):
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=admin).status_code == 404


def test_bad_peidetud_alla_admini(env, admin, editor, monkeypatch):
    _put(env, {"p-001.jpg": _entry(env["sha1"], review={"state": "bad", "by": "a", "at": "x"})})
    monkeypatch.setattr(config, "LINE_FOLLOW_MIN_ROLE", "editor")
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=editor).status_code == 404
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=admin).status_code == 200


def test_lugemine_privaatne_teos_403(env, admin, monkeypatch):
    _put(env, {"p-001.jpg": _entry(env["sha1"])})
    monkeypatch.setattr(env["router"], "can_read_work", lambda m, u: False)
    assert env["client"].get("/works/w1/line-boxes/p-001.jpg", headers=admin).status_code == 403


def test_account_line_follow_enabled(env, admin, editor):
    c = env["client"]
    assert c.get("/account", headers=admin).json()["line_follow_enabled"] is True
    assert c.get("/account", headers=editor).json()["line_follow_enabled"] is False


def test_admin_teed_nouavad_admini(env, editor):
    # require_role annab ebapiisava rolli korral 401 (get_user, kogu koodibaasi tava)
    c = env["client"]
    base = "/admin/work/w1/line-boxes"
    assert c.get(base, headers=editor).status_code in (401, 403)
    assert c.post(base + "/estimate", json={}, headers=editor).status_code in (401, 403)
    assert c.post(base, json={}, headers=editor).status_code in (401, 403)
    assert c.post(base + "/cancel", headers=editor).status_code in (401, 403)
    assert c.get(base + "/status", headers=editor).status_code in (401, 403)
    assert c.put(base + "/review", json={"file": "p-001.jpg", "entry_id": "e", "state": "ok"},
                 headers=editor).status_code in (401, 403)
