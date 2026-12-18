"""Ettepanekutööriistade sisendskeem: igal objektil on väljad, sisend jõuab muutmata.

Gemini-põhine klient muutis `list[dict]`-i väljadeta objektid `null`-iks
(„pages.0 Input should be a valid dictionary … input_value=None"). Skeem kirjeldab
nüüd väljad (`vutt_mcp.schemas`), aga kuju ei tohi muutuda filtriks: tundmatu võti
ja `null` peavad jõudma serverini, kes need ise vastu võtab või tagasi lükkab.
"""
import pytest

from vutt_mcp import exemplars as exemplars_mod
from vutt_mcp import page_text
from vutt_mcp import parts as work_parts_mod
from vutt_mcp import work_metadata as work_metadata_mod
from vutt_mcp.server import build_server

SUBMIT_TOOLS = ("submit_page_text_proposal", "submit_work_parts_proposal",
                "submit_exemplar_proposal", "submit_person_enrichment_proposal",
                "submit_work_metadata_proposal")


def _vaeljadeta_objektid(node, path, defs, found):
    if not isinstance(node, dict):
        return
    if "$ref" in node:
        node = defs[node["$ref"].split("/")[-1]]
    if node.get("type") == "object" and not node.get("properties"):
        found.append(path)
    for key, sub in (node.get("properties") or {}).items():
        _vaeljadeta_objektid(sub, f"{path}.{key}", defs, found)
    if "items" in node:
        _vaeljadeta_objektid(node["items"], f"{path}[]", defs, found)
    for sub in node.get("anyOf") or []:
        _vaeljadeta_objektid(sub, path, defs, found)


async def test_ettepanekutooriistadel_pole_valjadeta_objekte():
    server = build_server(client=object(), base_url="http://x")
    tools = {t.name: t for t in await server.list_tools()}
    for name in SUBMIT_TOOLS:
        schema = tools[name].input_schema
        found = []
        _vaeljadeta_objektid(schema, name, schema.get("$defs") or {}, found)
        assert found == [], f"väljadeta objekt(id) skeemis: {found}"


class _Captured(Exception):
    pass


@pytest.fixture
def capture(monkeypatch):
    got = {}

    def grab(key):
        def fake(*args):
            got[key] = args
            raise _Captured
        return fake

    monkeypatch.setattr(page_text, "submit", grab("page_text"))
    monkeypatch.setattr(work_parts_mod, "submit_parts", grab("parts"))
    monkeypatch.setattr(exemplars_mod, "submit_exemplars", grab("exemplars"))
    monkeypatch.setattr(work_metadata_mod, "submit", grab("metadata"))
    return got


async def _call(server, name, args):
    try:
        await server.call_tool(name, args)
    except Exception:  # SDK pakib _Captured'i oma veaks — argumendid on juba käes
        pass


async def test_lehe_tekst_jouab_muutmata_ka_lisavotme_ja_nulliga(capture):
    server = build_server(client=object(), base_url="http://x")
    pages = [{"stem": "s1", "text_hash": "h", "edits": [{"old": "a", "new": "b", "x": 1}],
              "note": None, "tundmatu": "jääb"}]
    await _call(server, "submit_page_text_proposal",
                {"handoff_code": "c", "work_id": "w", "pages": pages})
    assert capture["page_text"][3] == pages


async def test_osad_ja_isikud_jouavad_muutmata(capture):
    server = build_server(client=object(), base_url="http://x")
    parts = [{"kind": "letter", "pages": [1, 2],
              "creators": [{"person_ref": "p1", "role": "auctor", "id": None}],
              "dating": {"start": "1684-03-02"}, "place": {"label": "Tartu"},
              "attached_to": 0, "evidence": [{"page": 1, "quote": "q"}], "uus": True}]
    persons = [{"ref": "p1", "name": "N", "birth_year": None,
                "identifiers": [{"scheme": "gnd", "id": "1"}]}]
    await _call(server, "submit_work_parts_proposal",
                {"handoff_code": "c", "work_id": "w", "pages_version": "v",
                 "parts": parts, "persons": persons})
    _client, _code, _wid, _ver, got_parts, got_persons = capture["parts"]
    assert got_parts == parts and got_persons == persons
    assert "title" not in got_parts[0]  # puuduvat võtit ei lisata


async def test_eksemplarid_jouavad_muutmata(capture):
    server = build_server(client=object(), base_url="http://x")
    rows = [{"op": "update", "exemplar_id": "e1",
             "fields": {"shelfmark": "R 1", "convolute": {"reference": "R", "position": 1, "total": 3}},
             "base": {"shelfmark": None, "convolute": None},
             "source": {"kind": "ester", "ref": "b1", "quote": "q"}}]
    await _call(server, "submit_exemplar_proposal",
                {"handoff_code": "c", "work_id": "w", "rows": rows})
    assert capture["exemplars"][3] == rows


