# CLAUDE.md

Varauusaegsete tekstide transkriptsioonitöölaud (vutt.utlib.ut.ee).
Frontend: React 19 + TypeScript + Tailwind + Vite. Backend: FastAPI + Meilisearch.
UI eesti + inglise keeles. **Koodikommentaarid eesti keeles.**

## Töökord

- **Skoop:** tee see, mida küsiti, küsitud ulatuses. Rutiinsed otsused langeta ise; küsi ainult siis, kui erinevad tõlgendused annaksid sisuliselt erineva töö. Kui ülesanne tundub vale või on parem tee, ütle seda ühe lausega ja tee siis küsitu — ära vaikselt kitsenda, laienda ega asenda.
- **Vastus:** alusta tulemusest, siis detailid. Vahepealne uudis siis, kui leiad midagi olulist või muudad suunda.
- **Enne muutmist loe `docs/decisions/`** (ADR-register). Seal on invariandid, mille rikkumine on varem rikke põhjustanud. Uus arhitektuuriotsus → uus ADR-fail, mitte ainult vestlus. Ülejäänud dokumentide kaart: `docs/README.md` (elav) vs `docs/_archive/` (ajalugu, ei pruugi kehtida).
- **Kui sama käsk ebaõnnestub kaks korda samamoodi**, peatu ja ütle, mis blokeerib. Ära proovi variatsioone edasi.
- **Subagendid:** ainult suurele, tõeliselt sõltumatule tööle (nt lai mitmefaililine otsing). Mitte oma töö ülekontrollimiseks ega tööks, mille teed ise mõne tööriistakutsega ära.
- **Andmed elavad serveril.** Lokaalne `data/` ja `state/` EI peegelda tootmist — ära tee järeldusi nende sisu põhjal (vt [Andmeasukohad](#andmeasukohad)).
- **Suuremad featuurid** planeeritakse GitHub Issues kaudu (`gh issue list`, `gh issue create`).

## Käsud

**Arendus toimub LOKAALSELT. Server on eraldi masin (`ssh vutt`).** Lokaalsed käsud ei tööta serveris ja vastupidi.

```bash
npm install && npm run dev    # localhost:3000
npm run build                 # → dist/ + eelkompressioon (.br/.gz)
```

**UI kontroll tootmisandmetega** (lokaalset backendi ei ole): tunnel + dev-server.
Andmed on PÄRIS — lugemine ja paigutus ohutu, sisselogituna läheb salvestus tootmisse.

```bash
ssh -N -L 7700:localhost:7700 -L 8001:localhost:8001 -L 8002:localhost:8002 vutt   # eraldi aknas
npm run dev                   # DEV_BACKEND vaikimisi localhost; muu: VUTT_DEV_BACKEND=<host>
```

Väravad (samad jooksevad CI-s, `.github/workflows/ci.yml`):

| Käsk | Märkus |
|------|--------|
| `npm run typecheck` | Vite EI typecheck'i — `build` üksi ei püüa tüübivigu |
| `npm test` | vitest. Loogikatestid jooksevad `node`-keskkonnas; **komponenditest** (`*.test.tsx`) valib jsdom-i failipäises `/** @vitest-environment jsdom */` — vaikimisi jsdom-it EI ole, sest ta maksaks aega igas failis. `maxWorkers: 4` on tahtlik (vt allpool) |
| `npm run lint:ci` | ESLint (ainult `react-hooks`, teadlikult kitsas), lävi `--max-warnings 40` — parandades LANGETA arvu |
| `.venv/bin/pytest tests/` | Kasuta ALATI projekti venv-i (`.venv/bin/python`), süsteemi `python3`-l puuduvad sõltuvused. Juur-`conftest.py` suunab `VUTT_DATA_DIR`/`VUTT_STATE_DIR` sessiooni tmp-kausta ja kukutab jooksu, kui päris `data/` või `state/` muutus |

**Mälu arendusmasinas (13 GB RAM, kasutaja brauser jookseb kõrval):** väravad on mälumahukad —
`tsc` ~1–2 GB, vitest mitu Node'i töölist. Koos Firefoxiga viis see OOM-ini ja Firefox tapeti
(2026-11-13/14). Seepärast: `maxWorkers: 4` (`vitest.config.ts`) ära tõsta; **ära käivita
väravaid paralleelselt** (typecheck + vitest + lint korraga), vaid järjest; iteratsiooni ajal
jooksuta ainult muudetud failide teste (`npx vitest run <fail>`), kogu komplekt enne commit'i.

CI käivitub ainult main'i-PR-idel: virnastatud PR checke ei saa (baasi ümbersuunamine EI käivita, close+reopen käivitab). Merge-stiil = merge-commit.

### Deploy

```bash
# Backend (Python) — serveris
ssh vutt && cd ~/VUTT
./scripts/server_update.sh --no-cache   # git pull + docker build + restart; --no-cache on Python-muudatusel kohustuslik
./scripts/server_seed_data.sh           # Meilisearch reindeks (kui andmed/skeem muutusid)
docker logs vutt-backend                # backend jookseb Dockeris (vutt-backend)
docker logs vutt-images                 # pildiserver (8001): SAMA image, eraldi teenus (#388)
# Hosti crontab (meelisf, adm grupis): 15 0 * * * cd ~/VUTT && python3 scripts/usage_stats.py 2>&1 | logger -t vutt-usage-stats

# Frontend — lokaalses masinas
npm run build && rsync -avz --delete dist/ vutt:~/VUTT/dist/
```

`--delete` on tahtlik: ilma selleta kogunevad vanad hashitud chunk-failid.
`.br`/`.gz` failid PEAVAD rsync'iga kaasa minema — nginx serveerib need
`brotli_static`/`gzip_static` kaudu, muidu vaikne ~15% kaotus.

### nginx

Aktiivne config on **hostis** (`/etc/nginx/sites-available/vutt`), mitte gitis ega Dockeris; repos on koopia `nginx.host.conf`. **Muutmisel uuenda MÕLEMAT:**

```bash
scp nginx.host.conf vutt:/tmp/vutt.nginx.new
ssh vutt 'sudo cp /tmp/vutt.nginx.new /etc/nginx/sites-available/vutt && sudo nginx -t && sudo systemctl reload nginx'
```

Eeldused hostis (ei ole `nginx.host.conf`-is): rate-limit tsoonid `nginx.conf` http{} blokis
(`vutt_auth` 1r/s, `vutt_api` 10r/s, `vutt_meili` 20r/s, `vutt_images` 60r/s) ja brotli moodulid.

**`/api/files/` proksib KÕIK backend-teed avalikult** — sisemist infot lekitav endpoint pane
`/admin/` alla JA lisa `require_role("admin")`.

## Arhitektuur

```
Frontend (Vite/React 19)
├── Meilisearch (7700) — otsing + metaandmed (indeksid: teosed, kirjad)
├── Image Server (8001) — skaneeringud .jpg (konteiner `vutt-images`, ainult `data/` mount)
└── File Server (8002) — FastAPI: toimetamine, auth, git, prosopograafia
    ↓
Failisüsteem: data/{kaust}/{lehekülg}.txt + .jpg + .json + _metadata.json
```

Backend-pordid (7700, 8001, 8002) ei ole väljapoole avatud. HTTPS + HSTS, CSP nginx-is
(**kahel real — muuda mõlemat**). Meilisearch: frontend kasutab search-only võtit.

**Võtme-ID-d:** `work_id` (nanoid) — marsruutimine, filtrid, API. `slug` (kaustanimi) — ainult failisüsteemis.

### Andmeasukohad

Kaks eraldi kausta serveril, mõlemad Dockerisse mountitud. Teed tulevad `server/config.py`-st:

| Kaust (host) | Docker | Sisu | Git |
|---|---|---|---|
| `~/VUTT/data/` | `/data` | Teosed + leheküljed; `data/config/` konfiguratsioon | jah (`data/` oma sisemine git) |
| `~/VUTT/state/` | `/app/state` | Runtime: `users.json`, `sessions.json` (püsisessioonid, ADR 0081), tokenid, `reocr_log.json`, `ocr_run_reaps.json`, `client_errors.json`, `visibility_sync.json` (kogu nähtavuse jõustumine, ADR 0093), `usage_stats.json` (kasutusstatistika, kirjutab HOSTI cron, ADR 0087), `user_settings/`, `notifications/`, MCP agendikood (`agent_handoff.sqlite3`) ja ettepanekud (`prosopo_enrichment_proposals.sqlite3`, `work_part_proposals.sqlite3`, `page_text_proposals.sqlite3`, `exemplar_proposals.sqlite3`) | ei |

Teose kaustas on lisaks `_line_boxes.json` (reakastid, gitis, ADR 0092).

`data/config/` sisu: `collections.json`, `vocabularies.json`, `places.json`, `origin_groups.json`,
`labels.json` (Q-kood → label), `person_aliases.json`, `archives.json`, **`occupations.json`**, **`institutions.json`**
(ameti- ja asutuseregister, ADR 0059), **`work_sets/{id}.json`**, **`prosopography/{nanoid}.json`**
(~2350 isikukaarti; **kaardid JA pildid (`prosopography/images/`) on siin** — pildid ei ole gitis,
`data/.gitignore` ignoreerib `*.jpg`; `images/variants/` = laisad suurusvariandid, #424) ning tuletatud indeksid
`prosopography_index.json`, `person_to_works.json`, `works_creators_index.json`, `work_collections_index.json`,
`convolute_index.json` (konvoluudi võti → teosed, ADR 0076).

Tuletatud indeksid on read-modelid — nullist taastatavad (`rebuild_indices()` jookseb serveri
stardil taustalõimes), vt ADR 0007. **Nad EI OLE `data/` gitis** (`data/.gitignore`): iga start
kirjutab nad üle ja jälgimine tegi `git status`-i püsivalt müraseks. Skriptides:

```python
from server.config import DATA_CONFIG_DIR, STATE_DIR   # ← ainuõige allikas
# MITTE: os.path.join(os.path.dirname(__file__), "../state")
```

**Jälgitav fail on autoriteetne fail (ADR 0040).** Autoriteetne konfiguratsioon
(`collections.json`, `archives.json`, `places.json`, `origin_groups.json`, `vocabularies.json`,
`occupations.json`, `institutions.json`; `label_overrides.json` — Wikidata sildi kohalik ülekirjutus, ADR 0068,
käsitsi + commit)
kirjutatakse AINULT `save_config_with_git`-iga (`git_ops.py`; lugemine-muutmine-kirjutamine `mutate_config`-iga
ühe faililuku all, loetamatu fail → 503, D11-02) — autor tuleb toimingust,
taustateel `"Automaatne"`. Tuletatud read-modelid, `person_aliases.json` ja `labels.json`
ei ole gitis ja kasutavad `atomic_write_json`-i. Valvur: `tests/test_config_git_commit.py`.

`person_aliases.json`-il on KAKS kirjutajat eri võtmeruumis (#347): `rebuild_indices`
omab `vutt:P…` võtmeid, `people_ops` Wikidata/GND võtmeid (`Q…`, GND-number). Kumbki
ehitab oma poole nullist, aga EI TOHI teise võtmeid kustutada — `authors_text` Meilis
otsib just väliste ID-de järgi (`meili_doc.get_creator_aliases`).

Faili serverist alla tõmbamiseks: `scp vutt:~/VUTT/data/config/collections.json ./`

## Koodi paigutus

### Backend (`server/`)

`main.py` on ~140 rida: lifespan (taustalõimed, indeksid, keep-warm) + routerite ühendamine.
**Endpointid elavad routerites** — uus endpoint lisa õigesse routerisse, mitte `main.py`-sse.

| Asukoht | Sisu |
|---|---|
| `routers/` | `auth`, `admin`, `pages`, `editing`, `public`, `public_registries`, `collections`, `work_sets`, `notifications`, `upload`, `reocr`, `ocr_jobs`, `user_settings` |
| `prosopography/` | Oma alampakett + `router.py`: `person_crud`, `person_search`, `merge_ops`, `relations`, `reciprocal_ops`, `work_relations_ops`, `indices`, `places_ops`, `enrichment`, `git_history`, `locks`, `registries` (ameti-/asutuseregister), `network` + `network_rules` (seosed, ADR 0056), `enrichment_proposals` + `registry_candidates` (MCP ettepanekud, ADR 0058) |
| `config.py` | Kõik teed, pordid, rate-limitid, CORS, saladuste stardikontroll |
| `deps.py` | `get_user`, `require_role`, `get_json_data`, `optional_user` — üks tõene allikas |
| `work_parts.py`, `work_part_proposals.py` | Teose osad (ADR 0057) ja nende MCP-ettepanekud (ADR 0058) |
| `work_sets_ops.py`, `work_sets_access.py` | Töökollektsioonid (#354, ADR 0042): salvestus + `revision`-lukk; õiguste predikaadid |
| `metadata_ops.py` | `save_work_metadata()` — **KÕIK `_metadata.json` uuendused** käivad siit (`sync_meili`, `call_ptw`, `background_tasks`) |
| `meili_doc.py` | Puhas `_metadata.json` → Meili-dokument kaardistus (side-effect-vaba) |
| `meilisearch_ops.py` | Meili sünk, ThreadPoolExecutor, keep-warm |
| `git_ops.py`, `auth.py`, `cache.py`, `rate_limit.py` | Versioonihaldus, autentimine, cache (TTL 5 min), rate-limit |
| `client_errors.py` | Kliendipoolsed vead (#133): kaetud ring `state/client_errors.json`-is, valge nimekiri + pikkusepiirid |
| `upload/`, `upload_ops.py` | Upload-viisard + OCR-serveri integratsioon; poolitamine enne OCR-i elab `upload/prepress*.py` + `page_source.py` + `store_source.py` moodulites |
| `ada/` | ADA (dspace.ut.ee) import: `mapping` (puhas DC-kaardistus), `client` (REST), `fetch` (allalaadimine), `provenance` (ankrud) |
| `marginalia_normalize.py` | `normalize_marginalia_tags()` — kutsutakse KÕIGIS kirjutusteedes |

**Python 3.12 kõikjal** (Docker, CI, hosti `.venv`; #387). Tootmissõltuvused on
lukustatud `requirements.lock`-is — Dockerfile ja CI paigaldavad SEDA, `requirements.txt`
on ainult vahemike allikas. Uuendus = uus freeze (juhis faili päises), mitte käsitsi pin.
Blokeeriv I/O `async def` sees on keelatud (ADR 0002) — kas sync `def` route või `run_in_threadpool`.
Valvur `tests/test_async_ei_blokeeri.py` kontrollib konkreetset nimekirja (`find_directory_by_id`,
`_load_work_metadata`, `search_visible_work_ids`, `get_cached_suggestions` …) — uus raske abifunktsioon lisa sinna.
Funktsiooni eemaldamisel kontrolli ka `server/__init__.py` re-eksporte.

### Frontend (`src/`)

| Asukoht | Sisu |
|---|---|
| `pages/` | Dashboard, Workspace, SearchPage, Statistics, Review, Admin, WorkManage, Settings, Notifications + alamkaustad `admin/`, `manage/`, `search/`, `upload/` |
| `prosopography/` | Oma alampuu: `pages/` (PersonsPage + detail/edit), `components/` (PersonCard, personForm, PersonsMap — kaardivaade on PersonsPage'i sees, laisalt laetud), `services/`, `utils/` |
| `components/editor/` | TextEditor'i osad: CodeMirror-laiendid (`VuttMarkupExtension`, `MarginaliaExtension`), paneelid, hookid (`useEditorState`, `useEditorSave`) |
| `services/meiliService.ts` | Kõik Meilisearch-operatsioonid (`normalizeWork()` mapib legacy väljanimed) |
| `contexts/` | `UserContext`, `CollectionContext` (`selection`: kõik / püsikogu / töökollektsioon), `MeilisearchContext` |
| `components/` | `EntityPicker` (Wikidata), `MarkdownEditor`/`MarkdownView`, `UnsavedChangesDialog`, `Pagination`, `PageImageEditorModal` |

### MCP-server (`mcp/`)

Eraldi pakett `vutt_mcp` — agentide (Claude Code, Codex, Gemini, Antigravity) read-only
ligipääs korpusele üle avaliku API; ainus kirjutus on ootel ettepanek toimetaja koodiga
(ADR 0058). Stdio-transport. Vt `mcp/README.md`
ja spekk `docs/_archive/superpowers/specs/done/2026-08-15-vutt-mcp-server-design.md`.

Viis asja, mis on juba korra katki läinud:
- **Ei tohi importida `server`-it runtime'is** — pipx-venv on isoleeritud. Testid tohivad.
- **`mcp/tests/` ilma `__init__.py`-ta** — pakett `mcp.tests` varjutab repo `tests` paketi.
- **`mcp` sõltuvus AINULT `requirements-dev.txt`-is** — backend-konteiner ei vaja teda ja
  tootmise lukk (`requirements.lock`) ei tohi MCP SDK tõttu liikuda.
- **Iga tööriist `@mcp.tool(structured_output=False)`** — vaikimisi tuleks kaasa
  `structured_content`, mille klienditugi on ebaühtlane.
- **`VuttError` PEAB olema SDK `ToolError` alamtüüp** — alates `mcp` 2.1.0-st
  jõuab mudelini ainult `ToolError`-i sõnum, muu asendub tekstiga
  „Error executing tool X" ja agent kaotab juhise („kasuta `search_works`").

Indeksiseadete leping: `server/meili_settings.py` (ÜKS allikas, mida kasutavad nii
seed-skript kui `meilisearch_ops`) + `mcp/tests/test_meili_contract.py`.

## Invariandid

Iga rida siin on midagi, mis on varem katki läinud. Detailid: `docs/decisions/`.

**i18n (ADR 0011)** — `fallbackLng` on VÄLJAS: uus võti tuleb lisada **mõlemasse keelde korraga**,
muidu katkeb build. Kaks valvurit: `localeParity.test.ts` (et/en võtmestik identne) ja
`translationKeysResolve.test.ts`. Uus nimeruum → `src/locales/namespaces.ts` (MITTE `i18n.ts`,
selle import käivitab init'i). Keeletuvastus käib enne init'i `utils/detectLanguage.ts`-is.

```tsx
const { t } = useTranslation(['workspace', 'common']);
t('tabs.edit'); t('common:status.Valmis');
```

**Meilisearch (ADR 0006)** — indeks kasutab eestikeelseid legacy-väljanimesid (`pealkiri`,
`aasta`, `lehekylje_tekst`, `genre_et`, `type_ids`…). Ümbernimetamine nõuab täisreindeksit +
kõigi filtrite muutmist → eraldi projekt, mitte möödaminnes. **Uus indekseeritav väli läheb
AINULT `meili_doc.py`-sse** — mõlemad teed (live `meilisearch_ops.py` + seed
`scripts/1-1_consolidate_data.py`) impordivad sealt. `attributesToSearchOn` väli PEAB
dokumendis eksisteerima. `*_object` väljad on ainult Meili dokumentides; `work_id` peab olema KÕIGIS.

Uus filtreeritav väli läheb **mõlemasse** nimekirja `meili_settings.py`-s:
`FILTERABLE_ATTRIBUTES` (seed/täisreindeks) JA `RUNTIME_REQUIRED_FILTERABLE` — ainult
teist rakendab `_ensure_filterable_attributes()` juba jooksvale instantsile. Ainult
esimesse lisamine jätab välja tootmises filtreerimatuks: filter-päring ebaõnnestub,
ja kas keegi seda märkab, sõltub kutsujast — lai `except` ümber teeb sellest
vaikse no-op'i.

Kaks tekstivälja: `lehekylje_tekst` (**otsinguks puhastatud** — reavahetuse sidekriipsud liidetud,
markup eemaldatud) vs `text_content` (**toores, redaktorile** — kõik märgendid alles, otsitav ei ole).

**Salvestus (ADR 0012)** — muutusteta salvestus on no-op: ei kirjuta, ei commiti, ei indekseeri.
`save_work_metadata` tagastab `(meta, changed)`. Salvestamine EI paranda enam Meili lahknevust —
selleks on reindeks. Meili sünk koondatakse teose kaupa, dirty-lipp elab vea üle (ADR 0013).

**Õigused (ADR 0031)** — kirjutamisõigus on **lugemisõigus JA ulatus**, mõlemad
`can_write_work`-is (`server/access_ops.py`). Kirjutamisulatus (`edit_collections`,
ainult `contributor`) ei anna KUNAGI lugemisõigust; lugemisõigus on
`allowed_collections`. Uus kirjutustee kutsub `can_write_work`-i, ei kirjuta oma
kontrolli. Õigusotsust EI tehta `work_collections_index.json` põhjal — see on
read-model (ADR 0007); autoriteet on `_metadata.json`.
Kogu nähtavus pärib (ADR 0069): privaatse kogu alamkogu on privaatne, arvutus AINULT
`server/collection_tree.py` (frontendis `isCollectionRestricted`) — ära loe `visibility`-t otse.
`collections.json`-i lugemisviga EI OLE tühi konfiguratsioon (ADR 0093): lugeja on
`collections_file.read_collections` / `get_cached_collections`, `except: return {}` teeks kõik avalikuks.
Nähtavuse muutus jõustub otsingus AINULT `visibility_sync` kaudu (tavaline teosesünk, olek `state/`-is).
Kutsuja õigused tulevad **sessioonist** (ADR 0046): `get_user` ja `optional_user`
annavad sama kasutaja, tokenit loeb AINULT `deps.py`. Seepärast PEAB iga
`allowed_collections`/`edit_collections` kirjutus kutsuma `delete_user_sessions`-it
(valvur `test_oigusvalja_kirjutus_katkestab_sessiooni.py`).

**Reakastid (ADR 0092)** — `data/{slug}/_line_boxes.json` on eraldi hoidla gitis (`server/line_boxes.py`, oma
teosepõhine lukk), EI ela lehe JSON-is ega puuduta `/save`-i. Aegumine pildi räsi järgi LUGEMISEL (teksti muutus
ei aegu; sidumine teksti järgi). Ridade reegel on kahes keeles (`server/line_rows.py` + `lineFollow/lineRows.ts`)
ja mõlemat kontrollib `tests/fixtures/line_rows_cases.json` — muuda mõlemat. `line_follow_enabled` tuleb SERVERIST
(`LINE_FOLLOW_MIN_ROLE`), klient rolli ise ei arvuta. Tuvastus on `page_ops_jobs` registris liigina `line_boxes`;
Gemini semafor on OCR-iga jagatud.

**Marginaalia (ADR 0003, 0009)** — iga sisuline füüsiline marginaaliarida on eraldi `<m>…</m>`
plokk; `<m>` on VÄLIMINE täg ega sisalda reavahetust. Järjestikused plokid koondatakse üheks
kaardiks ainult renderduses (`groupMarginaliaBlocks`). Normaliseerimine toimub **ainult
salvestamisel** (`normalize_marginalia_tags` — `<m>` väliseks + `strip_empty_tags`), MITTE elavalt
iga klahvivajutuse peal. Kopeeritud marginaalia-sisu on alati **plain**; vormingu määrab sihtkoht.

**CodeMirror `VuttMarkupExtension`** — paaristägid (`<i> <b> <f> <m> <hi> <ann>`) on
**mark-dekoratsioon + `atomicRanges`**, MITTE `Decoration.replace` (replace murdis plain-kursori
nooleliikumise, kuigi Shift+Nool töötas). Replace/widget on ainult `<pb/>` ja `<fn>…</fn>` jaoks.
`RangeSetBuilder.add()` nõuab `from ASC`, sama `from` korral `to ASC` (**mitte DESC**).
Replace-dekoratsioonid EI TOHI kattuda (`isReplace && r.from < lastReplaceEnd`); mark-dekoratsioonid
VÕIVAD — ära blokeeri neid `lastReplaceEnd`-iga. Naaber-atomic-vahemikke EI ühendata (kursor jäi
ühendatud vahemikku kinni). Orvud tägid koristab `vuttAutoSanitizer` (updateListener) — ainult
pärast userEvent-tehingut, `SANITIZE`-annotatsioon väldib rekursiooni.

Kustutamise eest kaitseb `marginaliaProtectionFilter` (`MarginaliaExtension.ts`): peidetud plokid
lõigatakse kasutaja muudatusest välja. See peab jääma `marginaliaExtension()` listis **viimaseks**
ja tegutseb ainult `Transaction.userEvent`-tehingutel; ümberkirjutatud tehing peab `effects`-id
kaasa võtma. `wrapWithTag` ja annotatsioonitegevused kasutavad `userEvent.of('input.format')` —
filtrid peavad selle läbi laskma.

**Lehe vahetus (ADR 0010)** — lehepööre sama teose sees EI monteeri CodeMirrorit maha.
Programmaatiline dokumendi asendus peab kandma `pageSwapAnnotation`-it (`editorAnnotations.ts`),
ja see **EI TOHI olla `Transaction.userEvent`** (muidu hakkavad sanitiseerijad kettalt laetud
teksti muutma). Komponendisisene olek, mis varem lähtestus remountiga (`isDirty`, `saveError`,
kerimispositsioon), tuleb lehevahetuse effectis **selgesõnaliselt** lähtestada. Üldisemalt:
remount on vaikiv olekulähtestaja — early-returni eemaldamisel auditeeri kogu komponendi olek.
Peegelpilt (ADR 0060): Workspace'i lehe-effecti perioodiliselt muutuv dep (Meili token,
sessioon, kasutaja) EI TOHI juba laetud lehte uuesti laadida — laadimise võti on
`pageLoadKey` (teos + leht + viewer-token); sama lehe uuendus käib otse `setPage`-iga.

**Töökollektsioonid (ADR 0042)** — kureeritud teoste valik
(`data/config/work_sets/<id>.json`), MITTE kollektsioon. Kolm reeglit:

- **Liikmesus ei jõua Meilisearchi mitte kusagil** — ei uut välja, ei liitmist
  `collections` / `collections_hierarchy` sisse. Server tagastab
  `GET /work-sets/{id}/works` kutsujale **otsingus nähtavad** `work_id`-d ja
  klient filtreerib `work_id IN [...]` olemasoleva ligipääsufiltri KÕRVAL.
  Otsingus-nähtavus (`is_search_visible`) kordab tenant-tokeni filtrit, MITTE
  `can_read_work`-i: `shareable`-teos on lingiga avatav, aga mitte otsitav.
- **`server/cache.py` ei hoia kasutajapõhiseid vastuseid** — sealsed vahemälud on
  globaalsed moodulitasandi muutujad; kogu ID-loend sõltub kutsujast → risti-kasutaja leke.
- **Tühi ID-loend = null tulemust, mitte filtri ärajätmine.** Tühi kogu,
  ligipääsu tõttu tühjaks filtreeritud kogu ja „kõik teosed" on kolm eri olekut.
  Laadimata loend (`null`) VISKAB (`selectionFilterClause`) — vaikne tagasilangus
  piiramata korpusele näitaks teoseid väljaspool valikut. Iga filtrikoht käib
  `scopeClauses`-ist läbi (`src/services/selectionFilter.ts`), kutsuja ootab
  `useSelectionScope().ready` ära. Lagi `WORK_SET_MAX_MEMBERS = 1000` (mõõdetud).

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

**Eluloo keeleväljad (ADR 0039)** — sisuvälja keel on VÄLJANIMES: `biography_et`,
`biography_en`, `aa_raw`. `biography` on skeemist eemaldatud ja `update_person`
lükkab ta tagasi (identne → vaikselt maha, erinev → 409). Vananemisankur
(`biography_et_src` / `biography_en_src`) kirjutatakse AINULT selgesõnalise
kinnituse peale (`_confirm_translation`) ja kannab **teise keele** teksti räsi;
`null` = „seost ei ole salvestatud", mitte „originaal". Ankru pop kliendi
sisendist on kohustuslik. Indeks kannab NELJA katget
(`biography_snippet_et/_en`, `notes_snippet`, `aa_snippet`) — varuvariandi valib
VAADE (`biographyChain.ts`), mitte indeks. AA-kirje ei ole KUNAGI eluloo
varuvariant, aga on katke ahela lõpp.

**Isikukaardi ülevaatus ja ID-d (ADR 0048)** — `review` on serveri väli: kõik kliendi
kirjutusteed läbivad `strip_server_fields`-i (ka `review.*` rajad). Kaardi salvestus
käib `_save_person_locked` kaudu — see uuendab `ext_id_index`-i samas kriitilises
sektsioonis. ID-lisav tee võtab `ext_id_claim_lock`-i ENNE `person_lock`-i.
Automaatrikastus täidab ainult tühja; välisallika päringut ei tehta luku all.
Uus isik ainult `create_person_checked` kaudu (`POST /prosopography/persons/create`).

**Isiku seosed (ADR 0056)** — seose liik tuleneb rollipaarist AINULT
`network_rules.classify_pair`-is (sümmeetriline); võrgustiku ehitaja on üks
(`network.build_person_network`) nii isikulehele kui `/persons` seoste kaardile.
`works_creators_index.json` kirjutab AINULT `update_work_facts` (tingimusteta,
`update_work_collections` kõrval); kogud ja `restricted` tulevad
`work_collections_index.json`-ist. Trükikoht EI OLE kohtumiskoht. Osadega teosel
paaritatakse ainult ühises ulatuses (teos↔teos, osa↔sama osa; #464) — ka klient.

**Teose osad (ADR 0057)** — `_metadata.json` `parts[]`: lehed on lehetüvede HULK
(katkendlik, leht võib olla mitmes osas). Muudetakse AINULT `/works/{id}/parts`
otspunktidega (`server/work_parts.py`, `metadata_lock`); `/update-work-metadata`
lükkab `parts` tagasi. `refresh_work_mentions` kutsub `sync_work_parts`-i — uus
lehenumbreid/faile muutev tee saab osade sünkroni kaasa, kui ta kutsub
`refresh_work_mentions`-it (ADR 0055); poolitus annab `renamed`-i.
Osa avalik kokkuvõte on `abstract_et`/`abstract_en`, `notes` on toimetaja märkus
(API-s avalik, vaates ainult toimetajale); `abstract_en_src` ankru kirjutab AINULT server
kinnituse peale (ADR 0063).

**Teoste seos (ADR 0075)** — `relations` muutub AINULT `PUT /works/{id}/relations` kaudu
(`server/work_relations.py`); `/update-work-metadata` lükkab ta tagasi. Kirjutus on alati
vastastikune ühe range `bulk_update_works(all_or_nothing=True)` partiiga — üks commit või
mitte midagi. Praegu ainult `isVersionOf`. Tühi = võtme puudumine; `label` ei ole tõeallikas.
Teose kustutus koristab seosed `metadata_lock`-i all enne kausta eemaldamist.

**Vesimärgi vaatlused (ADR 0091)** — `_exemplars/{eid}/observations.json` on GITIS hoitav fail
(nagu `images.json`; eksemplari kustutus eemaldab mõlemad gitist, `GIT_TRACKED_NAMES`). Kirjutus AINULT
`server/exemplar_observations.py` kaudu `exemplar_locks` all; import on korduskindel allika identiteedi
(`source.kind`, `source.db_id`) järgi ja olemasolevat vaatlust EI muuda; commit `rollback_on_error=True`.
Import kirjutab ainult olemasolevatesse eksemplaridesse (`scripts/paber_import.py`, karm sobitus) —
eksemplare import ei loo. Paberiandmed on vaatlusel, mitte eksemplaril. Leheviiteid (`pages`) veel ei ole.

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

**Kirjaindeks (ADR 0065)** — `kirjad`: üks dokument kirja-osa kohta, tuletatakse
`meili_doc.build_letter_documents`-iga sama teose LEHEDOKUMENTIDEST (ligipääsuväljad ja
tekst ühest allikast). Iga tee, mis kirjutab/kustutab `teosed`-i, võtab `kirjad`-i kaasa
(sünk: upsert → aegunute kustutus alles pärast edukat taski; nähtavus = PUT indeksis
olevatele kirjadele). Tenant-tokeni `searchRules` annab mõlemale SAMA reegli
(`_access_rule`); teosele piiratud token `kirjad`-i ei saa. Väljanimed ingliskeelsed.

**Ameti- ja asutuseregister (ADR 0059)** — identiteet on VUTT-i võti (`occupation_key`,
`institution_key`), Q-kood on valikuline ühilduvusväli. Seotud AMETI `label` on registrile tuntud nimi
(nimi või variant); muu sõnastus läheb salvestusel fakti `notes`-i („Allikas: …"), asutuse
sõnastust salvestus ei puutu. Fakti `notes` PEAB vormi mustandis olema — server asendab
loendi tervikuna (täiendus 2026-10-05). Ametil on kas
`institution_key` VÕI `place_key`, haridusel ainult `institution_key`; koht ajas elab
registrikirje `place_periods`-is, mitte isikufaktis. Registrikirje on admini eraldi
toiming (`save_config_with_git`); isikufakti kinnitamine EI loo kirjet, v.a agendi
ettepaneku kinnitus `registries.ensure` kaudu (luku all, sama Q → seotakse).

**MCP ettepanekud (ADR 0058)** — MCP kirjutab AINULT ootel ettepaneku (isik — amet, haridus, sünd, surm, päritolu, sugu, elulugu, nimed, staatus, konfessioon, tegutsemisaeg, seos, ID (#834, `enrichment_kinds.py`; ID = ainult salvestus, seos sünkroonib vastastikuse `router._after_person_save` kaudu); teose osad, lehe tekst, eksemplarid);
kinnitus käib olemasolevate valideeritud kirjutusteede kaudu (`create_part`,
isikukaardi salvestus). Skalaarvälja tõend (`birth/death/origin.evidence`) PEAB isikuvormi
mustandis läbi käima (`birth_evidence` jne, `helpers.ts`) — vorm ehitab need objektid salvestusel uuesti. Agendikood on ÜKS (`/admin/agents`, `POST /agent-handoff`): üks hoidla
(`agent_handoff.py`, rida liigi kohta), kulutus + ettepanek üks tehing `ATTACH`-iga (WAL keelatud); loend `GET /agent-proposals`,
`target_url` koostab server (täiendus 2026-10-20). Kood kehtib 8 h, piiratud esitused, seotud
KASUTAJAGA, mitte sessiooniga. Ettepanekuteed: superadmin VÕI kasutajapõhise lipuga
(`agent_access`) admin — üks sõltuvus `deps.require_agent_access`; admin näeb AINULT oma
koodiga tulnud ettepanekuid, superadmin kõiki (`proposal_scope` → hoidlate `see_all`; #869).
Lipp on õigusväli (kirjutus katkestab sessiooni). Kood ja loend elavad `/admin/agents`-is.
Autentimata submit kontrollib koodi ENNE igat sisuvaliidsust — router jõuab sinna ainult olemasoleva
teosega ja muu veateade reedaks privaatse teose olemasolu (mall `page_text_proposals.submit`, N19-06).
Lehe teksti ettepanek (#641): agent saab toorteksti AINULT koodiga, esitab asendused
räsi vastu; ülevaatus liidab ketta vastu ühe `page_lock`-i all (`review_page`), pakk on
ÜKS commit, lukud ettepanek → leht → git. Kinnitus ei muuda lehe seisundit.
Eksemplari ettepanek (#703): ainus ettepanekuliik, mille tõend tohib olla väline — ESTERi
kirje number (`ester`, server kontrollib kuju, klient koostab lingi). Rea olek (`stale`,
`blocked_holder`, `duplicate`) arvutatakse lugemisel; kinnitus AINULT
`work_exemplars.apply_proposal_ops` kaudu (üks commit); otsustatud read säilivad aegumisel.

**Fraktuur `<f>` (ADR 0077)** — absoluutne: fraktuur on ALATI `<f>`-is, märgendamata ladina tähestik
on antiikva (`<cs>` on kadunud). `<f>` ja `<i>` välistavad teineteist; `<f>` on struktuuritägide SEES
ega ületa reapiiri (salvestamisel poolitatakse rea kaupa). Kuvamine on lehe kaupa SUHTELINE
(`scriptMode.ts`): hall = lehe vähemuskiri, enamus arvutatakse tervikasendusel/salvestamisel, mitte
iga klahvivajutusega. Vana `<cs>` ei tohi tagasi tulla: KÕIK teed läbivad `cs_to_f`-i
(`script_transition.py` — re-OCR/import kuni `OCR_OUTPUT_RELATIVE_CS = False`, `/git-restore`,
`/save` sisend) ja teisendatuse tunnus on manifest `data/config/migrations/0077-f.json`, MITTE `<f>`-i
olemasolu. `/save` vastab 409, kui kliendi `base` on migratsioonieelne.

**Markdown (ADR 0008)** — vabateksti väljad (Märkmed, Elulugu) kasutavad `MarkdownEditor` +
`MarkdownView`. **Ei mingit `rehype-raw`-i**, toores HTML escape'itakse; renderduv DOM on
allow-list (`p, strong, em, del, a, ul, ol, li, h1-h3, blockquote, code, br`), `urlTransform`
blokeerib `javascript:`. GFM on sees AINULT autolinkimiseks. See on eraldi süsteem
transkriptsiooni XML-märgendusest.

Rea alguses olev `N.` on CommonMarkis nummerdatud loendi marker — „1759. aastal…" muutus
`<ol start="1759">`-ks. `escapeAccidentalOrderedLists()` (`markdownViewHelpers.ts`) escape'ib
renderdusel markeri, kui number on ≥ 3-kohaline (aastaarv) VÕI kui plokis on ainult üks
loendirida (kuupäev). **Allikteksti EI muudeta** — teisendus elab ainult `MarkdownView`-s.

**Lehtede materialiseerimine (ADR 0028; varem 0017, 0026)** — **üks tee: VUTT
materialiseerib OCR-i lehed ja avaldab lehthaaval; LOSS ainult OCR-ib.** 300 DPI
EI OLE enam opt-in ja `admin_prepress_apply` ei hargne `is_trivial_plan` järgi.
Pildikausta leht, millel teisendust ei ole, kopeeritakse baithaaval
(`can_copy_source_bytes` — identity-lõige + JPEG + EXIF orientation 1/puudub;
PIL viskaks EXIF-i ära ja pöördega pilt näeks kahel teel erinev välja).

Kolm invarianti, iga rikkumine on nähtav viga:
- **I1** — kuni staatus on `applying`, ei muuda `poll_and_sync_thumbs` upload'i
  põhistaatust. Ilma selleta kirjutab juba esimene JPG-d näinud poll staatuse
  `reviewing`-uks keset apply't (`elif all_page_nums`). Poll ei tohi staatust ka
  **taastada**: lõppkirjutus on CAS (`s.get("status") == current_status`), mitte
  paljas `!=`. Aeglase tsükli algusest pärit hetktõmmis on vananenud — apply
  jõuab vahepeal `processing` kirjutada ja paljas võrdlus pani `applying`
  tagasi, kust CAS ei lasknud enam läbi ühtki „Rakenda" (y5fcky, 2026-09-15).
- **I2** — `applying` ajal ei laadi poll ühtki kaug-JPG-d alla; pisipildid
  kirjutab `prepress_apply` kohapeal (mitte-fataalselt: kaugpilt on juba
  avaldatud). Aken `publish_atomic` ja `write_thumbnail` vahel on reaalne.
- **I3** — apply ja poll ei jaga sama `SFTPClient`-i; jagatud on ainult
  `paramiko.Transport`.

`expected_pages` on ÜKS tähendus: `awaiting_split`/`prepping` → lähte-lehtede arv,
`applying`-ust alates → väljund-lehtede arv (`try_begin_applying` seab).
`PREPRESS_IDLE_STATUSES` ei sisalda `applying`-ut.

Katkenud apply kordus puhastab kaugtöökausta **failid** (`cleanup_run_files`,
mitte `rm -rf`) — muidu jääks muutunud pildile eelmise katse `.txt`.
`RENDER_SEMAPHORE(1)` on protsessi-lokaalne ja nüüd KRIITILINE (kõik upload'id
läbivad selle) — enne workerite lisamist vaja protsessideülene lukk;
`config.check_render_concurrency()` hoiatab käivitusel.

100 DPI ülevaatus renderdatakse endiselt igal upload'il.
`FULL_DPI`/`JPEG_QUALITY` (`server/upload/page_source.py`) PEAVAD kattuma
OCR-serveri `PDF_DPI = 300` / `quality=95` väärtustega. OCR-serverisse
avaldatakse **failipõhise `.tmp`+rename-ga** — valvuril pole piltidele
stabiilsuskontrolli. `prepress` alamvälju muudetakse AINULT `mutate_prepress`
kaudu (`set_upload_state(**extra)` seab terve ülemise taseme võtme ja pühiks
paralleelse muudatuse). `apply` on ühekordne CAS
(`awaiting_split | prepping | error → applying`, kordus = 409).

Plaani semantika: vaikimisi on kõik lehed `mode: "nosplit"`; `default_split_x` on
üldjoone VÄÄRTUS, mis rakendub alles „Poolita kõik" käsuga. `excluded` ja `mode` on
**risti** — väljajätmine domineerib väljundi koostamisel, aga EI kustuta poolitusolekut.
`ocr_model` on töötlusotsus omas state-väljas; `meta.type` on bibliograafiline väide ja
seda EI muudeta vaikselt. `preview_cancel` on ühe tsükli lipp (apply seab, `prepress/start`
nullib) ja seda kontrollitakse IGA lehe alguses — apply ja eelvaade jagavad
`RENDER_SEMAPHORE(1)`-i. Renderdaja tohib staatust lähtestada ainult siis, kui ta on
selle omanik (`_reset_status_if_prepping`), muidu lubaks ta teise apply CAS-i sisse.

**Kaks pildiredaktorit — muudatus tuleb teha MÕLEMAS (ADR 0049)** — teose halduse
`PageImageEditorModal` ja upload'i `SplitPageDetail` on kaks vaadet ühe tööriistakomplekti
peal ja peavad kasutajale tunduma ühesugused. Ühine on `src/components/pagePrep/`
(`useCropBox`, `CropOverlay`, `EditToolbar`, `PendingOutline`, `PendingGroup`,
`PageNavFooter`, `PageFilmstrip`, `SplitGuide`, `splitGeometry`, `RotateButtons`, `geometry`): sinna käib KÕIK, mis on mõlemal sama (tööriistaribad, kontuurid,
kasti loogika) — ära kopeeri oma versiooni. Muudad ühist osa → ava ja kontrolli MÕLEMAT vaadet
(`/work/<id>/manage` → lehe redaktor ja `/upload` → poolitusvaade); muudad ühes vaates midagi, mis
võiks olla mõlemas → tee mõlemasse või kirjuta, miks mitte. Päris ühte moodulisse neid ei panda:
andmeallikas (upload: plaan + 100 DPI eelvaade; haldus: ootel plaan + serveri eelvaade pileti
kaudu) ja haldusele omased toimingud (asenda pilt, taasta originaal, eksemplari päritolu) erinevad.
Päis (ootel-kapsel), tööriistaveerg, pisipiltide riba ja jalus on ühised; sõnastus elab `common:pagePrep`-is, mitte kummagi vaate nimeruumis. Vaatele omane: halduses „Rakenda kõik", asenda pilt, taasta originaal; upload'is „Välista leht" (päises) ja „Edasi" (apply).

**Lehe teisendus (ADR 0049)** — kalle/kärbe/perspektiiv käib AINULT
`server/image_transform.py` kaudu (teose haldus JA upload'i prepress); UI osad
`src/components/pagePrep/`. Upload'i apply järjekord: **pööre → `adjust` → poolitus**;
pööre eemaldab `adjust`-i (`withRotation`). Redaktor on ÜKS vaade (ADR 0085): kärpekast ja
poolitusjoon samal pildil, joon kärpe väljundi nelinurgas (`splitGeometry`); klõps ilma
liikumiseta = joon, lohistus = kast. Kõik on KOHE ootel (`usePendingCrop`): ekraanil olev
kast = ootel kärbe (taastatakse lehele tulles); „Kanna kärbe edasi" lüliti (vaikimisi väljas)
pakub viimast kasti samasse kohta, pakkumine läheb plaani alles puudutamisel. Plaani salvestuses puuduv `adjust` võti =
ära puutu, ainult `null` eemaldab. Eelvaade saab `adjust`-i URL-ist (`?adj=`), mitte plaanist.
Teose halduse pööre/kärbe/poolitus (ADR 0050, 0061) on **ootel plaan** (`manage/pageOpsPlan.ts`,
võti = failinimi; kärbe = `adjust` pööratud raamis, pöörde muutus eemaldab selle) ja rakendub **taustatööna** (`POST /admin/work/{id}/page-ops` +
`…/status`, `server/page_ops_jobs.py`): valideerimine enne muutmist, üks `work_lock`, Meili
sünk üks kord. Poolitus = ÜKS native commit (`commit_add_and_remove`) — GitPythoni
`index.commit` on /data repos ~2 s. Välistab järjekorra mustandi ja vastupidi.

**Lehestiku asendus (ADR 0089)** — `replace_work_content` on taastatav: URL-i teos PEAB olema
state'i `replace_work_id`. Järjekord teoseluku all: pooleli asenduse taaste (`recover_locked`) →
asendusmärk (`state/work_replacing/{slug}.json`, `server/replace_marker.py`, taasteinfo koopiaga)
→ vanade lehtede lukud → paarid → `old_head`. Märgi ajal lükkavad `page_lock` ja `work_lock`
tagasi kõik peale omaniku (`marker_owner`) → 409; üleslaadimise tühistus → 409. **Vana seis on
kettal, mitte gitis:** kõik vanad lehefailid (txt/json/jpg, mitte `_metadata.json`) liiguvad
prügikasti ja taastamine toob need tagasi (commitimata salvestatud tekst jääb alles). Lõplik
commit käib ajutise indeksiga (`GIT_INDEX_FILE` → commit-tree → update-ref, treiler `Upload: <id>`) —
ühine indeks ei näe asenduse ettevalmistust kunagi; tõrge = taastamine + 500. Teose kustutus võtab
teose luku (pooleli asendus → 409). HEAD-i uuendus on avaldamise piir: enne seda
märgitakse indeksi sünk ootele ja `git_write_lock` keeldub, kuni ootel sünk õnnestub. Kui
käivitusaegne taaste ei saa indeksit sünkroonida, server ei käivitu. Käivitusaegne taaste (`replace_recovery.recover_all`) jookseb
lifespan'is ENNE päringuid ja tegutseb ainult selle asenduse aktiivse märgi olemasolul; esimese
sammuna viib ta teose kausta indeksi HEAD-ile. Ajaloo lugemisviga ≠ „commit'i pole". Igal katsel
oma tühi prügikasti kaust. Uued lehed kannavad
`content_generation`-it (Meili → redaktor → `/save`); `/save` kontrollib olemasolu ja põlvkonda
leheluku SEES, võtmeta päring ainult põlvkonnata lehel. Osade nullimine on kohustuslik
järelsamm (`pages_before_replace` vihjeks). Järelsammud elavad `_after_replace_commit`-is ja
peavad jääma korratavaks. Uus asendustee kasutab neid, ei kirjuta oma.

**Kaugkoristus (ADR 0024)** — katkestamine kustutab OCR-serveris ainult **failid**
(`ocr_client.cleanup_run_files`), kataloog jääb alles: `rm -rf`/`rmdir` lennusoleva batchi
alt annab OCR-valvuri veakäsitluseta `.txt`-kirjutusele `FileNotFoundError`, mis kukutab
KOGU teenuse (#225). Tühja kataloogi eemaldab `server/ocr_reaper.py` armuaja
(`RUN_DIR_REAP_GRACE` = 600 s) järel; `reocr_recovery` jätab ajastatud kataloogi vahele.
Eduka impordi järgne koristus tohib jääda `rm -rf`-iks — seal ei ole ühtki pilti, millest
batch tekiks.

**`page_map` (ADR 0030)** — `_transfer_pages` kirjutab iga avaldatud lähtelehe kohta
listi temast tekkinud väljundlehtedest, MÕLEMAS kohas kus `out_index` kasvab, ja kaart
nullitakse apply alguses. `int` ei kõlba: sammu 4 `deleted` käib väljundlehe kohta ja
poolitatud lehe ühe poole kustutamine jätaks ankru kustutatud lehele.

**Lehe JSON serveripoolsed väljad** — `editing.py` kirjutab `meta_content`-i kliendilt
TERVIKUNA üle. Uus serveripoolne lehe-väli PEAB minema `SERVERIPOOLSED_LEHE_VALJAD`-i,
muidu kaob ta esimese Ctrl+S peale, ilma vea ja logita.
Iga lehe JSON-i lugev-ja-tagasikirjutav tee hoiab `page_lock`-i (`server/page_locks.py`)
lugemisest kirjutamiseni; kommentaaritoimingud kirjutavad ainult `.json`-i (ADR 0053).
Mitmeleheline tee võtab lukud AINULT `page_locks.pages_locked`-iga (sorteeritud, dedubleeritud);
lehtede `sequence` kirjutab AINULT `admin_page_ops.write_page_sequences` (loeb kõik enne kirjutust, üks commit).
`/save` liidab kliendi `base`-i vastu kolmesuunaliselt (`server/page_merge.py`, ADR 0054):
uus redaktori lehe-väli PEAB minema `PAGE_FIELDS`-i, `read_page_view` = `meili_doc` projektsioon.
Olemasoleva lehe JSON-i ülekirjutus käib `atomic_write_*` kaudu (kommentaarid + ajalugu).
Lehejärjekord on ÜKS reegel: `meili_doc.enumerate_page_images` (`sequence`-ita leht → lõppu,
seed/live pariteet) — haldus (`get_sorted_images`) ja git-ajalugu kutsuvad seda; ära kirjuta oma sorteerijat.

**OCR vea-märgend (ADR 0025)** — OCR-server kirjutab ebaõnnestunud lehe kõrvale
`{tüvi}.err` (üks rida: `ErandiTüüp: sõnum`). Märgend on **lõplik**: `main_loop` ei võta
`.err`-iga lehte enam ette, kordus = märgendi kustutamine. Iga uus lugemistee peab `.err`-i
käsitlema nagu `.txt`-d: leht on **lahendatud**, mitte ootel — see puudutab ka
seisaku-tuvastust (`last_progress_at`, `is_stalled`) ja upload'i `done`-üleminekut.
Tühi väljund EI ole viga. Lugemiskohad: `reocr_ops` (üksik + batch poll),
`reocr_recovery`, `upload/thumbs.py`, `upload/import_work.py`.

**Kliendipoolsed vead (#133)** — `POST /client-error` on **tahtlikult avalik**
(vead tabavad ka välja logimata kasutajaid), lugemine `GET|DELETE
/admin/client-errors` + `require_role("admin")`. Kliendi saadetu on ANDMED:
kirje ehitatakse valge nimekirja järgi ja väljad lõigatakse — ajatempli, IP ja
kasutajanime paneb SERVER. **Raportöör ei tohi ise vigu tekitada**: iga tõrge
neelatakse vaikselt, dedupe + lehesessiooni lagi hoiavad tsükli kinni.
Valvurid: `tests/test_client_errors.py` (sh endpointide kaitse),
`src/services/__tests__/clientErrorReporter.test.ts`. **Serveripool** kirjutab
samasse ringi sisemise teega (`record_server_error`, `server/server_errors.py`):
lõime surm (`threading.excepthook`) ja 500 (`source` = `server:thread` / `server:http`).
Kordus sama viskekoha pealt 5 min jooksul jäetakse vahele — muidu tõrjuks iga
päringuga korduv viga kliendivead ringist välja. Executor-tööde erindid siia EI jõua.
Kliendivigadel sama server-poolne aken (teade + esimene stack-rida, 5 min): kliendi
dedupe on lehesessioonipõhine ja hajutatud robot (2026-11-09: 233 IP-d) pühkis ringi tühjaks.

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

## Domeen

**`type` kannab ALATI Q-koodi** — `Q1261026` (trükis) või `Q87167` (käsikiri), vt
`src/pages/upload/constants.ts`. Silt on kuvand, Q-kood on väide: keelevahetus, OCR-mudeli
valik (`upload_ops.py`, `reocr.py`) ja Meili `type_ids` fassett sõltuvad koodist, mitte sildist.
Paljas string („Trükis") tähendab, et kirje on loodud enne viisardit — 8 sellist backfill'iti
2026-09-11, tootmises on kate nüüd 1396/1396.

**Linked data** — kõik metaandmeväljad toetavad `LinkedEntity`-objekte:
`{ label, id, labels: {et, en}, source }`. Toetatud: `genre`, `type`, `location`, `publisher`,
`tags`, `creators[]`. Allikad: Wikidata (`Q12345`), VIAF (`viaf:12345`), Album Academicum (`AA:123`).
Label-resolutsioon `et→en→la→de`, register `data/config/labels.json`, abiline `useEntityLabel`.
Prosopograafia massiiviväljad (`statuses[]`, `confessions[]`) kannavad inline `labels{et,en}`.

**Keeled (ADR 0019)** — `languages` loetleb teoses **sisuliselt esinevad** keeled, MITTE põhikeelt.
Keel kuulub loendisse, kui vähemalt ühe lehekülje tähtedest on ≥20 % selles keeles. Ladinakeelne
disputatsioon kreekakeelse gratulatsiooniga kannab nii `lat` kui `grc` — see ei ole viga.
Semantika on kõigil koodidel sama; põhikeelt ei kanna praegu ükski väli.
Kreeka automaattuvastus: `scripts/detect_greek.py` (kuivkäivitus vaikimisi).

**Kollektsioonid** — hierarhilised, `data/config/collections.json`; olek `CollectionContext`.
Värvid on Tailwindi värvinimed (vaikimisi `indigo`):

```tsx
const { bg, text, border, hoverBg } = getCollectionColorClasses(collection);
```

**Album Academicumi toorik** — `aa_raw` on KIRJE, mitte tekst: masinkopeeritud
struktureeritud allikakirje saksakeelsete lühenditega. Seda **ei tõlgita** ja
ta ei ole eluloo varuvariant. **Toimetatav** (2026-09-15): vormis oma väli,
`font-mono`, nähtav ainult AA-koodiga või juba täidetud kirjega isikul — AA on
niikuinii ainult AA-koodiga isikutel. Isikulehel on plokk kokkupandav; see
olek on VAATE mugavus ja seda ei salvestata.

**Isikute nimevariandid** — *Lorenz Luden* vs *Laurentius Ludenius*: admin salvestab Wikidata/GND
ID, `people_ops.py` tõmbab taustal aliased (`et, en, de, la`) → `person_aliases.json` →
`authors_text` Meilis. Otsing leiab kõik variandid, kuvatakse kanooniline nimi.

**`person_to_works.json` — kaks kirjutajat:** metaandmete rollid (autor jne) JA lehe-tägide
`mentioned`. **Kumbki ei tohi teise kirjeid pühkida.**
`/save` skannib `mentioned`-e ainult isikutägide muutusel (ADR 0055) — lehenumbreid nihutav
tee (järjestus, poolitus, lisamine, kustutamine, taaste) PEAB kutsuma `refresh_work_mentions`-it.

**Autentimine** — rollid `contributor` < `editor` < `admin` < `superadmin`. Kontroll ALATI
`is_at_least()` / `isAtLeast()`, **mitte** `role == "admin"`. Token UUID; sessioon püsib üle
restardi (`state/sessions.json`, võti tokeni SHA-256) ja aegub 24 h tegevusetuse või 14 päeva
järel (ADR 0081). Kettale kirjutav sessioonimuutja kutsutakse `async`-ruuterist `run_in_threadpool`-iga;
localStorage `vutt_user`, `vutt_token`. `contributor`-i eelkinnitust EI OLE (eemaldatud 099d0ad, ADR 0031) — järelevalve käib nähtavuse kaudu.
Login: kahekihiline rate-limit (nginx 1r/s + app 5/60s) + konto-lockout.

`GET /prosopography/{id}` on **autentimata avalik** ja tagastab salvestatud kaardi JSON-i.
Seepärast filtreerib `person_crud.get_person` väljad `SECRET_FIELDS` (`auth_token`, `token`)
**lugemisel** (#237) — kirjutustee popid üksi ei puhastanud juba salvestatud kirjeid.
Uus tundlik väli lisa `SECRET_FIELDS`-i, mitte ainult kirjutusteele.

**Git-versioonihaldus** — iga salvestus commitib `.txt` + `.json`; esimene commit = originaal-OCR
(alati taastatav). Sama kehtib prosopograafia kaartidele (`save_with_git`). Admin taastab
Workspace'i „Ajalugu" tabist. **Kommentaaride taaste = ÜKS git-commit** (`onCommentsRestored`).

**Upload (admin, `/upload`)** — neljaastmeline viisard: metaandmed → fail → **poolitamine**
→ ülevaatus. Failitüüp tuvastatakse magic byte'idest (mitte laiendist). Üksikfail tuleb
**tükkidena** (`/chunk`, ADR 0047): jätkamise tõde on `source.part` suurus, poolik elab
`pending` all väljal `partial_upload` — uut staatust EI OLE. Fail salvestatakse
esmalt VUTT-i poolele (`uploads/{id}/source.pdf` või `source/`) ja läheb OCR-serverisse alles
sammu 3 otsuse järel — ALATI lehthaaval materialiseerituna work-kausta (ADR 0028). Import: SFTP alla →
`_metadata.json` + lehe-JSON-id →
git commit → **sünkroonne** Meili sünk → navigeerimine teosele. Staging `uploads/{upload_id}/`
säilib üle seansi. Kausta nimi = `{slug}-{work_id}`.

**Uue metaandmevälja lisamine:** `types.ts` → `meiliService.ts` (`attributesToRetrieve`) →
`meili_doc.py` (kui indekseeritav) → komponent.

## Jõudlus

Sihtkoormus ~300 samaaegset kasutajat. Peamised valikud:

- **Async Meili sünk** — `/save` ei oota indekseerimist; `ThreadPoolExecutor` (`MEILISEARCH_POOL_SIZE = 10`).
- **Keep-warm** (`MEILI_KEEPWARM_INTERVAL = 7200`) — väldib ~60s cold-startit; põhjus:
  `prefixSearch: "indexingTime"` skannib igal updateil kogu FST-i. `prefixSearch: "disabled"`
  EI SOBI — „risin" ei leiaks „Risingh" (ADR 0005).
- **Cache** (`server/cache.py`, `CACHE_TTL_SECONDS = 300`) + `users.json` mälus.
- **Taustapuhastus** — sessioonid 60 s (`auth.py`: aegunud maha + `last_seen` kettale), rate-limit 10 min (`rate_limit.py`).
- **Dashboard** — server-side pagineerimine, 12/lk, `page`/`hitsPerPage` (mitte `estimatedTotalHits`,
  oli 7,5× vale). `distinct` EI mõjuta Meili `facetDistribution`-it.
- Kaanepilt mõõdetakse kaardi kastile (`object-cover` seob LAIUSE); `COVER_VERSION` tõsta MÕLEMAS otsas.
- Jõudlusliin #182 on lõpetatud — mõõda muudatusi ALATI gzip'itud suurusega.

## TODO

| Ülesanne | Prioriteet |
|---|---|
| `tags`-fallbacki eemaldamine (35 lk kasutab veel vana välja) | madal |
| JSON-i koristus (`page_number` eemaldamine) | madal |

Skaleerimine (kui koormus kasvab): gunicorn mitme workeriga (praegu uvicorn single-worker,
kui GIL hakkab piirama), Redis sessioonidele (mitu instantsi), Prometheuse metrics-endpoint.
