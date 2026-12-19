# tests/test_work_metadata_proposals.py
"""Agendi teose metaandmete ettepanekud (#935, ADR 0094): kood → ootel ettepanek →
toimetaja kinnitab või lükkab read tagasi. Esitus teost ei muuda; kinnitus käib
`bulk_update_works` kaudu ja kontrollib `seen`-i uuesti luku all."""
import json
import os

import pytest

from server import agent_handoff
from server import work_metadata_proposals as wmp

COMMITS: list = []

META = {
    "id": "w1",
    "title": "Sveciae elogia ... >Bibl. Nr. 1402.",
    "year": 1651, "year_display": "1651",
    "dating": {"start": "1651-12-20"},
    "type": {"id": "Q1261026", "label": "trükis"},
    "genre": {"id": "Q861911", "label": "oratsioon"},
    "location": {"id": "Q13972", "label": "Tartu", "source": "wikidata"},
    "languages": ["lat"],
    "creators": [{"name": "Daniel Morgonstierna", "role": "praeses", "id": "vutt:Pmorg"}],
    "collections": ["academia-gustaviana"],
}
PEOPLE = {
    "vutt:Pmorg": {"id": "vutt:Pmorg", "name": {"label": "Daniel Morgonstierna"}},
    "vutt:Pbring": {"id": "vutt:Pbring", "name": {"label": "Jonas Bringander"}},
    "vutt:Plud": {"id": "vutt:Plud", "name": {"label": "Lorenz Luden"}},
    "vutt:Pvogel": {"id": "vutt:Pvogel", "name": {"label": "Johann Vogel"}},
    "vutt:Pgone": {"id": "vutt:Pgone", "name": {"label": "X"}, "merged_into": "vutt:Pbring"},
}
ESTER = {"kind": "ester", "ref": "b2077327"}
PAGE = {"kind": "page", "page": 1, "quote": "SVEO GOTHICUM JUS CIVILE"}
TITLE = {"op": "set", "field": "title", "value": "SveoGothicum jus civile; quod Stadz-Lagh nominatur",
         "seen": META["title"], "sources": [ESTER, PAGE]}
DATING = {"op": "set", "field": "dating", "value": {"start": "1651-06-04"},
          "seen": {"start": "1651-12-20"}, "sources": [PAGE]}
CREATORS = {"op": "set", "field": "creators",
            "value": [{"id": "vutt:Pbring", "role": "auctor"}, {"id": "vutt:Plud", "role": "aui"}],
            "seen": [{"id": "vutt:Pmorg", "name": "Daniel Morgonstierna", "role": "praeses"}],
            "sources": [ESTER]}
FLAG = {"op": "flag", "field": "*", "note": "Skaneeringud on Bringanderi kõne, metaandmed Mårgonstiärna oma.",
        "sources": [PAGE]}


@pytest.fixture
def work(tmp_path, monkeypatch):
    from server import metadata_ops, work_parts
    from server.prosopography import person_crud
    monkeypatch.setattr(wmp, "DB_PATH", str(tmp_path / "wmp.sqlite3"))
    monkeypatch.setattr(agent_handoff, "DB_PATH", str(tmp_path / "handoff.sqlite3"))
    d = tmp_path / "slug-w1"
    d.mkdir()
    for s in ("t-001", "t-002", "t-003"):
        (d / f"{s}.jpg").write_bytes(b"x")
    (d / "_metadata.json").write_text(json.dumps(META), encoding="utf-8")
    COMMITS.clear()

    def fake_save(path, content, *a, additional_files=None, message="", **k):
        from server.utils import atomic_write_text
        atomic_write_text(path, content)
        COMMITS.append(message)
        return {"success": True}
    monkeypatch.setattr(metadata_ops, "save_with_git", fake_save)
    monkeypatch.setattr(metadata_ops, "uncommitted_paths", lambda paths: [])
    for name in ("sync_work_to_meilisearch", "sync_work_to_meilisearch_async", "update_person_to_works",
                 "update_work_collections", "update_work_facts"):
        monkeypatch.setattr(metadata_ops, name, lambda *a, **k: None)
    monkeypatch.setattr(work_parts, "page_stems", lambda wd: sorted(
        os.path.splitext(n)[0] for n in os.listdir(wd) if n.endswith(".jpg")))
    monkeypatch.setattr(person_crud, "get_person", lambda pid: PEOPLE.get(pid))
    import server.cache_invalidation as ci
    monkeypatch.setattr(ci, "invalidate_all_caches", lambda: None)
    return str(d)


