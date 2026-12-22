# VUTT-i koodiülevaade 22.12.2026 — lai vaade

Aluseks on `8ff4f716`. Varasemad ülevaated otsisid peamiselt üksikvigu. See vaatab, **mis mustrid vigu juurde toodavad** ja mida edaspidi silmas pidada. Lugesin läbi 19.11, 11.12 ja 19.12 ülevaated ning kontrollisin koodi valikuliselt: otspunktid, veakäsitlus, ettepanekumoodulid, OCR-i järeltöötlus, sõltuvused, väravad ja dokumentatsioon. Tootmist, logisid ja kasutajaliidest brauseris ei vaadanud. Ülevaate käigus koodi ei muudetud; hilisemad parandused on leiu juures lõigus **Lahendus**.

## Üldhinnang

Alus on tugev: väravad on rohelised, otspunktide õigused on järjekindlad ja kriitilist viga ei leidnud. Suurim risk ei ole enam üksik viga, vaid **kasv**. Kolme kuuga (15.09 → 22.12) kasvas `server/` 30 300 realt 49 700-ni ja `src/` 64 100 realt 105 000-ni (koos testidega). Viimased 100 PR-i (alates 13.11) lisasid ~38 900 rida ja ühelgi pole GitHubis ülevaatust kirjas. Reegleid hoiavad koos testid, ADR-id ja `CLAUDE.md`, seega tasub hoida just neid.

## Leiud

### D22-01 · P1 · Eesti `õ` → `ō` rikkumine jätkub trükistel (#909)

