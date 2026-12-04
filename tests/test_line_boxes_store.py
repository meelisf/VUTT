"""Reakastide hoidla (#897): `_line_boxes.json` gitis, aegumine pildi räsi järgi."""
import json
import os
import subprocess

import pytest
from git import Actor

from server import line_boxes


@pytest.fixture
def line_box_work(tmp_path, monkeypatch):
    """Päris git-repoga teos, 2 lehte (mall: conftest `exemplar_work`)."""
    from server import config, git_ops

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
    return {"data": str(data), "work_dir": str(work), "slug": "1640-test-w1"}


def _entry(sha="h1", complete=True, review=None, rows=None, entry_id="e1"):
    return {
        "image_sha256": sha, "text_sha256": "t", "entry_id": entry_id,
        "model": "m", "prompt_version": 1, "created_at": "2026-12-04T00:00:00Z",
        "created_by": "test", "dropped": 0,
        "rows": rows if rows is not None else [
            {"text": "a", "doc_line": 1, "kind": "main", "box": [0.1, 0.1, 0.9, 0.2]}],
        "complete": complete, "review": review,
    }


def _git_log(work_dir):
    return subprocess.run(
        ["git", "log", "-1", "--format=%s", "--", "1640-test-w1/_line_boxes.json"],
        cwd=os.path.dirname(work_dir), capture_output=True, text=True).stdout.strip()


def test_load_puuduv_fail_tuhi_hoidla(line_box_work):
    assert line_boxes.load(line_box_work["work_dir"]) == {"version": 1, "pages": {}}


def test_load_vigane_fail_tuhi_hoidla(line_box_work):
    with open(os.path.join(line_box_work["work_dir"], line_boxes.FILENAME), "w") as f:
        f.write("{katki")
    assert line_boxes.load(line_box_work["work_dir"]) == {"version": 1, "pages": {}}


def test_put_entries_commitib(line_box_work):
    wd = line_box_work["work_dir"]
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "Reakastid: test", "tester")
    assert _git_log(wd) == "Reakastid: test"
    assert line_boxes.load(wd)["pages"]["p-001.jpg"]["entry_id"] == "e1"


def test_aegunud_kui_pilt_muutus():
    assert line_boxes.page_state(_entry("h1"), "muu") == "stale"


def test_page_state_jarjestus():
    assert line_boxes.page_state(_entry(review={"state": "ok"}), "h1") == "ok"
    assert line_boxes.page_state(_entry(review={"state": "bad"}), "h1") == "bad"
    assert line_boxes.page_state(_entry(complete=False), "h1") == "incomplete"
    assert line_boxes.page_state(_entry(), "h1") == "unreviewed"
    assert line_boxes.page_state(None, "h1") == "missing"


def test_needs_detection_tuhi_leht_sai_teksti():
    e = _entry("h", rows=[])
    assert line_boxes.needs_detection(e, "h", 3) is True
    assert line_boxes.needs_detection(e, "h", 0) is False
    assert line_boxes.needs_detection(None, "h", 0) is True
    assert line_boxes.needs_detection(_entry("h"), "x", 1) is True
    assert line_boxes.needs_detection(_entry("h"), "h", 1) is False


def test_sha_abilised():
    assert line_boxes.image_sha256(b"a") == line_boxes.image_sha256(b"a")
    assert line_boxes.text_sha256("a") != line_boxes.text_sha256("b")


def test_orvud_eemaldatakse(line_box_work):
    wd = line_box_work["work_dir"]
    line_boxes.put_entries(wd, {"vana.jpg": _entry(), "p-001.jpg": _entry()}, "x", "t")
    line_boxes.put_entries(wd, {}, "y", "t", drop_orphans={"vana.jpg"})
    pages = line_boxes.load(wd)["pages"]
    assert "vana.jpg" not in pages and "p-001.jpg" in pages