def _meta(work):
    with open(f"{work}/_metadata.json", encoding="utf-8") as f:
        return json.load(f)


def _write_meta(work, **changes):
    meta = {**_meta(work), **changes}
    with open(f"{work}/_metadata.json", "w", encoding="utf-8") as f:
        json.dump(meta, f)


def _submit(work, rows, code=None, note=None):
    code = code or wmp.issue_handoff("ed", work_id="w1")["code"]
    return wmp.submit(code, "w1", work, rows, note)


def _proposal(work, username="ed"):
    (p,) = wmp.list_for_work("w1", work, username)
    return p


def _picks(p, *indices):
    return [(p["proposal_id"], i) for i in indices]


def test_source_annab_vaate_ja_ei_kuluta(work):
    h = wmp.issue_handoff("ed", work_id="w1")
    src = wmp.read_source(h["code"], "w1", work)
    f = src["fields"]
    assert f["title"] == META["title"] and f["dating"] == {"start": "1651-12-20"}
    assert f["type"] == "Q1261026" and f["genre"] == [{"id": "Q861911", "label": "oratsioon"}]
    assert f["creators"] == CREATORS["seen"] and src["pages"] == 3
    assert agent_handoff.check(h["code"], "metadata", "w1")["uses"] == 0
    with pytest.raises(wmp.ProposalError, match="invalid_or_expired_handoff"):
        wmp.read_source("vale", "w1", work)


def test_esitus_ei_muuda_teost(work):
    raw = open(f"{work}/_metadata.json", "rb").read()
    res = _submit(work, [FLAG, TITLE, DATING, CREATORS], note="ERB b2077327")
    assert res["status"] == "pending" and res["rows"] == 4
    assert open(f"{work}/_metadata.json", "rb").read() == raw and COMMITS == []
    p = _proposal(work)
    assert [r["review_state"] for r in p["rows"]] == ["pending"] * 4
    cr = p["rows"][3]
    # Nimi tuleb isikukaardilt, mitte agendilt.
    assert cr["proposed"] == [{"id": "vutt:Pbring", "name": "Jonas Bringander", "role": "auctor"},
                              {"id": "vutt:Plud", "name": "Lorenz Luden", "role": "aui"}]
    assert p["rows"][1]["sources"] == [ESTER, PAGE]


