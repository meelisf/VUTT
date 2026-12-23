"""Testid topeltlehe lõikamise loogikale."""
import sys
import json
import os
import pytest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.admin_page_ops import split_text_at_pb


def test_split_at_pb_present():
    left, right = split_text_at_pb("Vasak tekst.\n<pb/>\nParem tekst.")
    assert left == "Vasak tekst."
    assert right == "Parem tekst."


def test_split_at_pb_absent():
    left, right = split_text_at_pb("Ainult tekst.")
    assert left == "Ainult tekst."
    assert right == "Ainult tekst."


def test_split_at_pb_empty():
    left, right = split_text_at_pb("")
    assert left == ""
    assert right == ""


def test_split_at_pb_multiple_uses_first():
    left, right = split_text_at_pb("A<pb/>B<pb/>C")
    assert left == "A"
    assert right == "B<pb/>C"


def test_split_at_pb_trims_whitespace():
    left, right = split_text_at_pb("  Vasak  \n<pb/>\n  Parem  ")
    assert left == "Vasak"
    assert right == "Parem"


@pytest.fixture
def work_dir(tmp_path, monkeypatch):
    """Loob testtöö kataloogi ühe topeltlehega."""
    from PIL import Image as PILImage
    import server.admin_page_ops as aps

    wid = "testwork1"
    folder = tmp_path / "1690-test-work"
    folder.mkdir()

    # Minimaalne 200x100 JPEG testpildiks (200 laius → split 100px=50%)
    img = PILImage.new("RGB", (200, 100), color=(200, 100, 50))
    img_path = folder / "1690-test-work-testwork1-pg001.jpg"
    img.save(str(img_path), "JPEG", quality=95)

    # .txt <pb/> sisuga
    txt_path = folder / "1690-test-work-testwork1-pg001.txt"
    txt_path.write_text("Vasak.\n<pb/>\nParem.", encoding="utf-8")

    # .json sequence=100
    json_path = folder / "1690-test-work-testwork1-pg001.json"
    json_path.write_text(
        json.dumps({"sequence": 100, "status": "Toores"}), encoding="utf-8"
    )

    # _metadata.json
    meta_path = folder / "_metadata.json"
    meta_path.write_text(
        json.dumps({"id": wid, "title": "Test", "collections": []}), encoding="utf-8"
    )

    monkeypatch.setattr(aps, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(
        aps, "find_directory_by_id", lambda wid_: str(folder) if wid_ == wid else None
    )
    monkeypatch.setattr(aps, "save_with_git", lambda *a, **kw: {"success": True})
    monkeypatch.setattr(aps, "delete_page_from_git", lambda *a, **kw: True)
    # Poolitus teeb ühe commiti (#431); fail-ops tehakse siin käsitsi nagu git teeks.
    def _commit(adds, removes, *a, **kw):
        import os as _os
        for p, c in adds:
            open(p, "w", encoding="utf-8").write(c)
        for p in removes:
            if _os.path.exists(p):
                _os.remove(p)
        return {"success": True}
    monkeypatch.setattr(aps, "commit_add_and_remove", _commit)
    monkeypatch.setattr(aps, "sync_work_to_meilisearch", lambda *a: None)

    return {"folder": folder, "work_id": wid, "img_path": img_path}


def test_split_page_creates_two_files(work_dir):
    from server.admin_page_ops import split_page

    result = split_page(work_dir["work_id"], 1, 0.5, "testadmin")

    assert result["success"] is True
    assert result["new_page_count"] == 2


def test_split_page_left_right_dimensions(work_dir):
    from PIL import Image as PILImage
    from server.admin_page_ops import split_page, get_sorted_images

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    folder = work_dir["folder"]

    images = get_sorted_images(str(folder))
    assert len(images) == 2

    with PILImage.open(str(folder / images[0])) as left:
        assert left.width == 100  # 50% of 200
        assert left.height == 100

    with PILImage.open(str(folder / images[1])) as right:
        assert right.width == 100
        assert right.height == 100


def test_split_page_text_split_at_pb(work_dir):
    from server.admin_page_ops import split_page, get_sorted_images

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    folder = work_dir["folder"]
    images = get_sorted_images(str(folder))

    left_base = images[0].rsplit(".", 1)[0]
    right_base = images[1].rsplit(".", 1)[0]

    left_txt = (folder / (left_base + ".txt")).read_text(encoding="utf-8")
    right_txt = (folder / (right_base + ".txt")).read_text(encoding="utf-8")

    assert left_txt == "Vasak."
    assert right_txt == "Parem."


def test_split_page_sequence_order(work_dir):
    from server.admin_page_ops import split_page, get_sorted_images, get_page_sequence

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    folder = work_dir["folder"]
    images = get_sorted_images(str(folder))

    left_seq = get_page_sequence(str(folder / (images[0].rsplit(".", 1)[0] + ".json")))
    right_seq = get_page_sequence(str(folder / (images[1].rsplit(".", 1)[0] + ".json")))

    assert left_seq == 100
    assert right_seq == 150  # originaali seq + 50


def test_split_page_original_removed(work_dir):
    from server.admin_page_ops import split_page

    orig_img = work_dir["img_path"]
    assert orig_img.exists()

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")

    assert not orig_img.exists()


def test_split_page_invalid_split_x(work_dir):
    from server.admin_page_ops import split_page

    with pytest.raises(ValueError):
        split_page(work_dir["work_id"], 1, 0.02, "testadmin")

    with pytest.raises(ValueError):
        split_page(work_dir["work_id"], 1, 0.98, "testadmin")


# ─── Endpoint testid ──────────────────────────────────────────────


def test_split_endpoint_401_no_auth(backend_env):
    r = backend_env["client"].post("/admin/work/w1/page/1/split", json={"split_x": 0.5})
    assert r.status_code == 401


def test_split_endpoint_400_missing_split_x(backend_env, login):
    token = login("admin", "adminpass")
    r = backend_env["client"].post(
        "/admin/work/w1/page/1/split",
        json={},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400


def test_split_endpoint_403_editor(backend_env, login):
    token = login("editor", "editorpass")
    r = backend_env["client"].post(
        "/admin/work/w1/page/1/split",
        json={"split_x": 0.5},
        headers={"Authorization": f"Bearer {token}"},
    )
    # Süsteem tagastab 401 ka ebapiisavate õiguste korral (require_token → get_user → 401)
    assert r.status_code == 401


def test_split_endpoint_404_unknown_work(backend_env, login, monkeypatch):
    from server.routers import pages as pages_router
    monkeypatch.setattr(pages_router, "split_page", lambda *a, **kw: {"found": False})

    token = login("admin", "adminpass")
    r = backend_env["client"].post(
        "/admin/work/unknown/page/1/split",
        json={"split_x": 0.5},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


def test_split_endpoint_400_invalid_split_x(backend_env, login, monkeypatch):
    from server.routers import pages as pages_router

    def _raise(*a, **kw):
        raise ValueError("split_x peab olema vahemikus [0.05, 0.95]")

    monkeypatch.setattr(pages_router, "split_page", _raise)

    token = login("admin", "adminpass")
    r = backend_env["client"].post(
        "/admin/work/w1/page/1/split",
        json={"split_x": 0.02},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400


def test_split_endpoint_200_success(backend_env, login, monkeypatch):
    from server.routers import pages as pages_router
    monkeypatch.setattr(
        pages_router, "split_page", lambda *a, **kw: {"success": True, "new_page_count": 2}
    )

    token = login("admin", "adminpass")
    r = backend_env["client"].post(
        "/admin/work/testwork1/page/1/split",
        json={"split_x": 0.47},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "success"
    assert data["new_page_count"] == 2


def test_split_populates_originals_for_both_halves(work_dir):
    from PIL import Image as PILImage
    from server.admin_page_ops import split_page, get_sorted_images

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    folder = work_dir["folder"]
    images = get_sorted_images(str(folder))
    orig_dir = folder.parent / "._originals" / work_dir["work_id"]

    for half in images:
        op = orig_dir / half
        assert op.exists(), f"._originals puudub: {half}"
        with PILImage.open(str(op)) as im:
            assert (im.width, im.height) == (200, 100)


def test_split_half_restore_returns_double_page(work_dir):
    from PIL import Image as PILImage
    from server.admin_page_ops import split_page, restore_original_page_image, get_sorted_images

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    folder = work_dir["folder"]
    images = get_sorted_images(str(folder))
    half = images[0]
    r = restore_original_page_image(work_dir["work_id"], half, username="testadmin")
    assert r["restored"] is True
    with PILImage.open(str(folder / half)) as im:
        assert im.width == 200


def test_split_prefers_existing_originals(work_dir):
    """Kui originaalil oli juba ._originals, kasutab seda (pristine eelistus)."""
    from server.admin_page_ops import split_page, get_sorted_images
    from PIL import Image as PILImage

    folder = work_dir["folder"]
    wid = work_dir["work_id"]
    orig_dir = folder.parent / "._originals" / wid
    orig_dir.mkdir(parents=True, exist_ok=True)
    orig_name = "1690-test-work-testwork1-pg001.jpg"
    PILImage.new("RGB", (200, 100), color=(255, 0, 0)).save(str(orig_dir / orig_name), "JPEG", quality=95)

    split_page(wid, 1, 0.5, "testadmin")
    images = get_sorted_images(str(folder))
    for half in images:
        with PILImage.open(str(orig_dir / half)) as im:
            r, g, b = im.getpixel((100, 50))
            assert r > 200 and g < 60 and b < 60


def test_poolitus_asendab_osa_lehe_molema_poolega(work_dir, monkeypatch):
    """#464: poolitatud leht jääb osasse mõlema poolena (split_page → renamed →
    refresh_work_mentions → sync_work_parts)."""
    from server import metadata_ops
    from server.admin_page_ops import split_page, get_sorted_images

    def fake_save(path, content, *a, additional_files=None, **k):
        open(path, "w", encoding="utf-8").write(content)
        return {"success": True}
    monkeypatch.setattr(metadata_ops, "save_with_git", fake_save)
    for name in ("sync_work_to_meilisearch", "update_person_to_works", "update_work_collections", "update_work_facts"):
        monkeypatch.setattr(metadata_ops, name, lambda *a, **k: None)

    folder = work_dir["folder"]
    meta = json.loads((folder / "_metadata.json").read_text())
    meta["parts"] = [{"id": "p1", "kind": "letter", "pages": ["1690-test-work-testwork1-pg001"], "creators": []}]
    (folder / "_metadata.json").write_text(json.dumps(meta))

    split_page(work_dir["work_id"], 1, 0.5, "testadmin")

    stems = [os.path.splitext(n)[0] for n in get_sorted_images(str(folder))]
    parts = json.loads((folder / "_metadata.json").read_text())["parts"]
    assert parts[0]["pages"] == stems and len(stems) == 2


def test_lehtede_kustutus_uhtlustab_osad(work_dir, monkeypatch):
    """Arvustuse kriitiline leid: UI kustutab lehti delete_pages'iga, mis kutsus mainimisi
    otse ja jättis osad sünkroniseerimata. Nüüd refresh_work_mentions → sync_work_parts."""
    from server import metadata_ops
    import server.admin_page_ops as aps

    def fake_save(path, content, *a, additional_files=None, **k):
        open(path, "w", encoding="utf-8").write(content)
        return {"success": True}
    monkeypatch.setattr(metadata_ops, "save_with_git", fake_save)
    for name in ("sync_work_to_meilisearch", "update_person_to_works", "update_work_collections", "update_work_facts"):
        monkeypatch.setattr(metadata_ops, name, lambda *a, **k: None)
    monkeypatch.setattr(aps, "delete_pages_from_git", lambda *a, **k: None)

    folder = work_dir["folder"]
    stem = "1690-test-work-testwork1-pg001"
    meta = json.loads((folder / "_metadata.json").read_text())
    meta["parts"] = [{"id": "p1", "kind": "letter", "pages": [stem], "creators": []}]
    (folder / "_metadata.json").write_text(json.dumps(meta))

    aps.delete_pages(work_dir["work_id"], [stem], "testadmin")

    part = json.loads((folder / "_metadata.json").read_text())["parts"][0]
    assert part["pages"] == [] and part["needs_review"] is True


def test_poolitus_eemaldab_pildipaari(work_dir, monkeypatch):
    """ADR 0079 p 3 täiendus: poolitus EI jaota paare pooltele — algse tüve paar
    eemaldatakse ja tulemus kannab pairs_removed-i."""
    from server import exemplar_images as ei
    from server.admin_page_ops import split_page
    folder = work_dir["folder"]
    stem = "1690-test-work-testwork1-pg001"
    d = folder / "_exemplars" / "a1b2c3"
    d.mkdir(parents=True)
    (d / "images.json").write_text(json.dumps({"revision": 1, "imports": {}, "images": [
        {"id": "i1i1i1", "page": stem, "source": {"kind": "photo"}},
        {"id": "i2i2i2", "page": stem, "source": {"kind": "photo"}},
    ]}))
    written = {}
    monkeypatch.setattr(ei, "write_manifest_locked",
                        lambda wd, eid, m, u, msg: written.setdefault(eid, m) or True)

    result = split_page(work_dir["work_id"], 1, 0.5, "testadmin")

    assert result["pairs_removed"] == 2
    assert all("page" not in img for img in written["a1b2c3"]["images"])


def test_loetamatu_lehe_json_peatab_poolituse(work_dir):
    """Vaikeväärtusega jätkamine jätaks kommentaarid uutelt lehtedelt välja (D22-05)."""
    from server.admin_page_ops import split_page
    folder = work_dir["folder"]
    work_dir["img_path"].with_suffix(".json").write_text("{katki", encoding="utf-8")
    enne = sorted(p.name for p in folder.iterdir() if p.name != ".vutt-lock")
    with pytest.raises(ValueError, match="loetamatu"):
        split_page(work_dir["work_id"], 1, 0.5, "testadmin")
    assert sorted(p.name for p in folder.iterdir() if p.name != ".vutt-lock") == enne


def test_split_kirjutab_algse_tuve_moelemale_poolele(work_dir):
    """ADR 0095 p 7: `split_from` kasvab ahelana, ka poole uuel poolitamisel."""
    import server.admin_page_ops as aps
    folder = work_dir["folder"]
    aps.split_page(work_dir["work_id"], 1, 0.5, "admin")

    def ahelad():
        return [json.loads((folder / (n[:-4] + ".json")).read_text())["split_from"]
                for n in aps.get_sorted_images(str(folder))]
    esimene = "1690-test-work-testwork1-pg001"
    assert ahelad() == [[esimene], [esimene]]
    vasak = aps.get_sorted_images(str(folder))[0][:-4]
    aps.split_page(work_dir["work_id"], 1, 0.5, "admin")
    assert ahelad() == [[esimene, vasak], [esimene, vasak], [esimene]]
