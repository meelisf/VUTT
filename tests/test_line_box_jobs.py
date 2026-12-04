"""Reatuvastuse taustatöö (#897): plaan, tuvastus, katkestus, välistus lehetoimingutega."""
import hashlib
import os
import subprocess
import threading
import time

import pytest

from server import line_box_jobs, line_boxes, page_ops_jobs
from server.ocr_providers import gemini
from tests.test_line_boxes_store import line_box_work  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def _puhas_register():
    page_ops_jobs._reset_for_tests()
    yield
    page_ops_jobs._reset_for_tests()


@pytest.fixture
def fake_gemini(monkeypatch):
    """Gemini asendus: iga rida saab kasti; `calls` loeb kutseid."""
    st = {"calls": [], "scaled": [], "boxes_fn": None, "error": None}

    def scale(b):
        st["scaled"].append(b)
        return b"scaled:" + b

    def align(image_bytes, rows, should_cancel=None):
        st["calls"].append((image_bytes, list(rows)))
        if st["error"]:
            raise st["error"]
        if st["boxes_fn"]:
            boxes = st["boxes_fn"](rows, len(st["calls"]))
        else:
            boxes = [[0.1, 0.1, 0.9, 0.2] for _ in rows]
        # Päris `gemini._normalize_usage` kuju — vale kuju peitis kord kulu nullimise.
        return boxes, 0, {"input_tokens": 10, "output_tokens": 5, "thought_tokens": 2,
                          "cached_tokens": 0, "total_tokens": 17}

    monkeypatch.setattr(gemini, "scale_for_alignment", scale)
    monkeypatch.setattr(gemini, "align_lines", align)
    return st


def _oota(work_id, timeout=10.0):
    t0 = time.time()
    while page_ops_jobs.get_status(work_id).get("state") == "running":
        if time.time() - t0 > timeout:
            raise AssertionError("töö ei lõppenud")
        time.sleep(0.02)
    return page_ops_jobs.get_status(work_id)


def _run(wd, pages=None, redo=False, work_id="w1"):
    assert line_box_jobs.start(work_id, wd, pages, redo, "tester") is not None
    return _oota(work_id)


def _log(wd):
    return subprocess.run(
        ["git", "log", "--format=%s", "--", "1640-test-w1/_line_boxes.json"],
        cwd=os.path.dirname(wd), capture_output=True, text=True).stdout.split("\n")