[`convert_ocr_text`](../../server/macron.py#L117) jätab teksti puutumata ainult siis, kui `languages is None`. Kui trükise keeled on lihtsalt täitmata, tagastab [`work_languages`](../../server/macron.py#L92) aga `[]`.

**Katse:** `convert_ocr_text("sõna õpetus põhja", [])` → `sōna ōpetus pōhja`.

See on nimekirja ainus leid, mis rikub andmeid edasi. Rike on vaikne ja iga uus trükis suurendab hiljem parandatavat hulka. Praegust käitumist kinnitab ka test `tests/test_macron_ocr_postprocess.py:111`.

**Soovitus:** panna leke kinni kohe, kahju parandamisest eraldi: `[]` käitub nagu `None`. Samas kontrollida, kas 02.11 trükimudel kirjutab makroni juba ise. Kui jah, võib järeltöötluse ka trükistelt eemaldada (ADR 0062 samm b oli mõeldud vanale mudelile).

**Lahendus (PR #940):** `[]` käitub nagu `None`. Trükimudel on alates 20261006 makroniga treenitud, seega on allesjääv tilde haruldane. Lahti jäävad teosed, mille keeled on täidetud, aga `est` puudub, ja juba rikutud lehed (#909).

**Andmed parandatud 22.12 (PR #942):** `ō` → `õ` 24 teoses, 99 lehel; `1759-diarium`-i impordi lehemärgid eemaldatud. XIX sajandi eelses eesti tekstis `õ`-d ei ole, need lehed (4934p1, 6otsr5 jt) on käsitsi parandada.

### D22-02 · P2 · Vigane päringukeha annab 500, ka sisselogimata

[`get_json_data`](../../server/deps.py#L85) on paljas `await request.json()`. Keha loeb nii või otse `request.json()`-iga 74 otspunkti, neist 11 autentimata.

**Katse:** `/login`, `/verify-token`, `/register`, `/invite/validate`, `/reset/validate`, `/prosopography/query` ja `/prosopography/work-titles` vastasid kehadele `{katki`, `[]`, `"x"` ja `\xff` kõik 500-ga. `/login` annab 500 ka siis, kui `username` on arv.

Andmeid see ei ohusta. Iga selline 500 läheb aga admini vealogisse ja liikluse häire arvestab 5xx-vastuseid, nii et robot saab tekitada müra, mis varjab päris vigu.

**Soovitus:** parandada ühes kohas: `get_json_data` tagastab 400, kui JSON on vigane või ei ole objekt, ja otsesed `request.json()` kutsed lähevad selle peale. Sinna sobib ka #845 `read_json_body(request, max_bytes)`: baidipiiriga lugemine on praegu seitsmes kohas eraldi kirjutatud.

**Lahendus:** `get_json_data` annab vigase JSON-i ja mitte-objekti korral 400, ruuterid kasutavad ainult seda ja autentimise tekstiväljad käivad `json_str`-i kaudu. Kolm erandit käsitlevad vigast keha ise. Valvur: `tests/test_vigane_json_keha.py`. Baidipiiriga lugemise ühendamine jääb #845-sse.

### D22-03 · P2 · D19-02 parandati ühes kohas kolmest

`{"items": 123}` andis metaandmete ettepaneku otsusel 500 ja see parandati PR-is #938. Sama rida on alles kahes sõsarkohas: [work_exemplars.py:264](../../server/routers/work_exemplars.py#L264) ja [work_parts.py:145](../../server/routers/work_parts.py#L145).

**Katse:** mõlemad vastavad 500, parandatud otspunkt 400.

Mõju on väike, sest vaja on agendiligipääsu. Tähtsam on põhjus, vt D22-04.

**Lahendus:** kõik kolm otspunkti kasutavad ühist `deps.parse_items`-it, mõlemal sõsarkohal on test.

### D22-04 · P2 · Viis ettepanekumoodulit on üksteise koopiad

`exemplar_proposals`, `work_metadata_proposals`, `work_part_proposals`, `page_text_proposals` ja `enrichment_proposals`. Funktsioonide võrdlus: `_db`, `_clean`, `_parse_picks`, `_read_meta` ja `_serialized` on eksemplaride ja metaandmete moodulis **identsed**, `issue_handoff` 97% ja `submit` 86% sarnane. `_serialized` on identne kolmes moodulis. Need moodulid on viimase kolme kuu enim muudetud backend-koodi hulgas ja uusi liike on plaanis (#703, #804, #492).

**Soovitus:** enne **kuuendat** liiki tõsta ühine osa moodulisse `proposal_store.py`: skeem ja aegumine, `_parse_picks`, otsuste lukk, „kood enne sisu” järjekord (N19-06) ja kokkuvõtte loend. Liigipõhine valideerimine ja rakendamine jäävad eraldi.

**Lahendus:** `server/proposal_store.py` (ADR 0058 täiendus 2026-12-22): ühendus, viga, lukk ja valiku kontroll kõigil viiel, esitus/loend/otsus kahel reapõhisel liigil.

### D22-05 · P2 · OCR-i teksti normaliseerimise tõrge neelatakse impordil logita

[`normalize_txt_file`](../../server/upload/import_work.py#L23) lõpeb `except Exception: pass`-iga. Impordi jätkumine on õige, vaikus mitte: leht jõuab korpusesse marginaalia-, makroni- ja fraktuurireegleid läbimata ning sellest ei jää jälge.

Kokku on `server/`-is 373 `except Exception` plokki, neist 90 ainult `pass`/`continue`. Vaatasin läbi üheksa upload'i, re-OCR-i ja indekseerimise mooduli omad: valdav osa on ühenduse või ajutise faili koristus ja sobib nii. Lisaks normaliseerimisele väärivad logirida:

- [admin_page_ops.py:322](../../server/admin_page_ops.py#L322): poolitus asendab loetamatu lehe-JSON-i vaikeväärtusega, nii et kommentaarid jäävad uutelt lehtedelt välja (alles ainult gitis). Siin oleks õigem katkestada.
- [meilisearch_ops.py:78, 89, 202](../../server/meilisearch_ops.py#L78): loetamatu isikute, siltide või arhiivide fail annab vaikselt vaesema indeksi.

**Lahendus:** normaliseerimise tõrge ja loetamatud registrid logitakse; poolitus katkeb loetamatu lehe-JSON-i korral enne ühtki muudatust.

### D22-06 · P2 · Backendil ei ole CI-s ühtegi staatilist kontrolli

Frontendil on `tsc` ja ESLint, Pythoni 50 000 rida kontrollib ainult pytest. Proovijooks:

- `ruff` leidis 199 kasutamata importi ja 4 kasutamata muutujat, sh [`destructive_started`](../../server/upload_ops.py#L793): kommentaar räägib sellest tagasipöörde tingimusena, kuid muutujat ei loeta.
- `mypy` andis 103 teadet 179 failis. Vaatasin läbi kahtlasemad (`upload_ops.py:961`, `page_address.py:176`, `reocr_ops.py:928`) ja need olid valehäired.

**Soovitus:** lisada CI-sse `ruff` kitsa reeglistikuga (`F`, `E722`, `PLE`, `ASYNC`), samal põhimõttel nagu ESLint. `mypy` praegu ei tasu ära.

**Lahendus:** `ruff.toml` ja CI samm (`F`, `E722`, `PLE`, `ASYNC`). Välja jäetud `F401` (impordid on ka re-ekspordid ja testide sihtmärgid), `F541` ja `ASYNC240`; testid ja `scripts/archive/` ei ole kontrolli all.

### D22-07 · P2 · Sõltuvuste paigad

| Pakett | Hinnang |
|---|---|
| `vite` 6.4.5 → 6.4.6 | kriitiline teade puudutab võrku avatud dev-serverit; meil on `host: 'localhost'`, seega risk väike. Paik on väike |
| `react-router` 7.18.3 → ≥ 7.18.5 | teated puudutavad serveripoolset renderdust, mida meil ei ole. Uuendada tavakorras |
| `i18next` 25 → ≥ 26.3.4 | suurem versioon, tõlked on meie endi omad. Eraldi töö, kiiret ei ole |
| `pillow` 13.0.0 | teade käib `ImageMath`-i kohta; parandatud versiooni veel pole. Jälgida |

Ülejäänud `npm audit`-i teated on arendustööriistades. **Soovitus:** igakuine automaatne kontroll (nt Dependabot koondatud PR-iga), et see ei sõltuks ülevaatustest.

**Lahendus:** `vite` 6.4.6, `react-router` 7.18.8. Lahti: `i18next` 26 ja automaatne kontroll.

### D22-08 · P3 · Väiksemad

- **Aegunud valvur:** `tests/test_python39_compat.py` keelab `dict | None` kuju, kuigi kõikjal on Python 3.12. Kukutas PR-i #938 asjata. Kustutada.
- **Hulgikustutuse 409** ([WorkManage.tsx:782](../../src/pages/WorkManage.tsx#L782)): valik tühjendatakse, kinnitus jääb lahti („Kustutada 0 lehekülge?”). Kirjas `tegemata_tood.md`-s juunist saati, parandus on üks rida.
- **Metaandmete jälgija ja import** ([meilisearch_ops.py:801](../../server/meilisearch_ops.py#L801)): jälgija loob vaikemetaandmed ja uue ID igale piltidega kaustale, mis on 60 s muutumatu. Kui import seisab allalaadimise ajal üle minuti, võib jälgija vahele tulla. Leitud koodi lugedes, katsega ei kontrollinud. Lahendus: jätta vahele kaustad, mille import on pooleli.

**Lahendus:** kõik kolm parandatud; jälgijal on test `tests/test_metadata_watcher.py`.

## Mida edaspidi silmas pidada

**1. Paranda viga kogu klassina.** D22-03 ei ole erand: sama lugu oli lehelukkude, konfiguratsiooni kirjutuse ja lehejärjekorra reegliga. Leiu sulgemise tingimus võiks olla: *otsi sama muster üle kogu koodi ja kirjuta tulemus PR-i.*

**2. `CLAUDE.md` on liiga suur.** 18 KB juulis, 51 KB nüüd; 60% sellest on invariandid. Fail laetakse igasse seanssi, ka siis, kui töö puudutab üht nuppu, ja pikas failis läheb tähtis reegel kergemini kaduma. Soovitus: juurfaili jäävad töökord, käsud, andmeasukohad ja iga invariandi kohta üks rida ADR-i viitega. Üksikasjad lähevad alamkaustade `CLAUDE.md` failidesse (`server/upload/`, `server/prosopography/`, `src/components/editor/`, `mcp/`), mis laetakse siis, kui seal töötatakse. Sihiks ~15–20 KB.

**Tehtud:** juurfail 23 KB, täistekstid seitsmes alamkausta failis sõna-sõnalt samad; suurust hoiab `tests/test_claude_md.py`.

**3. Dokumentide staatused lähevad koodist lahku.** ADR 0076 ja 0082 on märgitud „teostamata”, kuigi kood kasutab neid. `tegemata_tood.md` on viimati tervikuna kontrollitud 04.08 ja reaviited on nihkunud. Uuenda staatust samas PR-is, mis otsuse teostab.

**4. Üks protsess on teadlik piirang.** Umbes 60 lukku ja semafori kehtivad ainult ühe protsessi sees, seega ei ole „lisame workereid” seadistuse muutmine, vaid eraldi projekt. `CLAUDE.md` skaleerimislõik (gunicorn, Redis) jätab lihtsama mulje. Enne seda tasub mõõta, mis tegelikult piirab.

**5. Suured moodulid: jaga siis, kui neid niikuinii muudad.** `WorkManage.tsx` (1759 rida, 68 `useState`) ja `_replace_work_content_locked` (366 rida) on alates 19.11 ülevaatest **kasvanud**, kuigi #845 on lahti. Eraldi suurt refaktorit ei soovita. Piisab reeglist, et uus funktsioon ei tee neid pikemaks.

**6. Uus funktsioon või stabiilsus.** Alates 22.09 on commit'ides 327 `feat` ja 261 `fix`. Lahti on 36 issue't, osa neist mõttekogud. Pärast suuremat liini tasub teha lühike koristusring.

## Soovitatav järjekord

1. D22-01: leke kinni, seejärel #909 andmeparandus.
2. Üks väike PR: D22-02, D22-03, D22-05 ja D22-08 kaks esimest punkti.
3. D22-06 ja D22-07: `ruff` CI-sse, paigad, automaatne sõltuvuste kontroll.
4. `CLAUDE.md` jagamine.
5. D22-04 enne järgmist ettepanekuliiki.

## Mis on korras

- **Õigused:** käisin läbi kõik otspunktid, mille signatuuris kohustuslikku sisselogimist ei ole. Need on teadlikult avalikud, piletiga, agendikoodiga või `optional_user`-iga. Uut auku ei leidnud; iga funktsiooni sisu ei auditeerinud.
- **Autoriteetsed failid:** `users.json`, kutsed, registreerimised, lähtestustokenid ja töökollektsioonid ei muutu lugemisvea korral tühjaks failiks. Tühjana jätkavad teavitused, sildiregister ja mõni taasteolek; mõju on väike.
- **HTML-i renderdus:** otsest `innerHTML`-i on üks koht (`MarginaliaExtension.ts:358`), sisu tuleb `renderVuttMarkup`-ist.

## Kontrollid

- pytest (`tests/` + `mcp/tests/`): **5078 läbis**, 8 jäid valikust välja. Jooksutasin neljas paralleelses osas: 1 min 7 s, 19.12 ülevaates 4 min. Sama jaotus sobiks ka CI-sse.
- `npm run typecheck`: 0 viga. `npm run lint:ci`: 0 viga, 40 hoiatust (täpselt piiril). vitest: **317 faili, 2684 testi läbis**. Need jooksid järjest, nagu `CLAUDE.md` nõuab.
- Katsed (D22-01…03) tegin ajutiste testidega väljaspool repot.
