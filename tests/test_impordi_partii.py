"""Partii 1 impordiskript (#897): ainult tõendatult samad tekst ja pilt."""
import importlib.util
import io
import json
import os
import subprocess

import pytest
from git import Actor
from PIL import Image

from server import line_boxes
from server.ocr_providers import gemini

SKRIPT = os.path.join(os.path.dirname(__file__), "..", "scripts", "archive",
                      "rea_joondus", "impordi_partii.py")


def _lae():
    spec = importlib.util.spec_from_file_location("impordi_partii", SKRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _jpeg(size=(300, 200), mode="RGB", rotate=0, q=90):
    im = Image.new("RGB", size, (255, 255, 255))
    for x in range(20, 200, 7):                      # asümmeetriline muster
        for y in range(10, 60):
            im.putpixel((x, y), (0, 0, 0))
    for x in range(250, 290):
        for y in range(150, 190):
            im.putpixel((x, y), (90, 90, 90))
    if rotate:
        im = im.rotate(rotate)
    im = im.convert(mode).convert("RGB") if mode != "RGB" else im
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


def test_image_matches_sama_pilt():
    m = _lae()
    a = _jpeg(q=95)
    assert m.image_matches(a, _jpeg(q=70))


def test_image_matches_pooratud_180_ei_labi():
    m = _lae()
    assert not m.image_matches(_jpeg(), _jpeg(rotate=180))


def test_image_matches_muu_mood_ei_labi():
    m = _lae()
    assert not m.image_matches(_jpeg(), _jpeg(size=(400, 200)))


RAW = '[{"i": 1, "box": [10, 20, 100, 500]}, {"i": 2, "box": [110, 20, 200, 500]}]'


@pytest.fixture
def partii(tmp_path, monkeypatch):
    from server import config, git_ops

    data = tmp_path / "data"
    data.mkdir()
    work = data / "1644-test-w1"
    work.mkdir()
    img = _jpeg()
    (work / "00001.jpg").write_bytes(img)
    (work / "00001.txt").write_text("esimene\nteine", encoding="utf-8")
    (work / "_metadata.json").write_text(json.dumps({"id": "w1"}), encoding="utf-8")
    monkeypatch.setattr(config, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "_git_repo", None)
    repo = git_ops.get_or_init_repo()
    actor = Actor("test", "test@vutt.local")
    repo.git.add(A=True)
    repo.index.commit("init", author=actor, committer=actor)

    p = tmp_path / "partii"
    (p / "in").mkdir(parents=True)
    (p / "out_gemini").mkdir()
    (p / "in" / "s1.jpg").write_bytes(_jpeg(q=70))
    (p / "in" / "s1.lines").write_text("esimene\nteine", encoding="utf-8")
    meta = {"work_id": "w1", "page": 1, "file": "00001.jpg", "slug": "1644-test-w1",
            "text_sha256": line_boxes.text_sha256("esimene\nteine"),
            "rows": [{"doc_line": 1, "kind": "main"}, {"doc_line": 2, "kind": "main"}]}
    (p / "in" / "s1.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (p / "out_gemini" / "s1.json").write_text(json.dumps({"raw": RAW, "boxes": []}),
                                              encoding="utf-8")
    return {"dir": str(p), "work": str(work), "meta": meta, "meta_path": str(p / "in" / "s1.meta.json")}


def test_kuivkaivitus_ei_kirjuta(partii, capsys):
    m = _lae()
    tulem = m.impordi(partii["dir"], apply=False)
    assert tulem["imporditav"] == 1
    assert not os.path.exists(os.path.join(partii["work"], line_boxes.FILENAME))


def test_teksti_rasi_erinev_jaetakse_vahele(partii):
    m = _lae()
    with open(os.path.join(partii["work"], "00001.txt"), "w", encoding="utf-8") as f:
        f.write("muudetud\nteine")
    tulem = m.impordi(partii["dir"], apply=True)
    assert tulem["tekst muutunud"] == 1 and tulem.get("imporditav", 0) == 0
    assert not os.path.exists(os.path.join(partii["work"], line_boxes.FILENAME))


def test_teost_pole_kui_id_ei_klapi(partii):
    m = _lae()
    meta = dict(partii["meta"], work_id="muu")
    with open(partii["meta_path"], "w") as f:
        json.dump(meta, f)
    assert m.impordi(partii["dir"], apply=False)["teost pole"] == 1


def test_import_kirje_kuju(partii):
    m = _lae()
    tulem = m.impordi(partii["dir"], apply=True)
    assert tulem["imporditav"] == 1
    d = line_boxes.load(partii["work"])["pages"]["00001.jpg"]
    with open(os.path.join(partii["work"], "00001.jpg"), "rb") as f:
        assert d["image_sha256"] == line_boxes.image_sha256(f.read())
    assert d["text_sha256"] == partii["meta"]["text_sha256"]
    assert d["created_by"] == "partii-1" and d["review"] is None
    assert d["model"] == "gemini-3.8-flash"
    assert d["prompt_version"] == gemini.ALIGN_PROMPT_VERSION == 1
    assert d["complete"] is True and d["dropped"] == 0
    assert [r["text"] for r in d["rows"]] == ["esimene", "teine"]
    assert d["rows"][0]["box"] is not None and d["rows"][1]["doc_line"] == 2
    log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=os.path.dirname(partii["work"]),
                         capture_output=True, text=True).stdout
    assert "Partii 1" in log
    # korduskäivitus: olemas
    assert m.impordi(partii["dir"], apply=True)["olemas"] == 1


def test_viga_raw_jaetakse_vahele(partii):
    m = _lae()
    with open(os.path.join(partii["dir"], "out_gemini", "s1.json"), "w") as f:
        json.dump({"raw": "VIGA: x"}, f)
    assert m.impordi(partii["dir"], apply=True)["gemini viga"] == 1
