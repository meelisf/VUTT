# tests/test_paber_import.py
"""paber.ut.ee import (#696, spets 2026-12-03-vesimargi-vaatlus-design „Import"): kaardistus,
sobitusreegel ja tabelid. Kujud on päris `paber-arhiiv/andmed/eksemplarid.json`-ist."""
import pytest

from scripts import paber_import as pi

WM_7_1 = {
    "nr": "7/1", "_db_id": 83,
    "valjad": {
        "Paberi tüüp": "veržee", "Paberi kvaliteet": "hea", "Paberisõela tüüp": "kahekordne",
        "Paberi äär": "lõigatud", "Poogna (lehe) suurus": "174 x 140 mm", "Aheljoonte vahekaugus": "22-23",
        "Ribijoonte tihedus": "10-11", "Vesimärgi asukoht": "a2, a3",
        "Vesimärgi klassifikatsioon IPH järgi": "A Inimene; mees; inimese kehaosad\nW Üksikud tähed\nY Nimed",
        "Vesimärgi kirjeldus": "kaks seisvat figuuri", "Tekst vesimärgil": "?",
        "Vesimärgi paigutus lehel": "keskel, osaliselt köite sees",
    },
    "pildid": [],
}


def _rec(paber_id=7, hoidja="Tartu Ülikooli Raamatukogu", kohaviit="R Bergm. 357(8)", jaanson="946", vms=None):
    valjad = {"Asukoht": hoidja, "Kohaviit": kohaviit, "Formaat": "4°", "Muu info": f"Jaanson: {jaanson};"}
    return {"id": paber_id, "url": f"https://paber.ut.ee/ET/vesimargid/eksemplar/{paber_id}",
            "et": {"paise": {"pealkiri": "De Messia", "aasta": "1692"}, "valjad": {k: v for k, v in valjad.items() if v},
                   "vesimargid": vms if vms is not None else [WM_7_1]},
            "en": {"valjad": {"Location": "x"}, "vesimargid": [{"valjad": {"Description of watermark": "two figures"}}]}}


def _row(paber_id=7, klass="kindel", work_id="7zot7j", markus="", jaanson="946"):
    return {"paber_id": str(paber_id), "klass": klass, "work_id": work_id, "markus": markus, "jaanson": jaanson,
            "vutt_url": f"https://vutt.utlib.ut.ee/work/{work_id}", "paber_url": "", "paber_pealkiri": "De Messia",
            "paber_aasta": "1692", "dspace": "10062/25368", "vesimarke": "1"}


def _vutt(*exemplars):
    return {"exemplars": list(exemplars)}


EX = {"id": "e1aaaa", "holder": "Tartu TÜR", "shelfmark": "R Bergm. 357(8)"}


# ── kaardistus ───────────────────────────────────────────────────────────────

def test_parse_iph_mitu_rida():
    assert pi.parse_iph("A Inimene; mees\nW Üksikud tähed") == [
        {"code": "A", "label": "Inimene; mees"}, {"code": "W", "label": "Üksikud tähed"}]
    assert pi.parse_iph("Z") == [{"code": "Z"}]


def test_observation_7_1_koik_valjad():
    o = pi.observation_from_watermark(WM_7_1, 7)
    assert o["kind"] == "watermark" and o["locus"] == "a2, a3" and len(o["iph"]) == 3
    assert o["paper"]["laid_lines"] == "10-11" and o["paper"]["mould"] == "kahekordne"
    assert o["description"] == "kaks seisvat figuuri" and o["placement"] == "keskel, osaliselt köite sees"
    assert o["source"] == {"kind": "paber", "ref": "7/1", "db_id": 83,
                           "url": "https://paber.ut.ee/ET/vesimargid/eksemplar/7"}


def test_numbrita_vesimark_ref_db():
    o = pi.observation_from_watermark({**WM_7_1, "nr": ""}, 2)
    assert o["source"]["ref"] == "db:83"


def test_kohataited_sailivad():
    assert pi.observation_from_watermark(WM_7_1, 7)["text"] == "?"
    wm = {**WM_7_1, "valjad": {**WM_7_1["valjad"], "Tekst vesimärgil": "-"}}
    assert pi.observation_from_watermark(wm, 7)["text"] == "-"


def test_tundmatu_silt_viskab():
    wm = {**WM_7_1, "valjad": {**WM_7_1["valjad"], "Beta-radiograafia": "jah"}}
    with pytest.raises(pi.UnknownLabel):
        pi.observation_from_watermark(wm, 7)


def test_ingliskeelset_plokki_ei_loeta():
    obs = pi.observations_from_record(_rec())
    assert len(obs) == 1 and obs[0]["description"] == "kaks seisvat figuuri"


# ── normaliseerimine ─────────────────────────────────────────────────────────

