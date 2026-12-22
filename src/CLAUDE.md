# Frontend — invariandid

Redaktor: `components/editor/CLAUDE.md`. Pildiredaktorid: `components/pagePrep/CLAUDE.md`. Isikud: `server/prosopography/CLAUDE.md`. Üleslaadimise viisard: `server/upload/CLAUDE.md`. Töökollektsioonid ja fraktuur: `server/CLAUDE.md`.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

**i18n (ADR 0011)** — `fallbackLng` on VÄLJAS: uus võti tuleb lisada **mõlemasse keelde korraga**,
muidu katkeb build. Kaks valvurit: `localeParity.test.ts` (et/en võtmestik identne) ja
`translationKeysResolve.test.ts`. Uus nimeruum → `src/locales/namespaces.ts` (MITTE `i18n.ts`,
selle import käivitab init'i). Keeletuvastus käib enne init'i `utils/detectLanguage.ts`-is.

```tsx
const { t } = useTranslation(['workspace', 'common']);
t('tabs.edit'); t('common:status.Valmis');
```

**Lehe vahetus (ADR 0010)** — lehepööre sama teose sees EI monteeri CodeMirrorit maha.
Programmaatiline dokumendi asendus peab kandma `pageSwapAnnotation`-it (`editorAnnotations.ts`),
ja see **EI TOHI olla `Transaction.userEvent`** (muidu hakkavad sanitiseerijad kettalt laetud
teksti muutma). Komponendisisene olek, mis varem lähtestus remountiga (`isDirty`, `saveError`,
kerimispositsioon), tuleb lehevahetuse effectis **selgesõnaliselt** lähtestada. Üldisemalt:
remount on vaikiv olekulähtestaja — early-returni eemaldamisel auditeeri kogu komponendi olek.
Peegelpilt (ADR 0060): Workspace'i lehe-effecti perioodiliselt muutuv dep (Meili token,
sessioon, kasutaja) EI TOHI juba laetud lehte uuesti laadida — laadimise võti on
`pageLoadKey` (teos + leht + viewer-token); sama lehe uuendus käib otse `setPage`-iga.

