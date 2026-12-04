"""Gemini reajoondus (#897): parser, kutse kuju, jagatud semafor. Võrku ei puututa."""
import io
import json
import os

import pytest
from PIL import Image

from server.ocr_providers import gemini

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "line_align_raw")


def _fix(nimi):
    with open(os.path.join(FIX, nimi + ".txt"), encoding="utf-8") as f:
        return f.read()


def test_parse_korras_vastus():
    boxes, dropped = gemini.parse_alignment(_fix("04na2fu4_0002"), 12)
    assert len(boxes) == 12 and all(b is not None for b in boxes)
    assert dropped == 0


def test_parse_paranda_viis_arvu():
    # {"i": 96, 387, 122, 914]} — i puudub, kast tuleb järjekorrast
    boxes, dropped = gemini.parse_alignment(_fix("04na2fu4_0012"), 35)
    assert len(boxes) == 35 and all(b is not None for b in boxes)
    assert dropped == 0
    assert boxes[1] == [0.387, 0.096, 0.914, 0.122]


def test_parse_neli_arvu_jarjekorrast():
    raw = '[{"i": 1, "box": [10, 20, 30, 40]}, {"box": [50, 60, 70, 80]}]'
    boxes, dropped = gemini.parse_alignment(raw, 2)
    assert boxes[1] == [0.06, 0.05, 0.08, 0.07]
    assert dropped == 0


def test_parse_viis_arvu_vahemikust_valjas_varuindeks():
    raw = '[{"i": 1, "box": [1, 2, 3, 4]}, {"i": 5, 20, 30, 40, 50]}]'
    boxes, dropped = gemini.parse_alignment(raw, 2)
    assert boxes[1] == [0.03, 0.02, 0.05, 0.04] and dropped == 0


def test_parse_kordus_ja_vahemikust_valjas_dropped():
    # i=98 (ymin lekkis) kohe pärast i=1 -> varuindeks 2
    boxes, dropped = gemini.parse_alignment(_fix("04na2fu4_0015"), 33)
    assert len(boxes) == 33 and all(b is not None for b in boxes)
    assert dropped == 0
    assert boxes[1] == [0.082, 0.098, 0.61, 0.126]
    # ilma varuindeksita (rida 2 juba hõivatud) kukub maha
    raw = ('[{"i": 1, "box": [1, 2, 3, 4]}, {"i": 2, "box": [1, 2, 3, 4]}, '
           '{"i": 99, "box": [1, 2, 3, 4]}, {"i": 2, "box": [5, 6, 7, 8]}]')
    boxes, dropped = gemini.parse_alignment(raw, 2)
    assert dropped == 2 and boxes[1] == [0.002, 0.001, 0.004, 0.003]


def test_parse_koordinaadid_teisendatud():
    boxes, _ = gemini.parse_alignment('[{"i":1,"box":[100,50,200,950]}]', 1)
    assert boxes == [[0.05, 0.1, 0.95, 0.2]]


def test_parse_koordinaadid_piiratud():
    boxes, _ = gemini.parse_alignment('[{"i":1,"box":[-5,0,1200,1000]}]', 1)
    assert boxes == [[0.0, 0.0, 1.0, 1.0]]


def test_parse_puuduv_rida_none():
    boxes, dropped = gemini.parse_alignment('[{"i":2,"box":[1,2,3,4]}]', 3)
    assert boxes[0] is None and boxes[2] is None and boxes[1] is not None
    assert dropped == 0


class _Resp:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data

    text = ""


def _ok(text):
    return _Resp(200, {"steps": [{"type": "model_output",
                                  "content": [{"type": "text", "text": text}]}],
                       "usage": {"total_input_tokens": 7, "total_output_tokens": 3}})


def test_align_lines_saadab_nummerdatud_read(monkeypatch):
    saadetud = {}

    def post(url, json=None, headers=None, timeout=None):
        saadetud["payload"] = json
        return _ok('[{"i":1,"box":[100,50,200,950]},{"i":2,"box":[300,50,400,950]}]')

    monkeypatch.setattr(gemini.requests, "post", post)
    monkeypatch.setattr(gemini, "_api_key", lambda: "k")
    boxes, dropped, usage = gemini.align_lines(b"jpg", ["esimene rida", "teine rida"])
    p = saadetud["payload"]
    tekst = " ".join(b["text"] for b in p["input"] if b["type"] == "text")
    assert "1. esimene rida\n2. teine rida" in tekst
    assert p["generation_config"]["thinking_level"] == gemini.GEMINI_ALIGN_THINKING_LEVEL
    assert p["store"] is False
    assert len(boxes) == 2 and dropped == 0 and usage["input_tokens"] == 7


def test_align_content_blocked(monkeypatch):
    monkeypatch.setattr(gemini.requests, "post", lambda *a, **k: _Resp(
        400, {"error": {"status": "content_blocked", "message": "x"}}))
    monkeypatch.setattr(gemini, "_api_key", lambda: "k")
    with pytest.raises(gemini.GeminiError, match="^content_blocked:"):
        gemini.align_lines(b"jpg", ["a"])


def test_scale_for_alignment_suurus_ja_vorming():
    im = Image.new("RGBA", (3200, 2000), (255, 0, 0, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = Image.open(io.BytesIO(gemini.scale_for_alignment(buf.getvalue())))
    assert out.format == "JPEG" and out.mode == "RGB"
    assert out.size == (1600, 1000)
    väike = io.BytesIO()
    Image.new("RGB", (800, 500)).save(väike, "JPEG")
    assert Image.open(io.BytesIO(gemini.scale_for_alignment(väike.getvalue()))).size == (800, 500)


def test_semafor_jagatud():
    from server import reocr_ops
    assert not hasattr(reocr_ops, "_GEMINI_SEMAPHORE")
    assert gemini.acquire_slot(None) is True
    gemini.release_slot()
    assert gemini.acquire_slot(lambda: True) is False
