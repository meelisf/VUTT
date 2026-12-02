"""Lähtefail jääb VUTT-i poolele, kuni admin on sammu 3 läbinud."""
import os

import pytest
from PIL import Image

from server.upload import store_source
from server.upload import state as upload_state


@pytest.fixture
def upload(tmp_path, monkeypatch):
    uid = "u1"
    base = tmp_path / uid
    base.mkdir(parents=True)
    monkeypatch.setattr(upload_state, "upload_dir", lambda i: str(base))
    monkeypatch.setattr(store_source.upload_state, "upload_dir", lambda i: str(base))
    upload_state.write_state(uid, {
        "id": uid, "status": "pending", "files": [],
        "meta": {"slug": "kirik-abc"},
        "remote_staging_path": "AUTO-OCR/print/u1",
        "remote_work_path": "AUTO-OCR/print/u1/kirik-abc",
    })
    return uid, base


def test_pdf_salvestatakse_lokaalselt_ja_ei_saadeta_kohe(upload, monkeypatch):
    """Fail jääb VUTT-i poolele, kuni admin on sammu 3 läbinud.

    Varem kontrollis see test, et `transfer_stored_source` ei saanud kutset.
    Seda funktsiooni enam ei ole (ADR 0028): edastus käib ALATI
    `prepress_apply.start_apply` kaudu, mille käivitab alles apply-endpoint.
    Staatus `awaiting_split` on nüüd ainus tõend, mida siin vaja on.
    """
    uid, base = upload
    src = base / "incoming.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "pdf")
    monkeypatch.setattr(store_source.file_detection, "count_pdf_pages", lambda p: 12)

    pages = store_source.store_pdf(uid, str(src))

    assert pages == 12
    assert (base / "source.pdf").is_file()
    state = upload_state.read_state(uid)
    assert state["status"] == "awaiting_split"
    assert state["expected_pages"] == 12
    assert len(state["prepress"]["pages"]) == 12
    assert all(p["mode"] == "nosplit" for p in state["prepress"]["pages"])


def test_pdf_salvestamine_kustutab_ajutise_faili(upload, monkeypatch):
    uid, base = upload
    src = base / "incoming.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "pdf")
    monkeypatch.setattr(store_source.file_detection, "count_pdf_pages", lambda p: 3)
    store_source.store_pdf(uid, str(src))
    assert not src.exists()


def test_toetamata_formaat_toustab_valueerrori(upload, monkeypatch):
    uid, base = upload
    src = base / "x.bin"
    src.write_bytes(b"\x00\x01")
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "unknown")
    with pytest.raises(ValueError, match="Toetamata"):
        store_source.store_pdf(uid, str(src))


def test_pildilehed_kogunevad_source_kausta(upload, monkeypatch):
    uid, base = upload
    monkeypatch.setattr(
        store_source.file_detection, "validate_upload_image", lambda p: (100, 200)
    )
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "jpeg")
    for n in (1, 2, 3):
        tmp = base / "in_{}.jpg".format(n)
        Image.new("RGB", (100, 200), "white").save(tmp, "JPEG")
        store_source.store_image_page(uid, str(tmp), n, 3)

    files = sorted(os.listdir(str(base / "source")))
    assert files == ["pg_001.jpg", "pg_002.jpg", "pg_003.jpg"]
    state = upload_state.read_state(uid)
    assert state["status"] == "awaiting_split"          # viimane leht → valmis
    assert len(state["prepress"]["pages"]) == 3


def test_pildilehed_jaavad_kogumisolekusse_kuni_viimaseni(upload, monkeypatch):
    uid, base = upload
    monkeypatch.setattr(
        store_source.file_detection, "validate_upload_image", lambda p: (100, 200)
    )
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "jpeg")
    tmp = base / "in_1.jpg"
    Image.new("RGB", (100, 200), "white").save(tmp, "JPEG")
    store_source.store_image_page(uid, str(tmp), 1, 3)
    assert upload_state.read_state(uid)["status"] == "collecting_images"


