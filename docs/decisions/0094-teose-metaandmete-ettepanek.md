# 0094 — Teose metaandmete ettepanek: väljapõhised toimingud agendikoodiga

**Staatus:** vastu võetud, teostatud (2026-12-18). Issue: #935.
**Seotud:** ADR 0058 (MCP esitab ainult ootel ettepaneku), ADR 0012 (muutusteta salvestus on no-op),
ADR 0031/0069 (õigused, kogu nähtavus), ADR 0057 (osad), ADR 0075 (seosed), ADR 0076 (eksemplarid,
`archive_refs` tuletatakse)

## Kontekst

Agent leiab teose metaandmetes vigu, mida ta tõendiga parandada oskaks, aga ei saa neist ettepanekut
teha. Ajend: `rl0xle` metaandmed kirjeldavad Mårgonstiärna kõnet *Sveciae elogia* (ESTER b1520101),
skaneeringud aga Bringanderi kõnet *SveoGothicum jus civile* (b2077327). Pealkirjaväljas on ka
konvoluudi järgmise üksuse kataloogirida. Praegu jõuab selline leid toimetajani ainult vestluse kaudu.

Olemas on ettepanekuliigid isikule, teose osadele, lehe tekstile ja eksemplaridele (ADR 0058).
Teose bibliograafilistele väljadele ettepanekut ei ole.

## Otsus

1. **Viies ettepanekuliik, sama mall.** Üks hoidla `state/work_metadata_proposals.sqlite3`. Kood
   kulutatakse ja ettepanek lisatakse ühes tehingus (`agent_handoff`, `ATTACH`). Autentimata submit
   kontrollib koodi ENNE igat sisulist valideerimist (N19-06). Loend on `GET /agent-proposals` all ja
   nähtavus `proposal_scope` järgi.
2. **Ettepanek koosneb väljapõhistest toimingutest, mitte `_metadata.json` tervikust.** Iga rida on
   `{op, field, value, seen, sources}`. Välja `seen` paneb agent sellest, mida ta luges.
   Aegumine (`stale`) arvutatakse lugemisel välja kaupa, ja aegunud rida ei blokeeri teisi.
3. **Lubatud väljad on suletud loend:** `title`, `dating`, `location`, `publisher`, `genre`,
   `languages`, `type`, `creators` (`set` kogu loendile; isik ainult olemasoleva `vutt:P…` ID-ga,
   roll lubatud rollide hulgast).
   - **Dateering käib ainult `dating`-u kaudu, `year` ei ole lubatud.** `work_dating.dating_updates`
     tuletab `dating`-ust `year` ja `year_display` välja. Ainult aasta muutmine jätaks need
     `dating`-uga vastuollu. Väärtus valideeritakse submitil `clean_dating`-uga. Ülevaatusvaade
     näitab ka tuletatud `year` / `year_display` muutust.
   - `type` on ainult `Q1261026` või `Q87167`. Muutus mõjutab OCR-mudeli valikut (`reocr`) ja
     Meili `type_ids`-i. Kinnitus EI käivita uut OCR-i. Ülevaatusvaade näitab hoiatust.
   - Välja jäävad **kogud** (nähtavus ja õigused, ADR 0031/0069), **osad** (ADR 0057), **seosed**
     (ADR 0075) ja **arhiiviviited** (tuletatakse eksemplaridest, ADR 0076; nende jaoks on
     eksemplari ettepanek).
4. **Tõend on kohustuslik: `sources[]`, vähemalt üks kirje igal real.** Kirje on kas
   `{kind: "ester", ref}` (server kontrollib numbri kuju nagu eksemplari ettepanekul) või
   `{kind: "page", page, quote}` (skaneeringu järjekorranumber ja sõnasõnaline tsitaat). Sama
   parandust võivad toetada nii ESTER kui ka tiitelleht, ja ülevaatus näitab mõlemat.
5. **Kahtlus on oma toiming:** `flag` (väli või `field = "*"` kogu teose kohta), vaba tekst, väärtust
   ei muuda. Kinnitus tähendab „nähtud”, kirjutust ei toimu.
   - **Teose identiteedi vastuolu on esmajoones `flag`.** Kui skaneeringud ja metaandmed kirjeldavad
     eri teoseid (näiteks `rl0xle`), on viga võib-olla hoopis piltide vales seostamises. Siis
     esitab agent `flag "*"` ja võib lisada identiteedivälju muutvad read ainult sama ettepaneku
     sees. Ülevaatus näitab neid lipu all ühe rühmana. Toimetaja otsustab, kumba parandada:
     metaandmeid (kinnitab read) või pilte (lükkab read tagasi, parandus käib teist teed). Seda
     juhist annab MCP tööriista kirjeldus, sest server ise vastuolu ära tunda ei oska.
6. **Iga rida otsustatakse eraldi.** Rea olek on `pending`, `accepted` või `rejected`. Kinnitus ja
   tagasilükkamine käivad valitud ridade kohta, ja valimata read jäävad ootele. Ettepanek on
   suletud alles siis, kui kõik read on otsustatud. Otsustatud read säilivad ka ettepaneku
   aegumisel, nagu eksemplari ettepanekul.
7. **Kinnitus käib olemasoleva tee kaudu ja kontrollib `seen`-i uuesti luku all.** Valitud read
   rakendatakse ühe `metadata_ops.bulk_update_works(all_or_nothing=True)` kutsega: selle
   transform jookseb `metadata_lock`-i SEES, loeb `_metadata.json`-i uuesti ja iga valitud rea `seen` võrreldakse kettal olevaga, sest ülevaatusvaate
   avamise järel võis väli muutuda. Kui mõni valitud rida on aegunud, lükatakse kogu kinnitus
   tagasi vastusega 409 ja aegunud read nimetatakse. Midagi ei kirjutata, toimetaja näeb uut
   seisu ja valib uuesti. Edu korral on tulemus üks commit (autor on toimetaja, treiler
   `Proposal: <id>`) ja üks Meili sünk. Õigus on `can_write_work`. Muutusteta tulemus on no-op
   (ADR 0012).

## Tagajärjed

- Uus väli lubatud loendis tähendab valideerimist hoidlas JA ülevaatusvaates. Laiendada ainult siis,
  kui väljal ei ole oma kirjutusteed.
- Agent ei saa ühegi rea kaudu muuta teose nähtavust ega ligipääsu.
- Teostus: hoidla `server/work_metadata_proposals.py` (`state/work_metadata_proposals.sqlite3`),
  otspunktid `server/routers/work_metadata_proposals.py` (`POST /works/metadata-proposals/source`
  ja `…/submit` koodiga, `GET /works/{id}/metadata-proposals`, `POST …/decide`), MCP
  `get_work_metadata_source` + `submit_work_metadata_proposal`, vahekaart „Metaandmed”
  (`src/pages/manage/metadata/MetadataProposalsTab.tsx`, `/work/{id}/manage?tab=metadata`).
  `seen` võrreldakse projektsioonis `fields_view` / `_key`: olem id järgi (sildi rikastus ei
  aegu), keeled hulgana, isikud (id, roll) järjendina.
- Ülevaatus on `/admin/agents` all nagu teistel liikidel: diff välja kaupa, valik ja tagasilükkamine
  rea kaupa.
- Uus tuletatud väli (nagu `year` `dating`-ust) ei kuulu lubatud loendisse. Lubatud on ainult
  autoriteetne väli, mille tuletuse teeb `metadata_ops` kirjutustee (`dating_updates`).
