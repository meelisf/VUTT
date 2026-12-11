"""Autoriteetse konfiguratsiooni muutmine ühe luku all (#917 D11-02) ja piiratud
kogu kustutamise avalikustamise hoiatus (#921 D11-07)."""
import json
import threading
import time

import pytest

import server.git_ops as git_ops
from server.git_ops import ConfigChangeRejected, ConfigUnreadable, mutate_config


@pytest.fixture
def lihtne_salvestus(monkeypatch):
    """Git-commit asendatud otsekirjutusega — testib lukku ja lugemist, mitte gitti."""
    salvestused = []

    def salvesta(path, data, username, message=None, indent=2):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        salvestused.append(message)
        return {"success": True}

    monkeypatch.setattr(git_ops, "save_config_with_git", salvesta)
    return salvestused


def test_kaks_samaaegset_muudatust_ei_kirjuta_teineteist_ule(tmp_path, lihtne_salvestus):
    """Ülevaate korduskatse: üks seab B piiratuks, teine muudab A värvi."""
    p = tmp_path / "collections.json"
    p.write_text(json.dumps({"A": {"color": "red"}, "B": {}}))
    esimene_luges = threading.Event()

    def piira_b(data):
        esimene_luges.set()
        time.sleep(0.2)            # teine päring saabub selle ajal
        data["B"]["visibility"] = "restricted"

    def varvi_a(data):
        data["A"]["color"] = "blue"

    t1 = threading.Thread(target=mutate_config, args=(str(p), piira_b, "u1", "B"))
    t1.start()
    assert esimene_luges.wait(5)
    t2 = threading.Thread(target=mutate_config, args=(str(p), varvi_a, "u2", "A"))
    t2.start()
    t1.join(5)
    t2.join(5)

    tulemus = json.loads(p.read_text())
    assert tulemus == {"A": {"color": "blue"}, "B": {"visibility": "restricted"}}


def test_loetamatut_faili_ule_ei_kirjutata(tmp_path, lihtne_salvestus):
    p = tmp_path / "archives.json"
    p.write_text("{katki")
    with pytest.raises(ConfigUnreadable):
        mutate_config(str(p), lambda d: d.update(X={}), "u", "m", missing_ok=True)
    assert p.read_text() == "{katki"
    assert lihtne_salvestus == []


def test_puuduv_fail_ainult_lubatult(tmp_path, lihtne_salvestus):
    p = tmp_path / "archives.json"
    with pytest.raises(ConfigUnreadable):
        mutate_config(str(p), lambda d: None, "u", "m")
    mutate_config(str(p), lambda d: d.update(X={"name": "x"}), "u", "m", missing_ok=True)
    assert json.loads(p.read_text()) == {"X": {"name": "x"}}


def test_tagasilukatud_muudatus_ei_kirjuta(tmp_path, lihtne_salvestus):
    p = tmp_path / "collections.json"
    p.write_text(json.dumps({"A": {}}))

    def keeldu(data):
        data["A"]["muudetud"] = True
        raise ConfigChangeRejected("ei")

    with pytest.raises(ConfigChangeRejected):
        mutate_config(str(p), keeldu, "u", "m")
    assert json.loads(p.read_text()) == {"A": {}}


def test_loetamatu_arhiiviregister_annab_503(client, login, backend_env):
    backend_env["archives_file"].write_text("{katki", encoding="utf-8")
    h = {"Authorization": f"Bearer {login('admin', 'adminpass')}"}
    r = client.post("/config/archives", json={"id": "UUS", "name": "Uus"}, headers=h)
    assert r.status_code == 503
    assert backend_env["archives_file"].read_text(encoding="utf-8") == "{katki"


# --- D11-07: piiratud kogu kustutamine -------------------------------------

@pytest.fixture
def kustutus_env(backend_env, tmp_path, monkeypatch, lihtne_salvestus):
    import server.routers.collections as rc
    data = tmp_path / "data"
    for slug, wid, cols in (("t1", "w1", ["priv"]),            # muutuks avalikuks
                            ("t2", "w2", ["priv", "avalik"]),  # oli juba avalik
                            ("t3", "w3", ["priv", "muu-priv"])):  # jääb privaatseks
        d = data / slug
        d.mkdir(parents=True)
        (d / "_metadata.json").write_text(json.dumps({"id": wid, "title": f"Teos {wid}", "collections": cols}))
    monkeypatch.setattr(rc, "BASE_DIR", str(data))
    backend_env["collections_file"].write_text(json.dumps({
        "priv": {"name": {"et": "Priv"}, "visibility": "restricted"},
        "muu-priv": {"name": {"et": "Muu"}, "visibility": "restricted"},
        "avalik": {"name": {"et": "Avalik"}},
    }))
    bulk = []

    def fake_bulk(items, username, message, **kw):
        assert kw.get("all_or_nothing") is True
        for meta_path, transform in items:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
            meta.update(transform(meta))
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(meta, f)
        bulk.append(message)
        return {"updated": len(items)}

    monkeypatch.setattr(rc, "bulk_update_works", fake_bulk)
    monkeypatch.setattr(rc, "_cleanup_collection_from_users", lambda cid: [])
    h = {"Authorization": f"Bearer {login_superadmin(backend_env)}"}
    return data, h, bulk


