# VUTT-i koodiülevaade 19.12.2026

Aluseks on `dd692eda`. Vaatasin üle muudatused pärast [11.12.2026 ülevaadet](2026-12-11-koodibaasi-ulevaade.md) (`f3bf4f94..dd692eda`): D11-01…D11-09 parandused (#924–#930), reakastide eemaldamise (#931–#932) ning teose metaandmete MCP-ettepaneku (#935, ADR 0094, PR #936–#937). Tegemist on kohaliku koodiülevaatusega; tootmiskeskkonda ega tegelikke logisid ei kontrollitud.

## Leiud

### D19-01 · P2 · `mutate_config` ignoreerib `save_config_with_git`-i tagastusväärtust

[`save_config_with_git`](../../server/git_ops.py#L803-L824) ei viska commiti või kirjutuse vea korral erandit, vaid tagastab `{"success": False, "error": ...}`. [`mutate_config`](../../server/git_ops.py#L848-L882) kutsub `save_config_with_git(...)` ja viskab tagastusväärtuse ära.

See mõjutab kõiki `mutate_config`-i kutsujaid: [collections.py](../../server/routers/collections.py), [places_ops.py](../../server/prosopography/places_ops.py) ja [registries.py](../../server/prosopography/registries.py). Kõik nad saavad eduvastuse ka siis, kui Git commit ebaõnnestus. Eriti tähelepanuväärne on `admin_delete_collection` ([collections.py](../../server/routers/collections.py#L465-L475)): kui `collections.json`-i salvestus pärast `bulk_update_works` ebaõnnestub, koristatakse kasutajate õigused ja kliendile tagastatakse `{"status": "success"}`.

**Soovitus:** kontrollida `save_config_with_git`-i tagastusväärtust ning eristada ketta kirjutusviga (katkestus/viga) Giti commiti veast (nt hoiatus nagu mujal redaktoris).

### D19-02 · P2 · Vigane `items` tüüp `metadata-proposals/decide` otspunktis võib anda 500

[`metadata_proposals_decide`](../../server/routers/work_metadata_proposals.py#L99-L106) teeb:

```python
picks = [(i.get("proposal_id"), i.get("index")) if isinstance(i, dict) else None
         for i in (body or {}).get("items") or []]
```

Kui klient saadab mitte-itereeritava väärtuse (nt `{"items": 123}`), tekib `TypeError: 'int' object is not iterable` (HTTP 500) oodatud 400 `invalid_decision` asemel.

**Soovitus:** kontrollida `isinstance(body, dict)` ja `isinstance(items, list)` enne list comprehensionit.

### D19-03 · P2 · `work_metadata_proposals.decide()` hoiab SQLite ühendust lahti üle `_apply()`

[`decide()`](../../server/work_metadata_proposals.py#L507-L548) käivitab `_apply()` (mis teeb `bulk_update_works`, failikirjutuse ja Giti commiti) `with _db() as db:` ploki sees. Kui `_apply()` õnnestub, aga järgnev `UPDATE proposal SET payload=?` ebaõnnestub (nt `database is locked`), on `_metadata.json` juba uuendatud, kuid read jäävad olekusse `pending` (järgmisel katsel näitavad `stale`).

**Soovitus:** lugeda ettepanekud lühikeses ühenduses, seejärel käivitada `_apply()` ja uuendada `payload` eraldi lühikeses tehingus (või lisada selge taastekäitumise märkus).

### D19-04 · P3 · `_config_lock` laisk initsialiseerimine ilma lukuta

[`_config_lock`](../../server/git_ops.py#L836-L845) loob `_config_locks = KeyedLocks(factory=threading.RLock)` esimesel kutsel ilma lukuta. Praktikas CPythonis haruldane, kuid selle võib luua otse mooduli laadimisel.

## Mis on korras

- **D11 parandused (#924–#930):**
  - [collections_file.py](../../server/collections_file.py) eristab lugemisvea tühjast konfiguratsioonist (`CollectionsUnavailable` → 503).
  - [visibility_sync.py](../../server/visibility_sync.py) sünkroonib mõjutatud teosed tavalise `sync_works_and_wait` tee kaudu ja hoiab oleku `state/visibility_sync.json`-is (restartil `resume_unfinished`).
  - [admin_page_ops.py](../../server/admin_page_ops.py) ja [page_locks.py](../../server/page_locks.py) (`pages_locked` + `write_page_sequences`) võtavad lehelukud sorteeritud järjekorras ja loevad kõik failid enne esimest kirjutust.
  - [useEditorSave.ts](../../src/components/editor/useEditorSave.ts), [Workspace.tsx](../../src/pages/Workspace.tsx) ja [pageService.ts](../../src/services/pageService.ts) eristavad `saved` ja `clean` tulemusi, ei nulli hoiatust kui salvestuse ajal trükiti edasi ning näitavad Giti hoiatust kasutajale.
- **Teose metaandmete MCP-ettepanek (#935, ADR 0094):**
  - Suletud väljaloend välistab kogud, osad, seosed ja eksemplarid; `dating_updates` kutsutakse [metadata_ops.py](../../server/metadata_ops.py#L169) sees.
  - `seen` kontrollitakse uuesti `metadata_lock`-i sees.
  - Autentimata `submit`/`source` ei leki teose olemasolu (`_code_work_dir` tagastab 400 `invalid_or_expired_handoff`).
- **Reakastide eemaldamine (#931–#932):** koodibaasis (`server/`, `src/`, `mcp/`, `scripts/`, `tests/`) ei leidunud ühtegi `line_box`, `lineBox`, `line_follow` ega `line_row` jääki (kõik otsinguvasted olid `timelineRows`).

## Kontrollid

- `.venv/bin/python -m pytest -q`: **5065 passed, 8 deselected, 2 warnings** (4m00s).
  - Hoiatused: Starlette'i `BlockingPortal` deprecation ja lühike HMAC-võti testis `tests/test_mcp_read_work_sets.py::test_bearer_token_ei_asenda_votit`.
  - Väljundis esinesid 5 `LABELS: Pärin ... Q-koodi Wikidatast` rida (ei kontrollinud, kas need olid mockitud või tegid päris võrgupäringu).
- `npm test`: **317 testifaili, 2682 testi läbis**.
- `npm run typecheck`: **0 viga**.
- `npm run lint:ci`: **0 viga, 40 hoiatust** (paranes 41 → 40).
