# Eksemplari piltide haldus ilma nimekirjata (#888, 2. osa) — teostusplaan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** „Muuda pilte" nimekiri (`ExemplarImageEditor`) kaob; eksemplari piltide järjestamine ja kustutamine käib ruudustikus valikurežiimi ja hõljuva tegevusriba kaudu nagu teose halduses, üleslaadimine oma dialoogis.

**Architecture:** Puhas loogika (`exemplarImageOrder.ts`) hoiab valiku, järjekorra mustandi, mustandi ühtlustamise uue manifestiga, PATCH-i koostamise värskest manifestist ja järjestikuse kustutuse. Ploki liigutus kasutab olemasolevat `utils/blockReorder.ts` (`computeBlockMoveOrder`) pildi-ID-dega. `ExemplarMaterial` hoiab olekut ja renderdab ruudustiku + `ExemplarImageActionBar` (esitluslik, `FloatingActionBar` peal) + `AddImagesDialog`; järjekorra mustand registreeritakse `ExemplarPage` ühises valvuris.

**Tech Stack:** React 19 + TypeScript, vitest (+ jsdom), i18next. Server ei muutu (olemasolevad `PATCH …/images`, `DELETE …/images/{image_id}`, `POST …/images`).

**Spec:** `docs/superpowers/specs/2026-11-27-eksemplari-pildi-marge-design.md` — jaotis „2. osa — piltide haldus ilma nimekirjata". 1. osa on tootmises (PR #899, #900).

## Global Constraints

- Koodikommentaarid eesti keeles.
- **Anti-eesmärk:** uut järjestamisvõtet (lohistamine, nooled) EI tule — SAMA mudel mis `WorkManage`: valik (klõps, Shift+klõps vahemik) → „Liiguta [nr] pildi järele" → mustandjärjekord → „Salvesta järjekord" / „Tühista muudatused".
- Väljaspool valikurežiimi avab klõps suure pildi nagu praegu (lugeja käitumine ei muutu); valikurežiim ainult toimetajale (`canEdit`).
- Kustutus: olemasolev `DELETE …/images/{image_id}` järjest, iga järgmine eelmise vastuse revisjoniga; tõrke korral peatub, teade ütleb mis kustutati ja mis jäi, manifest laetakse uuesti. Salvestamata järjekorra ajal on kustutus blokeeritud (tekst `manage.bulkDelete.draftBlocked`).
- Järjekorra salvestus: mustand hoiab AINULT pildi-ID-sid; salvestusel laetakse VÄRSKE manifest ja ülejäänud väljad tulevad sealt; märget ei saadeta (`patchExemplarImages` ilma `noteImageId`-ta jätab `note`-i välja — server säilitab).
- Tegevusriba `z-[1100]` (päise all) — kasuta olemasolevat `components/pagePrep/FloatingActionBar`.
- „Lisa pilte" = väike dialoog (failid + allikaliik/viide), modaal `z-[1300]`.
- Silti ja paari nimekirjas enam muuta ei saa: silt käib märke hüpikaknas (1. osa), paar kõrvutuses. Litsentsi/allika käsitsi muutmine kaob kasutajaliidesest (andmed jäävad).
- i18n et + en korraga; natiivseid dialooge ei kasutata (`useConfirm`/`useNotify` või riba sees kinnitusrida); ikoonid tähendusega `icons.ts`-ist (`Trash2`, `X`, `Upload` on neutraalsed).
- Mälu: väravad järjest; iteratsiooni ajal `npx vitest run <fail>`.

## Review Focus

1. **Pilte lisatakse (Lisa pilte / ADA import), kui järjekorra mustand on ootel** — ootus: mustand säilib, uued pildid lõppu. → Task 1 test `reconcileOrder` + Task 4 test.
2. **Teine kasutaja kustutas või lisas pildi mustandi ajal** — ootus: salvestus ei kirjuta vale loendit; teade, mustand ühtlustatud, kasutaja salvestab uuesti. → Task 1 `buildOrderPatch` → `null`; Task 4 test.
3. **Üle 24 pildi ja valikurežiim** — ootus: valikurežiimis on kõik pildid nähtaval (muidu ei saa valida ega sihtnumbrit näha). → Task 4 test.
4. **Eksemplari vahetus või lehelt lahkumine järjekorra mustandiga** — ootus: sama `UnsavedChangesDialog`; „Salvesta ja jätka" salvestab järjekorra. → Task 4 lehetest.
5. **Kustutus ebaõnnestub teisel pildil kolmest** — ootus: esimene on kustutatud, teade loendab, valikust kaob ainult kustutatu, manifest värske. → Task 1 test + Task 4 test.

