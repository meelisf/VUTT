# Backend — invariandid

Laetakse, kui töötad `server/` all. Üleslaadimine/OCR: `upload/CLAUDE.md` (kehtib ka `upload_ops.py`, `reocr*.py`, `ocr_*.py` kohta — loe see enne nende muutmist). Isikud: `prosopography/CLAUDE.md`.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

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

**Teose osad (ADR 0057)** — `_metadata.json` `parts[]`: lehed on lehetüvede HULK
(katkendlik, leht võib olla mitmes osas). Muudetakse AINULT `/works/{id}/parts`
otspunktidega (`server/work_parts.py`, `metadata_lock`); `/update-work-metadata`
lükkab `parts` tagasi. `refresh_work_mentions` kutsub `sync_work_parts`-i — uus
lehenumbreid/faile muutev tee saab osade sünkroni kaasa, kui ta kutsub
`refresh_work_mentions`-it (ADR 0055); poolitus annab `renamed`-i.
Osa avalik kokkuvõte on `abstract_et`/`abstract_en`, `notes` on toimetaja märkus
(API-s avalik, vaates ainult toimetajale); `abstract_en_src` ankru kirjutab AINULT server
kinnituse peale (ADR 0063). ID-ga isiku puuduva nime täidab `_write` isikukaardilt
(`fill_creator_names`): kuvad ja `authors_text` loevad `name`-i, mitte ID-d.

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

**Ülesanded (ADR 0095)** — `state/tasks.sqlite3`, kood `server/tasks.py`. Nähtavuse otsustab AINULT
`tasks.is_visible` (loend, loendur, ID-päring): isiklikku näeb ainult lisaja, ühist toimetaja, kellele
KÕIK selle teosed on `is_search_visible`; metaandmeteta teos → ainult admin. Kustutatud teose viidet ei
eemaldata, see laiendaks lugejaskonda. Poolituse seos on lehe JSON-i `split_from`: iga lehte poolitav tee
kirjutab selle samas commit'is, puuduv tüvi üksi ei tähenda kustutust. `sync_pages` / `sync_persons` on
olekupõhised, sündmuse andmetele (`renamed`) nad ei toetu.

**Kirjaindeks (ADR 0065)** — `kirjad`: üks dokument kirja-osa kohta, tuletatakse
`meili_doc.build_letter_documents`-iga sama teose LEHEDOKUMENTIDEST (ligipääsuväljad ja
tekst ühest allikast). Iga tee, mis kirjutab/kustutab `teosed`-i, võtab `kirjad`-i kaasa
(sünk: upsert → aegunute kustutus alles pärast edukat taski; nähtavus = PUT indeksis
olevatele kirjadele). Tenant-tokeni `searchRules` annab mõlemale SAMA reegli
(`_access_rule`); teosele piiratud token `kirjad`-i ei saa. Väljanimed ingliskeelsed.

**MCP ettepanekud (ADR 0058)** — MCP kirjutab AINULT ootel ettepaneku (isik — amet, haridus, sünd, surm, päritolu, sugu, elulugu, nimed, staatus, konfessioon, tegutsemisaeg, seos, ID (#834, `enrichment_kinds.py`; ID = ainult salvestus, seos sünkroonib vastastikuse `router._after_person_save` kaudu); teose osad, lehe tekst, eksemplarid, teose metaandmed — ADR 0094: väljapõhine `set` + `seen` / `flag`, `dating` mitte `year`, kogusid/osi/seoseid/eksemplare ei puuduta, `seen` uuesti `metadata_lock`-i all);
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
