# Rida pildil: Gemini reakastid teose haldusest + töölaua rea järgimine

**Issue:** #897 · **Taust ja mõõtmised:** `docs/reviews/2026-12-02-rea-joondus-vl-mudelitega.md`
(katseharu `spike/rea-jargimine`, commit 56791d42) · **Staatus:** disain kinnitatud 2026-12-03, ehitamata

## Miks

Toimetaja ja GT-kontrollija liigub pidevalt pildi ja teksti vahel ning silm kaotab koha.
Töölaual tõstetakse kursori rida pildil esile ja pilt liigub kaasa (eScriptoriumi „rida pildil“
moodi), ilma et VUTT-il oleks reatuvastust. Teine eesmärk: üle vaadatud kastidest koguneb
treeningmaterjal oma joonduse-LoRA jaoks (Qwen 3.5 9B peal eraldi adapter — OCR-LoRA on
joondusoskuse kustutanud, mõõdetud 2026-12-03).

Kastid annab **Gemini joondusena**: pilt + nummerdatud transkriptsiooniread sisse, iga rea kast
välja. See EI ole reatuvastus — ornament, initsiaal ja transkribeerimata ala ei sega.

## Eesmärgid

1. Admin käivitab teose halduses „Tuvasta read“ (kogu teos või valitud lehed) → taustatöö,
   edenemine, kulu hinnang enne käivitust.
2. Kastid salvestatakse teose kaupa gitti koos mudeli ridade tekstiga ja pildi/teksti räsiga.
3. Admin vaatab kastid lehe kaupa üle: **sobib / vigane**. See märge määrab treeningusse
   mineku ja (hiljem) kuvamise kaastöölistele.
4. Töölaual lüliti „Järgi rida pildil“: kursori rida pehme servaga heleda vööna tumendatud
   pildil, sujuv kerimine, reanumber vöö kõrval; redaktoris kursori rea number selgelt esile.
5. Partii 1 (1011 lehte, LOSS `~/Dokumendid/LLM/rea-joondus/partii/`) imporditakse samasse
   hoidlasse.

## Mitte-eesmärgid

- Kastide käsitsi muutmine (kasutaja: liiga suur töö, mitte esialgu).
- Oma mudeli treenimine (Rocket hõivatud; tehakse hiljem, see disain valmistab andmed ette).
- Interpolatsioon kastide vahel — kus kasti pole, ei näidata midagi.
- Avalikud (sisse logimata) lugejad.

## Anti-eesmärgid (rike ka siis, kui „töötab“)

- Lehe salvestus (`/save`) pühib või muudab kaste — kastid EI tohi elada lehe JSON-is.
- Pööratud/kärbitud/poolitatud/asendatud pildil näidatakse vana kasti valesse kohta.
- Kastide hoidla tõttu peab muutma lehtede muutmise teid (ADR 0049/0050/0089) — aegumine
  tuvastatakse lugemisel räsi järgi, mitte kirjutusteedes.
- Esiletõst on terava servaga kast, mis peidab poolikut sõna (kastid lõikavad vahel sõna otsast).

## Piirangud ja olemasolev kood

- **Taustatöö:** `server/jobs.py` `JobRegistry` + `page_ops_jobs.start_job` (üks töö teose kohta
  sõltumata liigist → tuvastus ja lehetoimingud välistavad teineteist; 409 topeltkäivitusel;
  olek protsessi mälus, restart → „idle“, klient näeb kettalt, mis valmis jõudis).
- **Gemini klient:** `server/ocr_providers/gemini.py` (olekuta; kordused 429/5xx, katkestus,
  `content_blocked`, `store: false`, Interactions API + `thinking_level`). Reajoondus = uus
  funktsioon samas moodulis, mitte teine klient. `GEMINI_API_KEY` puudub → funktsioon väljas
  (kehtiv seisund). Jagatud `GEMINI_MAX_INFLIGHT_REQUESTS`.
- **Git:** `data/` sisemine git; commit natiivselt (`commit_add_and_remove`-laadne), mitte
  GitPythoni `index.commit` (~2 s). ADR 0040: jälgitav fail on autoriteetne.