async def test_metaandmete_read_jouavad_muutmata(capture):
    import json
    server = build_server(client=object(), base_url="http://x")
    rows = [{"op": "flag", "field": "*", "note": "n", "sources": [{"kind": "page", "page": 1, "quote": "q"}]},
            {"op": "set", "field": "dating", "value": {"start": "1651-06-04"}, "seen": None,
             "sources": [{"kind": "ester", "ref": "b2077327"}], "lisavoti": 1},
            {"op": "set", "field": "creators", "value": [{"id": "vutt:Pa", "role": "auctor"}],
             "seen": [], "sources": [{"kind": "ester", "ref": "b2077327"}]}]
    await _call(server, "submit_work_metadata_proposal", {"handoff_code": "c", "work_id": "w", "rows": rows})
    assert capture["metadata"][3] == rows
    await _call(server, "submit_work_metadata_proposal",
                {"handoff_code": "c", "work_id": "w", "rows": json.dumps(rows)})
    assert capture["metadata"][3] == rows


async def test_isikukaardi_kirjed_jouavad_muutmata():
    class Client:
        posted = None

        def api_post_once(self, path, body):
            Client.posted = body
            return {"proposal_id": "p", "status": "pending"}

    items = [
        {"kind": "name", "label": "Ludenius", "type": "latinized", "from": 1650, "to": None,
         "evidence": [{"source_kind": "vutt_page", "work_id": "w", "page": 3, "quote": "q"}]},
        {"kind": "occupation", "match_status": "matched", "raw_occupation": "Notarius",
         "occupation_key": "notar", "date_from": {"date": "1650", "precision": "year"},
         "evidence": [{"source_kind": "vutt_page", "work_id": "w", "page": 3, "quote": "q",
                       "printed_page": "12"}],
         "lisavoti": "server lükkab tagasi"},
    ]
    server = build_server(client=Client(), base_url="http://x")
    await server.call_tool("submit_person_enrichment_proposal", {
        "handoff_code": "c", "person_id": "vutt:Pabc", "base_updated_at": "t", "items": items})
    assert Client.posted["items"] == items


# --- JSON-string varuvariant: Antigravity `call_mcp_tool` kaotab pesastatud objektid
#     ka kirjeldatud skeemi korral; string jõuab kohale. Lahtiparsimise teeb SDK
#     (`func_metadata.pre_parse_json`); tööriistakirjeldus juhatab agendi selleni.
#     Need testid valvavad, et SDK uuendus seda vaikselt ära ei võtaks. ---

async def test_json_stringina_massiiv_jouab_samal_kujul(capture):
    import json
    server = build_server(client=object(), base_url="http://x")
    pages = [{"stem": "s1", "text_hash": "h", "edits": [{"old": "a", "new": "b"}]}]
    rows = [{"op": "create", "fields": {"holder": "tyr"},
             "source": {"kind": "ester", "ref": "b1", "quote": "q"}}]
    parts = [{"kind": "letter", "pages": [1]}]
    persons = [{"ref": "p1", "name": "N"}]
    await _call(server, "submit_page_text_proposal",
                {"handoff_code": "c", "work_id": "w", "pages": json.dumps(pages)})
    await _call(server, "submit_exemplar_proposal",
                {"handoff_code": "c", "work_id": "w", "rows": json.dumps(rows)})
    await _call(server, "submit_work_parts_proposal",
                {"handoff_code": "c", "work_id": "w", "pages_version": "v",
                 "parts": json.dumps(parts), "persons": json.dumps(persons)})
    assert capture["page_text"][3] == pages
    assert capture["exemplars"][3] == rows
    assert capture["parts"][4] == parts and capture["parts"][5] == persons


async def test_isikukaardi_kirjed_json_stringina():
    import json

    class Client:
        posted = None

        def api_post_once(self, path, body):
            Client.posted = body
            return {"proposal_id": "p", "status": "pending"}

    items = [{"kind": "gender", "value": "M",
              "evidence": [{"source_kind": "vutt_page", "work_id": "w", "page": 1, "quote": "q"}]}]
    server = build_server(client=Client(), base_url="http://x")
    await server.call_tool("submit_person_enrichment_proposal", {
        "handoff_code": "c", "person_id": "vutt:Pabc", "base_updated_at": "t",
        "items": json.dumps(items)})
    assert Client.posted["items"] == items

