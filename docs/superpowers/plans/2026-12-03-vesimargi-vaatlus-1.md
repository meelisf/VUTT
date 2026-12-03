# Vesimärgi vaatlus, etapp 3 1. samm — teostusplaan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eksemplari juures on vesimärgi/paberi vaatlused (`observations.json`), eksemplari lehel vahekaart „Paber" neid lugemiseks, ja paber.ut.ee kindlad vasted imporditakse korduskindlalt olemasolevatesse eksemplaridesse; kuivkäivitus annab doktorandile jagatava tabeli.

**Architecture:** Server: uus moodul `server/exemplar_observations.py` (`exemplar_images.py` eeskujul — `exemplar_locks`, `save_with_git(rollback_on_error=True)`, revision), lugemis- ja impordiotspunkt `server/routers/exemplar_images.py`-s (sama `_readable`/`_writable`), vaatluste arv `_exemplars_view`-s. Frontend: `ExemplarMaterial` vahekaardid „Pildid | Paber" (otsustusloogika puhtas moodulis), vaatluse kaart. Import: puhas loogika `scripts/paber_import.py` (kaardistus, sobitusreegel, tabelid) + õhuke CLI; kirjutab ainult impordiotspunkti kaudu.

**Tech Stack:** FastAPI (Python 3.12), pytest; React 19 + TypeScript, vitest (+ jsdom); i18next.

**Spec:** `docs/superpowers/specs/2026-12-03-vesimargi-vaatlus-design.md`

## Global Constraints

