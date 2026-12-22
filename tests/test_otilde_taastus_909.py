"""#909: `ō` → `õ` ainult loendis olevatel tervetel sõnadel."""
import json
from pathlib import Path

from scripts.archive.otilde_taastus_909 import restore, strip_markers

LOEND = Path(__file__).resolve().parents[1] / "scripts/archive/otilde_taastus_909.json"


def test_ainult_loendi_terved_sonad():
    text = "nō lōpp lōppu <lk lōpp> cū\u0303 lōpp\u0304 Lōpp"
    new, done = restore(text, ["lōpp"])
    assert new == "nō lõpp lōppu <lk lõpp> cū\u0303 lōpp\u0304 Lōpp"
    assert done == ["lōpp", "lōpp"]


def test_tuhi_loend_ei_muuda():
    assert restore("lōpp", []) == ("lōpp", [])


def test_loendis_ei_ole_varaseid_eesti_trykiseid():
    """Seal on lehel ö, mitte õ."""
    plan = json.loads(LOEND.read_text(encoding="utf-8"))
    assert not {"4934p1", "6otsr5", "s44rw8", "2wvi8o"} & set(plan)
    assert all("ō" in w.lower() for words in plan.values() for w in words)


def test_lehemargid_eemaldatakse_ainult_lehe_servast():
    assert strip_markers("<lk algus>\n\n  Tekst\n  taane\n\n<lk lōpp>\n") == (
        "  Tekst\n  taane", ["<lk algus>", "<lk lōpp>"])
    keskel = "a\n<lk lõpp>\nb"
    assert strip_markers(keskel) == (keskel, [])


def test_rootsi_kohanimi_saab_o_tapiga():
    assert restore("Overslō (Söderm.)", ["Overslō"])[0] == "Overslö (Söderm.)"
