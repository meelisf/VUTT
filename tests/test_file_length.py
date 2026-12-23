"""Koodifailide kasvupiir (ülevaade 22.12.2026).

Uus fail võib olla kuni 800 rida. Juba suured failid on loendis: üle 1000-realine
ei tohi enam kasvada, 800–1000-realise lagi on 1000. Tahtlikult ei nõua see ühegi
faili kohest tükeldamist — ainult seda, et uus osa läheks eraldi moodulisse.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEW_FILE_MAX = 800
LARGE_MAX = 1000
# Kui fail on lühenenud sellest rohkem, tuleb loendi arv kaasa langetada.
SLACK = 50

# Üle 1000 rea: täpne lagi. Arvu võib ainult LANGETADA.
FROZEN = {
    "src/pages/WorkManage.tsx": 1021,
    "server/git_ops.py": 1719,
    "server/reocr_ops.py": 1551,
    "server/admin_page_ops.py": 1280,
    "src/prosopography/pages/PersonEditPage.tsx": 1228,
    "server/prosopography/router.py": 1225,
    "server/upload_ops.py": 1211,
    "src/pages/Dashboard.tsx": 1177,
    "src/prosopography/pages/PersonDetailPage.tsx": 1058,
    "server/prosopography/person_crud.py": 1017,
    "src/services/searchService.ts": 1014,
}
# 800–1000 rida: lagi on LARGE_MAX. Uusi faile siia ei lisata.
LARGE = {
    "server/meili_doc.py",
    "src/pages/Review.tsx",
    "server/prosopography/person_search.py",
    "src/components/EntityPicker.tsx",
    "server/prosopography/enrichment.py",
    "mcp/vutt_mcp/server.py",
    "src/components/MetadataModal.tsx",
    "server/routers/editing.py",
    "server/auth.py",
    "server/work_exemplars.py",
    "server/meilisearch_ops.py",
    "server/metadata_handler.py",
    "src/pages/Workspace.tsx",
    "scripts/reconcile_authors.py",
}


def _code_lengths() -> dict[str, int]:
    """Gitis (ja lisamata) koodifailid → ridade arv; testid ja arhiiv on väljas."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
         "src/*.ts", "src/*.tsx", "server/*.py", "mcp/vutt_mcp/*.py", "scripts/*.py", "scripts/*.mjs"],
        cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8").stdout
    result = {}
    for rel in filter(None, out.split("\0")):
        path = ROOT / rel
        if "__tests__" in rel or ".test." in rel or rel.startswith("scripts/archive/") or not path.is_file():
            continue
        result[rel] = path.read_bytes().count(b"\n")
    return result


def _limit(rel: str) -> int:
    return FROZEN.get(rel) or (LARGE_MAX if rel in LARGE else NEW_FILE_MAX)


def test_failid_ei_kasva_ule_lae():
    lengths = _code_lengths()
    assert len(lengths) > 300, "failide loend on kahtlaselt lühike"
    over = {rel: f"{n} rida, lagi {_limit(rel)}" for rel, n in lengths.items() if n > _limit(rel)}
    assert not over, f"Pane uus osa eraldi moodulisse, ära tõsta lage: {over}"


def test_loend_on_ajakohane():
    lengths = _code_lengths()
    stale = {rel: lengths.get(rel) for rel, limit in FROZEN.items() if lengths.get(rel, 0) < limit - SLACK}
    stale |= {rel: lengths.get(rel) for rel in LARGE if lengths.get(rel, 0) <= NEW_FILE_MAX - SLACK}
    assert not stale, f"Fail on lühenenud või kadunud — langeta arv või eemalda rida: {stale}"
