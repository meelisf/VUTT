# Eksemplari pildi märge (#888, 1. osa) — teostusplaan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eksemplari pildil on üks avalik lihttekstiline märge, mis paistab pildivaates, kõrvutuses, ruudustikus (kollane täpp) ja töölaual paaris lehe juures; aluse vahetus hoiatab märkusega lähtepiltide eest ja kontrollib seda lõpus uuesti.

**Architecture:** Märge elab pildikirjes (`_exemplars/{eid}/images.json`, väli `note`), kirjutus olemasoleva `PATCH …/images` kaudu, puuduv võti säilitab. Uus lugemisotspunkt `GET /works/{id}/exemplar-notes` annab töölauale paaris piltide märkmed ja kõrvutuse lehepoolele lehe kommentaarid (kettalt, mitte Meilist). Kliendi salvestusloogika on puhas funktsioon (`planImageMetaSave`), mis võrdleb väljapõhiselt avamisel nähtud baasi värske manifestiga. Aluse vahetus kasutab eemaldatavate lähtepiltide jaoks ÜHT funktsiooni nii lõppkontrollis kui eemalduses.

**Tech Stack:** FastAPI (Python 3.12), pytest; React 19 + TypeScript, vitest (+ jsdom komponenditestides), i18next.

**Spec:** `docs/superpowers/specs/2026-11-27-eksemplari-pildi-marge-design.md` (1. osa + „Aluse vahetus"). 2. osa (piltide haldus ilma nimekirjata) on eraldi plaan ja PR.

## Global Constraints

- Koodikommentaarid eesti keeles.
- Õigused: kirjutus = olemasolev `_writable` (admin + `can_write_work`), lugemine `can_read_work`. Uut õigusmudelit ei tule.
- `note`: lihttekst, kärbitud, `_MAX["note"] = 2000`; tühi = võtit pole. PATCH-is **puuduv `note` võti säilitab** salvestatud väärtuse, **selgesõnaline tühi kustutab**. `label` jääb senise semantika juurde.
- Märge EI lähe Meilisse ega `server/cache.py`-sse (vastus sõltub lugemisõigusest).
- Muutusteta salvestus on no-op (ADR 0012) — `patch_images` järgib seda juba.
- i18n: iga uus võti `et` + `en` korraga (ADR 0011; `localeParity.test.ts`, `translationKeysResolve.test.ts`).
- Ikoonid AINULT `src/components/icons.ts`-ist (ADR 0086): pildi märge = `NotesIcon` (toimetaja vabatekst), lehe kommentaarid = `CommentIcon`. Uut mõistet ei lisata.
- Natiivseid dialooge ei kasutata; mustandi kaitse = olemasolev `UnsavedChangesDialog` + `useUnsavedChangesGuard`.
- Lehe kommentaari EI lisata kõrvutusest — link viib töölauale; uut lehe JSON-i kirjutajat ei tehta.
- Paar on kehtiv ainult siis, kui pildi `page` tüvi on `enumerate_page_images` loendis.
- Mälu: väravad järjest, mitte paralleelselt; iteratsiooni ajal `npx vitest run <fail>` ja `.venv/bin/pytest tests/<fail>`.

## Review Focus

1. **Vana klient / vananenud koopia kirjutab üle teise kasutaja märke** — `savePair` ja vana `ExemplarImageEditor` saadavad laetud manifesti koopia. Ootus: nende PATCH ei puutu `note`-i. → Task 4: `patchExemplarImages` eemaldab `note`-i kõigilt piltidelt peale `noteImageId`; test.
2. **Märke mustand ja pildi vahetus nooleklahviga** — tekstikastis kirjutades ei tohi ← → pilti vahetada ega Escape vaaturit sulgeda ilma kinnituseta. → Task 6: klahvikuular ignoreerib `TEXTAREA`/`INPUT` sihtmärki ka `ExemplarImageModal`-is; test.
3. **Märkusega pildi paar osutab kustutatud lehele** — töölaual ei tohi tekkida linki olematule lehele. → Task 2: test rippuva paariga.
4. **Väljalogitud lugeja privaatse teose märkmed** — otspunkt peab andma 403. → Task 2: test.
5. **Kasutaja eemaldab poolitatud lähtepildi ühe poole impordist** — selle pildi märge ei tohi lõppkontrolli 409 tekitada. → Task 3: test (a).

---

### Task 0: Haru ettevalmistus

**Files:** — (git)

- [ ] **Step 1:** Worktree `/home/mf/.config/superpowers/worktrees/eksemplari-pildi-marge` (haru `feat/eksemplari-pildi-marge`) on olemas. Too main sisse: `git merge main` (haru sisaldab ainult spekki ja seda plaani, konflikte ei oota).
- [ ] **Step 2:** Loe `docs/decisions/0079-eksemplari-pildid.md` ja `0089-lehestiku-asendus-ja-aluse-vahetus.md` (p 6).

---

### Task 1: Server — pildikirje `note`

**Files:**
- Modify: `server/exemplar_images.py` (`_MAX`, `_IMAGE_KEYS`, `_merge_image`, `patch_images` docstring)
- Test: `tests/test_exemplar_images.py`

**Interfaces:**
- Produces: pildikirjel valikuline `note: str` (≤ 2000); `clean_manifest` hoiab seda võtmejärjekorras `("id", "original", "label", "page", "note", "source")`.

- [ ] **Step 1: Kirjuta testid** (`env` + `_add` olemasolevast failist):

```python
def _patch(env, m, **over):
    imgs = [dict(i) for i in m["images"]]
    imgs[0].update(over)
    return ei.patch_images(env["work_dir"], env["eid"], m["revision"], imgs, "meelisf")

def test_marge_salvestub_ja_karbitakse(env):
    m = _patch(env, _add(env), note="  Lk 5–8 puudu  ")
    assert m["images"][0]["note"] == "Lk 5–8 puudu"

def test_puuduv_marge_voti_sailitab(env):
    m = _patch(env, _add(env), note="vihje")
    imgs = [{k: v for k, v in i.items() if k != "note"} for i in m["images"]]
    m2 = ei.patch_images(env["work_dir"], env["eid"], m["revision"], imgs, "meelisf")
    assert m2["images"][0]["note"] == "vihje" and m2["revision"] == m["revision"]  # no-op

def test_tuhi_marge_kustutab_votme(env):
    m = _patch(env, _add(env), note="vihje")
    m2 = _patch(env, m, note="")
    assert "note" not in m2["images"][0]

def test_liiga_pikk_marge_400(env):
    with pytest.raises(ei.ExemplarImagesError) as e:
        _patch(env, _add(env), note="x" * 2001)
    assert e.value.status == 400

def test_marge_ei_muuda_impordi_allikat(env):
    # Impordipilt: source jääb muutumatuks (IMPORT_IMMUTABLE_SOURCE), märge salvestub.
    ...  # kasuta sama impordipildi seadistust mis olemasolev muutumatu allika test failis
```

Viimases testis kopeeri olemasoleva impordipildi testi seadistus (`import_id`-ga allikas) ja kontrolli `m["images"][0]["source"] == enne["source"]` ning `note` olemas.

- [ ] **Step 2:** `.venv/bin/pytest tests/test_exemplar_images.py -k marge -v` → FAIL (`note` puudub).
- [ ] **Step 3:** `_MAX["note"] = 2000`; `_IMAGE_KEYS` = `("id", "original", "label", "page", "note", "source")`; `_merge_image`: `note = _text(incoming["note"], "note") if "note" in incoming else stored.get("note")`. Kommentaar: miks puuduv võti säilitab (vana klient, spekk „Liitmisleping").
- [ ] **Step 4:** Sama käsk → PASS; siis kogu `tests/test_exemplar_images*.py` → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): pildikirje märge (note), puuduv võti säilitab (#888)`.

---

### Task 2: Server — märkmete lugemisotspunkt

**Files:**
- Create: `server/exemplar_notes.py`
- Modify: `server/routers/work_exemplars.py` (uus route)
- Test: `tests/test_exemplar_notes.py` (fixture'id nagu `tests/test_work_exemplars_api_pages.py`)

**Interfaces:**
- Produces: `collect_work_notes(work_dir: str, meta: dict) -> dict` →
  ```
  {"image_notes": {stem: [{"eid", "holder", "shelfmark", "image_id", "label", "note"}]},
   "page_comments": {stem: [Annotation]}}
  ```
  `image_notes`: ainult märkusega pildid, mille `page` tüvi on `enumerate_page_images(work_dir)` loendis; eksemplari järjekord nagu `meta["exemplars"]`, pildid manifesti järjekorras. `page_comments`: ainult kommentaaridega lehed, väärtus = lehe JSON-i `comments` loend muutmata.
- Produces: `GET /works/{work_id}/exemplar-notes` (sync `def`, `optional_user`, `can_read_work` → muidu 403; EI `server/cache.py`-sse).

- [ ] **Step 1: Kirjuta testid:**
  - `test_paaris_pildi_marge_tuleb_tuve_alla` — pilt `page=<tüvi>`, `note="x"` → `image_notes[tüvi] == [{"eid":…, "holder":…, "shelfmark":…, "image_id":…, "label":…, "note":"x"}]`.
  - `test_paarita_pildi_marge_ei_tule` — `note` ilma `page`-ita → `image_notes == {}`.
  - `test_rippuva_paari_marge_ei_tule` — `page="olematu"` (kirjuta manifest otse) → `image_notes == {}`.
  - `test_marketa_paaris_pilt_ei_tule` — paar ilma märketa → `{}`.
  - `test_lehe_kommentaarid` — lehe `.json`-is `comments: [{"id":"c1","text":"t","author":"A","created_at":"…"}]` → `page_comments[tüvi][0]["text"] == "t"`; kommentaarideta leht puudub võtmena.
  - `test_api_privaatne_teos_valjalogitule_403` ja `test_api_lugeja_saab_200` (`client` fixture).
- [ ] **Step 2:** `.venv/bin/pytest tests/test_exemplar_notes.py -v` → FAIL.
- [ ] **Step 3:** Teosta `collect_work_notes` (`exemplar_images.read_manifest`, `enumerate_page_images`; lehe JSON loetakse `json.load`-iga, vigane/puuduv fail = kommentaare pole) ja route `list_exemplar_notes` failis `server/routers/work_exemplars.py` (`_dir_and_meta` + `can_read_work`, nagu `list_exemplars`).
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): märkmete lugemisotspunkt töölauale ja kõrvutusele (#888)`.

---

### Task 3: Server — aluse vahetus loendab ja kontrollib märkusega lähtepilte

**Files:**
- Modify: `server/promote.py` (`noted_image_ids`, `preview`, `start`, `removable_source_ids`, `progress_extras`, `recheck_locked`, `confirm`)
- Modify: `server/upload_ops.py:765-771` (`recheck_locked` kutse)
- Modify: `server/routers/work_exemplars.py` (`promote_start`, `promote_confirm` edastavad `confirmed_noted`)
- Test: `tests/test_promote_eelvaade.py`, `tests/test_promote_algus.py`, `tests/test_promote_lopetus.py`

**Interfaces:**
- Produces: `noted_image_ids(work_dir: str, eid: str) -> list[str]` — eksemplari manifesti märkusega piltide ID-d manifesti järjekorras.
- Produces: `preview(...)` vastuses uus väli `"noted": list[str]` (= `noted_image_ids(work_dir, eid)`).
- Produces: `removable_source_ids(state: dict, importable: list) -> list[str]` — praegune `progress_extras`-i `remove`-arvutus (lähtepilt, mille KÕIK `page_map`-i väljundlehed on `importable`-is) välja tõstetud. `progress_extras` kutsub seda; muud arvutust ei ole.
- Produces: `recheck_locked(work_dir: str, pr: dict, removable: list[str]) -> None` — lisakontroll pärast olemasolevaid: `set(removable) & set(noted_image_ids(work_dir, pr["exemplar_id"]))` peab olema `⊆ set(pr.get("confirmed_noted") or [])`, muidu `PromoteError(409, "noted_images_changed", {**pv, "noted": noted_image_ids(...)})`.
- Produces: `start(..., confirmed_noted: list[str], ...)` ja `confirm(upload_id, unknown_target, confirmed_edited, confirmed_noted)` — `set(confirmed_noted) != set(pv["noted"])` → `PromoteError(409, "noted_images_changed", pv)`; salvestatakse `state["promote"]["confirmed_noted"]`.

**Täpsustus spekile:** lõppkontroll nõuab **alamhulka**, mitte võrdsust: kinnitus käib kõigi märkusega lähtepiltide kohta (eelvaates eemaldatavate hulka veel ei tea), eemaldatakse ainult täielikult imporditud. Väiksem tegelik hulk on ohutu; uus märkusega pilt eemaldatavate hulgas → 409.

- [ ] **Step 1: Kirjuta testid:**
  - `test_promote_eelvaade.py::test_eelvaade_loendab_markusega_pildid` — üks pilt `note`-iga → `pv["noted"] == [id]`.
  - `test_promote_algus.py::test_markuste_muutus_409` — `confirmed_noted=[]`, aga pildil märge → 409 `noted_images_changed`; `confirmed_noted=[id]` → algus õnnestub ja `state["promote"]["confirmed_noted"] == [id]`.
  - `test_promote_lopetus.py::test_poolitatud_lahtepilt_osaliselt_valja_ei_ole_hulgas` (regressioon a) — `_seadista(n_images=2, page_map={"1": [1], "2": [2, 3]})`, importable sisaldab 1 ja 2, mitte 3; pildil 2 märge, `confirmed_noted=[]` → asendus õnnestub, pilt 2 jääb manifesti.
  - `test_promote_lopetus.py::test_parast_eelvaadet_lisatud_marge_409_ja_uus_kinnitus` (regressioon b) — pildile 1 märge pärast `_seadista`-t → `_asenda` viskab 409 `noted_images_changed`, `detail["detail"]["noted"] == [id]`, teos muutmata, märk eemaldatud; seejärel `promote.confirm(upload_id, None, {}, [id])` → `_asenda` õnnestub.
  - `test_promote_lopetus.py::test_kontroll_ja_eemaldus_sama_loend` — monkeypatchi `promote.removable_source_ids` tagastama `[ids[0]]` → eemaldatakse täpselt see ja kontroll arvestab sama loendit (üks allikas).

  `_seadista` täienda: `s["promote"]["confirmed_noted"] = []`. Testides, kus importable peab olema osaline, kasuta `_JpgSftp` faililoendit nii, et lehte 3 ei ole.
- [ ] **Step 2:** `.venv/bin/pytest tests/test_promote_eelvaade.py tests/test_promote_algus.py tests/test_promote_lopetus.py -v` → uued FAIL.
- [ ] **Step 3:** Teosta liidesed ülal. `upload_ops.py` kutse: `_promote.recheck_locked(work_dir, state['promote'], _promote.removable_source_ids(state, importable))`. Routerid: `body.get("confirmed_noted") or []`.
- [ ] **Step 4:** Sama käsk → PASS; siis `.venv/bin/pytest tests/ -k "promote or replace" -q` → PASS.
- [ ] **Step 5:** Commit `feat(aluse vahetus): märkusega lähtepiltide hoiatus ja lõppkontroll (#888)`.

---

### Task 4: Frontend — andmekiht ja salvestusloogika

**Files:**
- Modify: `src/services/exemplarImagesService.ts` (`ExemplarImage.note`, `patchExemplarImages`, `fetchExemplarNotes`)
- Modify: `src/services/promoteApi.ts` (`PromotePreview.noted`, `PromoteConfirmBody.confirmed_noted`, `PROMOTE_RECONFIRM_CODES` += `'noted_images_changed'`)
- Modify: `src/components/exemplars/exemplarSequences.ts` (`SeqItem.note`, `SeqItem.commentCount`, `imagesSequence` täidab `note`, uus `withPageComments`)
- Create: `src/components/exemplars/imageNoteDraft.ts`
- Test: `src/components/exemplars/__tests__/imageNoteDraft.test.ts`, `src/components/exemplars/__tests__/exemplarSequences.test.ts`, `src/services/__tests__/exemplarImagesService.test.ts` (loo, kui puudub), `src/services/__tests__/promoteApi.test.ts`

**Interfaces:**
- Produces:
  ```ts
  // exemplarImagesService.ts
  interface ExemplarImage { …; note?: string }
  interface ExemplarImageNote { eid: string; holder?: string; shelfmark?: string; image_id: string; label?: string; note: string }
  interface ExemplarNotes { image_notes: Record<string, ExemplarImageNote[]>; page_comments: Record<string, Annotation[]> }
  function fetchExemplarNotes(workId: string, token: string | null): Promise<ExemplarNotes>
  function patchExemplarImages(workId, eid, revision, images, token, opts?: { noteImageId?: string }): Promise<ExemplarManifest>
  //   → saadab `note` AINULT pildil id === opts.noteImageId (ka tühja stringina); teistelt eemaldab võtme.

  // imageNoteDraft.ts
  interface ImageMetaFields { note: string; label: string }   // puuduv = ''
  function imageMetaOf(image: ExemplarImage): ImageMetaFields
  type SavePlan =
    | { kind: 'noop' }
    | { kind: 'gone' }                                        // pilt kadus värskest manifestist
    | { kind: 'conflict'; fresh: ImageMetaFields }            // muudetud välja värske ≠ baas
    | { kind: 'write'; revision: number; images: ExemplarImage[] };
  function planImageMetaSave(fresh: ExemplarManifest, imageId: string,
    base: ImageMetaFields, draft: ImageMetaFields): SavePlan

  // exemplarSequences.ts
  interface SeqItem { …; note?: string; commentCount?: number }
  function withPageComments(seq: Sequence, pageComments: Record<string, unknown[]>): Sequence
  ```
- `planImageMetaSave` reeglid: muudetud väli = `draft[f].trim() !== base[f]`; muudatusi pole → `noop`; mõne muudetud välja `imageMetaOf(värske)[f] !== base[f]` → `conflict`; muidu `write` värskete piltidega, kus sihtpildil muudetud väljad asendatud (`note: ''` jääb tühjaks stringiks = kustutus; `label: ''` → võti ära), muutmata väli värskest.

- [ ] **Step 1: Kirjuta testid** (`imageNoteDraft.test.ts`, spekist regressioonid):

```ts
const img = (o: Partial<ExemplarImage> = {}): ExemplarImage => ({ id: 'a', source: { kind: 'photo' }, ...o });
const man = (images: ExemplarImage[], revision = 3) => ({ revision, images, imports: {} });

it('ainult märge muudetud, teine muutis vahepeal silti → write, värske silt säilib', () => {
  const p = planImageMetaSave(man([img({ label: 'B silt' })]), 'a',
    { note: '', label: 'vana' }, { note: 'uus märge', label: 'vana' });
  expect(p).toEqual({ kind: 'write', revision: 3, images: [img({ label: 'B silt', note: 'uus märge' })] });
});
it('sama silt muudetud mõlemal → conflict', () => {
  const p = planImageMetaSave(man([img({ label: 'B' })]), 'a', { note: '', label: 'vana' }, { note: '', label: 'A' });
  expect(p).toEqual({ kind: 'conflict', fresh: { note: '', label: 'B' } });
});
it('sama märge muudetud mõlemal → conflict', () => { /* analoogne note-iga */ });
it('muudatuseta → noop', () => { /* draft == base */ });
it('pilt kustutati → gone', () => { /* fresh ilma id-ta 'a' */ });
it('märke tühjendamine → note: ""', () => { /* base.note='x', draft.note='' → images[0].note === '' */ });
```

`exemplarImagesService.test.ts`: mocki `apiPatch`; `patchExemplarImages(…, [img({note:'x'}), img({id:'b', note:'y'})], tok, { noteImageId: 'b' })` → saadetud `images[0]` ilma `note`-ita, `images[1].note === 'y'`; ilma `opts`-ita ei saadeta ühtki `note`-i.
`exemplarSequences.test.ts`: `imagesSequence` kannab `note`-i; `withPageComments(pages, { s2: [{}, {}] })` → `items[1].commentCount === 2`, teistel `undefined`.
`promoteApi.test.ts`: `PROMOTE_RECONFIRM_CODES` sisaldab `'noted_images_changed'`.

- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/imageNoteDraft.test.ts src/components/exemplars/__tests__/exemplarSequences.test.ts src/services/__tests__/exemplarImagesService.test.ts src/services/__tests__/promoteApi.test.ts` → FAIL.
- [ ] **Step 3:** Teosta liidesed. `fetchExemplarNotes` → `apiGet('/works/{id}/exemplar-notes', auth(token))`.
- [ ] **Step 4:** Sama käsk → PASS; `npm run typecheck` → olemasolevad `patchExemplarImages` kutsujad kompileeruvad (`savePair`, `ExemplarImageEditor` — neil `opts` puudub → `note` ei lähe kaasa, Review Focus 1).
- [ ] **Step 5:** Commit `feat(eksemplar): märke andmekiht ja väljapõhine salvestusplaan (#888)`.

---

### Task 5: Frontend — märke nupp ja hüpikaken

**Files:**
- Create: `src/components/exemplars/ItemNoteButton.tsx`
- Modify: `src/locales/et/workspace.json`, `src/locales/en/workspace.json` (nimeruum `exemplarNote.*`)
- Test: `src/components/exemplars/__tests__/ItemNoteButton.test.tsx` (`/** @vitest-environment jsdom */`)

**Interfaces:**
- Consumes: `ImageMetaFields`, `SavePlan` (Task 4).
- Produces:
  ```ts
  type ItemNoteButtonProps =
    | { kind: 'image'; imageId: string; note?: string; label?: string; canEdit: boolean;
        /** Laeb värske manifesti, rakendab planImageMetaSave, kirjutab. 'conflict' → värsked väärtused. */
        onSave: (imageId: string, base: ImageMetaFields, draft: ImageMetaFields)
          => Promise<{ ok: true } | { ok: false; fresh: ImageMetaFields }>;
        onDirtyChange: (dirty: boolean) => void;
        /** Mustandiga sulgemine/vahetus käib lehe valvuri kaudu. */
        guard: (fn: () => void) => void;
        /** Leht saab „Salvesta ja jätka" jaoks salvestusfunktsiooni. */
        saveRef: React.MutableRefObject<(() => Promise<boolean>) | null> }
    | { kind: 'page'; comments: Annotation[]; workspaceHref?: string /* puudub = muutmisõiguseta */ };
  ```
- Käitumine (spekk „Pildivaade ja kõrvutus"):
  - `image`: märge olemas → kollane nupp „Märge" (`NotesIcon`); puudub ja `canEdit` → hall „Lisa märge"; puudub ja `!canEdit` → `null`.
  - Klõps avab nupu all hüpikakna (absoluutne, `z-10` modaali sees). Märkega: tekst (`whitespace-pre-wrap`) + toimetajale „Muuda". Märketa toimetajale kohe redigeerimisvaade.
  - Redigeerimisvaade: „Silt" (input) + „Märge" (textarea, `maxLength=2000`) + Salvesta (üks täidetud nupp) / Tühista. Baas seotakse redigeerimise avamisel (`{ note, label }` propsidest).
  - `onSave` → `{ ok: false, fresh }`: tekst jääb kasti, kõrval plokk „Serveris praegu: …" (`fresh.note`, `fresh.label`) ja nupp „Kirjuta üle" (baas := fresh, siis uus salvestus).
  - Mustand (`draft ≠ base`) → `onDirtyChange(true)`; Tühista / hüpikakna sulgemine mustandiga → `guard(close)`.
  - `page`: kommentaaride olemasolul kollane „Märkmed (N)" (`CommentIcon`); hüpikaknas kommentaarid lugemiseks (autor, kuupäev, tekst; vastused taandega) ja `workspaceHref` olemasolul link „Lisa märge töölaual". Kommentaarideta + `workspaceHref` → hall nupp, hüpikaknas ainult link. Kommentaarideta + ilma lingita → `null`.
- i18n võtmed (et / en): `exemplarNote.add` „Lisa märge" / „Add note"; `exemplarNote.has` „Märge" / „Note"; `exemplarNote.edit` „Muuda" / „Edit"; `exemplarNote.label` „Silt" / „Label"; `exemplarNote.note` „Märge" / „Note"; `exemplarNote.serverNow` „Serveris praegu" / „Currently on server"; `exemplarNote.overwrite` „Kirjuta üle" / „Overwrite"; `exemplarNote.conflict` „Keegi muutis seda vahepeal — võrdle ja otsusta" / „Someone changed this meanwhile — compare and decide"; `exemplarNote.pageComments` „Märkmed ({{count}})" / „Notes ({{count}})"; `exemplarNote.addOnWorkspace` „Lisa märge töölaual" / „Add a note in the workspace"; `exemplarNote.saved` „Märge salvestatud" / „Note saved"; `exemplarNote.gone` „Pilti enam ei ole" / „The image no longer exists"; `exemplarNote.dot` „Pildil on märge" / „This image has a note"; `exemplarNote.pageDot` „Lehel on märkmeid" / „This page has notes". Salvesta/Tühista = `common:buttons.*`.

- [ ] **Step 1: Kirjuta testid:** märkega nupp kollane (`data-has-note="true"`); lugejale märketa `queryByTestId('item-note-button') === null`; toimetaja: klõps → textarea → kirjuta → Salvesta kutsub `onSave('a', {note:'',label:''}, {note:'x',label:''})`; `onSave` → `{ok:false, fresh:{note:'B',label:''}}` → tekst „x" kastis alles ja „B" nähtav; „Kirjuta üle" → teine `onSave` baasiga `{note:'B',label:''}`; mustand → `onDirtyChange(true)`; `page`: 2 kommentaari → nupp näitab `exemplarNote.pageComments` ja hüpikaknas kommentaaritekstid; `workspaceHref` puudub → linki pole.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/ItemNoteButton.test.tsx` → FAIL.
- [ ] **Step 3:** Teosta komponent + i18n.
- [ ] **Step 4:** Sama käsk + `npx vitest run src/locales` (paarsus) → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): märke nupp ja hüpikaken (#888)`.

---

### Task 6: Frontend — modaalid, ruudustik ja eksemplari leht

**Files:**
- Modify: `src/components/exemplars/CopyLinkButton.tsx` (alati ikoonnupp)
- Modify: `src/components/exemplars/ExemplarImageModal.tsx`
- Modify: `src/components/exemplars/ExemplarCompareModal.tsx`
- Modify: `src/components/exemplars/ExemplarMaterial.tsx` (täpp ruudustikus)
- Modify: `src/pages/ExemplarPage.tsx`
- Test: `src/components/exemplars/__tests__/ExemplarCompareModal.test.tsx`, `src/components/exemplars/__tests__/ExemplarImageModal.test.tsx` (loo)

**Interfaces:**
- Consumes: `ItemNoteButton` (Task 5), `withPageComments`, `fetchExemplarNotes`, `planImageMetaSave`, `patchExemplarImages(…, { noteImageId })` (Task 4).
- Produces (modaalide uued propid, mõlemal samad):
  ```ts
  noteProps?: {
    canEdit: boolean;
    imageNotes: Record<string, { note?: string; label?: string }>;   // võti = pildi id (kõik jadad)
    pageComments: Record<string, Annotation[]>;                      // võti = tüvi
    workspaceHref?: (stem: string) => string;                        // puudub = muutmisõiguseta
    onSave: (eid: string, imageId: string, base: ImageMetaFields, draft: ImageMetaFields)
      => Promise<{ ok: true } | { ok: false; fresh: ImageMetaFields }>;
    onDirtyChange: (dirty: boolean) => void;
    guard: (fn: () => void) => void;
    saveRef: React.MutableRefObject<(() => Promise<boolean>) | null>;
  }
  ```

- [ ] **Step 1: Kirjuta testid:**
  - `ExemplarCompareModal.test.tsx`: pildipoolel märkusega üksus → `item-note-button` tööriistaribal `data-has-note="true"`; lehepoolel kommentaaridega tüvi → nupp `exemplarNote.pageComments`; pisipildiribal märkusega üksusel `data-testid="note-dot"`; `copy-link` nupul ei ole nähtavat teksti (ainult `aria-label`/`title`).
  - `ExemplarImageModal.test.tsx`: textarea fookuses ArrowRight ei kutsu `onIndex` (Review Focus 2); Escape textareas ei kutsu `onClose`; märkusega pilt → nupp kollane.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/ExemplarCompareModal.test.tsx src/components/exemplars/__tests__/ExemplarImageModal.test.tsx` → FAIL.
- [ ] **Step 3: Teosta:**
  - `CopyLinkButton`: tekst ära, `aria-label` = `exemplarPage.copyLink`, kopeeritud olekus `Check` ikoon (kõik kasutuskohad, varianti ei tehta).
  - Modaalides `ItemNoteButton` lehe sildi järel (pildivaates päise alamreal, kõrvutuses iga poole tööriistaribal). Pildijada üksus → `kind: 'image'`, teose lehe üksus → `kind: 'page'`. „Kõrvuta" jääb päises ainsaks täidetud nupuks (`bg-primary-600 text-white`).
  - Pisipildiribadel (`ExemplarImageModal`, `Strip`) ja `ExemplarMaterial` ruudustikus kollane täpp (`data-testid="note-dot"`, `absolute top-1 right-1 w-2 h-2 rounded-full bg-amber-400`, `title` = `exemplarNote.dot` / `exemplarNote.pageDot`), kui `it.note` või `it.commentCount`.
  - `ExemplarImageModal` klahvikuular: `TEXTAREA`/`INPUT`/`SELECT` sihtmärgil ei tee midagi (nagu kõrvutus).
  - `ExemplarPage`:
    - laeb `fetchExemplarNotes(workId, authToken)` andmete kõrval (ebaõnnestumine = tühjad loendid, mitte viga); lehejadadele `withPageComments`.
    - hoiab `work` objekti (`getWorkMetadata`) → `workspaceHref = canEditWork(user, work) ? stem => `/work/${workId}/${page_numbers[stem]}?notes=add` : undefined`.
    - `saveImageMeta(eid, imageId, base, draft)`: `fetchExemplarImages` → `planImageMetaSave` → `write`: `patchExemplarImages(…, plan.revision, plan.images, authToken, { noteImageId: imageId })`, `storeManifest`, teade `exemplarNote.saved` (või `git_committed === false` hoiatus); `ManifestConflictError` → `planImageMetaSave(e.current, …)` ja `conflict` → `{ok:false, fresh}`, `write` → üks kordus; `conflict` → `{ok:false, fresh}`; `gone` → teade `exemplarNote.gone`, manifest uuesti; `noop` → `{ok:true}`.
    - valvur: ÜKS `useUnsavedChangesGuard({ isDirty: listDirty || noteDirty, onSave: noteDirty ? () => noteSaveRef.current?.() ?? Promise.resolve(true) : () => listRef.current?.saveDraft() ?? Promise.resolve(true) })`; `setImage`, `setCompare`, `closeCompare`, `openCompare` ja suure pildi sulgemine käivad `runGuarded(...)` kaudu (`?cmp=`/`?image=` vahetus jääb sama `pathname`-i alla, blocker seda ei püüa).
    - `savePair` ei muutu (Task 4 `patchExemplarImages` jätab `note`-i niikuinii välja).
- [ ] **Step 4:** Sama käsk → PASS; `npx vitest run src/components/exemplars src/pages` → PASS.
- [ ] **Step 5: Käsitsi kontroll** tootmisandmetega (tunnel + `npm run dev`, CLAUDE.md): `/work/<id>/exemplar/<eid>` — täpp, pildivaate nupp, kõrvutuse mõlemad pooled, noolega pildi vahetus mustandiga → `UnsavedChangesDialog`. **Ära salvesta sisselogituna**, kui pole nõus tootmisse kirjutama.
- [ ] **Step 6:** Commit `feat(eksemplar): märge pildivaates, kõrvutuses ja ruudustikus (#888)`.

---

### Task 7: Frontend — töölaua „Eksemplaride märkmed"

**Files:**
- Create: `src/components/editor/ExemplarNotesBlock.tsx`
- Create: `src/components/editor/useExemplarNotes.ts`
- Modify: `src/components/editor/AnnotationsTab.tsx` (plokk lehe kommentaaride all, juhise loendur, `?notes=add`)
- Modify: `src/components/editor/initialTab.ts` + `src/components/TextEditor.tsx` (`?notes=add` → `annotate`)
- Modify: `src/locales/{et,en}/workspace.json` (`exemplarNote.workspaceTitle` „Eksemplaride märkmed" / „Exemplar notes", `exemplarNote.openCompare` „Ava kõrvutus" / „Open comparison")
- Test: `src/components/editor/__tests__/ExemplarNotesBlock.test.tsx`, `src/components/editor/__tests__/initialTab.test.ts` (laienda/loo)

**Interfaces:**
- Consumes: `fetchExemplarNotes`, `ExemplarImageNote` (Task 4); `pageStem(page)` (`src/components/editor/useTextProposal.ts:55`).
- Produces:
  ```ts
  function useExemplarNotes(workId: string | undefined, token: string | null): Record<string, ExemplarImageNote[]>
  //   laeb korra teose kohta (võti workId); viga → {}. Moodulitasandi cache'i EI ole (kasutajapõhine).
  const ExemplarNotesBlock: React.FC<{ workId: string; stem: string; notes: ExemplarImageNote[] }>
  //   notes.length === 0 → null. Rida: `<holder> <shelfmark>: <note>` + link
  //   `/work/${workId}/exemplar/${eid}?cmp=${eid}:${image_id}~pages:${stem}`.
  function initialEditorTab(partParam: string | null, defaultTab?: string, notesParam?: string | null): EditorTab
  //   notesParam === 'add' → 'annotate'
  ```
- `AnnotationsTab`: `exemplarNotes = useExemplarNotes(work?.work_id ?? _page.work_id, authToken)[pageStem(_page)] ?? []`; plokk `PageCommentsPanel`-i järel sama `anchors.pageNotes` sees; juhise `pageNotes` loendur = `comments.length + exemplarNotes.length`; `?notes=add` korral üks kord (ref-lipp) `jump('addNote')` pärast esimest renderdust.

- [ ] **Step 1: Kirjuta testid:** `ExemplarNotesBlock` — kaks märget → kaks rida, link `href` täpselt nagu ülal; tühi → `container.firstChild === null`. `initialTab` — `initialEditorTab(null, 'edit', 'add') === 'annotate'`, `initialEditorTab(null, 'edit', null) === 'edit'`.
- [ ] **Step 2:** `npx vitest run src/components/editor/__tests__/ExemplarNotesBlock.test.tsx src/components/editor/__tests__/initialTab.test.ts` → FAIL.
- [ ] **Step 3:** Teosta.
- [ ] **Step 4:** Sama käsk + `npx vitest run src/components/editor` → PASS.
- [ ] **Step 5:** Käsitsi: paaris märkusega pildiga lehel töölaual plokk nähtav; ainult eksemplari märkega lehel juhise „Lehekülje märkmed" pill ilmub ja viib plokini; kõrvutuse link „Lisa märge töölaual" avab annotatsioonide vahekaardi kommentaarikasti fookusega.
- [ ] **Step 6:** Commit `feat(töölaud): eksemplaride märkmed lehe märkmete juures (#888)`.

---

### Task 8: Frontend — aluse vahetuse hoiatus

**Files:**
- Modify: `src/components/exemplars/PromoteDialog.tsx`
- Modify: `src/locales/{et,en}/workspace.json` (`exemplarPage.promote.notedWarning` „{{count}} pildil on märge; need jäävad ainult ajalukku" / „{{count}} images have a note; they will remain only in the history")
- Test: `src/components/exemplars/__tests__/PromoteDialog.test.tsx`

**Interfaces:**
- Consumes: `PromotePreview.noted`, `PromoteConfirmBody.confirmed_noted`, `'noted_images_changed'` (Task 4).

- [ ] **Step 1: Kirjuta testid:** eelvaade `noted: ['a','b']` → hoiatus `exemplarPage.promote.notedWarning` `count: 2`; `noted: []` → hoiatust pole; submit saadab `confirmed_noted: ['a','b']` (nii `start` kui `confirm` režiimis); 409 `noted_images_changed` värske eelvaatega → dialoog uueneb (`reconfirmPreview`) ja näitab uut arvu.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/PromoteDialog.test.tsx` → FAIL.
- [ ] **Step 3:** Hoiatus (amber, ilma kinnitusruuduta — märge on gitis alles) ja `confirmed_noted: preview.noted ?? []` kehas.
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** Commit `feat(aluse vahetus): hoiatus märkusega lähtepiltide kohta (#888)`.

---

### Task 9: ADR, väravad, PR

**Files:**
- Modify: `docs/decisions/0079-eksemplari-pildid.md` (täiendus 2026-12-03: `note` väli + liitmisleping, lugemisotspunkt `exemplar-notes`, väljapõhine konflikt kliendis)
- Modify: `docs/decisions/0089-lehestiku-asendus-ja-aluse-vahetus.md` (p 6 täiendus: `confirmed_noted`, alamhulga reegel, `removable_source_ids` üks allikas)

- [ ] **Step 1:** Kirjuta ADR täiendused (lühidalt, invariandid + põhjus).
- [ ] **Step 2:** Väravad JÄRJEST: `npm run typecheck` → 0 viga; `npm test` → kõik läbivad; `npm run lint:ci` → hoiatusi ≤ 41 (kui langes, langeta lävi `package.json`-is); `.venv/bin/pytest tests/` → kõik läbivad.
- [ ] **Step 3:** Commit `docs(adr): pildi märge ja aluse vahetuse märkmekontroll (#888)`.
- [ ] **Step 4:** Push + PR main'i vastu („#888 1. osa: eksemplari pildi märge"), kehas viide spekile ja sellele plaanile; märgi issue 1. osa checkboxid. Deploy (backend `--no-cache` + frontend rsync) alles pärast merge'i.