**Aktiivne kogu URL-is (ADR 0038)** — kogu sünkroniseerimine URL-i ja `CollectionContext`-i
vahel elab AINULT `useCollectionUrlSync`-is; suuna otsustab puhas `decideCollectionSync`
(`src/contexts/collectionSync.ts`). Ära lisa lehele oma vastassuunalist effecti: kaks
tingimusteta peeglit reageerivad teineteise EELMISELE väärtusele ja ühe sammu faasivahest
sünnib lõputu URL-i vahetus (#333). Omaksvõtt (URL → kontekst) EI kirjuta URL-i tagasi.
Leht lähtestatakse 1-le ainult päris vahetusel, mitte peegeldusel ega katkise lingi
parandusel. Töökollektsioon käib SAMA otsustaja kaudu ühe tokenina
(`all` | `<kogu-id>` | `s:<kogu-id>`) — teist efekti `?set=` jaoks EI lisata.
Püsikogu token on **paljas id**, mitte `c:<id>`: `agreed` võrdleb URL-ist loetud
tokenit kirjutatuga ja kaks eri kuju ei jõuaks kunagi püsipunkti.

**Eksemplari leht (ADR 0079 p 3 täiendus, spets `2026-11-10-eksemplari-leht-design.md`)** —
`/work/:id/exemplar/:eid?` (`:eid` = id või `pages`). Eksemplari kirje toimetamine käib AINULT
`ExemplarList`-is (vormi loogika `exemplarDraft.ts`); metaandmete modaalis on ainult viiterida.
Rida „Teose lehed" (alus märkimata) EI OLE eksemplar. Leheloend ja paari kehtivus tulevad
`GET /works/{id}/exemplars` vastusest (`page_numbers` = KÕIK tüved, `page_files` = failinimed,
kettalt), MITTE Meilist. Paar, mille tüve loendis pole, on paari puudumine. Paaride koristus
(`exemplar_images.prune_dangling_pairs`, kutsub `refresh_work_mentions`) võtab AINULT
`metadata_lock`-i — `work_lock` ei ole taassisenetav ja kutsuja hoiab seda. Poolitus paari ei
jaota; lehestiku asendus eemaldab kõik paarid enne sisu asendamist. Transkriptsiooni aluse vahetus
(ADR 0089 p 6) käib `server/promote.py` + lehestiku asenduse kaudu; `former_pages` on serveri
sisemine pildiallika liik (klient ei saa seda saata). `ImageViewer` ilma `view`
propita käitub nagu alati (töölaud); kõrvutus kasutab juhitud režiimi.

**Markdown (ADR 0008)** — vabateksti väljad (Märkmed, Elulugu) kasutavad `MarkdownEditor` +
`MarkdownView`. **Ei mingit `rehype-raw`-i**, toores HTML escape'itakse; renderduv DOM on
allow-list (`p, strong, em, del, a, ul, ol, li, h1-h3, blockquote, code, br`), `urlTransform`
blokeerib `javascript:`. GFM on sees AINULT autolinkimiseks. See on eraldi süsteem
transkriptsiooni XML-märgendusest.

Rea alguses olev `N.` on CommonMarkis nummerdatud loendi marker — „1759. aastal…" muutus
`<ol start="1759">`-ks. `escapeAccidentalOrderedLists()` (`markdownViewHelpers.ts`) escape'ib
renderdusel markeri, kui number on ≥ 3-kohaline (aastaarv) VÕI kui plokis on ainult üks
loendirida (kuupäev). **Allikteksti EI muudeta** — teisendus elab ainult `MarkdownView`-s.

**Ikoonid (ADR 0086)** — tähendusega ikoon (muuda, märkus, annotatsioon, marginaalia, redaktor,
kärbe, poolitus, pööre, taaste …) tuleb `src/components/icons.ts`-ist semantilise nimega, MITTE otse
`lucide-react`-ist; `SquarePen`/`Pen`/`PenLine` on keelatud. Uus mõiste → `icons.ts` + ADR tabel +
valvuri `VOCABULARY` (`iconVocabularyGuard.test.ts`).

**z-index kihid** — `Header` on `sticky z-[1200]`. Täisekraani-modaal PEAB olema **`z-[1300]`**
(nagu `PageImageEditorModal`), muidu katab päis modaali ülemise serva ja sulgemisnupp kaob
väikesel ekraanil ära. Tegevusribad (`PageActionBar`, `DashboardBulkActionBar`) on `z-[1100]`
ehk teadlikult päise all. `z-50` EI OLE piisav.

**Frontend, muu** — number-sisenditel `type="text" + inputMode="numeric"` (mitte `type="number"`,
tühjendamine katki). Salvestamata muudatuste jaoks on ÜKS dialoog (`UnsavedChangesDialog` +
`useUnsavedChangesGuard`) — ära lisa uut confirm-varianti.
Redaktori salvestamata oleku otsustab AINULT redaktor (`useEditorSave.runSaveDetailed`:
redaktori tekst vs saadetud tekst mõlemas vastuseharus); Workspace ei nulli seda ise. Lahkumine
käib `handleSaveWithDrafts` kaudu (`true` = salvestatud JA midagi ei jäänud üle, D11-04). Muu tagasiside käib AINULT
`FeedbackContext`-i kaudu: kinnitus `useConfirm()` (`await askConfirm(…)`), teade `useNotify()`
(viga / `'warning'` nt `git_committed === false` / `'success'`); natiivset `alert`/`confirm`
EI kasutata (valvur `noNativeDialogsGuard.test.ts`, #672). Kerib AKEN, mitte konteiner (v.a
Workspace). `LoginModal` `isOpen` EI TOHI olla seotud `sessionExpired`-iga.
Kaardi-CSS (`leaflet.css`, `maplibre-gl.css`) imporditakse KAARDIKOMPONENDIS, mitte `index.tsx`-is —
laisk tükk laeb pärast `index.css`-i, seega `index.css` reegel, mis kirjutab üle `.leaflet-*` /
`.maplibregl-*` klassi, vajab topeltklassi (`.leaflet-tooltip.vutt-region-tooltip`), muidu võidab Leaflet.
