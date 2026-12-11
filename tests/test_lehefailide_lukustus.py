"""Lehefailide ühtne lugemise-muutmise-lukustamise kord (#920 D11-05, #921 D11-09)."""
import json
import os
import threading
import time

import pytest
from git import Repo


@pytest.fixture
def teos(tmp_path, monkeypatch):
    import server.git_ops as git_ops
    import server.admin_page_ops as apo
    data_dir = tmp_path / "data"
    folder = data_dir / "1690-w1"
    folder.mkdir(parents=True)
    for i, base in enumerate(("a", "b", "c"), start=1):
        (folder / f"{base}.jpg").write_bytes(b"\xff\xd8\xff")
        (folder / f"{base}.txt").write_text(f"tekst {base}", encoding="utf-8")
        (folder / f"{base}.json").write_text(json.dumps({"sequence": i * 100, "comments": []}),
                                             encoding="utf-8")
    r = Repo.init(str(data_dir))
    with r.config_writer() as cw:
        cw.set_value("user", "name", "t").set_value("user", "email", "t@t")
    r.index.add([f"1690-w1/{f.name}" for f in folder.iterdir()])
    r.index.commit("v1")
    monkeypatch.setattr(git_ops, "BASE_DIR", str(data_dir))
    monkeypatch.setattr(apo, "BASE_DIR", str(data_dir))
    return folder, r


def _json(folder, base):
    return json.loads((folder / f"{base}.json").read_text(encoding="utf-8"))


def test_jarjestamine_ootab_lehelukku_ja_kommentaar_ei_kao(teos):
    """D11-05: järjestamine hoiab `page_lock`-i lugemisest kirjutuseni."""
    from server.admin_page_ops import reorder_pages
    from server.page_locks import page_lock
    folder, _ = teos
    tulemus = {}
    hoian = threading.Event()
    vabasta = threading.Event()

    def kommenteerija():
        with page_lock(str(folder / "b.json")):
            hoian.set()
            vabasta.wait(timeout=5)
            d = _json(folder, "b")
            d["comments"].append({"id": 1, "text": "uus"})
            (folder / "b.json").write_text(json.dumps(d), encoding="utf-8")

    t1 = threading.Thread(target=kommenteerija)
    t1.start()
    assert hoian.wait(timeout=5)
    t2 = threading.Thread(target=lambda: tulemus.update(
        reorder_pages(str(folder), ["c.jpg", "a.jpg", "b.jpg"], "admin")))
    t2.start()
    time.sleep(0.2)
    assert not tulemus, "järjestamine ei tohi lukus lehte kirjutada"
    vabasta.set()
    t1.join(5)
    t2.join(5)

    assert tulemus == {"status": "success"}
    b = _json(folder, "b")
    assert b["sequence"] == 300
    assert b["comments"] == [{"id": 1, "text": "uus"}]


def test_jarjestamine_ei_muuda_midagi_kui_hilisem_leht_on_loetamatu(teos):
    from server.admin_page_ops import reorder_pages
    folder, repo = teos
    (folder / "c.json").write_text("{katki", encoding="utf-8")
    enne = {b: (folder / f"{b}.json").read_text() for b in ("a", "b")}
    head = repo.head.commit.hexsha

    r = reorder_pages(str(folder), ["b.jpg", "a.jpg", "c.jpg"], "admin")

    assert "error" in r
    assert {b: (folder / f"{b}.json").read_text() for b in ("a", "b")} == enne
    assert repo.head.commit.hexsha == head


def test_jarjestamine_on_uks_commit(teos):
    from server.admin_page_ops import reorder_pages
    folder, repo = teos
    reorder_pages(str(folder), ["c.jpg", "a.jpg", "b.jpg"], "admin")
    assert repo.head.commit.message.startswith("Muuda lehekülgede järjekorda")
    assert set(repo.head.commit.stats.files) == {"1690-w1/a.json", "1690-w1/b.json", "1690-w1/c.json"}
    assert [_json(folder, b)["sequence"] for b in ("c", "a", "b")] == [100, 200, 300]


def test_tasakaalustus_commitib(teos):
    from server.admin_page_ops import rebalance_sequences
    folder, repo = teos
    (folder / "b.json").write_text(json.dumps({"sequence": 101}), encoding="utf-8")
    rebalance_sequences(str(folder), "admin")
    assert _json(folder, "b")["sequence"] == 200
    assert "Tasakaalusta" in repo.head.commit.message


def test_pages_locked_dedubleerib_ja_sorteerib(tmp_path):
    from server import page_locks
    vota = []
    algne = page_locks.page_lock

    from contextlib import contextmanager

    @contextmanager
    def jalgiv(path):
        vota.append(os.path.basename(path))
        with algne(path):
            yield

    page_locks.page_lock = jalgiv
    try:
        with page_locks.pages_locked([str(tmp_path / "b.txt"), str(tmp_path / "a.json"),
                                      str(tmp_path / "b.json")]):
            pass
    finally:
        page_locks.page_lock = algne
    assert [os.path.splitext(v)[0] for v in vota] == ["a", "b"]


def test_poolik_failipaar_taastatakse_ka_ilma_rollbackita(teos, monkeypatch):
    """D11-09: teise faili kirjutusviga ei jäta uut teksti vanade annotatsioonidega."""
    import server.git_ops as git_ops
    folder, _ = teos
    txt, js = str(folder / "a.txt"), str(folder / "a.json")
    enne_json = (folder / "a.json").read_text()
    algne = git_ops.atomic_write_text

    def kukub_jsonil(path, content):
        if path == js:
            raise OSError("ketas täis")
        return algne(path, content)

    monkeypatch.setattr(git_ops, "atomic_write_text", kukub_jsonil)
    with pytest.raises(OSError):
        git_ops.save_with_git(txt, "uus tekst", "admin", additional_files=[(js, '{"uus": 1}')])

    assert (folder / "a.txt").read_text() == "tekst a"
    assert (folder / "a.json").read_text() == enne_json


def test_git_torke_korral_failid_jaavad_alles(teos, monkeypatch):
    """`rollback_on_error=False` tähendus jääb: git-tõrge ei kaota kettale kirjutatut."""
    import subprocess
    import server.git_ops as git_ops
    folder, _ = teos
    txt, js = str(folder / "a.txt"), str(folder / "a.json")
    algne_run = subprocess.run

    def kukub_commitil(cmd, *a, **k):
        if cmd[:2] == ["git", "commit"]:
            raise subprocess.CalledProcessError(1, cmd, stderr="katki")
        return algne_run(cmd, *a, **k)

    monkeypatch.setattr(git_ops.subprocess, "run", kukub_commitil)
    monkeypatch.setattr(git_ops, "_record_git_failure", lambda *a, **k: None)
    res = git_ops.save_with_git(txt, "uus tekst", "admin", additional_files=[(js, '{"uus": 1}')])

    assert res["success"] is False
    assert (folder / "a.txt").read_text() == "uus tekst"
    assert (folder / "a.json").read_text() == '{"uus": 1}'
