# Rida pildil (reakastid + rea järgimine) — teostusplaan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Admin laseb teose halduses Geminil transkriptsiooniread pildil kastidega joondada, vaatab need lehe kaupa üle, ja töölaual tõstetakse kursori rida pildil esile.

**Architecture:** Kastid elavad teose kaupa failis `data/{slug}/_line_boxes.json` (gitis, oma lukk); kirje aegub lugemisel pildi räsi järgi, nii et lehtede muutmise teid ei puudutata. Tuvastus on `page_ops_jobs` registris liik `line_boxes` (välistab lehetoimingud), Gemini kutse on uus funktsioon olemasolevas kliendis. Töölaud seob redaktori read mudeli ridadega teksti järgi ja joonistab SVG-maski pildi peale.

**Tech Stack:** FastAPI (sync def route'id), Python 3.12, `data/` git (native `git commit --only`), Gemini Interactions API, React 19 + TS, CodeMirror 6, vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-rea-jargimine-design.md` (lugeda koos plaaniga). Katse kood: haru `origin/spike/rea-jargimine` (`git show origin/spike/rea-jargimine:<tee>`).

## Global Constraints

- Koodikommentaarid eesti keeles; UI tekst mõlemasse keelde korraga (`src/locales/et|en`, ADR 0011).
- Blokeeriv I/O `async def` sees keelatud (ADR 0002) — kõik uued route'id on sync `def`.
- Kastid EI tohi elada lehe JSON-is ega muuta `/save`-i; lehetoimingute teid (ADR 0049/0050/0089) ei muudeta.
- Commit ainult `git_ops.commit_add_and_remove` kaudu (mitte GitPythoni `index.commit`).
- Käivitus, hinnang, katkestus, ülevaatus: `require_role("admin")`. Lugemine töölaual: `can_read_work` JA roll ≥ `LINE_FOLLOW_MIN_ROLE = "admin"`.
- Alla admini ei tagastata kirjet, mille `review.state == "bad"`.
- Koordinaadid `[x0,y0,x1,y1]` 0–1, 3 komakohta; Gemini vastus `[ymin,xmin,ymax,xmax]` 0–1000.
- Gemini'le saadetav pilt: pikem külg 1600 px, JPEG q90; räsi ja saadetud pilt SAMAST kettalt loetud puhvrist.
- Hinnangu keskmine lehe kulu: 1 845 sisend- + 1 773 väljundtokenit (partii 1).
- Ikoonid `src/components/icons.ts` kaudu (ADR 0086); täisekraani modaal `z-[1300]`.
- Natiivset `alert`/`confirm` ei kasutata — `useConfirm()` / `useNotify()`.
- Väravad järjest, mitte paralleelselt (13 GB RAM); iteratsioonil ainult muudetud failide testid.

## Review Focus

1. **Pööratud/asendatud pilt pärast tuvastust** — kirje on aegunud: töölaud ei näita vööd, ülevaatus ei luba märkida (409), koondvaade näitab „aegunud". Test Task 2 (`test_aegunud_kui_pilt_muutus`) + Task 5 (`test_review_aegunud_409`).
2. **Serveri restart keset tuvastust** — commitimata `_line_boxes.json` taastatakse käivitusel HEAD-ist; valmis lehed tuvastatakse uuesti. Test Task 2 (`test_recover_uncommitted_taastab_head`).
3. **Leht ilma tekstita / ainult märgenditega** — Gemini't ei kutsuta, kirje `rows: [], complete: true`; hiljem transkribeeritud leht vajab uuesti tuvastust. Test Task 4 (`test_tuhi_leht_ei_kutsu_geminit`, `test_needs_detection_tuhi_leht_sai_teksti`).
4. **Kaks sakki: ülevaatus pärast uut tuvastust** — vana `entry_id` → 409, märge ei lähe nägemata kastidele. Test Task 5 (`test_review_vana_entry_id_409`).
5. **Teise liigi töö katkestus** — `/line-boxes/cancel` ei tohi peatada lehetoiminguid; reatuvastuse lõpp ei tohi tühjendada ootel lehetoimingute plaani. Test Task 5 (`test_cancel_teise_liigi_too_409`) + Task 6 (`jobKind.test.ts`).

---

## Failide kaart

| Fail | Vastutus |
|---|---|
| `server/line_rows.py` (uus) | Ridade reegel Pythonis: `rows_of(text)` |
| `src/components/lineFollow/lineRows.ts` (uus) | Sama reegel TS-is: `editorRows(docTexts)` |
| `tests/fixtures/line_rows_cases.json` (uus) | Ühised juhtumid mõlemale |
| `server/line_boxes.py` (uus) | Hoidla: lukk, lugemine, olek, aegumine, review, commit + taaste |
| `server/ocr_providers/gemini.py` | + `acquire_slot/release_slot` (semafor tõstetud siia), `align_lines`, `parse_alignment` |
| `server/reocr_ops.py` | Kasutab semaforit `gemini.py`-st |
| `server/jobs.py` | + katkestus (`cancel`, `is_cancelled`, olek `cancelled`) |
| `server/line_box_jobs.py` (uus) | Tuvastustöö, hinnang |
| `server/routers/line_boxes.py` (uus) | Kõik endpointid |
| `server/routers/auth.py` | `GET /account` + `line_follow_enabled` |
| `server/config.py` | `LINE_FOLLOW_MIN_ROLE`, `GEMINI_ALIGN_*`, hinnad |
| `server/main.py` | Router + käivitusaegne taaste |
| `src/services/lineBoxApi.ts` (uus) | Kliendi API |
| `src/pages/manage/jobKind.ts`, `src/services/workApi.ts` | Liik `line_boxes` |
| `src/pages/WorkManage.tsx`, `src/pages/manage/PageCard.tsx` | Nupp, edenemine, märk |
| `src/pages/manage/lineBoxes/LineBoxReviewModal.tsx` (uus) | Ülevaatus |
| `src/components/lineFollow/{matchLines,lineFollowStore,useLineBoxes,LineFollowOverlay,focus,imageHash}.ts(x)` (uued) | Töölaua sidumine ja kuvamine |
| `src/components/ImageViewer.tsx`, `src/components/editor/useCodeMirrorLifecycle.ts`, `src/pages/Workspace.tsx` | Ühendus |
| `scripts/archive/rea_joondus/impordi_partii.py` (uus) | Partii 1 import |
| `docs/decisions/0092-reakastid.md` (uus), `CLAUDE.md`, `docs/decisions/README.md` | ADR + invariant |

---

### Task 1: Ridade reegel kahes keeles + ühine fixture

**Files:**
- Create: `server/line_rows.py`, `src/components/lineFollow/lineRows.ts`, `tests/fixtures/line_rows_cases.json`
- Test: `tests/test_line_rows.py`, `src/components/lineFollow/__tests__/lineRows.test.ts`

**Interfaces:**
- Produces: `rows_of(text: str) -> list[dict]` — iga element `{"text": str, "doc_line": int (1-põhine), "kind": "main"|"marg"}`.
- Produces: `editorRows(docTexts: string[]): { texts: string[]; docLine: number[]; marg: boolean[] }` — sama järjestus ja sisu mis `rows_of` (indeks k ↔ k).

Reegel (üks): tekst jagatakse `\n`-ga (`\r` eemaldatakse enne); iga doc-rea kohta kõigepealt põhitekst = rida, millest on `<m>…</m>` plokid välja lõigatud, SIIS märgendid (`<[^>]+>`) maha, tühikud ühte, trim; mittetühi → `main`. Seejärel iga `<m>…</m>` ploki sisu samamoodi puhastatuna, mittetühi → `marg`. (Spike'i `editorRows` kontrollis `main`-i enne märgendite eemaldamist — see on viga, mitte reegel.)

- [ ] **Step 1: Kirjuta fixture** `tests/fixtures/line_rows_cases.json`: list `{"name", "text", "rows": [{"text","doc_line","kind"}]}`. Juhtumid vähemalt: tavaline kaks rida; ainult `<pb/>` rida (→ ridu pole); `a <m>x</m> b <m>y</m>` (→ main „a b", marg „x", marg „y"); `<m><i>z</i></m>` (→ marg „z"); `<m></m>` tühi (→ midagi); `rida1\r\nrida2`; `<f>Fraktur</f> text` (→ „Fraktur text"); tühi rida keskel (doc_line loendab ikka).
- [ ] **Step 2: Kirjuta testid** — `tests/test_line_rows.py::test_fixture_juhtumid` (parametriseeritud üle fixture'i, `rows_of(case["text"]) == case["rows"]`); `lineRows.test.ts` loeb sama faili (`import cases from '../../../../tests/fixtures/line_rows_cases.json'`) ja kontrollib `editorRows(text.replace(/\r/g,'').split('\n'))` vastet `rows`-iga (texts/docLine/marg kujul).
- [ ] **Step 3: Jooksuta, veendu et kukuvad** — `.venv/bin/pytest tests/test_line_rows.py -q`; `npx vitest run src/components/lineFollow/__tests__/lineRows.test.ts` → FAIL (moodulit pole).
- [ ] **Step 4: Teosta** `rows_of` ja `editorRows`.
- [ ] **Step 5: Jooksuta, PASS** (samad käsud).
- [ ] **Step 6: Commit** — `git add server/line_rows.py src/components/lineFollow tests/fixtures/line_rows_cases.json tests/test_line_rows.py && git commit -m "feat(rea-järgimine): ridade reegel Pythonis ja TS-is ühise fixture'iga (#897)"`

---

### Task 2: Hoidla `server/line_boxes.py`

**Files:**
- Create: `server/line_boxes.py`
- Modify: `server/main.py` (lifespan: `recover_uncommitted_all` pärast `replace_recovery.recover_all`)
- Test: `tests/test_line_boxes_store.py` (oma fixture `line_box_work`, mall `tests/conftest.py::exemplar_work` — päris git-repo, 2 lehte `p-001.jpg/.txt`, `p-002.jpg/.txt`)

**Interfaces:**
- Produces:
  - `FILENAME = "_line_boxes.json"`
  - `work_lock(slug: str) -> threading.Lock` (teosepõhine, moodulitasandi dict + meta-lukk)
  - `load(work_dir: str) -> dict` — puuduv/vigane fail → `{"version": 1, "pages": {}}`
  - `image_sha256(data: bytes) -> str`, `text_sha256(text: str) -> str`
  - `page_state(entry: dict | None, current_image_sha: str | None) -> str` — üks `"missing" | "stale" | "incomplete" | "unreviewed" | "ok" | "bad"`
  - `needs_detection(entry: dict | None, current_image_sha: str, current_rows: int) -> bool` — puudub VÕI aegunud VÕI (`rows == []` ja `current_rows ≥ 1`)
  - `put_entries(work_dir: str, entries: dict[str, dict], message: str, username: str, drop_orphans: set[str] = frozenset()) -> None` — luku all: loe, uuenda, eemalda orvud, kirjuta + commit; commiti vea korral taasta fail HEAD-ist (või kustuta) ja viska edasi
  - `set_review(work_dir: str, filename: str, entry_id: str, state: str | None, username: str, current_image_sha: str) -> dict` — viskab `LookupError` (puudub → 404), `ConflictError(code)` (`entry_changed`, `stale`, `incomplete` → 409)
  - `class ConflictError(Exception)` atribuudiga `code: str`
  - `recover_uncommitted_all(base_dir: str) -> list[str]` — leiab `uncommitted_paths`-iga commitimata `*/_line_boxes.json`, taastab HEAD-ist (`git checkout HEAD -- <rel>`) või kustutab jälgimata faili; tagastab taastatud teed, logib

Kirje kuju = spekk §1 (sh `dropped: int`). `page_state`: entry puudub → missing; `current_image_sha != entry.image_sha256` → stale; review ok/bad → ok/bad; `complete == False` → incomplete; muidu unreviewed.

- [ ] **Step 1: Testid** (`tests/test_line_boxes_store.py`):
  - `test_load_puuduv_fail_tuhi_hoidla`
  - `test_put_entries_commitib` — pärast `put_entries` on fail HEAD-is (`git log -1 -- _line_boxes.json` mittetühi) ja `load` tagastab kirje
  - `test_aegunud_kui_pilt_muutus` — `page_state(entry, "muu") == "stale"`
  - `test_page_state_jarjestus` — ok/bad/incomplete/unreviewed/missing
  - `test_needs_detection_tuhi_leht_sai_teksti` — `needs_detection({"rows": [], "image_sha256": h, ...}, h, 3) is True`, `..., h, 0) is False`
  - `test_orvud_eemaldatakse` — `drop_orphans={"vana.jpg"}` kaotab kirje
  - `test_commiti_viga_taastab_head` — monkeypatch `git_ops.commit_add_and_remove` viskama; pärast on kettal HEAD-i sisu (või fail puudub, kui HEAD-is polnud)
  - `test_set_review_vead` — vale entry_id → `ConflictError("entry_changed")`; aegunud → `"stale"`; `ok` + `complete False` → `"incomplete"`; puuduv → `LookupError`; `None` kustutab märke
  - `test_recover_uncommitted_taastab_head` — kirjuta fail käsitsi üle ilma commitita → `recover_uncommitted_all` tagastab tee ja sisu = HEAD
- [ ] **Step 2: Jooksuta → FAIL** `.venv/bin/pytest tests/test_line_boxes_store.py -q`
- [ ] **Step 3: Teosta** `server/line_boxes.py` (JSON `ensure_ascii=False, indent=1`, ümardus 3 kohta tehakse kirje koostajas Task 4-s, mitte siin).
- [ ] **Step 4: Lifespan** — `server/main.py` pärast `replace_recovery.recover_all`: `await run_in_threadpool(line_boxes.recover_uncommitted_all, BASE_DIR)`.
- [ ] **Step 5: PASS** + `.venv/bin/pytest tests/test_async_ei_blokeeri.py -q`
- [ ] **Step 6: Commit** `feat(rea-järgimine): reakastide hoidla gitis, aegumine pildi räsi järgi (#897)`

---

### Task 3: Gemini joondus + jagatud semafor

**Files:**
- Modify: `server/ocr_providers/gemini.py`, `server/reocr_ops.py:186-232`, `server/config.py:335-366`
- Create: `tests/fixtures/line_align_raw/*.txt` (3–5 toorvastust LOSSist `~/Dokumendid/LLM/rea-joondus/partii/out_gemini.toores/` — üks korras, üks `paranda` juhtum `{"i": 96, 387, 122, 914]}`, üks kordusega, üks vahemikust väljas indeksiga)
- Test: `tests/test_gemini_align.py`; olemasolevad `tests/test_reocr*.py` peavad läbima

**Interfaces:**
- Produces (gemini.py):
  - `acquire_slot(should_cancel: Callable[[], bool] | None) -> bool`, `release_slot() -> None` — `reocr_ops._acquire_gemini_slot`/`_GEMINI_SEMAPHORE` tõstetud siia; `reocr_ops` kutsub neid
  - `ALIGN_PROMPT_VERSION = 1`, `ALIGN_MAX_PX = 1600`
  - `scale_for_alignment(image_bytes: bytes) -> bytes` (RGB, pikem külg ≤ 1600, JPEG q90)
  - `parse_alignment(raw: str, n_rows: int) -> tuple[list[list[float] | None], int]` — tagastab pikkusega `n_rows` kastide loendi (`[x0,y0,x1,y1]` 0–1, 3 kohta) ja `dropped` arvu
  - `align_lines(image_bytes: bytes, rows: list[str], should_cancel=None) -> tuple[list[list[float] | None], int, dict]` — (kastid, dropped, usage); pilt peab olema juba skaleeritud; vead `GeminiError` (sh `content_blocked:` prefiks nagu `transcribe`)
- Produces (config.py): `GEMINI_ALIGN_THINKING_LEVEL = env(..., "low")`, `GEMINI_ALIGN_PARALLEL = int(env(..., str(max(1, GEMINI_MAX_INFLIGHT_REQUESTS - 1))))`, `GEMINI_PRICE_INPUT_PER_M = float(env(..., "0.5"))`, `GEMINI_PRICE_OUTPUT_PER_M = float(env(..., "3.0"))` (USD/1M tokenit; ehitaja kontrollib praeguse hinnakirja järgi ja kirjutab allika kommentaari), `LINE_FOLLOW_MIN_ROLE = "admin"`

Prompt = spike `vlm_lines.py` `PROMPT_STD` sõna-sõnalt (read nummerdatud `"{i}. {text}"`, 1-põhine). Parser: leia objektid `\{[^{}]*\}`; arvud objektis — 5 arvu = `i` + kast, 4 arvu = kast ja `i` = järgmine järjekorranumber; jäta alles ainult `1 ≤ i ≤ n_rows` ja iga `i` esimene esinemine; ülejäänud loe `dropped`-iks; teisenda `[ymin,xmin,ymax,xmax]/1000 → [x0,y0,x1,y1]`, piira 0–1. Kutse kuju: `build_payload`-laadne (Interactions API, `generation_config.thinking_level = GEMINI_ALIGN_THINKING_LEVEL`), kordused/katkestus nagu `transcribe` — tõsta `transcribe`-i korduste tsükkel abifunktsiooniks `_post_with_retries(payload, should_cancel) -> dict`, mida mõlemad kasutavad.

- [ ] **Step 1: Testid** — `test_parse_korras_vastus`, `test_parse_paranda_viis_arvu`, `test_parse_neli_arvu_jarjekorrast`, `test_parse_kordus_ja_vahemikust_valjas_dropped` (eeldatav `dropped`), `test_parse_koordinaadid_teisendatud` (`{"i":1,"box":[100,50,200,950]}` → `[0.05,0.1,0.95,0.2]`), `test_parse_puuduv_rida_none`, `test_align_lines_saadab_nummerdatud_read` (monkeypatch `requests.post`, kontrolli prompti ja `thinking_level`), `test_align_content_blocked` (prefiks), `test_semafor_jagatud` (`reocr_ops` ei defineeri enam oma semaforit: `not hasattr(reocr_ops, "_GEMINI_SEMAPHORE")`).
- [ ] **Step 2: FAIL** `.venv/bin/pytest tests/test_gemini_align.py -q`
- [ ] **Step 3: Teosta** (gemini.py, config.py, reocr_ops.py).
- [ ] **Step 4: PASS** `.venv/bin/pytest tests/test_gemini_align.py tests/ -q -k "gemini or reocr"`
- [ ] **Step 5: Mõtlemistaseme kontroll (käsitsi, kulu ~0,15 $)** — LOSSis (Gemini võti `~/Dokumendid/LLM/gemini/.env`) väike skript, mis kutsub `align_lines`-i 15 partii-lehel (`partii/in/`) tasemetega `low` ja `medium`; mõõdik = täielike lehtede osakaal. Eesmärk ≥ 99 %. Kirjuta tulemus ja valitud vaikimisi väärtus `config.py` kommentaari. Kui kumbki ei anna ≥ 99 %, peatu ja teata kasutajale.
- [ ] **Step 6: Commit** `feat(rea-järgimine): Gemini reajoondus, jagatud semafor (#897)`

---

### Task 4: Katkestatav taustatöö ja tuvastus

**Files:**
- Modify: `server/jobs.py`, `server/page_ops_jobs.py`
- Create: `server/line_box_jobs.py`
- Test: `tests/test_jobs_cancel.py`, `tests/test_line_box_jobs.py`

**Interfaces:**
- Consumes: Task 1 `rows_of`; Task 2 `load`, `put_entries`, `needs_detection`, `image_sha256`, `text_sha256`; Task 3 `scale_for_alignment`, `align_lines`, `acquire_slot`, `release_slot`, `ALIGN_PROMPT_VERSION`, config.
- Produces:
  - `JobRegistry.cancel(key: str, kind: str) -> bool` — True ainult kui käib SAMA liigi töö (seab `cancel_requested`); `JobRegistry.is_cancelled(key) -> bool`; töö, mis lõpeb `cancel_requested` olekus, saab `state="cancelled"` (mitte `done`), `result` säilib
  - `page_ops_jobs.cancel_job(work_id: str, kind: str) -> bool`, `page_ops_jobs.is_cancelled(work_id) -> bool`
  - `line_box_jobs.plan(work_dir: str, pages: list[str] | None, redo: bool) -> dict` — `{"pages": [failinimi], "empty": [failinimi], "estimate_usd": float}`; `pages=None` → kõik `enumerate_page_images` lehed, millel `needs_detection` või `redo`; valitud lehed (`pages`) filtreeritakse samuti `needs_detection`-iga, kui `redo` on False; tundmatu failinimi → `ValueError`
  - `line_box_jobs.start(work_id: str, work_dir: str, pages: list[str] | None, redo: bool, username: str) -> dict | None` — None = teose töö juba käib; muidu `{"total": int}`; registris liik `"line_boxes"`
  - Tulemus (`result`): `{"done": int, "empty": int, "incomplete": int, "blocked": [failinimi], "failed": [failinimi], "usage": {"input": int, "output": int}}`

Töö algoritm lehe kohta: kontrolli katkestust → loe pildibaidid ÜKS kord → `image_sha256` → loe `.txt` → `rows_of` → 0 rida: kirje `rows: [], complete: True` ilma Geminita → muidu `acquire_slot(is_cancelled)` → `align_lines(scale_for_alignment(bytes), …)` → `release_slot` → kui mittetäielik, üks kordus → kirje (`entry_id = secrets.token_urlsafe(8)`, `model`, `prompt_version`, `created_at` UTC `…Z`, `created_by`, `rows[i] = {"text","doc_line","kind","box"}`, `complete`, `dropped`, `review: None`). `content_blocked` → `blocked`, muu `GeminiError` → `failed`, leht vahele. Paralleelsus `ThreadPoolExecutor(GEMINI_ALIGN_PARALLEL)`. Vahekommit iga 20 valmis lehe järel ja lõpus (`put_entries`, sõnum `"Reakastid: <n> lehte"`); lõppkommit eemaldab orvud (failinimed, mida `enumerate_page_images` enam ei anna). Hinnang: `len(pages_to_call) * (1845 * IN + 1773 * OUT) / 1e6`.

- [ ] **Step 1: Testid** `tests/test_jobs_cancel.py`: `test_cancel_sama_liik`, `test_cancel_teine_liik_false`, `test_cancel_idle_false`, `test_katkestatud_too_olek_cancelled`. `tests/test_line_box_jobs.py` (Gemini monkeypatchitud, fixture Task 2-st): `test_tuhi_leht_ei_kutsu_geminit`, `test_plan_jatab_kehtiva_vahele`, `test_plan_redo_votab_koik`, `test_plan_tundmatu_fail_valueerror`, `test_mittetaielik_kordus_uks_kord` (2 kutset, siis `complete False`), `test_content_blocked_vahele`, `test_rasi_samast_puhvrist` (monkeypatch `scale_for_alignment` salvestab saadud baidid; `entry.image_sha256 == sha256(need baidid)`), `test_katkestus_salvestab_valmis` (katkesta pärast 1. lehte → kirje 1 commititud, olek `cancelled`), `test_lehetoiming_valistab` (`page_ops_jobs.start_job(work_id, "page_ops", …)` käib → `line_box_jobs.start` tagastab None).
- [ ] **Step 2: FAIL** `.venv/bin/pytest tests/test_jobs_cancel.py tests/test_line_box_jobs.py -q`
- [ ] **Step 3: Teosta.**
- [ ] **Step 4: PASS** + `.venv/bin/pytest tests/test_page_ops_batch.py -q` (register ei muutunud teistele)
- [ ] **Step 5: Commit** `feat(rea-järgimine): katkestatav reatuvastuse taustatöö (#897)`

---

### Task 5: Endpointid + `line_follow_enabled`

**Files:**
- Create: `server/routers/line_boxes.py`
- Modify: `server/main.py` (router), `server/routers/auth.py:79-84`
- Test: `tests/test_line_boxes_api.py` (`client`, `login` fixture'id + Task 2 teose fixture BASE_DIR-iga)

**Interfaces:**
- Consumes: Task 2, Task 4.
- Produces (kõik sync `def`; `/api/files` prefiks tuleb nginxist):
  - `GET /admin/work/{work_id}/line-boxes` → `{"gemini_enabled": bool, "pages": {failinimi: {"state": str, "rows": int, "boxes": int}}}`
  - `POST /admin/work/{work_id}/line-boxes/estimate` body `{pages?, redo?}` → `{"pages": int, "empty": int, "estimate_usd": float}`; Gemini väljas → 400 `{"detail": "gemini_disabled"}`
  - `POST /admin/work/{work_id}/line-boxes` body `{pages?, redo?}` → `{"status": "started", "total": int}`; 409 kui teose töö käib; 400 tundmatu fail / gemini väljas
  - `POST /admin/work/{work_id}/line-boxes/cancel` → `{"status": "cancelling"}`; muu liik või idle → 409
  - `GET /admin/work/{work_id}/line-boxes/status` → `page_ops_jobs.get_status(work_id)`
  - `PUT /admin/work/{work_id}/line-boxes/review` body `{file, entry_id, state}` → `{"status": "ok", "review": …}`; 404/409 vastavalt `LookupError`/`ConflictError` (`detail` = `code`)
  - `GET /works/{work_id}/line-boxes/{filename}` (`optional_user`) → kirje + `image_sha256`; aegunud → `{"stale": true}`; puudub → 404; `can_read_work` vale → 403; roll < `LINE_FOLLOW_MIN_ROLE` või anonüümne → 403; alla admini `bad` → 404
  - `GET /account` vastusesse `"line_follow_enabled": is_at_least(user role, LINE_FOLLOW_MIN_ROLE)`
- Failinimi valideeritakse: ainult `enumerate_page_images` loendis olev nimi (muidu 404) — ei luba `..`.

- [ ] **Step 1: Testid** — `test_koondvaade_olekud`, `test_estimate_gemini_valjas_400`, `test_start_409_kui_too_kaib`, `test_cancel_teise_liigi_too_409`, `test_review_vana_entry_id_409`, `test_review_aegunud_409`, `test_review_mittetaielik_ok_409`, `test_review_puuduv_404`, `test_lugemine_editor_403` (LINE_FOLLOW_MIN_ROLE admin), `test_lugemine_admin_ok_sisaldab_rasi`, `test_lugemine_aegunud_stale`, `test_bad_peidetud_alla_admini` (monkeypatch `LINE_FOLLOW_MIN_ROLE="editor"`, editor saab 404), `test_lugemine_privaatne_teos_403`, `test_vigane_failinimi_404`, `test_account_line_follow_enabled` (admin True, editor False), `test_admin_teed_nouavad_admini` (editor → 403 kõigil admin-teedel).
- [ ] **Step 2: FAIL** `.venv/bin/pytest tests/test_line_boxes_api.py -q`
- [ ] **Step 3: Teosta.**
- [ ] **Step 4: PASS** + kogu backend `.venv/bin/pytest tests/ -q` (üks kord, mitte paralleelselt frontendiga)
- [ ] **Step 5: Commit** `feat(rea-järgimine): reakastide endpointid ja line_follow_enabled (#897)`

---

### Task 6: Haldus — käivitus, edenemine, märk

**Files:**
- Create: `src/services/lineBoxApi.ts`
- Modify: `src/services/workApi.ts:268` (`WorkJobKind` += `'line_boxes'`, `PageOpsStatus.state` += `'cancelled'`), `src/pages/manage/jobKind.ts`, `src/pages/WorkManage.tsx:611-735`, `src/pages/manage/PageCard.tsx`, `src/components/icons.ts` + `src/utils/__tests__/iconVocabularyGuard.test.ts` VOCABULARY + ADR 0086 tabel (uus mõiste `LineBoxesIcon`, nt lucide `Rows3`), `src/locales/{et,en}/workspace.json` (`manage.*` võtmed elavad seal)
- Test: `src/pages/manage/__tests__/jobKind.test.ts` (laienda), `src/services/__tests__/lineBoxApi.test.ts`

**Interfaces:**
- Consumes: Task 5 endpointid.
- Produces (`lineBoxApi.ts`):
  - `type LineBoxPageState = 'missing'|'stale'|'incomplete'|'unreviewed'|'ok'|'bad'`
  - `getLineBoxSummary(workId, token): Promise<{gemini_enabled: boolean; pages: Record<string, {state: LineBoxPageState; rows: number; boxes: number}>}>`
  - `estimateLineBoxes(workId, token, body: {pages?: string[]; redo?: boolean})`, `startLineBoxes(...)`, `cancelLineBoxes(workId, token)`, `reviewLineBoxes(workId, token, body: {file: string; entry_id: string; state: 'ok'|'bad'|null})`
  - `getPageLineBoxes(workId, filename, token): Promise<LineBoxEntry | {stale: true}>` (404 → `null`)
  - `interface LineBoxEntry { entry_id: string; image_sha256: string; model: string; rows: {text: string; doc_line: number; kind: 'main'|'marg'; box: [number,number,number,number] | null}[]; complete: boolean; review: {state: 'ok'|'bad'} | null }`

`followJob` saab kolmanda haru `kind === 'line_boxes'`: oma edenemisolek (`lineBoxProgress`), lõpus `getLineBoxSummary` uuesti, teade tulemusest (`done/empty/incomplete/blocked/failed`); **ootel plaani (`setPendingOps`), valikut ega pilte ei puudutata**. Nupp „Tuvasta read" (nähtav: admin + `gemini_enabled`) lehtede tööriistaribal: valikuga → `pages`, muidu kõik; `useConfirm()` tekstiga hinnangust (`{{pages}} lehte, u {{usd}} $`, 0-realised eraldi); käimas → nupp „Katkesta". `PageCard` saab prop'i `lineBoxState?: LineBoxPageState` ja näitab väikest märki (ikoon + `title`), `missing` korral midagi.

- [ ] **Step 1: Testid** — `jobKind.test.ts`: `jobConflictAction({state:'running',kind:'line_boxes'}, 'page_ops') === 'other'`, `resumeFollower({state:'running',kind:'line_boxes'}) === 'line_boxes'`; `lineBoxApi.test.ts`: `getPageLineBoxes` 404 → `null`, kutse URL `/works/w/line-boxes/p-001.jpg`.
- [ ] **Step 2: FAIL** `npx vitest run src/pages/manage/__tests__/jobKind.test.ts src/services/__tests__/lineBoxApi.test.ts`
- [ ] **Step 3: Teosta** (sh i18n mõlemasse keelde, ikoonivalvur).
- [ ] **Step 4: PASS** + `npx vitest run src/locales src/utils/__tests__/iconVocabularyGuard.test.ts` + `npm run typecheck`
- [ ] **Step 5: Käsitsi** — tunnel + `npm run dev`, `/work/<id>/manage`: nupp näha, hinnangudialoog avaneb (käivitust tootmises EI tehta ilma kasutaja loata — maksab ja kirjutab gitti).
- [ ] **Step 6: Commit** `feat(rea-järgimine): teose halduses „Tuvasta read" ja lehe märk (#897)`

---

### Task 7: Ülevaatusmodaal

**Files:**
- Create: `src/pages/manage/lineBoxes/LineBoxReviewModal.tsx`, `src/components/lineFollow/imageHash.ts`
- Modify: `src/pages/WorkManage.tsx` (avamine), locale-failid
- Test: `src/pages/manage/lineBoxes/__tests__/LineBoxReviewModal.test.tsx` (`/** @vitest-environment jsdom */`), `src/components/lineFollow/__tests__/imageHash.test.ts`

**Interfaces:**
- Consumes: Task 6 `lineBoxApi`.
- Produces: `sha256OfUrl(url: string): Promise<string>` (`fetch` → `arrayBuffer` → `crypto.subtle.digest('SHA-256')` → hex); `<LineBoxReviewModal workId files={string[]} imageUrlOf={(file)=>string} onClose onReviewed={(file, state)=>void} />`.

Modaal `fixed inset-0 z-[1300]`: vasakul pilt (`<img>`), peal SVG (`viewBox="0 0 1 1"`, `preserveAspectRatio="none"`) kõigi kastidega + reanumber; all **Sobib** (täidetud) / **Vigane** (punane tekst, vasakul — mälureegel nupuhierarhiast); klahvid `1`=Sobib, `2`=Vigane, `←/→` leht; filter „ainult üle vaatamata" (`unreviewed` + `incomplete`). Kastid joonistatakse alles siis, kui `sha256OfUrl(imageUrl) === entry.image_sha256`; muidu teade „pilt on muutunud, tuvasta uuesti" ja nupud keelatud. `incomplete` → Sobib keelatud (server annaks 409). Ülevaatus saadab nähtud `entry_id`; 409 → teade + kirje uuesti laadimine.

- [ ] **Step 1: Testid** — `test: räsi ei klapi → kaste ei joonistata ja nupud keelatud`; `test: klahv 1 saadab reviewLineBoxes({file, entry_id, state:'ok'})`; `test: mittetäielikul Sobib keelatud`; `imageHash`: teadaolev puhver → teadaolev hex.
- [ ] **Step 2: FAIL** `npx vitest run src/pages/manage/lineBoxes src/components/lineFollow/__tests__/imageHash.test.ts`
- [ ] **Step 3: Teosta.**
- [ ] **Step 4: PASS** + `npm run typecheck`
- [ ] **Step 5: Commit** `feat(rea-järgimine): reakastide ülevaatusmodaal (#897)`

---

### Task 8: Töölaua rea järgimine

**Files:**
- Create: `src/components/lineFollow/matchLines.ts` (spike `vlmBoxes.ts` `matchLines` + `norm` + `similarity`, muutmata algoritm), `src/components/lineFollow/lineFollowStore.ts` (spike'ist: ainult `docTexts` + `curDocLine`; `lineLengths`/`docLines` välja), `src/components/lineFollow/useLineBoxes.ts`, `src/components/lineFollow/focus.ts`, `src/components/lineFollow/LineFollowOverlay.tsx`, `src/components/lineFollow/useLineFollowEnabled.ts`
- Modify: `src/components/ImageViewer.tsx`, `src/components/editor/useCodeMirrorLifecycle.ts:111-126`, `src/pages/Workspace.tsx:687-695` (props `workId`, `imageFile`), redaktori konteiner + CSS (`.vutt-line-follow .cm-activeLineGutter`), locale `workspace.json`, `icons.ts` (sama `LineBoxesIcon`)
- Test: `src/components/lineFollow/__tests__/{matchLines,focus,lineFollowStore}.test.ts`, `__tests__/LineFollowOverlay.test.tsx` (jsdom)

**Interfaces:**
- Consumes: Task 1 `editorRows`, Task 6 `getPageLineBoxes`/`LineBoxEntry`, Task 7 `sha256OfUrl`.
- Produces:
  - `matchLines(editor: string[], model: string[]): number[]`
  - `publishEditorState(state: EditorState): void`, `useLineFollowSnapshot(): {docTexts: string[]; curDocLine: number}`, `useLineFollowToggle(): [boolean, (v: boolean) => void]` (localStorage `vutt_line_follow`)
  - `useLineFollowEnabled(): boolean` — `GET /account` üks kord sessiooni kohta (moodulitasandi promise, tühjendub väljalogimisel), tagastab `line_follow_enabled`
  - `useLineBoxes(workId, imageFile, imageSrc, active): LineBoxEntry | null` — laeb lüliti sisselülitamisel ja `imageFile` muutusel; tagastab kirje alles pärast `sha256OfUrl(imageSrc) === image_sha256`; `{stale}`/404/räsi ei klapi → `null`
  - `activeBox(entry, docTexts, curDocLine): {box: Box; rowNumber: number} | null` (`matchLines` + `editorRows`; põhitekst eelistatud, siis marginaalia; rowNumber = mudelirea 1-põhine number)
  - `focusOffset(params: {band: Box; img: {w,h}; container: {w,h}; scale: number; pos: {x,y}}): {x: number; y: number}` — spec §5 reegel: vertikaalselt vöö keskpunkt konteineri 0,38 kõrgusele; horisontaalselt: kui vöö laius·scale ≤ konteineri laius, minimaalne nihe, et vöö (varuga 4 % konteineri laiusest) oleks tervikuna nähtav; muidu vöö vasak serv konteineri vasakust servast 4 % kaugusele. Suurendust ei muudeta.
  - `<LineFollowOverlay band={Box|null} rowNumber={number|null} />` — SVG `viewBox="0 0 1 1"`, mask: tumendus `rgba(15,23,42,0.45)`, vöö = kast laiendatud ±2 % laiusest ja ±35 % rea kõrgusest, `feGaussianBlur` servaga; reanumbri silt vöö vasakul; vöö liikumine CSS `transition` 200 ms, `prefers-reduced-motion: reduce` korral 0.

ImageViewer: uued valikulised props `workId?: string`, `imageFile?: string`; lüliti nupp (ikoon `LineBoxesIcon`, `aria-pressed`) nähtav kui `useLineFollowEnabled() && !controlled && workId && imageFile`. Fookuse `useEffect` sõltub ainult `activeBox`-i muutusest (mitte `innerScale`-ist ega `innerPosition`-ist) — kasutaja lohistus/suum ei käivita fookust; fookusnihke ajaks `transition: transform 200ms` (reduced-motion → none), lohistamisel jääb praegune. `useCodeMirrorLifecycle` updateListener: `if (update.docChanged || update.selectionSet) publishEditorState(update.state)` ja kohe pärast view loomist. Lehevahetus ei monteeri redaktorit maha (ADR 0010) — pood saab uue doc'i pageSwap-tehingust samuti (`docChanged`). Redaktori konteinerile klass `vutt-line-follow`, kui lüliti on sees ja lubatud.

- [ ] **Step 1: Testid** — `matchLines.test.ts`: identsed read → identiteetkaart; marginaalia rida redaktoris ilma mudelireata → −1; OCR-parandus (1 täht erinev) seob ikka. `focus.test.ts`: vöö vaates → nihe 0; vöö allpool → y nii, et keskpunkt 0,38 kõrgusel; topeltleht, suurendus 2, vöö paremas veerus → x nihkub nii, et vöö parem serv + varu on vaates; vöö laiem kui vaade → vasak serv 4 % kaugusele. `lineFollowStore.test.ts`: `publishEditorState` (CodeMirror `EditorState.create`) annab `curDocLine` ja `docTexts`. `LineFollowOverlay.test.tsx`: `band=null` → maski ega tumendust ei renderdata; band antud → `mask` + silt `rowNumber`. Lisaks `activeBox`: põhitekst eelistatud marginaaliale samal doc-real.
- [ ] **Step 2: FAIL** `npx vitest run src/components/lineFollow`
- [ ] **Step 3: Teosta.**
- [ ] **Step 4: PASS** + `npx vitest run src/components/__tests__ src/locales` + `npm run typecheck` + `npm run lint:ci` (hoiatuste arv ei tõuse üle 41)
- [ ] **Step 5: Käsitsi** — tunnel + dev, admin, teos, millel on kastid (pärast Task 9 importi või üks käsitsi käivitatud tuvastus kasutaja loal): lüliti, vöö liigub sujuvalt, topeltlehel horisontaalne fookus, reduced-motion, lohistamine ei hüppa tagasi, lehevahetus. Kontrolli ka kõrvutusvaadet (`/work/<id>/exemplar/…`) — lülitit pole.
- [ ] **Step 6: Commit** `feat(rea-järgimine): töölaual rea järgimine pildil (#897)`

---

### Task 9: Partii 1 import

**Files:**
- Create: `scripts/archive/rea_joondus/impordi_partii.py`
- Test: `tests/test_impordi_partii.py` (laeb skripti `importlib.util.spec_from_file_location`)

**Interfaces:**
- Consumes: Task 1 `rows_of`, Task 2 `put_entries`/`image_sha256`/`text_sha256`, Task 3 `parse_alignment`, `scale_for_alignment`.
- Produces: CLI `python3 scripts/archive/rea_joondus/impordi_partii.py <partii_kaust> [--apply]` (vaikimisi kuivkäivitus, prindib kokkuvõtte: imporditav / tekst muutunud / pilt ei vasta / teost pole); funktsioon `image_matches(current_bytes: bytes, partii_jpg: bytes, threshold: float = 4.0) -> bool` — mõlemad → `scale_for_alignment`-iga sama eeltöötlus → halltoon → mõõdud peavad võrduma → keskmine absoluutne erinevus (0–255) < `threshold`.

Sisend: `<kaust>/in/{stem}.meta.json` (`work_id`, `file`, `slug`, `text_sha256`, `rows`), `in/{stem}.jpg`, `in/{stem}.lines`, `out_gemini/{stem}.json` (`raw`). Kirje: `rows[i].text` `.lines`-ist, `doc_line`/`kind` meta `rows`-ist, kastid `parse_alignment(raw, n)`-ist (sama parser kui live), `complete`/`dropped` sama reegliga, `model = "gemini-3.8-flash"`, `prompt_version = 1`, `created_by = "partii-1"`, `review: None`, `image_sha256` praegusest failist alles pärast `image_matches`. Üks `put_entries` teose kohta. Serveris: `docker exec vutt-backend python3 scripts/archive/rea_joondus/impordi_partii.py /tmp/partii` (kaust kopeeritakse LOSSist serverisse `scp`-iga; käivitus ainult kasutaja loal).

- [ ] **Step 1: Testid** — `test_image_matches_sama_pilt` (uuesti kodeeritud JPEG läbib), `test_image_matches_pooratud_180_ei_labi`, `test_image_matches_muu_mood_ei_labi`, `test_kuivkaivitus_ei_kirjuta`, `test_teksti_rasi_erinev_jaetakse_vahele`, `test_import_kirje_kuju` (Task 2 fixture'iga).
- [ ] **Step 2: FAIL** `.venv/bin/pytest tests/test_impordi_partii.py -q`
- [ ] **Step 3: Teosta.**
- [ ] **Step 4: PASS**
- [ ] **Step 5: Commit** `feat(rea-järgimine): partii 1 impordiskript (#897)`

---

### Task 10: ADR, invariandid, lõppkontroll

**Files:**
- Create: `docs/decisions/0092-reakastid.md` (number kontrolli `ls docs/decisions` järgi)
- Modify: `docs/decisions/README.md`, `CLAUDE.md` (Invariandid: „Reakastid (ADR 0092)" — eraldi hoidla gitis, aegumine pildi räsi järgi, ridade reegel kahes keeles + fixture, `line_follow_enabled` serverist, kastid mitte lehe JSON-is; Andmeasukohad: `_line_boxes.json`), `docs/README.md` kui seal on dokumentide kaart

- [ ] **Step 1: Kirjuta ADR** spec §7 järgi (kontekst, otsus, teadlikud piirangud: interpolatsiooni pole, kastide käsitsi muutmist pole, `LINE_FOLLOW_MIN_ROLE` katseperiood).
- [ ] **Step 2: Lõppväravad järjest** — `npm run typecheck`, siis `npm test`, siis `npm run lint:ci`, siis `.venv/bin/pytest tests/ -q`, siis `.venv/bin/pytest mcp/tests -q`. Kõik PASS.
- [ ] **Step 3: Commit** `docs(adr): 0092 reakastid (#897)`

---

## Pärast plaani (mitte selle töö osa)

Deploy (backend `--no-cache`, frontend rsync), partii 1 import serveris ja esimene päris tuvastus — igaüks ainult kasutaja loal.
