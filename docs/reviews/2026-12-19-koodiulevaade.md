# VUTT-i koodiülevaade 19.12.2026

Aluseks on `dd692eda`. Vaatasin üle muudatused pärast [11.12.2026 ülevaadet](2026-12-11-koodibaasi-ulevaade.md) (`f3bf4f94..dd692eda`): D11-01…D11-09 parandused (#924–#930), reakastide eemaldamise (#931–#932) ning teose metaandmete MCP-ettepaneku (#935, ADR 0094, PR #936–#937). Tegemist on kohaliku koodiülevaatusega; tootmiskeskkonda ega tegelikke logisid ei kontrollitud.

## Seis 19.12.2026

Kõik leiud on lahendatud: D19-01, D19-02 ja D19-04 parandati [PR #938](https://github.com/meelisf/VUTT/pull/938)-ga (merge `804346f6`), mis on samal päeval tootmises. D19-03 vaadati üle ja jäeti teadlikult muutmata (põhjendus leiu juures). Iga leiu juures on lõik **Lahendus**.

## Leiud

### D19-01 · P2 · `mutate_config` ignoreerib `save_config_with_git`-i tagastusväärtust

[`save_config_with_git`](../../server/git_ops.py#L803-L824) ei viska commiti või kirjutuse vea korral erandit, vaid tagastab `{"success": False, "error": ...}`. [`mutate_config`](../../server/git_ops.py#L848-L882) kutsub `save_config_with_git(...)` ja viskab tagastusväärtuse ära.

See mõjutab kõiki `mutate_config`-i kutsujaid: [collections.py](../../server/routers/collections.py), [places_ops.py](../../server/prosopography/places_ops.py) ja [registries.py](../../server/prosopography/registries.py). Kõik nad saavad eduvastuse ka siis, kui Git commit ebaõnnestus. Eriti tähelepanuväärne on `admin_delete_collection` ([collections.py](../../server/routers/collections.py#L465-L475)): kui `collections.json`-i salvestus pärast `bulk_update_works` ebaõnnestub, koristatakse kasutajate õigused ja kliendile tagastatakse `{"status": "success"}`.

**Soovitus:** kontrollida `save_config_with_git`-i tagastusväärtust ning eristada ketta kirjutusviga (katkestus/viga) Giti commiti veast (nt hoiatus nagu mujal redaktoris).

**Lahendus (✅ PR #938):** leid oli kirjeldatust kitsam.
- *Kettale kirjutamise viga ei olnud vaikne.* `save_config_with_git` püüab kinni ainult `save_with_git`-i vea ja kirjutab siis faili `atomic_write_json`-iga ise. Kui see kirjutus kukub, lendab erind edasi. `admin_delete_collection` ei saa sel juhul eduvastust anda ega kasutajate õigusi koristada, nii et ülal kirjeldatud stsenaarium ei kehti.
- *Vaikne oli ainult git commiti tõrge.* Fail on siis juba kettal, mistõttu eduvastus ja õiguste koristus on õiged. Puudu oli ainult hoiatus kasutajale.
- *Parandus:* kui commit kukub, märgib `mutate_config` selle päringu kontekstis ([config_commit_report.py](../../server/config_commit_report.py)). Puhas ASGI vahevara lisab siis vastusele päise `X-Vutt-Git-Committed: false`, mis on CORS-is lubatud (`expose_headers`). Klient vaatab päist [`apiClient`](../../src/services/apiClient.ts)-is (`setGitCommitFailedHandler`) ja [`FeedbackProvider`](../../src/contexts/FeedbackContext.tsx) näitab olemasolevat hoiatust `common:error.gitCommitFailed`.
- *Miks päis, mitte tagastusväärtus:* ~10 kutsujat kolmes moodulis tagastavad eri kujuga vastuseid. Päise kaudu saavad hoiatuse korraga kogud, arhiivid, kohad, päritolugrupid ja registrid, ka koha automaatne lisamine ja agendi ettepaneku kinnitus.
- *Piirang:* väljaspool päringut (taustalõim, BackgroundTasks pärast vastust) jääb tõrge ainult logisse.
- Otsus on kirjas [ADR 0040](../decisions/0040-jalgitav-fail-on-autoriteetne-fail.md) täienduses 2026-12-19.
- *Testid:* uus [test_config_commit_report.py](../../tests/test_config_commit_report.py) (8 testi). Need kontrollivad sync- ja async-route'i (`run_in_threadpool`), et fail jääb tõrke korral alles, et eduka ja muutusteta salvestuse vastusel päist pole, et märge ei lekki järgmisse päringusse ning et vahevara ja CORS-päis on päris rakenduses olemas. Lisaks kaks testi `apiClient.test.ts`-is.

### D19-02 · P2 · Vigane `items` tüüp `metadata-proposals/decide` otspunktis võib anda 500

[`metadata_proposals_decide`](../../server/routers/work_metadata_proposals.py#L99-L106) teeb:

```python
picks = [(i.get("proposal_id"), i.get("index")) if isinstance(i, dict) else None
         for i in (body or {}).get("items") or []]
```

Kui klient saadab mitte-itereeritava väärtuse (nt `{"items": 123}`), tekib `TypeError: 'int' object is not iterable` (HTTP 500) oodatud 400 `invalid_decision` asemel.

**Soovitus:** kontrollida `isinstance(body, dict)` ja `isinstance(items, list)` enne list comprehensionit.

**Lahendus (✅ PR #938):** kinnitatud ja parandatud. Kui `items` ei ole loend, antakse see muutmata edasi `_parse_picks`-ile ja vastus on 400 `invalid_decision`. `isinstance(body, dict)` kontrolli pole vaja, sest `body: dict = Body(...)` laseb FastAPI-l mitte-objekti juba 422-ga tagasi lükata. Test `test_vigane_items_on_400_mitte_500` katab juhud `123`, `"abc"`, objekt, `null` ja `[]`. Ilma paranduseta kukkus neist läbi ainult `123`: string ja objekt on Pythonis itereeritavad ning jõudsid ka varem 400-ni.

### D19-03 · P2 · `work_metadata_proposals.decide()` hoiab SQLite ühendust lahti üle `_apply()`

[`decide()`](../../server/work_metadata_proposals.py#L507-L548) käivitab `_apply()` (mis teeb `bulk_update_works`, failikirjutuse ja Giti commiti) `with _db() as db:` ploki sees. Kui `_apply()` õnnestub, aga järgnev `UPDATE proposal SET payload=?` ebaõnnestub (nt `database is locked`), on `_metadata.json` juba uuendatud, kuid read jäävad olekusse `pending` (järgmisel katsel näitavad `stale`).

**Soovitus:** lugeda ettepanekud lühikeses ühenduses, seejärel käivitada `_apply()` ja uuendada `payload` eraldi lühikeses tehingus (või lisada selge taastekäitumise märkus).

**Lahendus (☑️ vaadatud, muutmata):** soovitatud ümberkorraldus akent ei sulgeks.
- Pythoni `sqlite3` ei alusta SELECT-iga tehingut ega hoia lukku, seega `_apply()` ajal pole midagi lukus. Tehing algab alles `UPDATE`-iga.
- Kahe lühikese ühenduse peale jagamine jätaks sama akna alles: metaandmed on kirjutatud, aga ettepaneku `payload` mitte. Kahe hoidla (`_metadata.json` + git ja SQLite) kirjutust ei saa ühte tehingusse panna.
- Tõrke tagajärg on kahjutu. Metaandmed on commititud ja rida näitab järgmisel lugemisel `stale` (`seen` ≠ live), nii et uut kirjutust see ei põhjusta. Tõenäosus on väike: `_DECIDE_LOCK` serialiseerib otsused ja `busy_timeout` on 5 s.
- Sama muster on `work_part_proposals.decide_many`-s. Arvestame seda teadaoleva väikese riskina.

### D19-04 · P3 · `_config_lock` laisk initsialiseerimine ilma lukuta

[`_config_lock`](../../server/git_ops.py#L836-L845) loob `_config_locks = KeyedLocks(factory=threading.RLock)` esimesel kutsel ilma lukuta. Praktikas CPythonis haruldane, kuid selle võib luua otse mooduli laadimisel.

**Lahendus (✅ PR #938):** `_config_locks = KeyedLocks(factory=threading.RLock)` luuakse nüüd mooduli laadimisel ja `KeyedLocks` imporditakse mooduli päises. Impordiahelat see ei tekita, sest `keyed_locks` impordib ainult `threading`-u ja `weakref`-i.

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

## Kontrollid enne parandusi (`dd692eda`)

- `.venv/bin/python -m pytest -q`: **5065 passed, 8 deselected, 2 warnings** (4m00s).
  - Hoiatused: Starlette'i `BlockingPortal` deprecation ja lühike HMAC-võti testis `tests/test_mcp_read_work_sets.py::test_bearer_token_ei_asenda_votit`.
  - Väljundis esinesid 5 `LABELS: Pärin ... Q-koodi Wikidatast` rida (ei kontrollinud, kas need olid mockitud või tegid päris võrgupäringu).
- `npm test`: **317 testifaili, 2682 testi läbis**.
- `npm run typecheck`: **0 viga**.
- `npm run lint:ci`: **0 viga, 40 hoiatust** (paranes 41 → 40).

## Kontrollid pärast parandusi (PR #938)

- `.venv/bin/pytest tests/`: **4699 passed, 1 failed**. Ainus tõrge oli `test_python39_compat`, mis keelas uues failis `list | None` annotatsiooni. See parandati `Optional`-iga; parandatud test ja uued testid läbivad. GitHubi CI „Backend pytest" läbis.
  - Valvur ise on aegunud: tootmine, CI ja hosti venv on Python 3.12 (#387). Selle eemaldamine on eraldi küsimus.
- `npm test`: **317 testifaili, 2684 testi läbis**.
  - Vahepeal kukkus `translationKeysResolve.test.ts`. `FeedbackContext.tsx` impordib nüüd `useTranslation`-it ja valvur pidas dokumentatsioonikommentaari `t('…')` päris kutseks. Kommentaar parandati.
- `npm run typecheck`: **0 viga**.
- `npm run lint:ci`: **0 viga, 40 hoiatust** (muutuseta).
- GitHubi CI: „Backend pytest" ja „Frontend typecheck/test/build" läbisid.

## Deploy 19.12.2026

- **Backend:** `./scripts/server_update.sh --no-cache`. `vutt-backend` on `healthy` ja esimeste minutite logis pole vigu ega traceback'e.
- **Frontend:** `npm run build` ja `rsync --delete` `dist/`-i (koos `.br`/`.gz`). https://vutt.utlib.ut.ee/ vastab 200.
- Päise `X-Vutt-Git-Committed` teekonda tootmises ei proovitud, sest selleks peaks git commit päriselt ebaõnnestuma. Seda katavad testid.
