"""CLAUDE.md laetakse igasse seanssi: juurfail jääb lühikeseks, täistekst elab
alamkaustade failides ja iga viide peab leidma oma faili (ülevaade 22.12.2026)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 26_000


def test_juurfail_on_luhike():
    size = len((ROOT / "CLAUDE.md").read_bytes())
    assert size <= MAX_BYTES, (
        f"CLAUDE.md on {size} baiti (lagi {MAX_BYTES}). Pane täistekst alamkausta "
        "CLAUDE.md-sse ja jäta juurfaili üks rida.")


def test_viidatud_failid_on_olemas():
    refs = set(re.findall(r"`([\w/]+/CLAUDE\.md)`", (ROOT / "CLAUDE.md").read_text(encoding="utf-8")))
    assert refs
    assert not [r for r in refs if not (ROOT / r).is_file()]