- **Õigused:** lugemine `can_read_work` (ADR 0031); käivitus ja ülevaatus `require_role("admin")`
  (kasutaja: „admin saab kutsuda“). NB: olemasolev Gemini OCR-tee on superadmin-only
  (`routers/reocr.py`) — reatuvastus on teadlikult admini toiming; kulu piirab hinnang +
  kinnitus enne käivitust.
- **Async:** blokeeriv I/O `async def` sees keelatud (ADR 0002).
- **i18n:** uued võtmed mõlemasse keelde (ADR 0011). **Ikoonid:** `icons.ts` (ADR 0086).
- **z-index:** täisekraani ülevaatusmodaal `z-[1300]`.

## Lähenemised (valitud: A)

| | Kus kastid elavad | Plussid | Miinused |
|---|---|---|---|
| **A ✔** | `data/{slug}/_line_boxes.json`, gitis | Raha eest tehtud ja üle vaadatud andmed versioonis ja varundatud; liigub teosega | Commit iga tuvastuse/ülevaatuse kohta; maht ~2,6 KB/lk (korpus ~30–35 MB pakitult, ~18 % praegusest `data/.git`-ist) |
| B | `state/line_boxes/{work_id}.json` | Lihtsaim | Ei ole versioonis; ülevaatustöö võib kaduda |
| C | lehe JSON | Lehe juures | `/save` liidab/kirjutab lehe JSON-i üle → kastid kaoksid vaikselt |

Kasutaja valis A (2026-12-03), küsimusega gitikoormusest — vastus mõõdetud ülal.

## Disain

### 1. Andmekuju `data/{slug}/_line_boxes.json`

```json
{
  "version": 1,
  "pages": {
    "<pildi failinimi>": {
      "image_sha256": "…",          // skaleerimata lehepildi data/{slug}/{fail}.jpg räsi (mitte
                                    // restore-original varukoopia, mitte 1600 px saadetud pilt)
      "text_sha256": "…",           // lehe .txt räsi tuvastuse hetkel
      "entry_id": "…",               // juhuslik id iga tuvastuse kohta; ülevaatus viitab sellele
      "model": "gemini-3.8-flash",
      "prompt_version": 1,
      "created_at": "…Z", "created_by": "…",
      "rows": [                      // mudelile antud read, järjekorras
        {"text": "mitlaufen kann. Die Moralität", "doc_line": 2, "kind": "main",
         "box": [0.045, 0.116, 0.952, 0.166]}      // [x0,y0,x1,y1] 0–1; null = kasti ei tulnud
      ],
      "complete": true,              // kaste == ridu
      "review": null                 // null | {"state": "ok"|"bad", "by": "…", "at": "…Z"}
    }
  }
}
```

- Võti = pildi failinimi (sama mis lehe tüvi + `.jpg`). Kirje on **aegunud**, kui praeguse
  pildi räsi ≠ `image_sha256` — siis seda ei kuvata ega treeningusse ei võeta. Orvud
  (failinime enam pole) on kahjutud; uus tuvastus koristab teose faili orvud.
- Teksti muutus EI aegu kirjet: töölaud seob ridu teksti järgi (talub sisuparandust).
  Treeningeksport võtab ainult kirjed, kus `review.state == "ok"`; `rows[].text` on täpne
  mudeli sisend, nii et praeguse teksti muutus treeningut ei riku.
- Komakohti 3 (u 0,1 % pildi mõõdust).
- **Räsi ja Gemini'le saadetud pilt tulevad SAMAST baidipuhvrist** (üks kettalt lugemine:
  räsi → skaleeri → saada). Tuvastus ei hoia `work_lock`-i ja sünkroonsed pildiendpointid
  (`transform`, `replace-image`, `restore-original` failis `routers/pages.py`) võtavad ainult
  `work_lock`-i, mitte `page_ops_jobs`-i — keset tööd pööratud lehe kirje on siis automaatselt
  aegunud ega näita kunagi valesid kaste.
- **0 reaga leht** (tühi, illustratsioon, ainult märgendid): Gemini't ei kutsuta; salvestatakse
  `rows: [], complete: true`, et korduv käivitus ja hinnang lehte uuesti ei loeks.