def login_superadmin(backend_env):
    r = backend_env["client"].post("/login", json={"username": "superadmin", "password": "superpass"})
    return r.json()["token"]


def test_eelvaade_naitab_avalikuks_muutuvaid(client, kustutus_env):
    _data, h, _ = kustutus_env
    r = client.get("/admin/collections/priv/works-count", headers=h).json()
    assert r["count"] == 3
    assert r["becomes_public"] == [{"id": "w1", "title": "Teos w1"}]


def test_kinnituseta_ei_kustutata(client, kustutus_env, backend_env):
    data, h, bulk = kustutus_env
    r = client.delete("/admin/collections/priv", headers=h).json()
    assert r["status"] == "error" and r["code"] == "becomes_public"
    assert [w["id"] for w in r["becomes_public"]] == ["w1"]
    assert "priv" in json.loads(backend_env["collections_file"].read_text())
    assert bulk == []
    assert json.loads((data / "t1" / "_metadata.json").read_text())["collections"] == ["priv"]


def test_vale_arvuga_kinnitus_ei_kustuta(client, kustutus_env, backend_env):
    _data, h, bulk = kustutus_env
    r = client.delete("/admin/collections/priv?confirm_public=0", headers=h).json()
    assert r["code"] == "becomes_public"
    assert bulk == []


def test_kinnitusega_kustutab_uhe_partiina(client, kustutus_env, backend_env):
    data, h, bulk = kustutus_env
    r = client.delete("/admin/collections/priv?confirm_public=1", headers=h).json()
    assert r == {"status": "success", "affected_works": 3}
    assert "priv" not in json.loads(backend_env["collections_file"].read_text())
    assert len(bulk) == 1
    assert json.loads((data / "t3" / "_metadata.json").read_text())["collections"] == ["muu-priv"]


# --- #922: kohad ja päritolugrupid sama tee peal ----------------------------

def test_paritolugruppide_samaaegsed_muudatused_jaavad_alles(tmp_path, monkeypatch, lihtne_salvestus):
    """Varem lukuta: kaks samaaegset `put_group`-i kirjutasid teineteise üle."""
    from server.prosopography import places_ops as po
    p = tmp_path / "origin_groups.json"
    p.write_text(json.dumps({}))
    monkeypatch.setattr(po, "ORIGIN_GROUPS_FILE", str(p))
    algne_mutate = po.mutate_config
    esimene_sees = threading.Event()

    def aeglane(path, fn, *a, **k):
        def aeglane_fn(data):
            if not esimene_sees.is_set():
                esimene_sees.set()
                time.sleep(0.2)
            return fn(data)
        return algne_mutate(path, aeglane_fn, *a, **k)

    monkeypatch.setattr(po, "mutate_config", aeglane)
    t1 = threading.Thread(target=po.put_group, args=("a", {"labels": {"et": "A"}}))
    t1.start()
    assert esimene_sees.wait(5)
    t2 = threading.Thread(target=po.put_group, args=("b", {"labels": {"et": "B"}}))
    t2.start()
    t1.join(5)
    t2.join(5)
    assert set(json.loads(p.read_text())) == {"a", "b"}


def test_ebaonnestunud_salvestus_ei_jaa_kohtade_vahemallu(tmp_path, monkeypatch):
    """Varem muudeti vahemälu objekti otse: salvestuse tõrke järel nägi API
    salvestamata kohta kuni vahemälu aegumiseni."""
    from server.prosopography import places_ops as po
    p = tmp_path / "places.json"
    p.write_text(json.dumps({"tartu": {"labels": {"et": "Tartu"}}}))
    monkeypatch.setattr(po, "PLACES_FILE", str(p))
    po._load_places_cache(force_reload=True)

    def katki(*a, **k):
        raise OSError("ketas täis")

    monkeypatch.setattr(git_ops, "save_config_with_git", katki)
    with pytest.raises(OSError):
        po.put_place("riia", {"labels": {"et": "Riia"}})
    assert "riia" not in po.get_places()
    assert "riia" not in json.loads(p.read_text())