---

### Task 1: Puhas loogika — valik, mustand, PATCH, järjestikune kustutus

**Files:**
- Create: `src/components/exemplars/exemplarImageOrder.ts`
- Test: `src/components/exemplars/__tests__/exemplarImageOrder.test.ts`

**Interfaces:**
- Consumes: `computeBlockMoveOrder`, `VisiblePage` (`src/utils/blockReorder.ts`); `ExemplarImage`, `ExemplarManifest` (`src/services/exemplarImagesService.ts`).
- Produces:
  ```ts
  /** Klõps / Shift+klõps (vahemik ankrust nähtavas järjekorras). Tagastab uue valiku. */
  function toggleSelection(prev: Set<string>, order: string[], id: string, shift: boolean, anchor: string | null): Set<string>
  function toVisible(order: string[]): VisiblePage[]              // filename = pildi id, visiblePageNum = i + 1
  function changedCount(saved: string[], draft: string[]): number  // mitu ID-d on teisel positsioonil
  /** Mustand uue manifesti peale: kadunud ID-d ära, uued lõppu serveri järjekorras. */
  function reconcileOrder(draft: string[], fresh: string[]): string[]
  /** Värske manifesti pildid mustandi järjekorras; ID-hulgad erinevad → null (keegi muutis). */
  function buildOrderPatch(fresh: ExemplarManifest, draft: string[]): ExemplarImage[] | null
  /** Pildid mustandi järjekorras (ruudustiku kuvamiseks). */
  function applyOrder(images: ExemplarImage[], draft: string[] | null): ExemplarImage[]
  type DeleteOutcome = { deleted: string[]; manifest: ExemplarManifest | null; failed: { id: string; error: unknown } | null };
  /** Järjest: iga kutse eelmise vastuse revisjoniga; esimese tõrke järel peatub. */
  async function deleteSequentially(ids: string[], revision: number,
    del: (id: string, revision: number) => Promise<ExemplarManifest>): Promise<DeleteOutcome>
  ```

- [ ] **Step 1: Kirjuta testid:**
  - `toggleSelection`: tühjast `'b'` → `{b}`; uuesti `'b'` → `{}`; ankur `'a'`, Shift `'c'` järjekorras `[a,b,c,d]` → `{a,b,c}`; Shift ilma ankruta käitub nagu klõps.
  - `changedCount(['a','b','c'], ['b','a','c']) === 2`; samad → `0`.
  - `reconcileOrder(['c','a','b'], ['a','b','c','d']) → ['c','a','b','d']`; `reconcileOrder(['c','a','b'], ['a','c']) → ['c','a']`.
  - `buildOrderPatch` värske `{revision:5, images:[a(label 'A2'),b,c]}`, mustand `['c','a','b']` → `[c, a(label 'A2'), b]` (väljad värskest); mustand `['c','a']` või värskes lisapilt `d` → `null`.
  - `applyOrder(images, null)` → muutmata; `applyOrder([a,b,c], ['c','a','b'])` → `[c,a,b]`; mustandis puuduv pilt lõppu.
  - `deleteSequentially(['a','b','c'], 3, del)`: `del` vastab revisjonidega 4, 5, 6 → `del` kutsutud `('a',3)`, `('b',4)`, `('c',5)`; tulemus `deleted: ['a','b','c']`, `manifest.revision === 6`, `failed: null`.
  - teine kutse viskab → `deleted: ['a']`, `failed.id === 'b'`, `manifest` = esimese vastus, `c`-d ei kutsuta.
  - Liigutus pildi-ID-dega: `computeBlockMoveOrder(toVisible(['a','b','c','d']), new Set(['a']), '3')` → `order: ['b','c','a','d']` (tõend, et util sobib muutmata).
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/exemplarImageOrder.test.ts` → FAIL (moodul puudub).
- [ ] **Step 3:** Teosta liidesed ülal.
- [ ] **Step 4:** Sama käsk → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): piltide järjekorra ja kustutuse puhas loogika (#888)`.