- **Üks normaliseerimine, üks `complete`:** parser (live ja import sama funktsioon) jätab alles
  ainult reaindeksid 1…n, iga indeksi ESIMESE esinemise; vahemikust väljas ja korduvad indeksid
  visatakse ära (arv logitakse kirjesse `dropped`). Pärast seda `complete` = igal real on kast.
  Liigne kast ei tee lehte mittetäielikuks, puuduv teeb. **Mittetäielikku lehte ei saa märkida
  `ok`-ks** (PUT → 409) — treeningusse lähevad ainult täielikud lehed.
- **Mis vajab tuvastust** (vaikimisi käivitus ja hinnang): kirje puudub VÕI on aegunud (pildi räsi)
  VÕI on tühi (`rows: []`) ja lehe praegune tekst annab nüüd ≥ 1 mudelirea (tühi leht on vahepeal
  transkribeeritud).

### 2. Ridade reegel — ÜKS reegel, kaks keelt

Mudeli read: lehe tekst rea kaupa; märgendid maha, tühikud kokku; **põhitekst ja iga `<m>…</m>`
plokk eraldi reana** (marginaalia on pildil eraldi kast); tühjad read välja.
Server (Python) koostab read tuvastusel (spike `eksport.py` `rows_of`), klient (TS) koostab
sama reegliga redaktori read sidumiseks (spike `vlmBoxes.ts` `editorRows`).
**Invariant + valvur:** ühised testjuhtumid (JSON fixture), mida jooksutavad nii pytest kui
vitest — lahknemisel jääb marginaalia sidumata. Lisa CLAUDE.md invariantide alla.
Spike juba lahkneb: `editorRows` (vlmBoxes.ts) kontrollib `main`-i ENNE märgendite eemaldamist,
`rows_of` (eksport.py) pärast — fixture peab katma: ainult-märgendiga rida (`<pb/>`), mitu `<m>`
plokki ühel real, pesastatud `<m><i>…</i></m>`, tühja `<m></m>`, `\r\n` reavahetused.

### 3. Backend

- `server/line_boxes.py`: hoidla lugemine/kirjutamine **oma teosepõhise lukuga** (taustatöö
  vahekommitid ja ülevaatuse PUT kirjutavad sama faili; `work_lock` ei sobi — töö kestab
  minuteid ja `work_lock` ei ole taassisenetav), aegumise arvutus, read (`rows_of`), git commit
  `git_ops.commit_add_and_remove` kaudu (natiivne `git commit --only`, `git_write_lock` all).
  `data/.gitignore` faili ei ignoreeri (kontrollitud).
- **Tõde = viimane commititud seis.** `commit_add_and_remove` kirjutab faili enne commitit ja
  vea korral taastab ainult indeksi ja kustutatud failid — uus sisu jääb tööpuusse ja koondvaade
  näitaks lehti valmis. Seepärast: (1) commiti vea korral taastab `line_boxes` faili HEAD-ist
  (või kustutab, kui HEAD-is pole) samas lukus ja viskab edasi; (2) serveri käivitusel (lifespan,
  enne päringuid) leiab `git_ops.uncommitted_paths`-iga commitimata `_line_boxes.json` failid
  (restart keset kirjutust) ja taastab need HEAD-ist, logiga. Valmis jõudnud, aga commitimata
  lehed tuvastatakse siis uuesti.
- `server/ocr_providers/gemini.py`: `align_lines(image_bytes, rows) → (boxes, usage)`.
  Prompt = spike `vlm_lines.py` `PROMPT_STD` (Gemini kuju `[ymin,xmin,ymax,xmax]` 0–1000);
  leebe parsimine **koos `paranda.py` parandusega** (5 arvu = i+kast, 4 arvu = kast, rida
  järjekorrast; kordused maha). Pilt pikem külg 1600 px (nagu partii 1).
  `thinking_level`: partii 1 jooksis `generateContent` vaikemõtlemisega; vale JSON tekkis
  just mõtlemiseta vastustes. **Ehitaja kontrollib** Interactions API-ga 10–20 partii-lehel,
  milline tase annab sama täielikkuse (eesmärk ≥ 99 % täielikke) — seade
  `GEMINI_ALIGN_THINKING_LEVEL` (ADR 0021: üks nimi ühe seade kohta).
