# 0092 — Reakastid: eraldi hoidla gitis, aegumine pildi räsi järgi

**Staatus:** TÜHISTATUD (2026-12-13), kood eemaldatud. Oli: vastu võetud, teostatud (2026-12-04). Issue #897.

> **Tühistamine 2026-12-13.** Reakastidega rea järgimine ei toiminud käsikirjades: Gemini
> kastid nihkusid/lagunesid ja horisontaalne ristkülik ei taba kaldus käsikirjarida (partii 1:
> käsikirjades 21–29 % kastidest kahe rea vahel). Töölaual asendas selle joonlaud + aktiivne rida
> (PR #915, spekk `2026-12-11-joonlaud-ja-aktiivne-rida-design.md`). Kogu reakastide kood
> (server `line_boxes`, `line_box_jobs`, `line_rows`, router, Gemini `align_lines`, klient
> `lineFollow/`, `lineBoxApi`, halduse tuvastus/ülevaatus) on eemaldatud; viimane seis on gitis
> enne PR-i „chore: reakastide kood maha". Tootmisandmetes jäänud `data/{slug}/_line_boxes.json`
> failid on nüüd lugejata. Kui rida pildil tuleb tagasi, lahendatakse see tõenäoliselt
> põhimõtteliselt teisiti — allolev on ajalugu, mitte kehtiv invariant.
Spets: [`2026-12-03-rea-jargimine-design.md`](../superpowers/specs/2026-12-03-rea-jargimine-design.md).

## Kontekst

Töölaual tahetakse näidata, millisel pildirea kohal toimetaja parajasti on (rea järgimine).
Selleks on vaja iga transkriptsioonirea kasti lehepildil. Gemini joondab read pildiga
(`align_lines`); kastid on ka tulevane treeningmaterjal (joonduse-LoRA). Kastid sõltuvad
PILDIST (pööre/kärbe muudab koordinaadid), mitte tekstist.

## Otsus

1. **Eraldi hoidla** `data/{slug}/_line_boxes.json` (`server/line_boxes.py`): gitis (ADR 0040,
   `commit_add_and_remove`), võti = pildi failinimi. Kastid EI ela lehe JSON-is ega puuduta
   `/save`-i, `meta_content`-i ega Meili sünki. Oma teosepõhine lukk (tuvastus kestab minuteid;
   `work_lock` jääks kinni). Muutusteta salvestus on no-op (ADR 0012). Käivitusel taastab
   `recover_uncommitted_all` commitimata faili HEAD-ist.
2. **Aegumine pildi räsi järgi, lugemisel:** kirje `image_sha256` ≠ praeguse pildi räsi →
   `stale`, ei kuvata. Räsi ja Gemini'le saadetud pilt tulevad SAMAST baidipuhvrist. Teksti muutus
   kirjet EI aegu: töölaud seob ridu teksti järgi (`matchLines.ts`); `rows[].text` on mudeli
   täpne sisend.
3. **Ridade reegel on ÜKS ja elab kahes keeles:** `server/line_rows.py::rows_of` ja
   `src/components/lineFollow/lineRows.ts`; mõlemat kontrollib ühine fixture
   `tests/fixtures/line_rows_cases.json`. Rida = doc-rea põhitekst (`<m>` välja, märgendid maha),
   seejärel iga `<m>` ploki sisu eraldi (`kind: main|marg`). Reegli muutus = mõlemad pooled + fixture.
4. **Tuvastus** on `page_ops_jobs` registris tööliik `line_boxes` (`server/line_box_jobs.py`):
   teose kohta üks töö (teine start 409), katkestatav, paralleelsus `GEMINI_ALIGN_PARALLEL`
   (vaikimisi `GEMINI_MAX_INFLIGHT_REQUESTS - 1`), semafor on OCR-iga JAGATUD (`acquire_slot`
   hoiab kutsuja). Ebaõnnestunud (mitte `content_blocked`) ja mittetäielik leht saavad ühe korduse;
   mittetäieliku korduse ajal katkestus/viga jätab esimese (makstud) tulemuse alles.
   Mõtlemistase `medium` (mõõdetud 2026-12-04, 15 lehte: low 13/15 täielikku, medium 15/15).
   Hinnangu vaikehinnad 1,5 / 7,5 USD 1M tokeni kohta (Google standard alates 2027-01-01).
5. **Parser on tolerantne** (`parse_alignment`): loeb objektist ARVUD. 5 arvu = i + kast; kui `i` on
   vahemikust väljas või juba nähtud, võetakse (viimane vastu võetud i)+1, kui see on vaba (päris
   andmetes lekkis `ymin` `i` kohale); 4 arvu = kast, mille indeks on (viimane vastu võetud i)+1
   (sama varureegel); muu arv arve = `dropped`.
6. **Ülevaatus lehe kaupa** (`review`: `ok` | `bad`, PUT `…/line-boxes/review`, `entry_id`
   konfliktikaitse). Teose halduses „Tuvasta read": valitud lehtedega saadetakse `redo: true`
   (tuvasta uuesti ka halvad/mittetäielikud), valikuta ainult lehed, mis vajavad tuvastust.
   Treeningusse tohib minna ainult `review.state == "ok"`.
7. **Kuvamine:** `line_follow_enabled` tuleb SERVERIST (`GET /account` vastus,
   `is_at_least(role, config.LINE_FOLLOW_MIN_ROLE)`), klient ei arvuta rolli ise. Lugemine
   `GET /works/{id}/line-boxes/{fail}` (`can_read_work` JA roll ≥ `LINE_FOLLOW_MIN_ROLE`, anonüümne 403); aegunud kirje → `{stale: true}`;
   `bad` kirjeid alla admini ei näidata (404).
   Töölaua pealiskiht: `src/components/lineFollow/`, ülevaatusmodaal `pages/manage/lineBoxes/`.
8. **Partii 1 import** (`scripts/archive/rea_joondus/impordi_partii.py`) kirjutab sama hoidlasse
   `line_boxes.put_entries` kaudu (teksti või ridade arvuga mittesobivad lehed ja sama pildiräsiga olemasolevad jäetakse vahele).

## Teadlikud piirangud

- Interpolatsiooni ei ole: kasti mitteleidnud rida jääb kastita (`box: null`, `complete: false`).
- Kastide käsitsi muutmist ei ole — leht on kas `ok` või `bad` (uus tuvastus).
- `LINE_FOLLOW_MIN_ROLE = "admin"` on katseperiood. Enne rolli langetamist projitseeri lugeja
  vastusest `created_by` ja `review.by` (praegu lähevad kaasa).
- Redaktori rea rõhk ei ole nähtav marginaaliaveeru režiimis.

## Tagajärjed

- Pildi muutus (pööre, kärbe, asendus) aegub kastid automaatselt; uus tuvastus koristab orvud.
- Lehestiku asendus / transkriptsiooni aluse vahetus (ADR 0089, `promote`) viib `_line_boxes.json`-i
  koos vanade lehtedega prügikasti: kastid EEMALDATAKSE (mitte ainult ei aegu). Asenduse ajal
  (asendusmärk olemas) lükkavad tuvastuse start ja hinnang tagasi 409 `replacing`.
- `_line_boxes.json` ei satu avalikku muudatuste logisse ega sitemapi (`_`-algusega fail).