def test_commiti_viga_taastab_head(line_box_work, monkeypatch):
    from server import git_ops
    wd = line_box_work["work_dir"]
    path = os.path.join(wd, line_boxes.FILENAME)
    # HEAD-is pole faili -> kustutatakse
    monkeypatch.setattr(git_ops, "commit_add_and_remove",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("pauk")))
    with pytest.raises(RuntimeError):
        line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "x", "t")
    assert not os.path.exists(path)
    monkeypatch.undo()
    # HEAD-is on fail -> taastatakse selle sisu
    from server import config
    monkeypatch.setattr(config, "BASE_DIR", line_box_work["data"])
    monkeypatch.setattr(git_ops, "BASE_DIR", line_box_work["data"])
    monkeypatch.setattr(git_ops, "_git_repo", None)
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "ok", "t")
    committed = open(path, encoding="utf-8").read()
    monkeypatch.setattr(git_ops, "commit_add_and_remove",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("pauk")))
    with pytest.raises(RuntimeError):
        line_boxes.put_entries(wd, {"p-002.jpg": _entry()}, "x", "t")
    assert open(path, encoding="utf-8").read() == committed


def test_set_review_vead(line_box_work):
    wd = line_box_work["work_dir"]
    line_boxes.put_entries(wd, {"p-001.jpg": _entry(), "p-002.jpg": _entry(complete=False)},
                           "x", "t")
    with pytest.raises(ConflictError := line_boxes.ConflictError) as ei:
        line_boxes.set_review(wd, "p-001.jpg", "vale", "ok", "t", "h1")
    assert ei.value.code == "entry_changed"
    with pytest.raises(ConflictError) as ei:
        line_boxes.set_review(wd, "p-001.jpg", "e1", "ok", "t", "muu")
    assert ei.value.code == "stale"
    with pytest.raises(ConflictError) as ei:
        line_boxes.set_review(wd, "p-002.jpg", "e1", "ok", "t", "h1")
    assert ei.value.code == "incomplete"
    with pytest.raises(LookupError):
        line_boxes.set_review(wd, "puudub.jpg", "e1", "ok", "t", "h1")
    out = line_boxes.set_review(wd, "p-001.jpg", "e1", "ok", "t", "h1")
    assert out["review"]["state"] == "ok" and out["review"]["by"] == "t"
    assert line_boxes.load(wd)["pages"]["p-001.jpg"]["review"]["state"] == "ok"
    out = line_boxes.set_review(wd, "p-001.jpg", "e1", None, "t", "h1")
    assert out["review"] is None
    assert line_boxes.load(wd)["pages"]["p-001.jpg"]["review"] is None


def test_recover_uncommitted_taastab_head(line_box_work):
    wd = line_box_work["work_dir"]
    path = os.path.join(wd, line_boxes.FILENAME)
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "x", "t")
    committed = open(path, encoding="utf-8").read()
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"version": 1, "pages": {}}')
    out = line_boxes.recover_uncommitted_all(line_box_work["data"])
    assert out == [path]
    assert open(path, encoding="utf-8").read() == committed


def test_recover_uncommitted_kustutab_jalgimata(line_box_work):
    path = os.path.join(line_box_work["work_dir"], line_boxes.FILENAME)
    with open(path, "w") as f:
        f.write("{}")
    assert line_boxes.recover_uncommitted_all(line_box_work["data"]) == [path]
    assert not os.path.exists(path)


def test_put_entries_muutuseta_noop(line_box_work):
    wd = line_box_work["work_dir"]
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "esimene", "t")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=line_box_work["data"],
                          capture_output=True, text=True).stdout
    line_boxes.put_entries(wd, {}, "y", "t", drop_orphans={"puudub.jpg"})
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "sama", "t")
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=line_box_work["data"],
                          capture_output=True, text=True).stdout == head
    # tühi hoidla ilma failita ei loo faili
    other = os.path.join(line_box_work["data"], "teine")
    os.makedirs(other)
    line_boxes.put_entries(other, {}, "z", "t")
    assert not os.path.exists(os.path.join(other, line_boxes.FILENAME))


def test_set_review_sama_olek_noop(line_box_work):
    wd = line_box_work["work_dir"]
    line_boxes.put_entries(wd, {"p-001.jpg": _entry()}, "x", "t")
    line_boxes.set_review(wd, "p-001.jpg", "e1", None, "t", "h1")  # juba tühi
    first = line_boxes.set_review(wd, "p-001.jpg", "e1", "ok", "t", "h1")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=line_box_work["data"],
                          capture_output=True, text=True).stdout
    again = line_boxes.set_review(wd, "p-001.jpg", "e1", "ok", "u", "h1")
    assert again["review"] == first["review"]
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=line_box_work["data"],
                          capture_output=True, text=True).stdout == head