@pytest.mark.parametrize("bad, code", [
    ({**TITLE, "field": "year", "value": 1651, "seen": 1651}, "invalid_field"),            # ainult dating
    ({**TITLE, "field": "collections", "value": ["x"], "seen": []}, "invalid_field"),      # nähtavus
    ({**TITLE, "field": "parts", "value": [], "seen": []}, "invalid_field"),
    ({**TITLE, "sources": []}, "invalid_source"),
    ({**TITLE, "sources": [{"kind": "ester", "ref": "12345"}]}, "invalid_source"),
    ({**TITLE, "sources": [{"kind": "page", "page": 9, "quote": "x"}]}, "invalid_source"),  # lehti 3
    ({**TITLE, "sources": [{"kind": "page", "page": 1, "quote": " "}]}, "invalid_source"),
    ({**TITLE, "sources": [{"kind": "web", "url": "x"}]}, "invalid_source"),
    ({**TITLE, "seen": "midagi muud"}, "stale_seen"),
    ({**TITLE, "value": META["title"]}, "no_change"),
    ({**DATING, "value": {"start": "1651-13-01"}}, "invalid_value"),
    ({**DATING, "value": "1651"}, "invalid_value"),
    ({**TITLE, "field": "type", "value": "Q5", "seen": "Q1261026"}, "invalid_value"),
    ({**CREATORS, "value": [{"id": "vutt:Pnobody", "role": "auctor"}]}, "unknown_person"),
    ({**CREATORS, "value": [{"id": "vutt:Pgone", "role": "auctor"}]}, "unknown_person"),
    ({**CREATORS, "value": [{"id": "Q123", "role": "auctor"}]}, "invalid_value"),
    ({**CREATORS, "value": [{"id": "vutt:Pbring", "role": "pope"}]}, "invalid_value"),
    ({**CREATORS, "value": [{"id": "vutt:Pbring", "role": "auctor", "name": "Muu"}]}, "invalid_value"),
    ({"op": "set", "field": "languages", "value": ["latin"], "seen": ["lat"], "sources": [ESTER]}, "invalid_value"),
    ({"op": "set", "field": "genre", "value": [{"id": "x", "label": "y"}], "seen": META["genre"],
      "sources": [ESTER]}, "invalid_value"),
    ({**FLAG, "note": ""}, "invalid_row"),
    ({**FLAG, "value": 1}, "invalid_row"),
    ({**FLAG, "field": "collections"}, "invalid_field"),
    ({**TITLE, "extra": 1}, "invalid_row"),
])
def test_vigane_rida_lukatakse_tagasi_ja_kood_ei_kulu(work, bad, code):
    h = wmp.issue_handoff("ed", work_id="w1")
    with pytest.raises(wmp.ProposalError, match=code) as e:
        _submit(work, [FLAG, bad], code=h["code"])
    assert "rows[1]" in str(e.value)
    assert agent_handoff.check(h["code"], "metadata", "w1")["uses"] == 0


def test_sama_valja_kaks_rida_lukatakse_tagasi(work):
    with pytest.raises(wmp.ProposalError, match="duplicate_field"):
        _submit(work, [TITLE, {**TITLE, "value": "Teine"}])


def test_kood_enne_sisu(work):
    # Vigane kood ja vigane sisu → koodi viga (N19-06: ei reeda teose olemasolu).
    with pytest.raises(wmp.ProposalError, match="invalid_or_expired_handoff"):
        wmp.submit("vale", "w1", work, "pole list")


def test_kinnitus_kirjutab_valitud_read_uhe_commitiga(work):
    _submit(work, [FLAG, TITLE, DATING, CREATORS])
    p = _proposal(work)
    res = wmp.decide("w1", work, "ed", _picks(p, 0, 1, 2, 3), "accept")
    assert res["updated"] is True and res["accepted"] == 4
    meta = _meta(work)
    assert meta["title"] == TITLE["value"]
    # dating → year ja year_display tuletatakse (ADR 0094 p 3).
    assert meta["dating"] == {"start": "1651-06-04"} and meta["year"] == 1651
    assert meta["year_display"] == "1651-06-04"
    assert meta["creators"] == [{"name": "Jonas Bringander", "role": "auctor", "id": "vutt:Pbring"},
                                {"name": "Lorenz Luden", "role": "aui", "id": "vutt:Plud"}]
    assert meta["collections"] == ["academia-gustaviana"]          # puutumata
    assert len(COMMITS) == 1 and f"Proposal: {p['proposal_id']}" in COMMITS[0]
    assert [r["review_state"] for r in _proposal(work)["rows"]] == ["accepted"] * 4


def test_valimata_read_jaavad_ootele(work):
    _submit(work, [TITLE, DATING])
    p = _proposal(work)
    wmp.decide("w1", work, "ed", _picks(p, 0), "accept")
    assert [r["review_state"] for r in _proposal(work)["rows"]] == ["accepted", "pending"]
    wmp.decide("w1", work, "ed", _picks(p, 1), "reject")
    assert [r["review_state"] for r in _proposal(work)["rows"]] == ["accepted", "rejected"]
    assert _meta(work)["dating"] == META["dating"] and len(COMMITS) == 1


def test_flag_kinnitus_ei_kirjuta(work):
    _submit(work, [FLAG])
    p = _proposal(work)
    res = wmp.decide("w1", work, "ed", _picks(p, 0), "accept")
    assert res["updated"] is False and COMMITS == []
    assert _proposal(work)["rows"][0]["review_state"] == "accepted"