def test_tuhi_leht_ei_kutsu_geminit(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    for n in ("001", "002"):
        with open(os.path.join(wd, f"p-{n}.txt"), "w") as f:
            f.write("\n  \n")
    st = _run(wd)
    assert st["state"] == "done"
    assert fake_gemini["calls"] == []
    pages = line_boxes.load(wd)["pages"]
    assert pages["p-001.jpg"]["rows"] == [] and pages["p-001.jpg"]["complete"] is True
    assert st["result"]["empty"] == 2 and st["result"]["done"] == 2
    assert _log(wd)[0] == "Reakastid: 2 lehte"


def test_kokkuvote_loeb_tokenid(line_box_work, fake_gemini):
    """Kahe lehe kulu summeerub; mõtlemine (thought) läheb väljundi alla."""
    st = _run(line_box_work["work_dir"], pages=["p-001.jpg", "p-002.jpg"])
    assert st["result"]["usage"] == {"input": 20, "output": 14}


def test_plan_jatab_kehtiva_vahele(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    _run(wd, pages=["p-001.jpg"])
    p = line_box_jobs.plan(wd, None, False)
    assert p["pages"] == ["p-002.jpg"]
    assert p["empty"] == []
    # valitud lehed filtreeritakse samuti
    assert line_box_jobs.plan(wd, ["p-001.jpg"], False)["pages"] == []


def test_plan_redo_votab_koik(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    _run(wd)
    p = line_box_jobs.plan(wd, None, True)
    assert p["pages"] == ["p-001.jpg", "p-002.jpg"]
    config = line_box_jobs.config   # objekt, mida kood tegelikult loeb
    oodatav = 2 * (1845 * config.GEMINI_PRICE_INPUT_PER_M
                   + 1773 * config.GEMINI_PRICE_OUTPUT_PER_M) / 1e6 * config.GEMINI_EUR_PER_USD
    assert p["estimate_eur"] == pytest.approx(oodatav)


def test_plan_tundmatu_fail_valueerror(line_box_work):
    with pytest.raises(ValueError):
        line_box_jobs.plan(line_box_work["work_dir"], ["puudub.jpg"], False)


def test_mittetaielik_kordus_uks_kord(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    fake_gemini["boxes_fn"] = lambda rows, n: [None for _ in rows]
    st = _run(wd, pages=["p-001.jpg"])
    assert len(fake_gemini["calls"]) == 2
    e = line_boxes.load(wd)["pages"]["p-001.jpg"]
    assert e["complete"] is False
    assert e["rows"][0]["box"] is None
    assert st["result"]["incomplete"] == 1


def test_content_blocked_vahele(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    fake_gemini["error"] = gemini.GeminiError(f"{gemini.CONTENT_BLOCKED}: keeldus")
    st = _run(wd)
    assert sorted(st["result"]["blocked"]) == ["p-001.jpg", "p-002.jpg"]
    assert st["result"]["failed"] == []
    assert line_boxes.load(wd)["pages"] == {}


def test_rasi_samast_puhvrist(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    _run(wd, pages=["p-001.jpg"])
    saadud = fake_gemini["scaled"][0]
    e = line_boxes.load(wd)["pages"]["p-001.jpg"]
    assert e["image_sha256"] == hashlib.sha256(saadud).hexdigest()
    assert fake_gemini["calls"][0][0] == b"scaled:" + saadud
    assert e["text_sha256"] == line_boxes.text_sha256("tekst")
    assert e["rows"] == [{"text": "tekst", "doc_line": 1, "kind": "main",
                          "box": [0.1, 0.1, 0.9, 0.2]}]
    assert e["review"] is None and e["created_by"] == "tester"
    assert e["created_at"].endswith("Z")
    assert e["prompt_version"] == gemini.ALIGN_PROMPT_VERSION


def test_katkestus_salvestab_valmis(line_box_work, fake_gemini, monkeypatch):
    monkeypatch.setattr(line_box_jobs.config, "GEMINI_ALIGN_PARALLEL", 1)
    wd = line_box_work["work_dir"]

    def boxes(rows, n):
        if n == 1:
            assert page_ops_jobs.cancel_job("w1", "line_boxes") is True
        return [[0.1, 0.1, 0.9, 0.2] for _ in rows]

    fake_gemini["boxes_fn"] = boxes
    st = _run(wd)
    assert st["state"] == "cancelled"
    assert len(fake_gemini["calls"]) == 1
    pages = line_boxes.load(wd)["pages"]
    assert list(pages) == ["p-001.jpg"]
    assert _log(wd)[0] == "Reakastid: 1 lehte"
    assert st["result"]["done"] == 1


def test_lehetoiming_valistab(line_box_work, fake_gemini):
    lase = threading.Event()
    assert page_ops_jobs.start_job("w1", "page_ops", 1, "x", lambda p: lase.wait(5))
    try:
        assert line_box_jobs.start("w1", line_box_work["work_dir"], None, False, "t") is None
        assert page_ops_jobs.cancel_job("w1", "line_boxes") is False
    finally:
        lase.set()
    _oota("w1")


def test_loppkommit_eemaldab_orvud(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    _run(wd)
    os.remove(os.path.join(wd, "p-002.jpg"))
    _run(wd, redo=True)
    assert list(line_boxes.load(wd)["pages"]) == ["p-001.jpg"]


def test_ebaonnestunud_leht_kordus_uks_kord(line_box_work, fake_gemini, monkeypatch):
    wd = line_box_work["work_dir"]
    orig = gemini.align_lines
    n = {"c": 0}

    def align(image_bytes, rows, should_cancel=None):
        n["c"] += 1
        if n["c"] == 1:
            raise gemini.GeminiError("Gemini päring ebaõnnestus: 503")
        return orig(image_bytes, rows, should_cancel)

    monkeypatch.setattr(gemini, "align_lines", align)
    st = _run(wd, pages=["p-001.jpg"])
    assert n["c"] == 2
    assert st["result"]["failed"] == [] and st["result"]["done"] == 1
    assert line_boxes.load(wd)["pages"]["p-001.jpg"]["complete"] is True


def test_ebaonnestunud_kaks_korda_failed(line_box_work, fake_gemini):
    wd = line_box_work["work_dir"]
    fake_gemini["error"] = gemini.GeminiError("Gemini päring ebaõnnestus: 503")
    st = _run(wd, pages=["p-001.jpg"])
    assert len(fake_gemini["calls"]) == 2
    assert st["result"]["failed"] == ["p-001.jpg"]
    assert line_boxes.load(wd)["pages"] == {}


def test_katkestus_korduse_ajal_hoiab_esimese(line_box_work, fake_gemini, monkeypatch):
    monkeypatch.setattr(line_box_jobs.config, "GEMINI_ALIGN_PARALLEL", 1)
    wd = line_box_work["work_dir"]

    def boxes(rows, n):
        # 1. kutse: mittetäielik + katkestus → kordus ei jõua Geminini
        assert page_ops_jobs.cancel_job("w1", "line_boxes") is True
        return [None for _ in rows]

    fake_gemini["boxes_fn"] = boxes
    st = _run(wd)
    assert st["state"] == "cancelled"
    assert len(fake_gemini["calls"]) == 1
    pages = line_boxes.load(wd)["pages"]
    assert list(pages) == ["p-001.jpg"]
    assert pages["p-001.jpg"]["complete"] is False
    assert st["result"]["incomplete"] == 1


def test_vahekommiti_toorge_ei_kaota_kirjeid(line_box_work, fake_gemini, monkeypatch):
    """Esimene vahekommit kukub → töö jätkub, lõpuks on kõik kirjed salvestatud."""
    monkeypatch.setattr(line_box_jobs.config, "GEMINI_ALIGN_PARALLEL", 1)
    monkeypatch.setattr(line_box_jobs, "COMMIT_EVERY", 1)
    wd = line_box_work["work_dir"]
    orig = line_boxes.put_entries
    kutsed = []

    def put(*a, **kw):
        kutsed.append(sorted(a[1]))
        if len(kutsed) == 1:
            raise RuntimeError("git_index_sync_pending")
        return orig(*a, **kw)

    monkeypatch.setattr(line_boxes, "put_entries", put)
    st = _run(wd)
    assert st["state"] == "done"
    assert len(fake_gemini["calls"]) == 2
    assert sorted(line_boxes.load(wd)["pages"]) == ["p-001.jpg", "p-002.jpg"]
    assert kutsed[0] == ["p-001.jpg"]                  # kukkunud vahekommit
    assert ["p-001.jpg", "p-002.jpg"] in kutsed[1:]    # ootel kirje jäi alles


def test_pusiv_salvestustoorge_loppeb_veaga(line_box_work, fake_gemini, monkeypatch):
    """Ka lõppkommit kukub → olek error, sõnumis salvestamata lehtede arv."""
    monkeypatch.setattr(line_box_jobs.config, "GEMINI_ALIGN_PARALLEL", 1)
    monkeypatch.setattr(line_box_jobs, "COMMIT_EVERY", 1)
    wd = line_box_work["work_dir"]

    def put(*a, **kw):
        raise RuntimeError("git katki")

    monkeypatch.setattr(line_boxes, "put_entries", put)
    st = _run(wd)
    assert st["state"] == "error"
    assert "2 lehte jäi salvestamata" in st["error"]
    n = len(fake_gemini["calls"])
    assert n == 2
    time.sleep(0.1)
    assert len(fake_gemini["calls"]) == n              # pärast lõppu Gemini kutseid ei tule
    assert line_boxes.load(wd)["pages"] == {}
