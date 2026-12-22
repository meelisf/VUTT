"""Ettepanekuhoidlate ühisosa: uus reapõhine liik saab selle lepingu tasuta (D22-04)."""
import importlib
import json
import os
import stat

import pytest

from server import agent_handoff
from server import proposal_store as ps

KIND = "exemplars"   # hoidla ise ei tea liigist midagi; kood vajab registreeritud liiki


@pytest.fixture
def db(tmp_path):
    return lambda: ps.open_db(str(tmp_path / "x" / "uus.sqlite3"), ps.ROWS_SCHEMA)


def _kood(user="u1", uses=5):
    return agent_handoff.issue(user, "", {KIND: (None, uses)})["code"]


def _esita(db, code, rows=None, clean=None, **kw):
    lim = {"max_rows": 3, "max_body": 1000, "ttl": 100, **kw}
    return ps.submit_rows(db, KIND, code, "w1", rows if rows is not None else ["a", "b"], None,
                          clean or (lambda raw: [{"v": r, "status": "pending"} for r in raw]), **lim)


def test_kood_enne_sisu(db):
    """Koodita küsija ei tohi jõuda ühegi sisukontrollini (N19-06)."""
    def clean(raw):
        raise AssertionError("sisu kontrolliti enne koodi")
    for rows in ("vigane", ["a"]):
        with pytest.raises(ps.ProposalError, match="invalid_or_expired_handoff"):
            _esita(db, "vale-kood", rows, clean)


def test_viga_ei_kuluta_koodi(db):
    code = _kood(uses=1)
    with pytest.raises(ps.ProposalError, match="proposal_too_large"):
        _esita(db, code, max_body=5)
    assert _esita(db, code)["rows"] == 2
    with pytest.raises(ps.ProposalError, match="handoff_used_up"):
        _esita(db, code)


def test_otsus_margib_ainult_valitud_read(db):
    pid = _esita(db, _kood())["proposal_id"]
    with db() as conn:
        loaded = ps.load_picked(conn, [(pid, 1)], "w1", "u1", False, 0)
        ps.save_decided(conn, loaded, [(pid, 1)], "accept", "u1", 7)
    rows = ps.list_rows(db, "w1", "u1", False, lambda r, i, expired: r)[0]["rows"]
    assert [r["status"] for r in rows] == ["pending", "accepted"]
    assert rows[1]["decided_by"] == "u1" and rows[1]["decided_at"] == 7


def test_voora_ettepaneku_viga_on_sama_mis_puuduval(db):
    pid = _esita(db, _kood())["proposal_id"]
    with db() as conn:
        for key, user in (((pid, 0), "u2"), (("puudub", 0), "u1")):
            with pytest.raises(ps.ProposalError, match="^proposal_not_found$"):
                ps.load_picked(conn, [key], "w1", user, False, 0)
        assert ps.load_picked(conn, [(pid, 0)], "w1", "admin", True, 0)
        with pytest.raises(ps.ProposalError, match="not_decidable"):
            ps.load_picked(conn, [(pid, 2)], "w1", "u1", False, 0)


def test_aegunud_otsustatud_ridadega_jaab_alles(db):
    code = _kood()
    vana, otsustatud = (_esita(db, code, ttl=-10)["proposal_id"] for _ in range(2))
    with db() as conn:
        # Teine esitus koristas esimese; kirjutame otsuse otse allesjäänusse.
        assert [r["id"] for r in conn.execute("SELECT id FROM proposal")] == [otsustatud]
        conn.execute("UPDATE proposal SET payload=?", (json.dumps({"rows": [{"status": "accepted"}]}),))
    out = ps.list_rows(db, "w1", "u1", False, lambda r, i, expired: expired)
    assert [(p["proposal_id"], p["rows"]) for p in out] == [(otsustatud, [True])]
    assert vana != otsustatud


@pytest.mark.parametrize("picks", [None, [], [("p", True)], [("p", "0")], [("p", 0), ["p", 0]], [("p",)],
                                   [("p", i) for i in range(4)]])
def test_vigane_valik(picks):
    with pytest.raises(ps.ProposalError, match="invalid_decision"):
        ps.parse_picks(picks, 3)


def test_fail_on_varundusele_loetav(db, tmp_path):
    vana = os.umask(0o022)
    try:
        with db():
            pass
    finally:
        os.umask(vana)
    assert stat.S_IMODE((tmp_path / "x" / "uus.sqlite3").stat().st_mode) == 0o644


@pytest.mark.parametrize("name", ["exemplar_proposals", "work_metadata_proposals", "work_part_proposals",
                                  "page_text_proposals", "prosopography.enrichment_proposals"])
def test_hoidlad_kasutavad_uhisosa(name):
    """Ühenduse ja vea koopia tagasi liigi moodulisse = sama viga jälle viies kohas."""
    mod = importlib.import_module(f"server.{name}")
    with open(mod.__file__, encoding="utf-8") as f:
        src = f.read()
    assert "sqlite3.connect" not in src and "class ProposalError" not in src
