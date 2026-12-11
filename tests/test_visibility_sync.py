"""Kogude konfiguratsiooni lugemisviga ei ole luba (#916) ja nähtavuse muutus
jõustub otsingus kontrollitult (#918)."""
import json
import threading
import time

import pytest

from server import meilisearch_ops as mo
from server.collections_file import CollectionsUnavailable, read_collections


# --- D11-01: range lugeja ---------------------------------------------------

def test_puuduv_fail_ei_ole_tuhi_konfiguratsioon(tmp_path):
    with pytest.raises(CollectionsUnavailable):
        read_collections(str(tmp_path / "puudub.json"))


@pytest.mark.parametrize("sisu", ["{katki", "[]", ""])
def test_vigane_fail_ei_ole_tuhi_konfiguratsioon(tmp_path, sisu):
    p = tmp_path / "collections.json"
    p.write_text(sisu)
    with pytest.raises(CollectionsUnavailable):
        read_collections(str(p))


def test_paris_tuhi_objekt_on_konfiguratsioon(tmp_path):
    p = tmp_path / "collections.json"
    p.write_text("{}")
    assert read_collections(str(p)) == {}


@pytest.fixture
def cache_env(tmp_path, monkeypatch):
    import server.cache as cache
    p = tmp_path / "collections.json"
    monkeypatch.setattr(cache, "COLLECTIONS_FILE", str(p))
    monkeypatch.setattr(cache, "VOCABULARIES_FILE", str(tmp_path / "vocab.json"))
    monkeypatch.setattr(cache, "_collections_last_good", None)
    cache.invalidate_cache()
    yield cache, p
    cache.invalidate_cache()


def test_cache_viskab_kui_varasemat_seisu_pole(cache_env):
    cache, p = cache_env
    p.write_text("{katki")
    with pytest.raises(CollectionsUnavailable):
        cache.get_cached_collections()
    # Sõnavarad ei sõltu kogude veast.
    assert cache.get_cached_vocabularies() == {}


def test_cache_jaab_viimase_loetud_seisu_juurde_ja_taastub(cache_env):
    cache, p = cache_env
    piiratud = {"priv": {"visibility": "restricted"}}
    p.write_text(json.dumps(piiratud))
    assert cache.get_cached_collections() == piiratud

    p.write_text("{katki")
    cache.invalidate_cache()
    # Mitte {} (= kõik avalik), vaid viimane teadaolev seis.
    assert cache.get_cached_collections() == piiratud

    uus = {"priv": {"visibility": "public"}}
    p.write_text(json.dumps(uus))
    cache.invalidate_cache()
    assert cache.get_cached_collections() == uus


def test_lugemisoigus_ei_ole_lubav_kui_konfiguratsioon_puudub(cache_env):
    from server.access_ops import can_read_work
    _cache, p = cache_env
    p.write_text("{katki")
    with pytest.raises(CollectionsUnavailable):
        can_read_work({"collections": ["priv"]}, None)
    # Kogudeta teose reegel jääb (avalik), konfiguratsiooni pole vaja.
    assert can_read_work({"collections": []}, None) is True