- Taustatöö liik `line_boxes` samas registris mis `page_ops` (välistavad teineteist).
  **Gemini semafor** `_GEMINI_SEMAPHORE` elab praegu `server/reocr_ops.py:190` → tõsta
  `ocr_providers/gemini.py`-sse (või ühisesse moodulisse), et OCR, tõlge ja reatuvastus jagaksid
  sama lage. Töö sisene paralleelsus `GEMINI_ALIGN_PARALLEL` (vaikimisi
  `max(1, GEMINI_MAX_INFLIGHT_REQUESTS - 1)`), et pealkirjatõlge (15 s timeout) ei jääks ootama.
- **Haldusvaate tööliik:** `line_boxes` saab `WorkManage.followJob`-is ja `jobKind.ts`-is OMA
  haru. Praegu käsitleb `followJob` iga PDF-ist erinevat liiki lehetoiminguna ja selle lõpp
  tühjendab ootel pöörete/kärbete/poolituste plaani — reatuvastuse lõpp EI TOHI plaani puudutada
  (ADR 0074 loogika: klient jälgib ainult oma liiki tööd). `resumeFollower` / `jobConflictAction`
  testid laiendada.
- **Katkestamine:** `JobRegistry`-l praegu katkestamist pole → lisada (lipp registris, mida töö
  kontrollib iga lehe ees ja mis antakse Gemini `should_cancel`-ina). Katkestatud töö lõpeb olekus
  `cancelled`, valmis jõudnud lehed on salvestatud ja commititud (osaline tulemus kehtib).
  Ebaõnnestunud/mittetäielik leht → üks kordus; ikka mittetäielik → salvestatakse
  `complete: false` (nähtav ülevaatuses). `content_blocked` → leht vahele, loendis.
  Commit: üks commit töö lõpus (ja vahekommit iga N lehe järel, et restart ei kaotaks palju).
- Endpointid:
  - `GET /admin/work/{id}/line-boxes` → koondvaade: `gemini_enabled` (admin ei saa seda
    superadmin-only `GET /admin/ocr/providers`-ist), iga lehe olek (puudub / olemas / aegunud /
    mittetäielik / ok / vigane, ridu, kaste) — lehekaartide märgid ja ülevaatuse filter ühe päringuga.
  - `POST /admin/work/{id}/line-boxes/estimate` `{pages?, redo?}` → samad valikud mis käivitusel
    (POST, sest lehtede loend võib olla pikk): lehti, 0-realisi, hinnanguline kulu (keskmine lehe
    kulu partii 1-st: 1 845 sisend + 1 773 väljund+mõtlemine tokenit; hinnad konfis).
  - `POST /admin/work/{id}/line-boxes` `{pages?: [failinimi], redo?: bool}` → start (409 kui
    teose töö käib); vaikimisi ainult lehed, millel kehtivat kirjet pole.
  - `POST /admin/work/{id}/line-boxes/cancel` → katkestab AINULT `line_boxes` liiki töö; teise
    liigi töö või idle → 409 (lehetoimingut ega PDF-tööd ei tohi selle kaudu katkestada).
  - `GET /admin/work/{id}/line-boxes/status` (sama register mis page-ops status).
  - `PUT /admin/work/{id}/line-boxes/review` `{file, entry_id, state: "ok"|"bad"|null}` → üks
    commit. Hoidla luku all: kirje `entry_id` ≠ saadetud (vahepeal tehti uus tuvastus) → **409**;
    aegunud kirje (pilt muutunud) → 409; `ok` mittetäielikule → 409; puuduv → 404. Nii ei saa
    märge minna kastidele, mida admin ei näinud.
  - `GET /works/{id}/line-boxes/{file}` → lehe kirje, kui `can_read_work` ja kasutaja roll ≥
    `LINE_FOLLOW_MIN_ROLE`; aegunud → `{"stale": true}`; puudub → 404. Admin näeb kõiki;
    alla admini ei näidata `review.state == "bad"` kirjeid.
- `server/config.py`: `LINE_FOLLOW_MIN_ROLE = "admin"` (katseperiood; hiljem `contributor`
  ühe muudatusega), Gemini hinnad hinnangu jaoks.
- **Frontend ei dubleeri rollireeglit:** server annab valmis tõeväärtuse `line_follow_enabled`
  (kasutaja konto/seadete vastuses, nt `GET /account`), töölaud näitab lülitit selle järgi.

