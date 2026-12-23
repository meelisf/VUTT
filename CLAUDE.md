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
| `npm run lint:ci` | ESLint (ainult `react-hooks`, teadlikult kitsas), lävi `--max-warnings 39` — parandades LANGETA arvu |
| `ruff check server mcp/vutt_mcp scripts` | Kitsas reeglistik (`ruff.toml`); versioon `requirements-dev.txt`-is, lokaalselt ka `uvx ruff` |
| `.venv/bin/pytest tests/` | Kasuta ALATI projekti venv-i (`.venv/bin/python`), süsteemi `python3`-l puuduvad sõltuvused. Juur-`conftest.py` suunab `VUTT_DATA_DIR`/`VUTT_STATE_DIR` sessiooni tmp-kausta ja kukutab jooksu, kui päris `data/` või `state/` muutus |
| Faili pikkus | `tests/test_file_length.py`: uus koodifail kuni 800 rida, loendis olev ei kasva; tükeldamisel langeta arv |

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
#   ja 30 3 * * * scripts/sync_labels.py — koodist sellele ei viidata, ära arhiveeri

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
| `~/VUTT/state/` | `/app/state` | Runtime: `users.json`, `sessions.json` (püsisessioonid, ADR 0081), tokenid, `reocr_log.json`, `ocr_run_reaps.json`, `client_errors.json`, `visibility_sync.json` (kogu nähtavuse jõustumine, ADR 0093), `usage_stats.json` (kasutusstatistika, kirjutab HOSTI cron, ADR 0087), `user_settings/`, `notifications/`, MCP agendikood (`agent_handoff.sqlite3`) ja ettepanekud (`prosopo_enrichment_proposals.sqlite3`, `work_part_proposals.sqlite3`, `page_text_proposals.sqlite3`, `exemplar_proposals.sqlite3`), ülesanded (`tasks.sqlite3`, ADR 0095) | ei |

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

Eraldi pakett `vutt_mcp` — agentide read-only ligipääs korpusele; ainus kirjutus on ootel ettepanek
(ADR 0058). Ei tohi importida `server`-it runtime'is. Reeglid: `mcp/CLAUDE.md`, kasutus: `mcp/README.md`.

## Invariandid

Iga rida on midagi, mis on varem katki läinud. Siin on reegel, **täistekst on grupi juures
nimetatud failis — loe see enne selle koodi muutmist**, ka siis, kui muudad faili mujalt kaustast.
Uus invariant: täistekst alamkausta `CLAUDE.md`-sse, siia üks rida.

### Andmed ja backend — `server/CLAUDE.md`