def test_png_konverteeritakse_jpeg_iks(upload, monkeypatch):
    uid, base = upload
    monkeypatch.setattr(
        store_source.file_detection, "validate_upload_image", lambda p: (100, 200)
    )
    monkeypatch.setattr(store_source.file_detection, "detect_file_type", lambda p: "png")
    tmp = base / "in.png"
    Image.new("RGB", (100, 200), "white").save(tmp, "PNG")
    store_source.store_image_page(uid, str(tmp), 1, 1)
    with Image.open(str(base / "source" / "pg_001.jpg")) as im:
        assert im.format == "JPEG"


def _fake_thread(monkeypatch):
    """Käivitab lõimefunktsiooni sünkroonselt.

    staticmethod on vajalik: paljas funktsioon klassi dikti sees seotaks
    meetodiks ja `start()` annaks talle instantsi argumendiks.
    """
    monkeypatch.setattr(
        store_source.threading, "Thread",
        lambda target, **kw: type("T", (), {"start": staticmethod(target)})(),
    )


def _fake_sftp(monkeypatch, published):
    """Asendab SFTP-kihi listiga, kuhu publish_atomic kirjutab sihtteed."""
    from server.upload import prepress_apply

    class _Sftp:
        def close(self):
            pass

    monkeypatch.setattr(store_source.ocr_client, "sftp_open", lambda i: _Sftp())
    monkeypatch.setattr(store_source.ocr_client, "ensure_remote_dirs",
                        lambda sftp, dirs: None)
    monkeypatch.setattr(prepress_apply, "publish_atomic",
                        lambda sftp, src, dst: published.append(dst))


# --- PNG/TIFF → JPEG teisendus (paljas convert("RGB") oli vale) ---

def _keskmine(path):
    from PIL import ImageStat
    with Image.open(path) as im:
        return ImageStat.Stat(im.convert("L")).mean[0]


def test_16bit_halltoonis_tiff_ei_lahe_valgeks(tmp_path):
    """I;16 kärbiti convert("RGB")-ga 255-le — keskmine hall andis valge lehe."""
    src = tmp_path / "in.tif"
    Image.new("I;16", (40, 30), 32768).save(src)
    dst = store_source.write_source_image(str(tmp_path / "out"), str(src), 1)
    with Image.open(dst) as im:
        assert im.mode == "RGB" and im.size == (40, 30)
    assert 120 < _keskmine(dst) < 136


def _tiff_pooratud(path, orientation, compression):
    """40×30, valge 10×10 ruut üleval vasakul, TIFF-i Orientation silt."""
    from PIL import TiffImagePlugin
    im = Image.new("L", (40, 30), 0)
    im.paste(255, (0, 0, 10, 10))
    ifd = TiffImagePlugin.ImageFileDirectory_v2()
    ifd[0x0112] = orientation
    im.save(path, tiffinfo=ifd, compression=compression)
    return im


def test_tiff_orientation_silt_rakendatakse(tmp_path):
    """LZW-TIFF Orientation 6 (90° päripäeva): mõõt vahetub, nurk liigub paremale üles."""
    src = tmp_path / "in.tif"
    _tiff_pooratud(src, 6, "tiff_lzw")
    dst = store_source.write_source_image(str(tmp_path / "out"), str(src), 1)
    with Image.open(dst) as out:
        assert out.size == (30, 40)
        g = out.convert("L")
        assert g.getpixel((25, 4)) > 200 and g.getpixel((4, 4)) < 50


def test_tihendamata_tiff_90_kraadi_pooramisega_lykatakse_tagasi(tmp_path):
    """Pillow 13 dekodeeriks selle rikutuna — parem selge viga kui segane leht."""
    src = tmp_path / "in.tif"
    _tiff_pooratud(src, 6, None)
    with pytest.raises(ValueError, match="TIFF"):
        store_source.write_source_image(str(tmp_path / "out"), str(src), 1)
    assert not os.path.exists(src)
    assert not os.path.exists(tmp_path / "out" / "pg_001.jpg")


def test_labipaistev_png_lamendatakse_valgele(tmp_path):
    src = tmp_path / "in.png"
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(src)
    dst = store_source.write_source_image(str(tmp_path / "out"), str(src), 1)
    assert _keskmine(dst) > 250
