# 0094 — Teose metaandmete ettepanek: väljapõhised toimingud agendikoodiga

**Staatus:** ettepanek (2026-12-18), arutlusel. Issue: #935.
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
   `{op, field, value, seen, source}`. Kirjutusvälja `seen` paneb agent sellest, mida ta luges.
   Aegumine (`stale`) arvutatakse lugemisel välja kaupa. Aegunud rida ei blokeeri teisi.
3. **Lubatud väljad on suletud loend:** `title`, `year`, `location`, `publisher`, `genre`,
   `languages`, `type`, `creators` (`set` kogu loendile; isik ainult olemasoleva `vutt:P…` ID-ga,
   roll lubatud rollide hulgast).
   - `type` on ainult `Q1261026` või `Q87167`. Muutus mõjutab OCR-mudeli valikut (`reocr`) ja
     Meili `type_ids`-i. Kinnitus EI käivita uut OCR-i. Ülevaatusvaade näitab hoiatust.
   - Välja jäävad **kogud** (nähtavus ja õigused, ADR 0031/0069), **osad** (ADR 0057), **seosed**
     (ADR 0075) ja **arhiiviviited** (tuletatakse eksemplaridest, ADR 0076; nende jaoks on
     eksemplari ettepanek).
4. **Tõend on kohustuslik igal real:** `source.kind = "ester"` (server kontrollib kirje numbri kuju
   nagu eksemplari ettepanekul) või `"page"` (skaneeringu järjekorranumber + sõnasõnaline tsitaat).
5. **Kahtlus on oma toiming:** `flag` (väli või `field = "*"` kogu teose kohta), vaba tekst, väärtust
   ei muuda. Näiteks „skaneeringud ja metaandmed ei klapi”. Kinnitus tähendab „nähtud”: kirjutust
   ei toimu.
6. **Kinnitus käib olemasoleva tee kaudu:** valitud read rakendatakse ühe `save_work_metadata`
   kutsega `metadata_lock`-i all. Tulemus on üks commit (autor on toimetaja, treiler
   `Proposal: <id>`) ja üks Meili sünk. Õigus on `can_write_work`. Muutusteta tulemus on no-op
   (ADR 0012).

## Tagajärjed

- Uus väli lubatud loendis tähendab valideerimist hoidlas JA ülevaatusvaates. Laiendada ainult siis,
  kui väljal ei ole oma kirjutusteed.
- Agent ei saa ühegi rea kaudu muuta teose nähtavust ega ligipääsu.
- Ülevaatus on `/admin/agents` all nagu teistel liikidel: diff välja kaupa, valik rea kaupa.