- **Meilisearch (ADR 0006)** — legacy-väljanimesid ei nimetata ümber; uus indekseeritav väli AINULT `meili_doc.py`-sse, filtreeritav MÕLEMASSE nimekirja `meili_settings.py`-s.
- **Salvestus (ADR 0012)** — muutusteta salvestus on no-op; Meili lahknevust parandab reindeks, mitte salvestus.
- **Õigused (ADR 0031, 0046, 0069, 0093)** — kirjutustee kutsub `can_write_work`-i, oma kontrolli ei kirjuta; õigusotsus `_metadata.json`-ist, mitte indeksist; `visibility`-t otse ei loe; `collections.json`-i lugemisviga EI OLE tühi konfiguratsioon; õigusvälja kirjutus kutsub `delete_user_sessions`-it.
- **Töökollektsioonid (ADR 0042)** — liikmesus ei jõua Meilisearchi; `cache.py` ei hoia kasutajapõhiseid vastuseid; tühi ID-loend = null tulemust, mitte filtri puudumine.
- **Teose osad (ADR 0057)** — `parts[]` muutub AINULT `/works/{id}/parts` kaudu; lehenumbreid või faile muutev tee kutsub `refresh_work_mentions`-it (ka ADR 0055).
- **Teoste seos (ADR 0075)** — `relations` AINULT `PUT /works/{id}/relations` kaudu, alati vastastikku ühe commit'iga.
- **Vesimärgi vaatlused (ADR 0091)** — `observations.json` AINULT `exemplar_observations.py` kaudu; import olemasolevat ei muuda ega loo eksemplare.
- **Ülesanded (ADR 0095)** — nähtavus AINULT `tasks.is_visible`; kustutatud teose viidet ei eemaldata; lehte poolitav tee kirjutab `split_from`-i.
- **Kirjaindeks (ADR 0065)** — iga tee, mis kirjutab või kustutab indeksit `teosed`, võtab `kirjad`-i kaasa; ligipääsureegel on mõlemal sama.
- **MCP ettepanekud (ADR 0058, 0094)** — agent kirjutab AINULT ootel ettepaneku; kood kontrollitakse ENNE sisu; kinnitus käib olemasolevate kirjutusteede kaudu; `require_agent_access`.
- **Fraktuur `<f>` (ADR 0077)** — fraktuur on ALATI `<f>`-is; `<cs>` ei tohi tagasi tulla, kõik teed läbivad `cs_to_f`-i.
- **Lehe teisendus (ADR 0049, 0050, 0061)** — AINULT `server/image_transform.py` kaudu; järjekord pööre → `adjust` → poolitus; teose halduses ootel plaan + taustatöö.
- **Lehestiku asendus (ADR 0089)** — taastatav, asendusmärgi all; vana seis on kettal, mitte gitis; uus tee kasutab olemasolevaid samme (`_after_replace_commit`).
- **Lehe JSON (ADR 0053, 0054)** — loe-muuda-kirjuta `page_lock`-i all, mitu lehte `pages_locked`-iga; uus serveri väli → `SERVERIPOOLSED_LEHE_VALJAD`, redaktori väli → `PAGE_FIELDS`; lehejärjekord ainult `enumerate_page_images`.
- **Vealogi (#133)** — `POST /client-error` on tahtlikult avalik, saadetu on ANDMED; raportöör ei tohi ise vigu tekitada.
- **Autentimine (ADR 0081)** — rollikontroll ALATI `is_at_least()` / `isAtLeast()`; `GET /prosopography/{id}` on avalik, uus tundlik väli → `SECRET_FIELDS`.

### Üleslaadimine ja OCR — `server/upload/CLAUDE.md`

- **Lehtede materialiseerimine (ADR 0028)** — VUTT materialiseerib ja avaldab lehthaaval, LOSS ainult OCR-ib; `applying` ajal poll staatust ei muuda ega pilte ei laadi (I1–I3); `RENDER_SEMAPHORE(1)` on protsessi-lokaalne.
- **Upload** — neljaastmeline viisard, fail tükkidena (ADR 0047), OCR-i alles pärast poolitusotsust.
- **Kaugkoristus (ADR 0024)** — OCR-serveris kustutatakse ainult failid; kataloogi `rm -rf` lennusoleva töö alt kukutab kogu teenuse.
- **`page_map` (ADR 0030)** — lähteleht → väljundlehtede LIST, mitte `int`.
- **OCR vea-märgend (ADR 0025)** — `.err` = lahendatud leht nagu `.txt`; tühi väljund ei ole viga.

### Prosopograafia — `server/prosopography/CLAUDE.md`

- **Eluloo keeleväljad (ADR 0039)** — `biography_et` / `biography_en` / `aa_raw`, `biography` on skeemist väljas; tõlkeankur ainult kinnitusega.
- **Isikukaart (ADR 0048)** — `review` on serveri väli; uus isik ainult `create_person_checked`; `ext_id_claim_lock` ENNE `person_lock`-i; välispäring mitte luku all.
- **Isiku seosed (ADR 0056)** — liik AINULT `network_rules.classify_pair`-is; trükikoht EI OLE kohtumiskoht.
- **Ameti- ja asutuseregister (ADR 0059)** — identiteet on VUTT-i võti, mitte Q-kood; fakti `notes` PEAB vormi mustandis olema.
- **Album Academicumi toorik** — `aa_raw` on allikakirje: ei tõlgita, ei ole eluloo varuvariant.
- **Nimevariandid** — taustal `people_ops.py` → `person_aliases.json` → `authors_text`; otsing leiab kõik kujud.
- **`person_to_works.json`** — kaks kirjutajat (rollid ja `mentioned`), kumbki ei pühi teise kirjeid.

### Frontend — `src/CLAUDE.md`

- **i18n (ADR 0011)** — `fallbackLng` on VÄLJAS: uus võti MÕLEMASSE keelde korraga; nimeruum → `locales/namespaces.ts`.
- **Lehe vahetus (ADR 0010, 0060)** — CodeMirror ei monteeru maha: lähtesta olek selgesõnaliselt; `pageSwapAnnotation` ei ole `userEvent`; perioodiline sõltuvus ei lae lehte uuesti.
- **Aktiivne kogu URL-is (ADR 0038)** — AINULT `useCollectionUrlSync`; oma vastassuunalist effecti ei lisata.
- **Eksemplari leht (ADR 0079)** — kirjet toimetab AINULT `ExemplarList`; leheloend tuleb eksemplaride vastusest, mitte Meilist.
- **Markdown (ADR 0008)** — `MarkdownEditor` + `MarkdownView`, ei mingit `rehype-raw`-i.
- **Ikoonid (ADR 0086)** — tähendusega ikoon tuleb `components/icons.ts`-ist, mitte otse `lucide-react`-ist.
- **z-index** — päis `z-[1200]`, täisekraani-modaal `z-[1300]`, tegevusribad `z-[1100]`; `z-50` ei piisa.
- **Dialoogid ja vormid** — `useUnsavedChangesGuard`, `useConfirm()`, `useNotify()`, mitte natiivne `alert`/`confirm`; numbriväli `type="text" + inputMode="numeric"`.

### Redaktor ja pildiredaktorid — `src/components/editor/CLAUDE.md`, `src/components/pagePrep/CLAUDE.md`

- **Marginaalia (ADR 0003, 0009)** — iga füüsiline rida on eraldi `<m>…</m>`, `<m>` on välimine; normaliseeritakse AINULT salvestamisel.
- **CodeMirror `VuttMarkupExtension`** — paaristägid = mark + `atomicRanges`, MITTE `Decoration.replace`; `marginaliaProtectionFilter` jääb listis viimaseks.
- **Kaks pildiredaktorit (ADR 0049)** — `PageImageEditorModal` ja `SplitPageDetail`: muudatus tehakse ja kontrollitakse MÕLEMAS, ühine osa `components/pagePrep/`-is.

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

**Git-versioonihaldus** — iga salvestus commitib `.txt` + `.json`; esimene commit = originaal-OCR
(alati taastatav). Sama kehtib prosopograafia kaartidele (`save_with_git`). Admin taastab
Workspace'i „Ajalugu" tabist. **Kommentaaride taaste = ÜKS git-commit** (`onCommentsRestored`).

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

**Üks protsess on teadlik piirang:** ~60 lukku ja semafori kehtivad ainult ühe protsessi sees.
Workerite lisamine on eraldi projekt, mitte seadistus — mõõda enne, mis tegelikult piirab.
