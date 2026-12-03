# VUTT MCP-server

Annab lokaalsetele agentidele (Claude Code, Codex CLI, Gemini CLI, Antigravity)
ligipääsu VUTT-i transkriptsioonidele ja prosopograafiale. stdio.

Enamik tööriistu on lugemiseks. Ühekordse üleandmiskoodiga saab MCP esitada
ainult **ootel prosopo ettepaneku**; isikukaarti või registreid ta ei muuda
(ADR 0058).

Server on VUTT-i HTTPS-API õhuke klient. Ootel ettepaneku üleandmiseks lisandub
backendis eraldi piiratud API; ülejäänud tööriistad kasutavad seniseid päringuid.

## Paigaldus

```bash
pipx install -e mcp/            # → käsk `vutt-mcp` PATH-il
export VUTT_MEILI_SEARCH_KEY=…  # tootmise otsinguvõti
```

| Muutuja | Vaikimisi |
|---|---|
| `VUTT_BASE_URL` | `https://vutt.utlib.ut.ee` |
| `VUTT_MEILI_SEARCH_KEY` | — (kohustuslik) |

Võti on repo `.env`-is nime all `MEILI_SEARCH_KEY` (ADR 0021 — üks nimi ühe
seade kohta). MCP-server ise loeb `VUTT_MEILI_SEARCH_KEY`; see on teadlik
erand, sest `vutt-mcp` paigaldatakse pipx-iga globaalselt ega loe repo
`.env`-i, ja prefiks väldib kollisiooni kasutaja shellis oleva võõra
`MEILI_SEARCH_KEY`-ga. Väärtus on sama.

### Teine kasutaja (ilma repota)

Repo on avalik, kloonida pole vaja.

**Väline kasutaja (doktorant, uurija) saab avaliku tenant-tokeni, MITTE serveri
otsinguvõtit** (ADR 0090). Serveri võti näeb piiratud kogusid ja on saidi
tokenite allkirjastamisvõti; token näeb ainult avalikku korpust, aegub ise ja
on eraldi tühistatav. Token tehakse serveris:

```bash
docker exec vutt-backend python3 scripts/mcp_tenant_token.py create --name doktorant-x --until 2027-06-30 --description "Nimi, projekt"
docker exec vutt-backend python3 scripts/mcp_tenant_token.py list
docker exec vutt-backend python3 scripts/mcp_tenant_token.py revoke --name doktorant-x   # token kehtetu
```

`create` kirjutab stdout-i ainult tokeni — saada see turvalise kanali kaudu.
Uus token samale nimele = `revoke`, siis `create`.

Kasutaja paigaldab (token läheb samasse muutujasse, mida võti kasutab):

```bash
pipx install "git+https://github.com/meelisf/VUTT#subdirectory=mcp"
claude mcp add --scope user vutt --env VUTT_MEILI_SEARCH_KEY='<token>' -- vutt-mcp
claude mcp list                  # vutt: ✓ Connected
```

Tokeniga töötab kõik lugemine avalikus korpuses; `list_work_sets` näitab ainult
avalikke kogusid (neist avalikke teoseid). Aegunud/tühistatud token → tööriist
ütleb „VUTT lükkas võtme tagasi … tõenäoliselt aegunud".

Serveri võtit (`MEILI_SEARCH_KEY`) anna ainult adminile — see annab ligipääsu ka
piiratud kogudele ja kõigile töökollektsioonidele (`/mcp/work-sets` admini õigustes).

Uuendus: `pipx reinstall vutt-mcp` (mitte-editable install ei järgi `git pull`-i),
seejärel uus agendiseanss. Codex/Gemini: sama väärtusega järgmise jaotise käsud.
Ettepanekute tööriistad vajavad agendikoodi (superadmin või agendi õigusega admin,
`/admin/agents`); kirjanduskogu
tööriistu ilma oma Zotero indeksita ei teki.

## Kliendi seadistus

Serverit **ei anta agendile kaustana** — see registreeritakse kliendile üks
kord, misjärel tööriistad on olemas igas seansis, ükskõik millises kataloogis.
`mcp/` kaust on ainult paigalduse allikas.