### 4. Haldus (frontend, `/work/:id/manage`)

- Nupp „Tuvasta read“ (admin, ainult kui Gemini võti on seadistatud): kinnitus hinnanguga
  („N lehte, u X $“), siis edenemisriba nagu lehetoimingutel. Valitud lehtede kaudu ka osaline.
- Lehekaardil märk: kastid puuduvad / olemas / aegunud / üle vaadatud ok / vigane / mittetäielik.
- **Ülevaatusvaade** (täisekraani modaal `z-[1300]`): leht pildina, kõik kastid peale
  joonistatud (reanumbriga), all nupud **Sobib** / **Vigane** + klaviatuur (1/2, ←/→ leht),
  filter „ainult üle vaatamata“. Kastide muutmist EI ole.

### 5. Töölaud

- Lüliti „Järgi rida pildil“ pildiriba nupuna (vaikimisi väljas, olek localStorage'is), nähtav
  ainult kui serveri `line_follow_enabled` on tõene. **Juhitud režiimis** (`view`/`onViewChange`,
  eksemplaride kõrvutus) on rea järgimine välja lülitatud — ei kakle `onViewChange`-iga. Kastid tulevad lehe kaupa `GET …/line-boxes/{file}`
  (laetakse lüliti sisse lülitamisel ja lehevahetusel; lehevahetus ei monteeri redaktorit
  maha — ADR 0010).
- **Esiletõst:** SVG mask üle pildi: tumendus (≈ 45 % must) + kursori rea vöö, mis on kastist
  laiem/kõrgem (ehitaja valib varu, alustuseks ±2 % laiust, ±35 % rea kõrgust) ja **hägustatud
  servaga** (`feGaussianBlur` maskis) — mitte raam. Vöö vasakul väike reanumbri silt.
  Vöö liikumine ja pildi kerimine **sujuvalt** (CSS transition / interpolatsioon ~150–250 ms).
  Transition rakendub AINULT automaatsele fookusenihkele — mitte kasutaja lohistamisele/suumimisele
  ega `prefers-reduced-motion: reduce` korral (ImageViewer kontrollib seda juba,
  `prefersReducedMotion()`).
- **Fookus mõlemas teljes:** pilt nihkub nii, et aktiivne vöö on vaates — vertikaalselt ülemise
  kolmandiku kohal (nagu spike'is) JA **horisontaalselt** (spike nihutas ainult y-telge). Topeltlehel
  hüppab kursor 1. ja 2. lehekülje vahel; suurendatud vaates jääks teise veeru rida muidu vaatest
  välja. Reegel: kui vöö mahub vaatesse, nihuta minimaalselt nii, et ta on tervikuna nähtav (varuga);
  kui vöö on vaatest laiem, joonda rea ALGUS vaate vasaku serva lähedale (lugemine algab sealt).
  Suurendust automaatselt EI muudeta — see on kasutaja valik. Kasutaja enda lohistamine/suumimine
  ei käivita fookust; järgmine kursori reavahetus käivitab.
- **Redaktor:** kui lüliti on sees, saab `.cm-activeLineGutter` aktsentvärvi ja paksu kirja
  (praegu `#f3f4f6`, peaaegu nähtamatu). Klass redaktori konteinerile, mitte CodeMirrori uus laiendus.
- **Kastid seotakse tegelikult kuvatud pildiga.** Kastivastus kannab `image_sha256`. Töölaud
  laeb pildi `<img src>`-ga; vöö kuvatakse alles siis, kui sama URL-i (brauseri vahemälust,
  `fetch` + `crypto.subtle.digest`) räsi == `image_sha256`. Teises sakis pööratud pilt + uus
  tuvastus ei saa nii panna uusi kaste vanale pildile. Sama reegel ülevaatusmodaalis (pilt ja
  kastid laetakse eraldi) — ja modaal saadab ülevaatusel kaasa nähtud kirje `entry_id`.
- **Sidumine:** spike `matchLines` (järjestust säilitav DP, Dice tähepaaridel, lävi 0,5) +
  `editorRows`; kursori doc-rea mudelirida — põhitekst eelistatud, siis marginaalia. Partii 1
  peal 31 838 reast 1 vale. Kursor reale ilma vasteta → vööd ei ole (tumendus kaob).
- Redaktor → vaataja side: spike `lineFollowStore.ts` (moodulitasandi pood,
  `useSyncExternalStore`), `publishEditorState` `useCodeMirrorLifecycle` updateListeneris;
  `workId`/leht tulevad vaatajale prop'idena (spike'i `useParams` häkk välja).

### 6. Partii 1 import

Ühekordne skript `scripts/archive/rea_joondus/impordi_partii.py` (PR kaudu, mälureegel:
serveriskriptid repo kaudu), jookseb serveris konteineris: loeb LOSSist toodud `out_gemini/` +
`in/*.meta.json`, kirjutab `line_boxes.py` kaudu. Kirje võetakse ainult siis, kui praeguse
`.txt` räsi == `text_sha256` JA **praegune pilt vastab partiis Gemini'le saadetud pildile**:
praegusest lehepildist tehakse sama eeltöötlus (pikem külg 1600 px) ja võrreldakse partii
`in/*.jpg`-ga pikslite järgi (JPEG uuesti kodeerimine muudab baite — nt vähendatud halltoonis
keskmine absoluutne erinevus alla läve; sama mõõduga asendus või 180° pööre ei läbi). Mõõtude
võrdsus üksi EI piisa. Vastavust ei saa tõendada → leht jäetakse importimata (tuvastatakse hiljem
uuesti). `image_sha256` arvutatakse impordil praegusest failist alles pärast vastavuse tõendamist. Kuvamiseks vajalik `rows[].text` tuleb `.lines`-ist. `review: null`. `complete` sama
üldreegliga mis live-parseris (kõigil ridadel kast; liigsed kastid = mittetäielik) — kuus teadaolevalt
lahknevat lehte langevad sinna ilma erikäsitluseta. Üks commit teose kohta (või üks kokku).

### 7. ADR

Uus ADR „Reakastid: eraldi hoidla gitis, aegumine pildi räsi järgi“ — andmekuju, ridade
reegel kahes keeles (invariant), kuvamise rolliseade, teksti muutus ei aegu.

## Minu otsused (kontrolli)

- **Privaatkogud on lubatud — admin otsustab käivitamisega** (kasutaja otsus 2026-12-03). Kogupõhist
  keeldu ega lubatud kogude nimekirja ei ole.
- Ülevaatus lehe kaupa (ok/vigane), mitte rea kaupa.
- Alla admini ei kuvata `bad` kirjeid; üle vaatamata kirjeid kuvatakse.
- Rea tekst salvestatakse hoidlasse (vajalik sidumiseks pärast teksti muutmist ja treeninguks).
- Reanumbri silt pildil vöö kõrval (lisaks redaktori servaribale).

## Kontrollitud: töötab lisatööta

- Viimaste muudatuste voog (`git_ops.py` ~1585) võtab ainult `.txt` ja `_metadata.json` —
  `_line_boxes.json` commitid ei risusta avalikku logi.
- Sitemap / bot-HTML vahemälu (`text_reading.py:78`) jätab `_`-algusega failid vahele —
  `work_latest_mtime` ei muutu.
- `data/.gitignore` faili ei ignoreeri.

## Ehitajale jäetud

- Täpne varu ja hägususe raadius esiletõstel (proovida kurrendil ja trükisel).
- Vahekommiti sagedus; paralleelsus töö sees.
- Ülevaatusvaate paigutus; kas lehekaardi märk on ikoon või tekst.
- Testid: hoidla (aegumine, orvud, review), parser (sh `paranda` juhtumid toorvastustest
  `out_gemini.toores/`), ridade reegli ühine fixture, endpointide õigused (sh `bad` peitmine
  alla admini, `LINE_FOLLOW_MIN_ROLE`), sidumine (vitest).

## Lahtine pärast seda tööd

- Kaastööliste kuvamine (`LINE_FOLLOW_MIN_ROLE` → `contributor`) pärast katset.
- Treeningeksport ja joonduse-LoRA (Rocket vabanedes).
- Hiljem võimalik: modaal „pildiriba + rida üksteise all“ (eScriptoriumi stiil).