def test_normalize_shelfmark():
    n = pi.normalize_shelfmark
    assert n("R Bergm.357(8)") == n("R Bergm. 357(8)")
    assert n("I 6689 (konv)") == n("I 6689 (konvoluut)") == n("I 6689")
    assert n("I-5541") == n("I 5541")


def test_jaanson_numbers():
    exs = [{"source": {"kind": "jaanson", "ref": "Jaanson 1316"}}, {"source": {"kind": "ester", "ref": "b1"}}, {}]
    assert pi.jaanson_numbers(exs) == {"1316"}


# ── sobitusreegel ────────────────────────────────────────────────────────────

def test_uks_vaste_valmis():
    m = pi.match_exemplar(_rec(), _row(), _vutt(EX, {"id": "e2bbbb", "holder": "Uppsala UB", "shelfmark": "x"}))
    assert m == {"status": "valmis", "eid": "e1aaaa", "reason": None}


def test_kirje_486_markusega_kahtlane():
    rec = _rec(486, kohaviit="R Est. A-5064(7)", jaanson="1314")
    m = pi.match_exemplar(rec, _row(486, markus="pealkiri erineb (skoor 0.02)", jaanson="1314"),
                          _vutt({"id": "s0wg5e", "holder": "Tartu TÜR", "shelfmark": "R Est. A-5064(7)"}))
    assert m["status"] == "kahtlane" and m["reason"].startswith("märkus")


def test_jaansoni_vastuolu_kahtlane():
    ex = {**EX, "source": {"kind": "jaanson", "ref": "Jaanson 1316"}}
    m = pi.match_exemplar(_rec(jaanson="1314"), _row(jaanson="1314"), _vutt(ex))
    assert m["status"] == "kahtlane" and "Jaanson" in m["reason"]


def test_tuhi_kohaviit_kahtlane():
    m = pi.match_exemplar(_rec(kohaviit=""), _row(), _vutt(EX))
    assert m == {"status": "kahtlane", "eid": None, "reason": "hoidja/kohaviit puudub"}


def test_tundmatu_hoidja_kahtlane():
    m = pi.match_exemplar(_rec(hoidja="Mingi Muuseum"), _row(), _vutt(EX))
    assert m["status"] == "kahtlane" and "hoidja" in m["reason"]


def test_kaks_eksemplari_kahtlane():
    m = pi.match_exemplar(_rec(), _row(), _vutt(EX, {**EX, "id": "e3cccc"}))
    assert m["status"] == "kahtlane" and m["reason"] == "mitu eksemplari"


def test_vasteta_eksemplar_puudub():
    m = pi.match_exemplar(_rec(), _row(), _vutt({"id": "e2bbbb", "holder": "Uppsala UB", "shelfmark": "R Bergm. 357(8)"}))
    assert m == {"status": "eksemplar_puudub", "eid": None, "reason": None}


def test_konvoluudi_sufiks_leiab_vaste():
    m = pi.match_exemplar(_rec(kohaviit="I 6689 (konv)", hoidja="Eesti Kirjandusmuuseum"), _row(),
                          _vutt({"id": "e4dddd", "holder": "Tartu EKM", "shelfmark": "I 6689"}))
    assert m["status"] == "valmis"


# ── tabelid ──────────────────────────────────────────────────────────────────

def test_build_tables_jarjestus_ja_lehed():
    results = [
        {"row": _row(1), "rec": _rec(1, vms=[]), "match": {"status": "eksemplar_puudub", "eid": None, "reason": None}},
        {"row": _row(2), "rec": _rec(2), "match": {"status": "eksemplar_puudub", "eid": None, "reason": None}},
        {"row": _row(3, klass="vasteta", work_id=""), "rec": _rec(3), "match": None},
        {"row": _row(4), "rec": _rec(4), "match": {"status": "valmis", "eid": "e1aaaa", "reason": None}},
        {"row": _row(5), "rec": _rec(5), "match": {"status": "kahtlane", "eid": None, "reason": "mitu eksemplari"}},
    ]
    t = pi.build_tables(results)
    assert [r["paber_id"] for r in t["eksemplar_puudub"]] == ["2", "1"]
    assert t["eksemplar_puudub"][1]["vesimargita"] == "jah" and t["eksemplar_puudub"][0]["tehtud"] == ""
    assert [r["paber_id"] for r in t["teosevastet_ei_leitud"]] == ["3"]
    assert [r["paber_id"] for r in t["valmis"]] == ["4"]
    assert t["kahtlane"][0]["pohjus"] == "mitu eksemplari"


# ── CLI kuivkäivitus ─────────────────────────────────────────────────────────