Käsuasendus loeb võtme repo `.env`-ist, et väärtus ei satuks shelli-ajalukku
ega agendi transkripti. **Jooksuta iga rida tervikuna ühe käsuna** — kui
tõstad `$(...)` eraldi `KEY=`-reale, kaob see teise käsu ajaks (nt Claude
Code'i `!`-käsud käivad igaüks omas shellis) ja server registreeritakse
tühja võtmega.

```bash
# Claude Code — kättesaadav igas projektis sellel masinal
claude mcp add --scope user vutt --env VUTT_MEILI_SEARCH_KEY="$(grep '^MEILI_SEARCH_KEY=' /home/mf/LLM/VUTT/.env | cut -d= -f2- | tr -d '"')" -- vutt-mcp

# Codex CLI
codex mcp add vutt --env VUTT_MEILI_SEARCH_KEY="$(grep '^MEILI_SEARCH_KEY=' /home/mf/LLM/VUTT/.env | cut -d= -f2- | tr -d '"')" -- vutt-mcp

# Gemini CLI — `-s user` on oluline, vaikimisi on scope `project`
gemini mcp add -s user -e VUTT_MEILI_SEARCH_KEY="$(grep '^MEILI_SEARCH_KEY=' /home/mf/LLM/VUTT/.env | cut -d= -f2- | tr -d '"')" vutt vutt-mcp
```

`^MEILI_SEARCH_KEY=` lõpu-`=` on tahtlik — ilma selleta haaraks grep kaasa ka
`MEILI_SEARCH_KEY_UID` rea.

Antigravity: oma UI kaudu (Settings → MCP), sama käsk `vutt-mcp` ja sama
keskkonnamuutuja.

Kontroll: `claude mcp list` / `codex mcp list` / `gemini mcp list`.

`Failed to connect — CONNECTION_CLOSED` tähendab peaaegu alati tühja võtit:
`claude mcp add` võtab `--env` väärtuse vastu ka siis, kui käsuasendus ei
leidnud midagi, ja veateade ei vihja võtmele kuidagi. Diagnostika:
`claude mcp get vutt` näitab, kas `VUTT_MEILI_SEARCH_KEY=` on tühi;
`vutt-mcp </dev/null` kirjutab konfiguratsioonivea `stderr`-i.

Kolm asja, mis üllatavad:

- **Editable install** (`pipx install -e`) tähendab, et pipx-venv osutab tagasi
  repo `mcp/` kausta. Kausta liigutamine või kustutamine lõhub serveri.
  `git pull` jõustub kohe, aga klient peab serveri taaskäivitama (uus seanss).
- **README-d agent lugema ei pea** — tööriistade kirjeldused tulevad protokolli
  kaudu kaasa. See fail on inimesele.
- Server käib **avaliku HTTPS-API vastu**, mitte lokaalse backendi vastu.
  Lokaalse vastu testimiseks lisa `--env VUTT_BASE_URL=http://localhost:8002`.

## Tööriistad

| Tööriist | Mida teeb |
|---|---|
| `search_pages` | Täistekstiotsing, lehekülje-katked |
| `search_works` | Sama teosetasandil + esindav lehekülg |
| `list_work_sets` | Töökollektsioonid (id, nimi, liikmete arv, arhiveeritud); `search_pages`/`search_works` parameeter `work_set` piirab otsingu kogu liikmetega |
| `get_work` | Teose metaandmed + lehekülgede loend; ESTERi kirje number (`ester_id`) ja arhiiviviited (hoidja · kohaviit · digikoopia) — agendi eksemplariettepanekute lähtepunkt (#703) |
| `get_pages` | Lehekülgede vahemiku täistekst (kuni 20 lk) |
| `get_page_image` | Ühe skaneeringu täisresolutsiooniga pilt OCR-i kontrolliks |
| `search_persons` | Isikuotsing (nimevariandid kaetud) |
| `get_person` | Isikukaart + seotud teosed (kuni 50) |
| `get_person_enrichment_context` | Ühe isiku ametite ja hariduse täielikud JSON-kirjed + `updated_at` ettepaneku koostamiseks |
| `search_enrichment_registry` | Ametite või asutuste registrikandidaadid püsivõtme, Q-koodi ja nimevariandi järgi; eristab puuduva registri tühjast tulemusest |
| `submit_person_enrichment_proposal` | Toimetaja koodiga (8 h; üks isik või kõik isikud) ootel ettepanek VUTT-i ülevaatuseks; kaarti ei muuda |
| `get_work_parts` | Teose olemasolevad osad leheküljenumbritega, lehtede arv ja `pages_version`; käsikirjal määratud lehenummerdusega ka osa `address` (nt `fol. 10r–[10v]`, nurksulgudes tuletatud; #630) |
| `submit_work_parts_proposal` | Teose osade (kirjad, istungid jm) ootel ettepanek toimetaja koodiga; teost ei muuda |
| `get_work_exemplars` | Teose eksemplarid püsiva `id`-ga (hoidja, kohaviit, konvoluut jm) + hoidjate register; piiratud teose kohta viga (#703) |
| `get_works_exemplars` | Sama mitme teose kohta ühe päringuga (kuni 50 `work_id`-d); piiratud/puuduv teos läheb `errors`-i. Kasuta tsükli asemel — server piirab sagedust (nginx `vutt_api`, ~10 päringut sekundis kogu ülikooli IP kohta) |
| `submit_exemplar_proposal` | Eksemplaride ettepanek ESTERi põhjal (uus eksemplar / olemasoleva muudatus `base`-iga, igal real ESTERi allikas); koodi andnud toimetaja kinnitab teose halduse „Eksemplarid" vahekaardil; teost ei muuda |
| `get_page_source` | Lehe toortekst (märgendus, reavahetused) + `stem` + `text_hash` + lubatud tägid; nõuab agendikoodi (#641) |
| `submit_page_text_proposal` | Lehe teksti asendused (`old` → `new`) ootel ettepanekuna; koodi andnud toimetaja vaatab Workspace'is pildi kõrval üle; lehti ei muuda |
| `list_filter_values` | Legaalsed filtriväärtused |

`get_person_enrichment_context` ei kärbi ameti- ega hariduskirjeid vaikselt:
väga suure või vigase kaardi korral annab vea.

**Agendikood on ÜKS** (ADR 0058 täiendus 2026-10-20): superadmin või agendi õigusega
admin (#869) loob selle VUTT-i agentide lehel (`/admin/agents` → „Loo agendikood",
`POST /api/files/agent-handoff`) ja
sama kood kehtib `submit_person_enrichment_proposal`-ile, `submit_work_parts_proposal`-ile,
`submit_exemplar_proposal`-ile ning `get_page_source` / `submit_page_text_proposal`-ile — kõigis teostes ja kõigil
isikutel, 8 h, iga liigi esituste lae piires. Tööriistad talletavad ainult ajutise
ettepaneku. Ootel ettepanekud on samal lehel ühes loendis (admin näeb oma koodiga tulnuid,
superadmin kõiki)
(`GET /api/files/agent-proposals`); rida viib sinna, kus otsustatakse: lehe tekst
redaktorisse, osad teose halduse „Osad" vahekaardile, eksemplarid „Eksemplarid"
vahekaardile, isiku kirjed isikuvormi.
Koodi ei panda MCP seadistusse. Toimetaja värskendab isikuvormi „Ametid ja
haridus” jaotises ootel ettepanekuid, valib vajadusel teise
registrivaste, parandab aja või allikakoha ning kinnitab valitud kirjed või
lisab tõendi olemasolevale kirjele. Kinnitamine nõuab sama sessiooni
ja värsket kaardiversiooni; MCP-le kinnitamise tööriista ei ole. Puuduva
registrivõtmega viidet ei kinnitata seosena. `search_enrichment_registry`
tagastab praegu `registry_available=false`, kuni #462/#471 registrifailid on
loodud; tühja tulemust ei tohi tõlgendada uue registrikirje vajadusena.

OCR-i kontrollimiseks kutsu `get_page_image(work_id, page)` ja võrdle pilti
`get_pages(work_id, page, page)` tekstiga. `page` on skaneeringu 1-põhine
järjekorranumber, mitte trükitud paginatsioon. Tööriist tagastab MCP
pildisisu (vajab seda toetavat klienti), mitte ainult pildilingi.

Otsing on vaikimisi range (`matchingStrategy: "all"` — kõik päringu sõnad peavad
esinema). `relax_matching=true` lülitab Meili vaikekäitumisele.

Lehekülje­numeratsioon on VUTT-i sisemine 1-põhine skaneeringute järjestus —
mitte trükise paginatsioon ega foliatsioon.

### Serveri juhend (`instructions`)

`vutt_mcp/instructions.py` sisaldab teksti, mille klient süstib mudeli konteksti
juba ühendumisel — enne esimest tööriistakutset. Sinna kuulub see, mida ükski
üksik tööriista kirjeldus ei ütle: korpuse **keelekihid** (allikad ladina/saksa/
rootsi/kreeka, sekundaarkirjandus saksa/eesti), tööriistade järjekord ja
`work_id` tähendus.

**Claude Code lõikab juhendi 2048 märgi pealt** (logib „Server instructions
truncated from N to 2048 chars") — teksti pikendades jälgi seda piiri;
`mcp/tests/test_instructions.py` valvab.

## Kirjanduskogu (valikuline, lokaalne)

Lokaalne sekundaarkirjanduse kogu Zotero põhjal. **Tööriistad tekivad ainult
siis, kui indeksifail on olemas** — teisel paigaldajal neid ei ole.

```bash
vutt-library index     # loeb Zotero kollektsiooni „VUTT kirjandus", ehitab indeksi
vutt-library status    # mis kogus on
```

| Muutuja | Vaikimisi |
|---|---|
| `VUTT_LIBRARY_DB` | `~/.local/share/vutt-library/library.db` |
| `VUTT_LIBRARY_COLLECTION` | `VUTT kirjandus` (nimi või Zotero key) |
| `VUTT_LIBRARY_ZOTERO_DIR` | `~/.zotero/Zotero` (ainult `storage/` jaoks) |
| `VUTT_LIBRARY_ZOTERO_API` | `http://127.0.0.1:23119/api/users/0` |

| Tööriist | Mida teeb |
|---|---|
| `list_literature` | Kogu sisu: doc_id, viide, lehekülgede arv |
| `search_literature` | Täistekstiotsing → katked + tsiteeritav viide |
| `get_literature_pages` | Lehevahemiku täistekst (`page_ref` on kohustuslik) |

Kolm asja, mis üllatavad:

- **Zotero peab indekseerimise ajal jooksma** ja Local API olema lubatud
  (Settings → Advanced). Otse `zotero.sqlite` lugemine ei ole võimalik —
  jooksev Zotero hoiab baasi lukus nii, et isegi read-only ühendus kukub.
- **`page_ref` on kohustuslik.** Trükise lehekülg ja PDF-i leht ei ole samad;
  vaikimisi valik oleks vaikne viga.
- **Kogusse pane ainult kvaliteetse OCR-iga PDF-e.** Indekseerija ei hinda
  tekstikvaliteeti ja lagunenud OCR jääb otsingust vaikselt välja.

### Loojad ja rollid

`get_work` näitab kogu `creators`-massiivi rollide kaupa. Tuletatud väljad
`autor`/`respondens` ei kata **praesest, gratulante ega eessõna autorit** —
need elavad ainult `creators`-is.

| Roll | Tähendus |
|---|---|
| `auctor` | autor |
| `praeses` | eesistuja (disputatsiooni juhataja, sageli tegelik autor) |
| `respondens` | kaitsja |
| `aui` | eessõna või järelsõna autor |
| `dedicator` | pühendaja |
| `gratulator` | õnnitleja (gratulatsiooniluuletuse autor) |
| `editor` | toimetaja |

Otsingutulemuse päises näidatakse ainult peamine looja rolliga + respondens;
täisnimekiri tuleb `get_work`-ist.

### Otsinguulatus ja rühmitamine

**Lehe tähistus** (leheküljenumber, signatuur, siirdeviit, veerutiitel; ADR 0070) ei ole
otsingutekstis — `search_pages` seda ei leia; `get_pages` näitab märgendatud tähistust
lehe päises (`signatuur A iij · siirdeviit Vor⸗`).

`search_pages` otsib **ainult lehetekstist** (`PAGE_SEARCH_FIELDS`), `search_works`
ka pealkirjast, autoritest ja osade isikutest (`WORK_SEARCH_FIELDS`, ADR 0072). Teose metaandmed on
dubleeritud igale lehe-dokumendile, nii et ilma selle piiranguta andis üks
pealkirjavaste kõik teose leheküljed „vasteks" — „Buchdrucker" 469 vastet,
millest 380 ei sisaldanud sõna, ja top-10 ühest teosest. Vt ADR 0027.

Vastus on rühmitatud teose kaupa (päis üks kord) ja teoseülene otsing laotatakse
teoste peale: kuni `PAGES_PER_WORK` (3) lehte teose kohta. `work_id`-ga piiratud
otsingus kappi ei ole — seal ongi küsimus „kus SELLES teoses".

### Korduste kokkusurumine (`collapse_repeats`)

OCR-mudel läheb mõnel leheküljel sõlme ja kordab sama plokki kümneid kuni
tuhandeid kordi. Mõõdetud 2026-08-25: **494 lehte (2,0 %) 127 teoses**,
unikaalset teksti mediaanina 27 %, maht 846 sõna vs tavalise lehe 255.
493 neist on seisundis „Toores". **Re-OCR ei aita — silmus on mudelis**,
mitte andmetes; parandus tuleb koos uue mudeliga.

`get_pages` surub järjestikused kordused kokku, aga **NÄHTAVALT**:

```
— [sama 1-sõnaline lõik kordub veel 1819× — välja jäetud]
```

Märgend ütleb ploki, korduste arvu ja selle, et midagi jäi välja; originaal on
lehe lingi taga. **Vaikne kokkusurumine on keelatud** — agent tsiteeriks siis
transkriptsiooni, mida failis ei ole. Läved: ≥4 kordust JA ≥12 sõna
(vähem = ehtne retoorika), periood kuni 30 sõna.

Kokkusurumine EI puuduta otsingukatkeid — need on niikuinii 40 sõnaga piiratud.

Kordus ei ole alati viga: `g194aj` (Album Academicum) lk 53 on statistikatabel,
kus tühje lahtreid märgib kriips. Seepärast on märgend kirjeldav, mitte
diagnoosiv — programm ei suudaks silmust ehtsast kordusest eristada.

### Avastusrežiim ja pagineerimine

`compact=true` (mõlemal otsingutööriistal) jätab katked välja: `search_pages`
`limit=50` puhul 17 584 → 4657 märki (−74 %), `search_works` `limit=10` puhul
5916 → 3284. Vastuse lõpus on `Järgmine leht: offset=N`, aga ainult siis, kui
aken sai täis JA vasteid on veel — muidu lubaks vihje tühja järelpäringut.

**Loenduri ühik on välja öeldud**, sest „Vasteid kokku" üksi luges üks agent
teoste arvuks ja teine lehekülgedeks:

- `search_pages` → `Vasteid kokku: 1929 lehekülge (kuvatud 10 lk 4 teosest)`
- `search_works` → `Teoseid kokku: 571 (kuvatud 10)`

`distinct: work_id` puhul ONGI `totalHits` teoste arv (kontrollitud: `oratio`
571 = 571 eri teost) — vale oli ainult silt, mitte arvutus.

### Seisund

Lehekülje seisundeid on **viis**: `Toores`, `Töös`, `Parandatud`,
`Annoteeritud`, `Valmis`. Kolmene `Toores/Töös/Valmis` on `WorkStatus` — teose
koondstaatus, eri asi. Sõnavara elab `src/types.ts`-is.

`get_work` ei loetle lehti ükshaaval, vaid **vahemikena** (`format_page_index`):
korpuses on mediaanteoses 9 lehte ja 89 % teostest kannab kõigil lehtedel sama
seisundit, nii et rida lehe kohta oli peaaegu puhas kordus — 706-leheküljeline
teos maksis ~18 000 tokenit, vahemikena ~33 (kogu korpuse peale −93 %).
Kodeering käib tegelike lehenumbrite peale, nii et auk numbrites annab eraldi
vahemiku. Täis-URL-i iga lehe juures annavad endiselt `search_pages` ja
`get_pages` — need on kohad, kust lehe sisuni jõutakse.

Skaala seletus on **ainult `instructions.py`-s**, mitte vastustes: klient süstib
juhendi konteksti üks kord seansi kohta, vastuses kordumine maksis ~100 tokenit
päringu kohta. `test_meili_contract.py` valvab, et juhend kõiki `types.ts`-i
seisundeid nimetaks; `test_instructions.py` valvab 2048-märgi lage, millest
klient juhendi lõikab. Sama loogika rollilegendil: `needs_role_legend()` väljastab
selle ainult siis, kui teosel on mõni roll peale `auctor`-i.

## Arendus

```bash
.venv/bin/pip install -e mcp/
.venv/bin/pytest mcp/tests/                      # võrguvabad
VUTT_MEILI_SEARCH_KEY=… .venv/bin/pytest mcp/tests/ -m live   # päris API vastu
```

CI jooksutab `pytest tests/ mcp/tests/` — selgesõnaline tee, sest `testpaths`
üksi ei kataks seda.

**Invariandid** (vt `docs/_archive/superpowers/specs/done/2026-08-15-vutt-mcp-server-design.md`):

- `vutt_mcp` EI TOHI importida `server`-it runtime'is — pipx-venv on isoleeritud.
  Testid tohivad (`mcp/tests/conftest.py` lisab repo juure sys.path'i).
- `mcp/tests/` EI TOHI sisaldada `__init__.py`-d — pakett `mcp.tests` varjutaks
  repo enda `tests` paketi ja lõhuks 5 olemasolevat testi.
- `mcp` sõltuvus on AINULT `requirements-dev.txt`-is — backend-konteiner ei vaja
  teda ja tootmise lukk (`requirements.lock`) ei tohi MCP SDK tõttu liikuda.
- Iga tööriist on `@mcp.tool(structured_output=False)`. Vaikimisi lisaks SDK
  `-> str` tagastusele ka `structured_content`-i, mille tugi on klientide vahel
  ebaühtlane.
- stdio-režiimis kirjutab ainult MCP protokoll `stdout`-i; logid `stderr`-i.
- Skaneeringu pilti annab ainult `get_page_image` (OCR-i kontrolliks) — tokenita
  päring pildiserverisse, seega sama ligipääs mis sisselogimata töölaual; muud
  tööriistad annavad töölaua lingid.
- Meili väljanimed on legacy (ADR 0006). `mcp/tests/test_meili_contract.py`
  valvab, et päringus kasutatavad väljad oleksid indeksiseadetes õiges rühmas
  (filterable / sortable / searchable) — mitte ainult dokumendis olemas.

**Võltsandmed peavad päris kuju peegeldama.** Neli viga jõudsid teostuses läbi
ainult seetõttu, et fixture'id olid tootmisest lihtsamad:

1. listingu `occupations` on LinkedEntity-objektid, mitte stringid;
2. `get_work` päis oli tühi — päring ei küsinud metaandmevälju;
3. `creators` puudus päringust, nii et praeses/gratulandid/eessõna autor kadusid;
4. seisundeid on viis, mitte kolm (`Parandatud`, `Annoteeritud` puudusid legendist).

Kõik neli tulid välja live-kontrollis. Uue välja lisamisel kontrolli kuju
päris API vastu, ära oleta fixture'i põhjal.
