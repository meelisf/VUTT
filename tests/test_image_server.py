import hmac
import hashlib
import os
import time
import pytest


def test_safe_image_path_allows_jpg(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "page_001.jpg"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is True


def test_safe_image_path_allows_jpeg(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "scan.jpeg"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is True


def test_safe_image_path_allows_png(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "page.png"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is True


def test_safe_image_path_blocks_metadata_json(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "_metadata.json"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is False


def test_safe_image_path_blocks_txt(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "page_001.txt"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is False


def test_safe_image_path_blocks_page_json(tmp_path):
    from server.image_server import _is_safe_image_path
    f = tmp_path / "work" / "page_001.json"
    f.parent.mkdir()
    f.touch()
    assert _is_safe_image_path(str(f), str(tmp_path)) is False


def test_safe_image_path_blocks_path_outside_base(tmp_path):
    from server.image_server import _is_safe_image_path
    outside = str(tmp_path.parent / "other" / "secret.jpg")
    assert _is_safe_image_path(outside, str(tmp_path)) is False


def test_safe_image_path_blocks_symlink_outside_base(tmp_path):
    from server.image_server import _is_safe_image_path
    outside = tmp_path.parent / "secret.jpg"
    outside.touch()
    link = tmp_path / "work"
    link.mkdir()
    link_file = link / "page.jpg"
    link_file.symlink_to(outside)
    assert _is_safe_image_path(str(link_file), str(tmp_path)) is False


def test_generate_og_image_is_language_neutral_dashboard_crop(tmp_path):
    from PIL import Image
    from server.image_server import generate_og_image

    source_path = tmp_path / "page.jpg"
    output_path = tmp_path / "og.jpg"
    Image.new("RGB", (600, 900), "white").save(source_path)

    assert generate_og_image(str(source_path), str(output_path)) is True

    with Image.open(output_path) as result:
        assert result.size == (1200, 630)
        assert result.format == "JPEG"
        # Keele-neutraalne pilt ei lisa allserva tumedat gradienti ega märgendeid.
        assert sum(result.convert("RGB").getpixel((20, 610))) > 700


def test_get_or_create_og_image_uses_first_page_and_cache(tmp_path):
    from PIL import Image
    from server.image_server import get_or_create_og_image

    work = tmp_path / "work"
    work.mkdir()
    Image.new("RGB", (400, 600), "white").save(work / "page_001.jpg")
    (work / "page_001.json").write_text('{"sequence": 1}', encoding="utf-8")
    (work / "_metadata.json").write_text('{"tags": []}', encoding="utf-8")

    first = get_or_create_og_image(str(work))
    second = get_or_create_og_image(str(work))
    assert first == second
    assert os.path.basename(first) == "_og_v2_page_001.jpg"
    assert os.path.exists(first)


# ---------------------------------------------------------------------------
# Dashboardi kaanepilt (#178)
# ---------------------------------------------------------------------------

def _make_work(tmp_path, pages=3, size=(400, 600)):
    from PIL import Image
    work = tmp_path / "work"
    work.mkdir(parents=True)
    for i in range(1, pages + 1):
        Image.new("RGB", size, "white").save(work / f"page_00{i}.jpg")
        (work / f"page_00{i}.json").write_text('{"sequence": %d}' % i, encoding="utf-8")
    return work


def test_cover_on_eraldi_versioonitud_fail(tmp_path):
    """Kaanepilt on oma nimeruumis + versioonis, et vanad 560 px coverid uueneksid."""
    from server.image_server import get_or_create_thumbnail, COVER_VERSION

    work = _make_work(tmp_path)
    first = get_or_create_thumbnail(str(work))
    second = get_or_create_thumbnail(str(work))

    assert first == second  # cache
    assert os.path.basename(first) == f"_cover_v{COVER_VERSION}_page_001.jpg"
    assert os.path.exists(first)


def test_cover_on_kaardi_kasti_moodus(tmp_path):
    """Kaart on LAI kast (h-40 + object-cover) — kaas peab katma laiuse, mitte ainult
    kõrguse. Ainult kõrguse järgi skaleerimine andis portreelehelt 241 px laia pildi,
    mida kaart venitas ~1,3× (Retinal 2,6×) → udu."""
    from PIL import Image
    from server.image_server import get_or_create_thumbnail, COVER_BOX

    work = _make_work(tmp_path)
    with Image.open(get_or_create_thumbnail(str(work))) as img:
        assert img.size == COVER_BOX == (640, 320)


def test_cover_on_sama_moodus_ka_topeltlehel(tmp_path):
    """REGRESSIOON: portreeleht (udu) ja topeltleht (terav) said varem eri laiuse
    (241 vs 497 px). Kaardi kast on sama → kaas peab olema sama."""
    from PIL import Image
    from server.image_server import get_or_create_thumbnail

    portree = _make_work(tmp_path / "a", size=(2311, 3448))
    topelt = _make_work(tmp_path / "b", size=(6118, 4428))

    with Image.open(get_or_create_thumbnail(str(portree))) as a, \
            Image.open(get_or_create_thumbnail(str(topelt))) as b:
        assert a.size == b.size == (640, 320)


def test_cover_ei_kustuta_lehekulje_thumbe(tmp_path):
    """REGRESSIOON: kaane genereerimine glob'is _thumb_*.jpg ja kustutas KÕIK
    leheküljegridi thumbid → iga dashboardi vaatamine sundis Workspace'i neid
    uuesti genereerima."""
    from server.image_server import get_or_create_thumbnail, get_or_create_page_thumbnail

    work = _make_work(tmp_path)
    for i in (1, 2, 3):
        get_or_create_page_thumbnail(str(work), f"_thumb_page_00{i}.jpg")

    get_or_create_thumbnail(str(work))

    thumbs = sorted(os.listdir(work / "_thumbs"))
    assert "_thumb_page_001.jpg" in thumbs
    assert "_thumb_page_002.jpg" in thumbs
    assert "_thumb_page_003.jpg" in thumbs


def test_cover_koristab_ainult_vananenud_coverid(tmp_path):
    """Esilehe muutumisel/versiooni tõstmisel kaob vana cover, lehe-thumbid jäävad."""
    from server.image_server import get_or_create_thumbnail

    work = _make_work(tmp_path)
    thumbs_dir = work / "_thumbs"
    thumbs_dir.mkdir(exist_ok=True)
    (thumbs_dir / "_cover_v0_vana.jpg").write_bytes(b"vana")
    (thumbs_dir / "_thumb_page_002.jpg").write_bytes(b"lehe-thumb")

    current = get_or_create_thumbnail(str(work))

    listing = sorted(os.listdir(thumbs_dir))
    assert "_cover_v0_vana.jpg" not in listing      # vananenud cover koristatud
    assert "_thumb_page_002.jpg" in listing          # lehe-thumb puutumata
    assert os.path.basename(current) in listing


def test_invalidate_cover_kustutab_muudetud_lehe_kaane(tmp_path):
    """Pildi asendamisel/pööramisel invalideeriti kaas varem "tasuta", sest kaas OLI
    esilehe thumb. Eraldi nimeruumiga peab seda tegema selgesõnaliselt — muidu jääb
    dashboardile vana pilt."""
    from server.image_server import get_or_create_thumbnail, invalidate_cover

    work = _make_work(tmp_path)
    cover = get_or_create_thumbnail(str(work))
    assert os.path.exists(cover)

    invalidate_cover(str(work), "page_001.jpg")

    assert not os.path.exists(cover)
    assert os.path.exists(get_or_create_thumbnail(str(work)))  # regenereerub


def test_invalidate_cover_ei_puutu_teise_lehe_muutmisel(tmp_path):
    from server.image_server import get_or_create_thumbnail, invalidate_cover

    work = _make_work(tmp_path)
    cover = get_or_create_thumbnail(str(work))

    invalidate_cover(str(work), "page_002.jpg")

    assert os.path.exists(cover)


def test_cover_on_vaiksem_kui_vana_560px_variant(tmp_path):
    """Kaas peab jääma leheküljegridi thumbist kergemaks. Crop lisab laiust, aga võtab
    ära üla-/alaserva, mida kaart niikuinii ei kuva — päris skaneeringul 75 → 60 kB."""
    from server.image_server import generate_thumbnail, get_or_create_thumbnail

    work = _make_work(tmp_path, size=(1200, 1800))
    vana = work / "vana_560.jpg"
    generate_thumbnail(str(work / "page_001.jpg"), str(vana), height=560, quality=85)

    uus = get_or_create_thumbnail(str(work))
    assert os.path.getsize(uus) < os.path.getsize(vana)


def test_thumbnail_kirjutus_on_atomaarne(tmp_path, monkeypatch):
    """Pooleliolev pisipilt ei tohi kunagi olla sihtnime all (N19-13)."""
    from PIL import Image as PILImage
    from server import image_server

    work = _make_work(tmp_path)
    siht = work / "_thumb_page_001.jpg"
    nahtud = []
    orig_save = PILImage.Image.save

    def save(self, fp, *a, **kw):
        nahtud.append((str(fp), siht.exists()))
        return orig_save(self, fp, *a, **kw)

    monkeypatch.setattr(PILImage.Image, "save", save)
    assert image_server.generate_thumbnail(str(work / "page_001.jpg"), str(siht))
    assert nahtud and nahtud[0][0] != str(siht) and nahtud[0][1] is False
    assert siht.exists() and not list(work.glob("*.tmp.*"))


# ---------------------------------------------------------------------------
# HMAC tokeni valideerimine
# ---------------------------------------------------------------------------

SECRET = "test-image-secret"


def _make_sig(work_id: str, exp: int) -> str:
    return hmac.new(SECRET.encode(), f"image:{work_id}:{exp}".encode(), hashlib.sha256).hexdigest()


@pytest.fixture(autouse=True)
def patch_image_secret(monkeypatch):
    import server.image_server as img
    monkeypatch.setattr(img, "IMAGE_TOKEN_SECRET", SECRET)


def test_validate_image_token_valid():
    from server.image_server import _validate_image_token
    exp = int(time.time()) + 3600
    sig = _make_sig("work123", exp)
    assert _validate_image_token("work123", str(exp), sig) is True


def test_validate_image_token_expired():
    from server.image_server import _validate_image_token
    exp = int(time.time()) - 1
    sig = _make_sig("work123", exp)
    assert _validate_image_token("work123", str(exp), sig) is False


def test_validate_image_token_wrong_sig():
    from server.image_server import _validate_image_token
    exp = int(time.time()) + 3600
    assert _validate_image_token("work123", str(exp), "bad-sig") is False


def test_validate_image_token_wrong_work():
    from server.image_server import _validate_image_token
    exp = int(time.time()) + 3600
    sig = _make_sig("other-work", exp)
    assert _validate_image_token("work123", str(exp), sig) is False


def test_validate_image_token_missing_params():
    from server.image_server import _validate_image_token
    assert _validate_image_token("work123", "", "") is False
    assert _validate_image_token("work123", "not-a-number", "sig") is False


def test_check_image_access_restricted_work_valid_token():
    from server.image_server import _check_image_access
    exp = int(time.time()) + 3600
    sig = _make_sig("syktl7", exp)
    meta = {"id": "syktl7", "collections": ["col-restricted"], "shareable": False}
    assert _check_image_access("syktl7", meta, f"exp={exp}&sig={sig}") is True


def test_check_image_access_allows_shareable_without_token():
    from server.image_server import _check_image_access
    meta = {"id": "syktl7", "collections": ["col-restricted"], "shareable": True}
    assert _check_image_access("syktl7", meta, "") is True


# --- #419: esilehe valik ei loe valmis teosel kõigi lehtede JSON-e ---

def _sequence_work(tmp_path, n):
    import json
    from PIL import Image
    work = tmp_path / "teos"
    work.mkdir()
    for i in range(n):
        Image.new("RGB", (40, 60), "white").save(work / f"p{i:04d}.jpg")
        (work / f"p{i:04d}.json").write_text(json.dumps({"sequence": (n - i) * 100}))
    return work


def _count_json_opens(monkeypatch):
    import builtins
    opened = []
    real_open = builtins.open

    def counting_open(file, *args, **kwargs):
        if str(file).endswith(".json"):
            opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", counting_open)
    return opened


def test_esileht_korduspaering_ei_loe_jsone(tmp_path, monkeypatch):
    from server.image_server import get_first_image
    work = _sequence_work(tmp_path, 50)
    assert os.path.basename(get_first_image(str(work))) == "p0049.jpg"  # väikseim sequence
    opened = _count_json_opens(monkeypatch)
    assert os.path.basename(get_first_image(str(work))) == "p0049.jpg"
    assert opened == []


def test_esileht_jarjestuse_muutus_vahetab_esilehe(tmp_path):
    import json
    from server.image_server import get_first_image
    work = _sequence_work(tmp_path, 5)
    assert os.path.basename(get_first_image(str(work))) == "p0004.jpg"
    path = work / "p0002.json"
    path.write_text(json.dumps({"sequence": 1}))
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))  # sama-tiksu kirjutus
    assert os.path.basename(get_first_image(str(work))) == "p0002.jpg"


def test_esileht_kustutamine_ja_lisamine(tmp_path):
    import json
    from PIL import Image
    from server.image_server import get_first_image
    work = _sequence_work(tmp_path, 5)
    os.remove(work / "p0004.jpg")
    os.remove(work / "p0004.json")
    assert os.path.basename(get_first_image(str(work))) == "p0003.jpg"
    Image.new("RGB", (40, 60), "white").save(work / "uus.jpg")
    (work / "uus.json").write_text(json.dumps({"sequence": 0}))
    assert os.path.basename(get_first_image(str(work))) == "uus.jpg"


def test_kaas_korduspaering_ei_loe_jsone(tmp_path, monkeypatch):
    from server.image_server import get_or_create_thumbnail
    work = _sequence_work(tmp_path, 20)
    first = get_or_create_thumbnail(str(work))
    opened = _count_json_opens(monkeypatch)
    assert get_or_create_thumbnail(str(work)) == first
    assert opened == []


def test_ootejarjekord_mahutab_pisipiltide_ruudustiku():
    """Vaikimisi 5 → ListenOverflows ja nginxi 502, kui leht küsib korraga kümneid pilte."""
    from server.image_server import SafeThreadingHTTPServer
    assert SafeThreadingHTTPServer.request_queue_size >= 100