---

### Task 2: „Lisa pilte" dialoog

**Files:**
- Create: `src/components/exemplars/AddImagesDialog.tsx`
- Test: `src/components/exemplars/__tests__/AddImagesDialog.test.tsx` (jsdom)
- Modify: `src/locales/{et,en}/workspace.json` (`exemplarImages.manage.addTitle`)

**Interfaces:**
- Consumes: `uploadExemplarImages`, `UploadSource`, `ManifestConflictError` (`exemplarImagesService.ts`).
- Produces:
  ```ts
  const AddImagesDialog: React.FC<{
    workId: string; exemplarId: string; authToken: string | null;
    onUploaded: (m: ExemplarManifest) => void;   // kutsuja uuendab manifesti; dialoog sulgub
    onClose: () => void;
  }>
  ```
- Sisu = praeguse `ExemplarImageEditor` ülaosa: allika liik (`photo` | `url` | `other`, sildid `exemplarImages.editor.kinds.*`), viide (`exemplarImages.editor.uploadRef`), failivalik (`accept="image/jpeg,image/png,image/tiff"`, `multiple`, `data-testid="exemplar-upload-input"`), lohistusala + `exemplarImages.editor.dropHint`. Tühi viide → võtit ei saadeta. Laadimise ajal sisendid keelatud; `git_committed === false` → hoiatus `exemplarImages.editor.notCommitted`; viga → `apiErrorMessage(e, t('exemplarImages.editor.error'))`. Modaal `fixed inset-0 z-[1300]`, pealkiri `exemplarImages.manage.addTitle` („Lisa pilte" / „Add images"), sulgemine X / Escape.

- [ ] **Step 1: Kirjuta testid:** failivalik (2 faili, liik `url`, viide `" https://x "`) → `uploadExemplarImages('w1','e1',[f1,f2],{kind:'url',ref:'https://x'},'tok')` ja `onUploaded(m)`; tühi viide → allikas `{kind:'photo'}` ilma `ref`-ita; tõrge → `onUploaded` ei kutsuta ja dialoog jääb lahti.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/AddImagesDialog.test.tsx` → FAIL.
- [ ] **Step 3:** Teosta.
- [ ] **Step 4:** Sama käsk + `npx vitest run src/locales` → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): „Lisa pilte" oma dialoogis (#888)`.

---

### Task 3: Tegevusriba

**Files:**
- Create: `src/components/exemplars/ExemplarImageActionBar.tsx`
- Test: `src/components/exemplars/__tests__/ExemplarImageActionBar.test.tsx` (jsdom)
- Modify: `src/locales/{et,en}/workspace.json` (`exemplarImages.manage.*`)

**Interfaces:**
- Consumes: `FloatingActionBar` (`src/components/pagePrep/FloatingActionBar.tsx`), `MovePreview` (`blockReorder.ts`).
- Produces (puhtalt esitluslik, nagu `PageActionBar`):
  ```ts
  interface ExemplarImageActionBarProps {
    selectedCount: number; onClearSelection: () => void;
    moveTarget: string; setMoveTarget: (v: string) => void;
    moveCanApply: boolean; moveHintText: string | null; onMove: () => void;
    orderDirty: boolean; changedCount: number; orderSaving: boolean;
    onOrderSave: () => void; onOrderDiscard: () => void;
    deleteConfirm: boolean; deleting: boolean;
    onDeleteClick: () => void; onDeleteGo: () => void; onDeleteCancel: () => void;
  }
  ```