def test_vahepeal_muutunud_vali_on_stale_ja_partii_ei_kirjuta(work):
    _submit(work, [TITLE, DATING])
    p = _proposal(work)
    _write_meta(work, title="Toimetaja parandas")
    assert [r["review_state"] for r in _proposal(work)["rows"]] == ["stale", "pending"]
    with pytest.raises(wmp.ProposalError, match="stale"):
        wmp.decide("w1", work, "ed", _picks(p, 0, 1), "accept")
    assert _meta(work)["dating"] == META["dating"] and COMMITS == []
    assert [r["status"] for r in _proposal(work)["rows"]] == ["pending", "pending"]
    # Aegunud rea saab tagasi lükata, teise kinnitada.
    wmp.decide("w1", work, "ed", _picks(p, 0), "reject")
    wmp.decide("w1", work, "ed", _picks(p, 1), "accept")
    assert _meta(work)["dating"] == DATING["value"]


def test_seen_kontrollitakse_luku_all(work, monkeypatch):
    """Ülevaatuse eelkontroll läbib, aga väli muutub enne kirjutust (TOCTOU) → 409, ei kirjutata."""
    _submit(work, [TITLE])
    p = _proposal(work)
    from server import metadata_ops
    real = metadata_ops.bulk_update_works

    def racing(items, *a, **k):
        _write_meta(work, title="Samal ajal parandatud")
        return real(items, *a, **k)
    monkeypatch.setattr(metadata_ops, "bulk_update_works", racing)
    with pytest.raises(wmp.ProposalError, match="stale"):
        wmp.decide("w1", work, "ed", _picks(p, 0), "accept")
    assert _meta(work)["title"] == "Samal ajal parandatud" and COMMITS == []
    assert _proposal(work)["rows"][0]["status"] == "pending"


def test_sildi_rikastus_ei_tee_rida_aegunuks(work):
    row = {"op": "set", "field": "location", "value": {"id": "Q1773", "label": "Riia"},
           "seen": {"id": "Q13972", "label": "Tartu"}, "sources": [ESTER]}
    _submit(work, [row])
    _write_meta(work, location={"id": "Q13972", "label": "Tartu", "labels": {"et": "Tartu", "en": "Tartu"}})
    assert _proposal(work)["rows"][0]["review_state"] == "pending"


def test_type_kirjutab_q_koodi_koos_sildiga(work):
    row = {"op": "set", "field": "type", "value": "Q87167", "seen": "Q1261026", "sources": [PAGE]}
    _submit(work, [row])
    wmp.decide("w1", work, "ed", _picks(_proposal(work), 0), "accept")
    assert _meta(work)["type"]["id"] == "Q87167" and _meta(work)["type"]["labels"]["en"] == "manuscript"


def test_teise_kasutaja_ettepanek_ainult_see_all(work):
    _submit(work, [TITLE])
    assert wmp.list_for_work("w1", work, "muu") == []
    (p,) = wmp.list_for_work("w1", work, "muu", see_all=True)
    with pytest.raises(wmp.ProposalError, match="proposal_not_found"):
        wmp.decide("w1", work, "muu", _picks(p, 0), "accept")
    wmp.decide("w1", work, "muu", _picks(p, 0), "accept", see_all=True)
    assert _meta(work)["title"] == TITLE["value"]


def test_kokkuvote_loendab_ootel_ja_aegunud(work, monkeypatch):
    import server.utils as utils
    monkeypatch.setattr(utils, "find_directory_by_id", lambda wid: work if wid == "w1" else None)
    _submit(work, [TITLE, DATING])
    _write_meta(work, title="Muu")
    (s,) = wmp.list_pending_summary("ed")
    assert s["pending"] == 2 and s["stale"] == 1 and s["work_id"] == "w1"


# ── Otspunktid ───────────────────────────────────────────────────────────────