def test_sunk_katkeb_kui_konfiguratsioon_loetamatu(tmp_path, monkeypatch):
    """Indekseerija ei tohi tühja konfiguratsiooniga `is_public: true` kirjutada."""
    work = tmp_path / "teos"
    work.mkdir()
    (work / "_metadata.json").write_text(json.dumps({"id": "w1", "collections": ["priv"]}))
    (work / "p_001.jpg").touch()
    bad = tmp_path / "collections.json"
    bad.write_text("{katki")
    monkeypatch.setattr(mo, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(mo, "COLLECTIONS_FILE", str(bad))
    saadetud = []
    monkeypatch.setattr(mo, "send_to_meilisearch", lambda docs, wait=True: saadetud.append(docs) or True)

    with pytest.raises(CollectionsUnavailable):
        mo.sync_work_to_meilisearch("teos")
    assert saadetud == []


def test_http_vastab_503(backend_env, monkeypatch):
    import server.access_ops as access_ops

    def katki():
        raise CollectionsUnavailable("test")

    monkeypatch.setattr(access_ops, "get_cached_collections", katki)
    monkeypatch.setattr("server.client_errors.record_server_error", lambda *a, **k: True)
    app = backend_env["main"].app

    @app.get("/__test_collections_unavailable")
    def _probe():
        access_ops.can_read_work({"collections": ["priv"]}, None)

    try:
        r = backend_env["client"].get("/__test_collections_unavailable")
        assert r.status_code == 503
    finally:
        app.router.routes[:] = [rt for rt in app.router.routes
                                if getattr(rt, "path", None) != "/__test_collections_unavailable"]


# --- D11-03: kontrollitav jõustumine ----------------------------------------

KOGUD = {"priv": {"visibility": "restricted"}, "laps": {"parent": "priv"}, "muu": {}}


@pytest.fixture
def vs_env(tmp_path, monkeypatch):
    import server.visibility_sync as vs
    for slug, cols in (("a", ["priv"]), ("b", ["laps"]), ("c", ["muu"])):
        d = tmp_path / "data" / slug
        d.mkdir(parents=True)
        (d / "_metadata.json").write_text(json.dumps({"id": slug, "collections": cols}))
    monkeypatch.setattr(vs, "BASE_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(vs, "STATE_FILE", str(tmp_path / "visibility_sync.json"))
    monkeypatch.setattr(mo, "load_collections", lambda: KOGUD)
    vs._running.clear()
    vs._rerun.clear()
    return vs


def _oota(vs, cid, timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cid not in vs._running:
            return vs.get_status(cid)
        time.sleep(0.01)
    raise AssertionError("jõustamine ei lõppenud")


def test_joustamine_sunkroonib_moodustatud_teosed(vs_env, monkeypatch):
    kutsutud = []
    monkeypatch.setattr(mo, "sync_works_and_wait", lambda dirs: kutsutud.append(dirs) or [])

    vs_env.start("priv")
    status = _oota(vs_env, "priv")

    assert kutsutud == [["a", "b"]]
    assert status["status"] == "succeeded"
    assert status["total"] == 2
    assert vs_env.is_enforced("priv")


def test_ebaonnestunud_teos_jatab_joustamata_ja_resume_kordab(vs_env, monkeypatch):
    monkeypatch.setattr(mo, "sync_works_and_wait", lambda dirs: ["b"])
    vs_env.start("priv")
    status = _oota(vs_env, "priv")
    assert status["status"] == "failed"
    assert status["failed"] == ["b"]
    assert not vs_env.is_enforced("priv")

    monkeypatch.setattr(mo, "sync_works_and_wait", lambda dirs: [])
    vs_env.resume_unfinished()
    assert _oota(vs_env, "priv")["status"] == "succeeded"


def test_loetamatu_konfiguratsioon_on_ebaonnestumine(vs_env, monkeypatch):
    def katki():
        raise CollectionsUnavailable("katki")
    monkeypatch.setattr(mo, "load_collections", katki)
    vs_env.start("priv")
    status = _oota(vs_env, "priv")
    assert status["status"] == "failed"
    assert "katki" in status["error"]


def test_kaimise_ajal_uus_paring_annab_uhe_jarjeljooksu(vs_env, monkeypatch):
    gate = threading.Event()
    kutsed = []

    def aeglane(dirs):
        kutsed.append(dirs)
        gate.wait(timeout=5)
        return []

    monkeypatch.setattr(mo, "sync_works_and_wait", aeglane)
    vs_env.start("priv")
    deadline = time.time() + 5
    while not kutsed and time.time() < deadline:
        time.sleep(0.01)
    vs_env.start("priv")
    vs_env.start("priv")
    gate.set()
    assert _oota(vs_env, "priv")["status"] == "succeeded"
    assert len(kutsed) == 2


# --- sync_works_and_wait: tegelik koondamise masinavärk ----------------------

def test_sync_works_and_wait_tagastab_ebaonnestunud(monkeypatch):
    mo._reset_sync_state_for_tests()
    monkeypatch.setattr(mo, "sync_work_to_meilisearch", lambda d: d != "halb")
    try:
        assert mo.sync_works_and_wait(["hea", "halb", "hea"], timeout=10) == ["halb"]
    finally:
        mo._reset_sync_state_for_tests()


# --- router -----------------------------------------------------------------

@pytest.fixture
def router_env(backend_env, monkeypatch):
    import server.visibility_sync as vs
    import server.routers.collections as rc
    backend_env["collections_file"].write_text(json.dumps({"k": {"name": {"et": "K"}}}))
    import server.git_ops as git_ops
    monkeypatch.setattr(git_ops, "save_config_with_git",
                        lambda path, data, *a, **k: open(path, "w").write(json.dumps(data)))
    kaivitused = []
    olek = {}
    monkeypatch.setattr(vs, "start", lambda cid: kaivitused.append(cid) or {"status": "pending"})
    monkeypatch.setattr(vs, "is_enforced", lambda cid: olek.get(cid, True))
    return kaivitused, olek


def test_nahtavuse_muutus_kaivitab_joustamise_ja_vastus_utleb_oleku(client, login, router_env):
    kaivitused, _ = router_env
    token = login("superadmin", "superpass")
    r = client.put("/admin/collections/k", json={"visibility": "restricted"},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.json() == {"status": "success", "visibility_sync": {"status": "pending"}}
    assert kaivitused == ["k"]


def test_sama_nahtavus_kordab_ainult_joustamata_kogul(client, login, router_env):
    kaivitused, olek = router_env
    token = login("superadmin", "superpass")
    h = {"Authorization": f"Bearer {token}"}
    client.put("/admin/collections/k", json={"visibility": "public"}, headers=h)
    assert kaivitused == []          # muutust ei olnud, jõustatud
    olek["k"] = False
    client.put("/admin/collections/k", json={"visibility": "public"}, headers=h)
    assert kaivitused == ["k"]       # eelmine ebaõnnestus → kordus


def test_olek_ja_kordus_otspunktid(client, login, router_env):
    kaivitused, _ = router_env
    h = {"Authorization": f"Bearer {login('superadmin', 'superpass')}"}
    assert client.post("/admin/collections/k/visibility-sync", headers=h).json()["status"] == "success"
    assert kaivitused == ["k"]
    assert client.post("/admin/collections/puudub/visibility-sync", headers=h).status_code == 404
    admin = {"Authorization": f"Bearer {login('admin', 'adminpass')}"}
    assert client.get("/admin/collections/k/visibility-sync", headers=admin).status_code == 200
    assert client.post("/admin/collections/k/visibility-sync", headers=admin).status_code in (401, 403)