- Riba puudub, kui `selectedCount === 0 && !orderDirty`. Read (ülevalt alla, `PageActionBar` kuju): kustutuse kinnitusrida (punane, `exemplarImages.manage.deleteConfirm` + `manage.bulkDelete.button` + `common:buttons.cancel`); järjekorra rida (amber, `exemplarImages.manage.changedSummary`, `manage.reorder.discard`, `manage.reorderSave`); valikurida (`exemplarImages.manage.selected`, X `exemplarImages.manage.clearSelection`, sisend `type="text" inputMode="numeric"` placeholder `manage.move.placeholder` + silt `exemplarImages.manage.moveLabel` + nupp `manage.move.button`, vihje; paremal „Kustuta valitud" `manage.bulkDelete.button`, keelatud kui `orderDirty`, `title` = `manage.bulkDelete.draftBlocked`).
- i18n (et / en): `exemplarImages.manage.select` „Vali" / „Select"; `selectDone` „Valmis" / „Done"; `selected` „{{count}} valitud" / „{{count}} selected"; `clearSelection` „Tühista valik" / „Clear selection"; `moveLabel` „pildi järele" / „after image"; `anchorInSelection` „Sihtpilt on valikus; ploki lõppu viimiseks kasuta {{end}}." / „The target image is selected; use {{end}} to move the block to the end."; `changedSummary` „{{count}} pildi asukoht erineb salvestatud järjekorrast" / „{{count}} images differ from the saved order"; `deleteConfirm` „Kustutada {{count}} pilti? Failid liiguvad prügikasti." / „Delete {{count}} images? The files go to the trash."; `deleteDone` „Kustutatud {{count}} pilti" / „Deleted {{count}} images"; `deletePartial` „Kustutati {{done}} pilti, {{left}} jäi kustutamata: {{error}}" / „Deleted {{done}} images, {{left}} were not deleted: {{error}}"; `orderSaved` „Järjekord salvestatud" / „Order saved"; `orderConflict` „Piltide loendit muudeti vahepeal. Järjekorda kohandati — kontrolli ja salvesta uuesti." / „The image list changed meanwhile. The order was adjusted — check it and save again."; `addTitle` (Task 2).

- [ ] **Step 1: Kirjuta testid:** valiku ja mustandita → `container.firstChild === null`; `selectedCount: 2` → tekst `exemplarImages.manage.selected` + „Liiguta" keelatud kui `moveCanApply: false`; `orderDirty: true` → „Kustuta valitud" keelatud ja `title === 'manage.bulkDelete.draftBlocked'`, „Salvesta järjekord" kutsub `onOrderSave`; `deleteConfirm: true` → kinnitusrida, kinnitus kutsub `onDeleteGo`.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/ExemplarImageActionBar.test.tsx` → FAIL.
- [ ] **Step 3:** Teosta + i18n.
- [ ] **Step 4:** Sama käsk + `npx vitest run src/locales` → PASS.
- [ ] **Step 5:** Commit `feat(eksemplar): piltide tegevusriba (#888)`.

---

### Task 4: Valikurežiim ruudustikus, nimekiri ära, valvur

**Files:**
- Modify: `src/components/exemplars/ExemplarMaterial.tsx`
- Modify: `src/pages/ExemplarPage.tsx` (`key={selected}` `ExemplarMaterial`-ile, järjekorra mustand ühises valvuris)
- Delete: `src/components/exemplars/ExemplarImageEditor.tsx`, `src/components/exemplars/__tests__/ExemplarImageEditor.test.tsx`
- Test: `src/components/exemplars/__tests__/ExemplarMaterial.test.tsx`, `src/pages/__tests__/ExemplarPage.test.tsx`

**Interfaces:**
- Consumes: Task 1 kõik; `AddImagesDialog` (Task 2); `ExemplarImageActionBar` (Task 3); `fetchExemplarImages`, `patchExemplarImages`, `deleteExemplarImage`.
- Produces: `ExemplarMaterial` uus prop
  ```ts
  /** Järjekorra mustand lehe valvurile: salvestus „Salvesta ja jätka" jaoks; null = mustandit pole. */
  registerOrderDraft?: (save: (() => Promise<boolean>) | null) => void;
  ```
- `ExemplarMaterial` olek: `selecting: boolean`, `selected: Set<string>`, `anchor: string | null`, `draft: string[] | null` (null = salvestatud järjekord), `moveTarget`, `deleteConfirm`, `deleting`, `orderSaving`, `addOpen`.
  - Piltide päis toimetajale: „Lisa pilte" (avab `AddImagesDialog`), „ADA import…" (nagu praegu), „Vali"/„Valmis" (`exemplarImages.manage.select` / `selectDone`, ainult piltide olemasolul). „Muuda pilte" nuppu ja `ExemplarImageEditor`-it pole.
  - Ruudustik näitab `applyOrder(manifest.images, draft)` järjekorda; valikurežiimis kõik pildid (`VISIBLE_LIMIT` ei kehti), pisipildil märkeruut (`data-testid="image-select"`) ja valitul `outline-primary-600`; klõps → `toggleSelection` (Shift = vahemik), MITTE suur pilt. Väljaspool valikurežiimi klõps avab suure pildi (praegune `onOpen`).
  - Liigutus: `computeBlockMoveOrder(toVisible(order), selected, moveTarget)`; `ok` → `draft = result.order` (valik jääb); vihje `anchorInSelection` → `exemplarImages.manage.anchorInSelection` `{end: order.length + 1}`, `invalidTarget` → `manage.move.invalidTarget`.
  - Manifest muutub (üleslaadimine, import, kustutus) → `draft = reconcileOrder(draft, ids)`; valikust kaovad puuduvad ID-d.
  - Salvesta järjekord: `fresh = await fetchExemplarImages(...)`; `buildOrderPatch(fresh, draft)` → `null` ⇒ `onManifest(fresh)`, `draft = reconcileOrder(draft, freshIds)`, hoiatus `exemplarImages.manage.orderConflict`; muidu `patchExemplarImages(workId, eid, fresh.revision, images, authToken)` → `onManifest`, `draft = null`, teade `exemplarImages.manage.orderSaved` (või `notCommitted` hoiatus). `ManifestConflictError` → sama mis `null`-haru `e.current`-iga. Tagastab `true`/`false` (valvuri jaoks).
  - Tühista muudatused → `draft = null`.
  - Kustuta valitud → kinnitusrida → `deleteSequentially([...selected] ruudustiku järjekorras, manifest.revision, (id, rev) => deleteExemplarImage(workId, eid, id, rev, authToken))` → `manifest` olemas ⇒ `onManifest`; valikust kaovad `deleted`; `failed` ⇒ teade `deletePartial` `{done, left, error: apiErrorMessage(...)}` (`'error'`) ja manifest laetakse uuesti (`onImported()` — laeb manifesti + andmed); muidu `deleteDone` (`'success'`). Keelatud, kui `draft !== null`.
  - `registerOrderDraft?.(draft ? () => saveOrder() : null)` effectis; unmount'il `null`.
- `ExemplarPage`: `<ExemplarMaterial key={selected} …>`; `orderSaveRef` + `orderDirty` olek; `useUnsavedChangesGuard({ isDirty: listDirty || noteDirty || orderDirty, onSave })`, kus `onSave` salvestab märkemustandid → järjekorra (kui `orderDirty`) → kirje (kui `listDirty`), esimene `false` katkestab. `guardNote` jääb ainult märkemustandi peale (pildi avamine järjekorra mustandit ei kaota).

- [ ] **Step 1: Kirjuta testid** (`ExemplarMaterial.test.tsx`, toimetaja, 6 pildiga manifest `a…f`; mocki `exemplarImagesService`):
  - `test('valikurežiimis klõps valib, väljaspool avab pildi')` — enne „Vali": klõps → `onOpen`; pärast: klõps ei kutsu `onOpen`, `image-select` märgitud.
  - `test('Shift+klõps valib vahemiku')` — klõps `b`, Shift+klõps `d` → riba tekst `selected:{"count":3}`.
  - `test('liiguta 1 pildi järele → mustand ruudustikus, salvestus saadab värske manifesti järjekorras')` — vali `a`, siht `3`, „Liiguta" → ruudustiku järjekord `b,c,a,d,e,f`; `fetchExemplarImages` annab värske (revision 7, `b` sildiga `B2`) → „Salvesta järjekord" → `patchExemplarImages('w1','e1',7,[b(B2),c,a,d,e,f],'tok')`.
  - `test('teine kasutaja kustutas pildi mustandi ajal → kirjutust ei toimu, mustand ühtlustatud')` (Review Focus 2) — värske manifest ilma `f`-ita → `patchExemplarImages` ei kutsuta, `onManifest(fresh)`, hoiatus.
  - `test('pildi lisamine mustandi ajal: uus lõppu, mustand säilib')` (Review Focus 1) — rerender manifestiga `[a…f, g]` → järjekord `b,c,a,d,e,f,g`.
  - `test('valikurežiimis kõik 30 pilti nähtaval')` (Review Focus 3).
  - `test('kustutus peatub teisel tõrkel')` (Review Focus 5) — vali `a,b,c`; `deleteExemplarImage` 1. ok (rev 3), 2. viskab → `onManifest` revisjoniga 3, teade `deletePartial`, valik = `{b, c}`.
  - `test('järjekorra mustandi ajal kustutus keelatud')`.
  - `test('„Muuda pilte" nuppu ei ole, „Lisa pilte" avab dialoogi')`.
  - `ExemplarPage.test.tsx`: `test('järjekorra mustand → valvur määrdunud ja „Salvesta" salvestab järjekorra')` (Review Focus 4) — admin, liiguta pilt, `guard.opts.isDirty === true`, `await guard.opts.onSave()` → `patchExemplarImages` kutsutud.
- [ ] **Step 2:** `npx vitest run src/components/exemplars/__tests__/ExemplarMaterial.test.tsx src/pages/__tests__/ExemplarPage.test.tsx` → uued FAIL.
- [ ] **Step 3:** Teosta `ExemplarMaterial` + `ExemplarPage` muudatused; kustuta `ExemplarImageEditor.tsx` ja selle test. Eemalda i18n-ist võtmed, mida enam ükski fail ei kasuta (`grep -rn "exemplarImages.editor\.<võti>" src` iga kandidaadi kohta: `sourceRef`, `license`, `label`, `page`, `moveUp`, `moveDown`, `delete`, `deleteConfirm`, `save`, `saved`, `importOnlyLicense`, `exemplarPage.editImages`) — mõlemast keelest korraga.
- [ ] **Step 4:** `npx vitest run src/components/exemplars src/pages src/locales` → PASS; `npm run typecheck` → 0 viga.
- [ ] **Step 5: Käsitsi** (tunnel + dev, CLAUDE.md): `/work/m5hafb/exemplar/p8ph1g` — „Vali", Shift-vahemik, liiguta, riba tekstid, „Tühista muudatused". **Salvestust ja kustutust tootmisse ei tehta ilma kasutaja loata.**
- [ ] **Step 6:** Commit `feat(eksemplar): piltide valik ja tegevusriba ruudustikus, nimekiri kadunud (#888)`.

---

### Task 5: ADR, väravad, PR

**Files:**
- Modify: `docs/decisions/0079-eksemplari-pildid.md` (täiendus: kasutajaliides — järjestamine/kustutamine valikurežiimis, silt märke hüpikaknas, paar ainult kõrvutuses, litsentsi/allika käsitsi muutmine kasutajaliideses puudub)
- Modify: `docs/superpowers/specs/2026-11-27-eksemplari-pildi-marge-design.md` (**Seis:** 1. ja 2. osa teostatud)

- [ ] **Step 1:** Kirjuta ADR täiendus ja speki seis.
- [ ] **Step 2:** Väravad JÄRJEST: `npm run typecheck` → 0; `npm test` → kõik läbivad (worktree symlingi korral teadaolev `HistoricalMapLayer.cleanup` erand — kontrolli põhikaustas); `npm run lint:ci` → ≤ 41 hoiatust.
- [ ] **Step 3:** Commit `docs(adr): eksemplari piltide haldus valikurežiimis (#888)`.
- [ ] **Step 4:** Push + PR main'i vastu („#888 2. osa: piltide haldus ilma nimekirjata"). Merge, deploy ja issue linnukesed ainult kasutaja loal.