@pytest.fixture
def client(work, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from server import deps
    from server.routers import work_metadata_proposals as r
    app = FastAPI()
    app.include_router(r.router)
    state = {"user": {"username": "ed", "role": "superadmin"}, "write": True}

    async def fake_get_user(request, min_role="contributor"):
        from fastapi import HTTPException
        from server.auth import is_at_least
        if not is_at_least(state["user"]["role"], min_role):
            raise HTTPException(status_code=403, detail="Puudub õigus")
        return state["user"]
    monkeypatch.setattr(deps, "get_user", fake_get_user)
    monkeypatch.setattr(r, "find_directory_by_id", lambda wid: work if wid == "w1" else None)
    monkeypatch.setattr(r, "load_work_metadata_by_id", lambda wid: _meta(work) if wid == "w1" else None)
    monkeypatch.setattr(r, "can_write_work", lambda meta, user: state["write"])
    monkeypatch.setattr(r, "check_rate_limit", lambda key, endpoint: (True, 0))
    c = TestClient(app)
    c.state = state
    return c


def test_otspunktide_voog(client, work):
    code = wmp.issue_handoff("ed", work_id="w1")["code"]
    src = client.post("/works/metadata-proposals/source", json={"code": code, "work_id": "w1"})
    assert src.status_code == 200 and src.json()["fields"]["title"] == META["title"]
    r = client.post("/works/metadata-proposals/submit",
                    json={"code": code, "work_id": "w1", "rows": [FLAG, TITLE], "note": "ERB"})
    assert r.status_code == 200 and r.json()["rows"] == 2
    pid = r.json()["proposal_id"]
    (p,) = client.get("/works/w1/metadata-proposals").json()
    assert [row["review_state"] for row in p["rows"]] == ["pending", "pending"]
    r = client.post("/works/w1/metadata-proposals/decide",
                    json={"items": [{"proposal_id": pid, "index": 1}], "action": "accept"})
    assert r.status_code == 200 and r.json()["updated"] is True
    assert _meta(work)["title"] == TITLE["value"]
    r = client.post("/works/w1/metadata-proposals/decide",
                    json={"items": [{"proposal_id": pid, "index": 1}], "action": "accept"})
    assert r.status_code == 400 and r.json()["detail"].startswith("not_decidable")

    client.state["user"] = {"username": "ed", "role": "admin"}           # agendi liputa
    assert client.get("/works/w1/metadata-proposals").status_code == 403
    client.state["user"] = {"username": "ed", "role": "superadmin"}
    client.state["write"] = False
    assert client.get("/works/w1/metadata-proposals").status_code == 403


def test_koodita_kusija_ei_saa_teose_olemasolu_teada(client, work):
    for path, extra in (("/works/metadata-proposals/source", {}),
                        ("/works/metadata-proposals/submit", {"rows": [TITLE]})):
        known = client.post(path, json={"code": "vale", "work_id": "w1", **extra})
        unknown = client.post(path, json={"code": "vale", "work_id": "puudub", **extra})
        assert known.status_code == unknown.status_code == 400
        assert known.json() == unknown.json() == {"detail": "invalid_or_expired_handoff"}


def test_aegunud_kinnitus_on_409(client, work):
    code = wmp.issue_handoff("ed", work_id="w1")["code"]
    pid = client.post("/works/metadata-proposals/submit",
                      json={"code": code, "work_id": "w1", "rows": [TITLE]}).json()["proposal_id"]
    _write_meta(work, title="Muu")
    r = client.post("/works/w1/metadata-proposals/decide",
                    json={"items": [{"proposal_id": pid, "index": 0}], "action": "accept"})
    assert r.status_code == 409 and r.json()["detail"].startswith("stale")


@pytest.mark.parametrize("items", [123, "abc", {"proposal_id": "x", "index": 0}, None, []])
def test_vigane_items_on_400_mitte_500(client, work, items):
    # D19-02: mitte-loend `items` jõudis list comprehensioni → TypeError → 500.
    r = client.post("/works/w1/metadata-proposals/decide", json={"items": items, "action": "accept"})
    assert r.status_code == 400 and r.json()["detail"] == "invalid_decision"