- Koodikommentaarid eesti keeles. Väljanimed ingliskeelsed; ainult eestikeelne sisu (paljas võti = et), hilisem `*_en` kõrvale (kaardi väljade kuvamine ühe abifunktsiooni kaudu).
- Fotosid, vormi, leheviiteid (`pages`), kõrvutuse paneeli, Meili/MCP-d, IPH puud selles sammus EI tehta.
- Vaatluse `kind`: `watermark` | `unmarked`; `unmarked` korral `iph`, `description`, `text`, `placement` keelatud. Tühi vaatlus (peale `kind`-i ühtki sisulist välja) → 400. `locus` valikuline.
- Tühi väärtus = võtit pole; `-` ja `?` säilivad täpselt. `at` = `YYYY-MM-DD`.
- Allika identiteet = (`source.kind`, `source.db_id`); `source.kind` ainult `paber`; `db_id` täisarv; `url` ainult `http(s)://`.
- Import korduskindel: olemasolevat vaatlust EI muudeta; kõik skipped → revision ja commit muutumata; `save_with_git(..., rollback_on_error=True)`, `added` alles pärast edukat commiti.
- Import ainult olemasolevatesse eksemplaridesse; automaatne vaste ainult: `klass = kindel` + paberikirjel hoidja JA kohaviit + täpselt üks VUTT-i eksemplar + vastuoludeta (sobitusrea märkus või erinev Jaansoni nr → „Kahtlane").
- Õigused: lugemine `can_read_work` (+ eksemplari olemasolu → 404), import admin + `can_write_work`. Sync `def` route'id; EI `server/cache.py`-sse.
- `observations.json` on gitis hoitav fail (eksemplari kustutus eemaldab gitist, prügikasti ei viida).
- i18n et + en korraga; uus ikoonimõiste `icons.ts` + ADR 0086 tabel + valvuri `VOCABULARY`.
- Tootmisse kirjutav import (`--kirjuta`) ainult kasutaja loal. Mälu: väravad järjest.

## Review Focus

1. **Paberikirje vesimärgiga, mille kõik väljad on ainult kohatäited („-", „?")** — ootus: vaatlus imporditakse (sisuline väli olemas), väärtused säilivad. → Task 1 test.
2. **Sama eksemplari kordusimport pärast seda, kui keegi on vaatlusi käsitsi muutnud** (2. sammus võimalik, faili kaudu juba nüüd) — ootus: muudetud vaatlust ei puudutata. → Task 1 test (muudetud `description` jääb).
3. **Lugeja avab jagatud lingi `?tab=paper` eksemplarile, mille vaatlused on vahepeal kustutatud** — ootus: pildivaade, param kaob. → Task 4 test.
4. **Paber.ut.ee kohaviit, mis erineb VUTT-ist ainult tühiku/punktiga või konvoluudi sufiksiga** — ootus: vaste leitakse (`R Bergm.357(8)` ↔ `R Bergm. 357(8)`, `I 6689 (konv)` ↔ `I 6689`). → Task 6 test.
5. **Teose kustutus ja taastamine eksemplaril, millel on vaatlused ja pildid** — ootus: mõlemad failid tagasi, vaatlused alles. → Task 3 test.

---

### Task 1: Server — vaatluste moodul

**Files:**
- Create: `server/exemplar_observations.py`
- Test: `tests/test_exemplar_observations.py` (fixture `exemplar_work` juurikonftestist)

**Interfaces:**
- Consumes: `exemplar_images.exemplar_dir`, `exemplar_locks`, `require_exemplar`, `ID_RE`, `ExemplarImagesError`; `git_ops.save_with_git(..., rollback_on_error=True)`; `utils.generate_nanoid`.
- Produces:
  ```python
  OBS_NAME = "observations.json"
  KINDS = ("watermark", "unmarked")
  PAPER_KEYS = ("type", "quality", "mould", "edge", "sheet_size", "chain_lines", "laid_lines", "characterization")
  WATERMARK_KEYS = ("iph", "description", "text", "placement")
  class ObservationsError(ValueError):  # status: int
  def observations_path(work_dir: str, eid: str) -> str
  def read_observations(work_dir: str, eid: str) -> dict            # {"revision": int, "observations": list}
  def clean_observation(raw: dict) -> dict                          # valideeritud, võtmejärjekord, tühjad ära; source/added_by/at EI sisaldu
  def clean_source(raw: dict) -> dict                               # {"kind","ref","db_id","url"}
  def import_observations(work_dir: str, eid: str, items: list, username: str) -> dict
      # {"added": [id…], "skipped": [db_id…], "revision": int, "git_committed": bool}
  def observation_counts(work_dir: str, exemplar_ids) -> dict       # {eid: n}, ainult n > 0
  ```
- Võtmejärjekord vaatlusel: `id, kind, locus, iph, description, text, placement, paper, comment, source, added_by, at`. `iph` = `[{code, label}]`, `code` regex `^[A-Z](\.[0-9]+)*$`. Pikkused: `description`/`comment` 4000, muud 500.

- [ ] **Step 1: Kirjuta testid:**
  - `test_clean_watermark_sailitab_valjad` — kõik väljad + `paper` → sama sisu, tühjad võtmed ära; `"text": "?"` ja `"-"` säilivad.
  - `test_unmarked_keelab_vesimargi_valjad` — `kind: unmarked` + `description` → `ObservationsError` 400.
  - `test_tuhi_vaatlus_400` — `{"kind": "watermark"}` → 400; `{"kind": "unmarked", "paper": {"quality": "hea"}}` → ok; `{"kind": "watermark", "text": "?"}` → ok (Review Focus 1).
  - `test_pages_lukatakse_tagasi` — `pages` võti → 400.
  - `test_vigane_iph_kood` — `{"code": "a1"}` → 400.
  - `test_source_valideerimine` — `db_id: "83"` → 400; `url: "javascript:x"` → 400; `kind: "muu"` → 400.
  - `test_import_lisab_ja_commitib` — 2 kirjet → `added` 2 id-d, `revision == 1`, fail commititud (`uncommitted_paths == []`), `at` kujul `YYYY-MM-DD`, `added_by == "meelisf"`.
  - `test_kordusimport_ei_muuda` — esimene import; failis vaatluse `description` käsitsi muudetud (otsekirjutus + commit); teine import samade kirjetega → `added == []`, `skipped == [83, 84]`, revision ja commit'ide arv muutumata, muudetud `description` alles (Review Focus 2).
  - `test_osaline_kordus_lisab_uue_lõppu` — teises impordis üks uus `db_id` → lisatakse lõppu.
  - `test_duplikaat_paringus_400` ja `test_tuhi_items_400` — midagi ei kirjutata.
  - `test_commit_torge_taastab_ja_kordus_lisab` — monkeypatch `git_ops.save_with_git` esimesel kutsel tõrkega (rollback teostab päris funktsioon: kasuta monkeypatchi, mis tekitab commiti vea, nt `subprocess`-i viskega nagu olemasolevad `rollback_on_error` testid `tests/test_git_ops*.py`) → viga, fail kettal muutmata; teine katse → `added` 1.
  - `test_puuduv_eksemplar_404`.
  - `test_observation_counts_ainult_positiivsed`.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_exemplar_observations.py -q` → FAIL (moodul puudub).
- [ ] **Step 3:** Teosta. Kirjutus `exemplar_locks` all: `require_exemplar` → loe → filtreeri olemasolevad allika identiteedid → ühtki uut pole ⇒ tagasta ilma kirjutamata → muidu `revision + 1`, `save_with_git(path, json, username, message=f"Eksemplar: vaatlused +{n} [{eid}]", rollback_on_error=True)`; tõrge (`success is False`) ⇒ `ObservationsError(…, 500)`.
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): vesimärgi vaatluste hoidla ja import (#696)`.

---

### Task 2: Server — otspunktid ja arv eksemplarivaates

**Files:**
- Modify: `server/routers/exemplar_images.py` (kaks route'i)
- Modify: `server/routers/work_exemplars.py` (`_exemplars_view` → `"observations"`)
- Test: `tests/test_exemplar_observations_api.py` (fixture'id nagu `tests/test_exemplar_images_api.py`)

**Interfaces:**
- Consumes: Task 1 (`read_observations`, `import_observations`, `observation_counts`, `ObservationsError`).
- Produces:
  - `GET /works/{work_id}/exemplars/{eid}/observations` → `{revision, observations}`; `_readable` (403 / 404).
  - `POST /works/{work_id}/exemplars/{eid}/observations/import`, keha `{"items": [...]}` → Task 1 tulemus; `require_role("admin")` + `_writable` + eksemplari olemasolu (404). `ObservationsError` → `HTTPException(e.status, str(e))`.
  - `GET /works/{id}/exemplars` vastuses `"observations": {eid: n}` (ainult `n > 0`).

- [ ] **Step 1: Kirjuta testid:** lugeja saab 200; privaatne teos väljalogitule 403; puuduv eksemplar 404; import adminile 200 ja `added`; import toimetajale (mitte admin) 403; vigane kirje 400; `/exemplars` vastuses `observations == {"a1b2c3": 2}` ja vaatlusteta eksemplari võtit pole.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_exemplar_observations_api.py -q` → FAIL.
- [ ] **Step 3:** Teosta (sync `def`).
- [ ] **Step 4:** Sama käsk + `.venv/bin/pytest tests/test_exemplar_images_api.py tests/test_work_exemplars_api_pages.py -q` → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): vaatluste lugemise ja impordi otspunktid (#696)`.

---

### Task 3: Server — kustutus ja taastamine

**Files:**
- Modify: `server/exemplar_images.py` (`_non_git_files`, `remove_exemplar_images_locked`; `restore_exemplar_files` kontroll, et ainult vaatlustega eksemplar ei jää vahele)
- Test: `tests/test_exemplar_observations_lifecycle.py` (eeskuju `tests/test_exemplar_images_lifecycle.py`)

**Interfaces:**
- Consumes: Task 1 `OBS_NAME`.
- Produces: `_non_git_files` jätab välja nii `images.json` kui `observations.json`; `remove_exemplar_images_locked` eemaldab gitist mõlemad (olemasolu korral), ka siis kui pildikausta failid puuduvad.

- [ ] **Step 1: Kirjuta testid:** `test_eksemplari_kustutus_eemaldab_vaatlused_gitist` (ainult vaatlused, pilte pole → fail kadunud kettalt JA gitist, prügikastis seda pole); `test_eksemplari_kustutus_piltide_ja_vaatlustega`; `test_teose_kustutus_ja_taastamine_sailitab_vaatlused` (pildid + vaatlused, Review Focus 5) ja sama ainult vaatlustega eksemplaril.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_exemplar_observations_lifecycle.py -q` → FAIL.
- [ ] **Step 3:** Teosta. `remove_exemplar_images_locked` praegu `return`-ib, kui kaust puudub — vaatlustega kaust on olemas, seega piisab mõlema faili eemaldamisest gitist (üks `delete_file_from_git` kutse faili kohta) ja tühjade kaustade koristusest.
- [ ] **Step 4:** Sama käsk + `.venv/bin/pytest tests/ -k "exemplar" -q` → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): vaatluste fail eksemplari ja teose kustutusel (#696)`.

---

### Task 4: Frontend — andmekiht ja vahekaardi otsus

**Files:**
- Create: `src/services/exemplarObservationsService.ts`
- Create: `src/components/exemplars/materialTabs.ts`
- Modify: `src/services/workApi.ts` (`WorkExemplarsResponse.observations?: Record<string, number>`)
- Test: `src/services/__tests__/exemplarObservationsService.test.ts`, `src/components/exemplars/__tests__/materialTabs.test.ts`

**Interfaces:**
- Produces:
  ```ts
  type ObservationKind = 'watermark' | 'unmarked';
  interface IphClass { code: string; label?: string }
  interface ObservationPaper { type?: string; quality?: string; mould?: string; edge?: string;
    sheet_size?: string; chain_lines?: string; laid_lines?: string; characterization?: string }
  interface Observation { id: string; kind: ObservationKind; locus?: string; iph?: IphClass[];
    description?: string; text?: string; placement?: string; paper?: ObservationPaper; comment?: string;
    source?: { kind: 'paber'; ref?: string; db_id: number; url?: string }; added_by?: string; at?: string }
  interface ObservationsFile { revision: number; observations: Observation[] }
  function fetchObservations(workId: string, eid: string, token: string | null): Promise<ObservationsFile>

  type MaterialTab = 'images' | 'paper';
  interface TabInput { tabParam: string | null; isExemplar: boolean; canEdit: boolean;
    materialCount: number;   // aluse eksemplaril lehed + pildid, muidu pildid
    observationCount: number }
  interface TabDecision { tabs: MaterialTab[]; active: MaterialTab; dropParam: boolean }
  function decideMaterialTabs(i: TabInput): TabDecision
  ```
- Reeglid (spekk „Lugemisvaade"): `paper` vahekaart olemas ⇔ `isExemplar && (canEdit || observationCount > 0)`; `images` olemas ⇔ `canEdit || materialCount > 0 || !paperOlemas`; `active` = `tabParam === 'paper' && paper olemas` → `paper`; muidu `materialCount === 0 && paper olemas && observationCount > 0` → `paper`; muidu `images`. `dropParam = tabParam === 'paper' && !paper olemas`.

- [ ] **Step 1: Kirjuta testid** (`materialTabs.test.ts`): lugeja, 0 materjali, 2 vaatlust, param puudub → `{tabs: ['paper'], active: 'paper', dropParam: false}`; lugeja, materjal 16, 0 vaatlust, `tabParam: 'paper'` → `{tabs: ['images'], active: 'images', dropParam: true}` (Review Focus 3); toimetaja, 0/0 → `tabs: ['images','paper']`, `active: 'images'`; `isExemplar: false`, `tabParam: 'paper'` → `dropParam: true`, `tabs: ['images']`; lugeja 5 materjali + 3 vaatlust, param puudub → `active: 'images'`, `tabs: ['images','paper']`. Teenus: `fetchObservations('w1','e1','t')` → GET `/works/w1/exemplars/e1/observations`.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/materialTabs.test.ts src/services/__tests__/exemplarObservationsService.test.ts` → FAIL.
- [ ] **Step 3:** Teosta.
- [ ] **Step 4:** Sama käsk → PASS; `npm run typecheck` → 0.
- [ ] **Step 5:** Commit `feat(eksemplar): vaatluste andmekiht ja vahekaardi otsus (#696)`.

---

### Task 5: Frontend — vahekaart „Paber" ja vaatluse kaart

**Files:**
- Create: `src/components/exemplars/ObservationCard.tsx`, `src/components/exemplars/observationFields.ts`
- Modify: `src/components/exemplars/ExemplarMaterial.tsx`, `src/pages/ExemplarPage.tsx`
- Modify: `src/components/icons.ts` (`Stamp as WatermarkIcon` — „vesimärk / paber"), `docs/decisions/0086-ikoonisonastik.md` (tabeli rida), `src/utils/__tests__/iconVocabularyGuard.test.ts` (`VOCABULARY` += `'Stamp'`)
- Modify: `src/locales/{et,en}/workspace.json` (`exemplarPaper.*`)
- Test: `src/components/exemplars/__tests__/ObservationCard.test.tsx`, `src/components/exemplars/__tests__/ExemplarMaterial.test.tsx`, `src/pages/__tests__/ExemplarPage.test.tsx`

**Interfaces:**
- Consumes: Task 4 (`Observation`, `fetchObservations`, `decideMaterialTabs`).
- Produces:
  ```ts
  // observationFields.ts — ainus koht, mis teab, millist välja ja keelt kuvada (hilisem *_en tuleb siia)
  function observationText(o: Observation, field: 'locus'|'description'|'text'|'placement'|'comment', lang: string): string | undefined
  function paperSummary(p: ObservationPaper | undefined, t: TFunction): string   // „veržee, hea, kahekordne sõel, …"; tühi → ''
  const ObservationCard: React.FC<{ observation: Observation; index: number }>
  ```
- `ExemplarMaterial` uued propid: `observationCount: number`, `tabParam: string | null`, `onTab: (tab: MaterialTab | null) => void`; renderdab vahekaardid `decideMaterialTabs`-i järgi; paberivahekaart laeb `fetchObservations` (laisalt, esimesel avamisel; viga → teade „exemplarPaper.loadError"); null-kaitse: `!hasPages && !hasImages && !(canEdit && isExemplar) && observationCount === 0` → null.
- `ExemplarPage`: `tabParam = searchParams.get('tab')`; `onTab` kirjutab/eemaldab `tab` param (`replace`); `dropParam` → eemaldab param effectis; `observationCount = data.observations?.[selected] ?? 0`; `materialCount` = `materialParts` lehed + pildid.
- Kaart: järjekorranumber (`source.ref` olemasolul, nt „7/1", muidu `index + 1`), liigi silt (`exemplarPaper.kind.watermark` / `.unmarked`; `unmarked` katkendjoonega raam), `locus`, IPH sildid (`code label`), kirjeldus, „Tekst:", „Paigutus:", kommentaar (kollane taust), paberirida kokkupandav (`▸ Paber: …`, klõps avab väljad siltidega), allikalink `paber.ut.ee {ref} ↗` (`source.url`, `rel="noopener noreferrer"`).
- i18n (et / en): `exemplarPaper.tabImages` „Pildid ({{count}})" / „Images ({{count}})"; `tabPaper` „Paber ({{count}})" / „Paper ({{count}})"; `empty` „Vaatlusi pole" / „No observations"; `loadError` „Vaatluste laadimine ebaõnnestus" / „Could not load observations"; `kind.watermark` „vesimärk" / „watermark"; `kind.unmarked` „vesimärgita paber" / „unmarked paper"; `locus` „Asukoht" / „Location"; `text` „Tekst" / „Text"; `placement` „Paigutus" / „Placement"; `comment` „Kommentaar" / „Comment"; `paper` „Paber" / „Paper"; `source` „paber.ut.ee {{ref}}" / „paber.ut.ee {{ref}}"; `paperField.type` „Paberi tüüp" / „Paper type"; `.quality` „Kvaliteet" / „Quality"; `.mould` „Paberisõel" / „Mould"; `.edge` „Äär" / „Edge"; `.sheet_size` „Poogna suurus" / „Sheet size"; `.chain_lines` „Aheljooned" / „Chain lines"; `.laid_lines` „Ribijooned" / „Laid lines"; `.characterization` „Iseloomustus" / „Characterization"; `mouldSuffix` „sõel" / „mould".

- [ ] **Step 1: Kirjuta testid:**
  - `ObservationCard.test.tsx`: vesimärk 7/1 → tekstid „7/1", „A Inimene…", kirjeldus, „Tekst: ?"; paberirida algul kokku, klõps → `paperField.quality` nähtav; `unmarked` → IPH-d ja kirjeldust pole, `data-kind="unmarked"`; allikalink `href === source.url`.
  - `ExemplarMaterial.test.tsx`: lugeja, 0 pilti, `observationCount: 2` → kaart renderdub (mitte null), aktiivne „Paber", „Pildid" vahekaarti pole; toimetaja, 6 pilti → mõlemad vahekaardid, klõps „Paber" kutsub `onTab('paper')` ja laeb vaatlused (mock).
  - `ExemplarPage.test.tsx`: `/work/w1/exemplar/b2?tab=paper`, `data.observations` puudub, lugeja → URL-ist `tab` eemaldatud; aluse eksemplar 25 lehe ja 0 pildiga → silt `exemplarPaper.tabImages:{"count":25}`.
- [ ] **Step 2:** `npx vitest run src/components/exemplars src/pages/__tests__/ExemplarPage.test.tsx` → uued FAIL.
- [ ] **Step 3:** Teosta + ikoon + ADR 0086 rida + valvur + i18n.
- [ ] **Step 4:** `npx vitest run src/components/exemplars src/pages src/locales src/utils` → PASS; `npm run typecheck` → 0.
- [ ] **Step 5:** Käsitsi (tunnel + dev): pärast Task 7 kuivkäivitust pole vaatlusi tootmises — kontrolli ainult toimetaja vaadet tühja „Paber (0)" vahekaardiga `m5hafb`-l; täisvaade pärast importi (Task 8).
- [ ] **Step 6:** Commit `feat(eksemplar): vahekaart „Paber" ja vaatluse kaart (#696)`.

---

### Task 6: Import — puhas loogika

**Files:**
- Create: `scripts/paber_import.py` (puhtad funktsioonid; CLI Task 7)
- Test: `tests/test_paber_import.py` (`from scripts import paber_import as pi`)

**Interfaces:**
- Produces:
  ```python
  LABEL_MAP: dict[str, str]          # 14 silti → võti; paberiväljad "paper.<võti>"
  HOLDER_MAP: dict[str, str]         # paber „Asukoht" → VUTT arhiivi võti (6 hoidjat, sh Tallinna Linnaarhiiv)
  class UnknownLabel(ValueError)
  def parse_iph(raw: str) -> list[dict]                       # "A Inimene; mees\nW Üksikud tähed" → [{"code":"A","label":"Inimene; mees"}, …]
  def observation_from_watermark(wm: dict, paber_id: int) -> dict   # impordikirje koos source-iga; tundmatu silt → UnknownLabel
  def normalize_shelfmark(s: str) -> str                      # casefold, tühikud ja . , ; ära, sufiks "(konv)"/"(konvoluut)" ära
  def jaanson_numbers(exemplars: list) -> set[str]            # VUTT eksemplaride source.kind == "jaanson" ref-ide numbrid
  Match = dict  # {"status": "valmis"|"eksemplar_puudub"|"kahtlane", "eid": str|None, "reason": str|None}
  def match_exemplar(paber_rec: dict, sobitus_row: dict, vutt: dict) -> Match   # vutt = GET /works/{id}/exemplars vastus
  def build_tables(results: list[dict]) -> dict[str, list[dict]]  # {"valmis","eksemplar_puudub","teosevastet_ei_leitud","kahtlane"}
  ```
- `match_exemplar` reegel (spekk Import p 1): `kahtlane` põhjusega `"hoidja/kohaviit puudub"` | `"märkus: <sobitusrea markus>"` | `"Jaanson <p> ≠ <vutt>"` | `"mitu eksemplari"` | `"kohaviit sarnane: <vutt shelfmark>"`; `eksemplar_puudub` kui ühtki hoidja+kohaviida vastet pole (ja vastuolusid pole); `valmis` täpselt ühe vastega. Jaansoni kontroll: paberikirjel Jaansoni nr olemas JA teose eksemplaridel on vähemalt üks Jaansoni viide JA ükski ei võrdu → kahtlane.
- Tabeliread: `eksemplar_puudub` — `work_id`, VUTT link, paber id + link, hoidja, kohaviit, vesimärke, formaat, seisund, tüpograafia, leidumus, `tehtud` (tühi); sorteeritud: vesimärgiga enne (vesimärkide arv kahanevalt), siis vesimärgita (`vesimargita: jah`). `teosevastet_ei_leitud` — `vasteta` read: pealkiri, aasta, hoidja, kohaviit, Jaanson, DSpace, vesimärke, `tehtud`; vesimärgiga enne.

- [ ] **Step 1: Kirjuta testid** (päris andmekujud `eksemplarid.json`-ist inline'ina):
  - `test_parse_iph_mitu_rida`; `test_observation_7_1_koik_valjad` (eksemplar 7 vesimärk 7/1 → `locus "a2, a3"`, 3 IPH-d, `paper.laid_lines "10-11"`, `source == {"kind":"paber","ref":"7/1","db_id":83,"url":"https://paber.ut.ee/ET/vesimargid/eksemplar/7"}`); `test_numbrita_vesimark_ref_db` (nr puudub → `ref == "db:<id>"`); `test_kohatäited_sailivad` (`"Tekst vesimärgil": "?"` → `text == "?"`); `test_tundmatu_silt_viskab`; `test_ingliskeelset_plokki_ei_loeta`.
  - `normalize_shelfmark`: `"R Bergm.357(8)"` == `"R Bergm. 357(8)"`; `"I 6689 (konv)"` == `"I 6689 (konvoluut)"` == `"I 6689"` (Review Focus 4).
  - `match_exemplar`: üks vaste → `valmis`; kirje 486 kuju (`kohaviit` kattub, `markus: "pealkiri erineb (skoor 0.02)"`) → `kahtlane`, põhjus algab `"märkus"`; Jaanson 1314 vs eksemplari `source {"kind":"jaanson","ref":"Jaanson 1316"}` → `kahtlane`; tühi kohaviit → `kahtlane` `"hoidja/kohaviit puudub"`; kaks sama kohaviidaga eksemplari → `kahtlane` `"mitu eksemplari"`; vastet pole → `eksemplar_puudub`.
  - `build_tables`: vesimärgiga read enne vesimärgita ridu; `vasteta` → `teosevastet_ei_leitud`.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_paber_import.py -q` → FAIL.
- [ ] **Step 3:** Teosta.
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** Commit `feat(scripts): paber.ut.ee impordi kaardistus ja sobitusreegel (#696)`.

---

### Task 7: Import — CLI ja kuivkäivitus

**Files:**
- Modify: `scripts/paber_import.py` (`main()`)
- Test: `tests/test_paber_import.py` (CLI kuivkäivitus mockitud HTTP-ga)

**Interfaces:**
- Consumes: Task 6 kõik; Task 2 otspunktid.
- Produces: `python3 -m scripts.paber_import --andmed ~/kood/paber-arhiiv/andmed --valjund <kaust> [--api https://vutt.utlib.ut.ee/api/files] [--kirjuta --token-env VUTT_ADMIN_TOKEN]`. Kuivkäivitus (vaikimisi): loeb `eksemplarid.json` + `sobitus.csv`, iga `kindel` rea teose `GET /works/{id}/exemplars` (avalik; paus 0,2 s), kirjutab `<kaust>/{valmis,eksemplar_puudub,teosevastet_ei_leitud,kahtlane}.csv` + `kokkuvote.md` (arvud klassi kaupa). `--kirjuta`: ainult `valmis` read, üks POST eksemplari kohta, prindib `added/skipped`; ilma tokenita keeldub. Token ainult keskkonnamuutujast (mitte argumendist, mitte logisse).

- [ ] **Step 1: Kirjuta test** `test_kuivkaivitus_kirjutab_tabelid` — mockitud `fetch_exemplars` (funktsioon parameetrina või monkeypatch) → 4 CSV-d olemas, `kokkuvote.md` sisaldab arve; POST-i ei kutsuta.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_paber_import.py -q` → uus FAIL.
- [ ] **Step 3:** Teosta (`urllib.request`; sõltuvusi ei lisata).
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** **Päris kuivkäivitus** (loeb ainult avalikku API-t): `python3 -m scripts.paber_import --andmed ~/kood/paber-arhiiv/andmed --valjund <scratchpad>/paber-import-<kuupäev>`; kontrolli `kokkuvote.md` (kirje 486 on „kahtlane").
- [ ] **Step 6:** Commit `feat(scripts): paber.ut.ee impordi CLI ja kuivkäivituse tabelid (#696)`.

---

### Task 8: ADR, dokumendid, väravad, PR

**Files:**
- Create: `docs/decisions/0091-vesimargi-vaatlused.md` (hoidla `observations.json` gitis, `kind`, paberiandmed vaatlusel, allika identiteet ja kordusimpordi reegel „olemasolevat ei muudeta", import ainult olemasolevatesse eksemplaridesse ja karm sobitus, leheviited/fotod/vorm hilisemad sammud); `docs/decisions/README.md` rida
- Modify: `docs/superpowers/specs/2026-10-19-eksemplari-kiht-ja-paber-arutelu.md` (Vastuolu p 1 → fotod eraldi `watermarks/` kogu, suund kokku lepitud; p 3 → paberiandmed vaatlusel, lahendatud; viide uuele spekile)
- Modify: `CLAUDE.md` (Invariandid: üks lõik „Vesimärgi vaatlused (ADR 0091)"; andmeasukohtade tabelis `_exemplars/{eid}/observations.json`)

- [ ] **Step 1:** Kirjuta ADR + dokumendid.
- [ ] **Step 2:** Väravad JÄRJEST: `npm run typecheck` → 0; `npm test` → kõik läbivad (worktree symlingi `HistoricalMapLayer.cleanup` erand kontrolli põhikaustas); `npm run lint:ci` → ≤ 41; `.venv/bin/pytest tests/ -q` → kõik läbivad.
- [ ] **Step 3:** Commit `docs(adr): 0091 vesimärgi vaatlused (#696)`.
- [ ] **Step 4:** Push + PR main'i vastu. **Pärast merge'i ja backendi deploy'd, kasutaja loal:** jagatav tabel kuivkäivituse CSV-dest (Artifact spreadsheet või Google Sheet — kasutaja valib), siis `--kirjuta` „valmis" ridadele ja käsitsi kontroll `m5hafb`-l (kirje 482) vahekaardil „Paber".