def test_kuivkaivitus_kirjutab_tabelid(tmp_path):
    import csv
    import json
    andmed = tmp_path / "andmed"
    andmed.mkdir()
    recs = [_rec(7), _rec(8, kohaviit=""), _rec(9)]
    (andmed / "eksemplarid.json").write_text(json.dumps(recs, ensure_ascii=False), encoding="utf-8")
    cols = list(_row().keys())
    with open(andmed / "sobitus.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerow(_row(7))
        w.writerow(_row(8))
        w.writerow(_row(9, klass="vasteta", work_id=""))
    posted = []
    out = tmp_path / "valjund"
    tables = pi.run(str(andmed), str(out), fetch_exemplars=lambda wid: _vutt(EX))
    for name in ("valmis", "eksemplar_puudub", "teosevastet_ei_leitud", "kahtlane"):
        assert (out / f"{name}.csv").exists()
    assert [r["paber_id"] for r in tables["valmis"]] == ["7"]
    assert [r["paber_id"] for r in tables["kahtlane"]] == ["8"]
    assert [r["paber_id"] for r in tables["teosevastet_ei_leitud"]] == ["9"]
    kokku = (out / "kokkuvote.md").read_text(encoding="utf-8")
    assert "valmis: 1" in kokku and "kahtlane: 1" in kokku
    assert posted == []


def test_kirjutus_saadab_ainult_valmis_read(tmp_path):
    import csv
    import json
    andmed = tmp_path / "andmed"
    andmed.mkdir()
    (andmed / "eksemplarid.json").write_text(json.dumps([_rec(7), _rec(8, kohaviit="")]), encoding="utf-8")
    with open(andmed / "sobitus.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(_row().keys()))
        w.writeheader()
        w.writerow(_row(7))
        w.writerow(_row(8))
    posted = []
    pi.run(str(andmed), str(tmp_path / "v"), fetch_exemplars=lambda wid: _vutt(EX),
           post_import=lambda wid, eid, items: posted.append((wid, eid, len(items))) or {"added": ["x"], "skipped": []})
    assert posted == [("7zot7j", "e1aaaa", 1)]


def test_kirjuta_ilma_tokenita_keeldub(tmp_path, monkeypatch):
    monkeypatch.delenv("VUTT_ADMIN_TOKEN", raising=False)
    assert pi.main(["--andmed", str(tmp_path), "--valjund", str(tmp_path / "v"), "--kirjuta"]) == 2


def test_jaansoni_lisatekst_ei_tekita_vastuolu():
    # Päris sobitus.csv: „912." ja „935 DSpace: …" — number loetakse välja (kuivkäivitus 2026-12-04).
    ex = {**EX, "source": {"kind": "jaanson", "ref": "Jaanson 912"}}
    assert pi.match_exemplar(_rec(jaanson="912"), _row(jaanson="912."), _vutt(ex))["status"] == "valmis"
    ex2 = {**EX, "source": {"kind": "jaanson", "ref": "Jaanson 935"}}
    assert pi.match_exemplar(_rec(jaanson="935"), _row(jaanson="935 DSpace: 10062/1"), _vutt(ex2))["status"] == "valmis"


def test_sama_hoidjaga_eksemplar_olemas_kahtlane():
    # Ülevaatus I2: TLÜAR/TÜM eksemplar ilma kohaviidata VUTT-is → mitte „eksemplar puudub" (topeltide oht).
    m = pi.match_exemplar(_rec(), _row(), _vutt({"id": "e5eeee", "holder": "Tartu TÜR"}))
    assert m["status"] == "kahtlane" and m["reason"].startswith("sama hoidjaga eksemplar olemas")
    m2 = pi.match_exemplar(_rec(), _row(), _vutt({"id": "e6ffff", "holder": "Tartu TÜR", "shelfmark": "Best. 957"}))
    assert m2["status"] == "kahtlane" and "Best. 957" in m2["reason"]


def test_kaks_paberikirjet_samale_eksemplarile_kahtlane():
    # Ülevaatus I3: paber 506 ja 611 — sama kohaviit, TÜR-is kaks füüsilist eksemplari.
    results = [
        {"row": _row(506), "rec": _rec(506), "match": {"status": "valmis", "eid": "e1aaaa", "reason": None}},
        {"row": _row(611), "rec": _rec(611, vms=[]), "match": {"status": "valmis", "eid": "e1aaaa", "reason": None}},
        {"row": _row(7, work_id="muu"), "rec": _rec(7), "match": {"status": "valmis", "eid": "e1aaaa", "reason": None}},
    ]
    pi.flag_shared_exemplars(results)
    assert [r["match"]["status"] for r in results] == ["kahtlane", "kahtlane", "valmis"]
    assert results[0]["match"]["reason"] == "mitu paber.ut.ee kirjet samale eksemplarile"
