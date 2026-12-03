# Vesimärgi vaatlus — disain (etapp 3, 1. samm)

**Seis:** disain, arutelu kasutajaga 2026-12-03. Issue [#696](https://github.com/meelisf/VUTT/issues/696)
(„Seis 2026-12-03" ja tööviisi otsus). **Seotud:** ADR 0076 (eksemplari kiht), ADR 0079 (eksemplari
pildid), arutelufail [`2026-10-19-eksemplari-kiht-ja-paber-arutelu.md`](2026-10-19-eksemplari-kiht-ja-paber-arutelu.md)
(uurija vastused K1–K13, „Vastuolud"), eksemplari lehe disain [`2026-11-10-eksemplari-leht-design.md`](2026-11-10-eksemplari-leht-design.md).
Andmeallikas: kohalik repo `~/kood/paber-arhiiv` (`andmed/eksemplarid.json`, 25.11 kraabitud).

## Miks

Vesimärkide uurija (doktorant) võrdleb paberit vesimärgi nimetuse/kujundi ja aasta järgi (K10).
paber.ut.ee (522 eksemplari, 150 vesimärki, 398 pilti) on 10+ aastat hooldamata ja on nüüd
kraabitud; VUTT-is on eksemplari kiht valmis (ADR 0076/0079, #888). **Tööviis (otsus 2026-12-03):**
ehitatakse vaikselt, alustades kindlast osast, etappide kaupa — lahtised küsimused otsustatakse siis,
kui ehitus nendeni jõuab. See dokument on etapi 3 **esimene samm**: vaatluse kirje, lugemisvaade ja
paber.ut.ee import, **ilma fotode ja vormita**.

## Eesmärgid (1. samm)

1. **Vaatluse kirje** eksemplari juures: üks vesimärgitüüp eksemplari kindlates kohtades VÕI
   vesimärgita paber (nt erineva kvaliteediga vahelehed).
2. **Lugemisvaade** eksemplari lehel: vahekaart „Paber" pildimaterjali kaardil, vaatlused kaartidena.
3. **paber.ut.ee import** kindla teosevastega kirjetele, ainult **olemasolevatesse** eksemplaridesse,
   korduskindlalt; kuivkäivitus annab **jagatava tabeli** doktorandile.

## Mitte-eesmärgid (1. samm)

- **Fotod** (vaatluse fotod) — 2. samm. Andmemudel jätab neile koha (vt Fotod).
- **Toimetamisvorm** („＋ Lisa vaatlus", „Muuda") — 2. samm. Kirjutus käib 1. sammus ainult impordi
  otspunkti kaudu.
- **Kõrvutuse paberipaneel**, **korpuseülene vaade / indeks / MCP**, **„seotud vesimärk" viide**
  (etapp 4), **IPH puu** (K7 ootel) — hilisemad sammud.
- Eksemplari kirjete loomine impordist — EI (vt Import). Eksemplaride liitmist VUTT-is ei ole.
- Kandidaatvasted (sobitusraporti „kandidaat-tugev/nõrk") — jäävad sobitusraporti ülevaatusele.
- Eksemplari tasemel paber.ut.ee väljade (formaat, tüpograafia, seisund, leidumus) automaatne
  kirjutamine eksemplari kirjesse — EI; doktorant näeb neid tabelis.

## Anti-eesmärgid

- Andmekadu impordil: iga paber.ut.ee vesimärgi **eestikeelne** väli peab VUTT-is alles olema algse
  sisuga — ka kohatäited „-" ja „?" (tähendavad eri asju: „teksti pole" vs „pole loetav").
- Topelteksemplarid VUTT-is impordi tõttu.
- Kordusimport, mis tekitab duplikaatvaatlusi või kirjutab üle uurija hilisema parandused
  (1. sammus parandusi veel ei ole, aga reegel kehtib algusest — vt Import p 4).

## Kaalutud lähenemised

**Hoidla:** (valitud) eraldi fail `_exemplars/{eid}/observations.json` eksemplari piltide manifesti
kõrval, gitis, oma `revision`-iga. Kõrvale jäetud: `_metadata.json` `exemplars[]` sees (iga muudatus
käivitaks Meili sünki ja koormaks eksemplari kirje teed; arutelu 09.11: paberi toimetamine on kirjest
eraldi); `state/` andmebaas (vaatlus on autoriteetne andmestik → versioonihaldus).

**Impordi tee (valitud 1):**
1. *Impordi otspunkt + kohalik skript* — admini otspunkt võtab ühe eksemplari vaatlused, valideerib,
   kirjutab korduskindlalt ühe commit'iga; kohalik skript loeb `paber-arhiiv/andmed`-i, teeb
   kuivkäivituse ja saadab. Valideerimine ühes kohas serveris, sama mida 2. sammu vorm kasutab;
   paber-arhiiv jääb kohalikuks. **Valitud.**
2. *Serveriskript* (`scripts/archive/`, andmed + pildid serverisse kopeeritud) — lihtsam, aga mööda
   API-st, eraldi valideerimine. Tagasi lükatud.

**Paberiandmete tase (otsustatud):** vaatluse juures, nagu allikas. Eksemplar koosneb eri poognatest ja
vahelehtedest, mis ei ole ühesugused (kasutaja); paber.ut.ee-s erinevad kvaliteet ja ribijooned sama
eksemplari vaatluste vahel (7/1 „hea", ribi 10–11; 7/3 „halb", ribi 13–14). „Paberi üldandmete"
eksemplari-tasandit ei tehta — arutelufaili Vastuolu p 3 on sellega lahendatud.

**Lugemisvaate paigutus (valitud B):** vahekaardid „Pildid | Paber" pildimaterjali kaardil; vahekaardi
sees kaart vaatluse kohta (paigutus A). Kõrvale jäetud: oma plokk piltide all (leht läheb pikaks),
tihe tabel (vaatlusi on eksemplaril ≤ 7, kaart mahutab fotod ja kirjelduse avamata).

## Disain

### 1. Andmemudel

Fail `_exemplars/{eid}/observations.json`:

```json
{
  "revision": 3,
  "observations": [
    {
      "id": "k3m9xq",
      "kind": "watermark",
      "locus": "a2, a3",
      "pages": ["r_acad_dorp_1692_0003"],
      "iph": [{"code": "A", "label": "Inimene; mees; inimese kehaosad"}, {"code": "W", "label": "Üksikud tähed"}],
      "description": "kaks seisvat figuuri (mees ja naine?), …",
      "text": "?",
      "placement": "keskel, osaliselt köite sees",
      "paper": {
        "type": "veržee", "quality": "hea", "mould": "kahekordne", "edge": "lõigatud",
        "sheet_size": "174 x 140 mm", "chain_lines": "22-23", "laid_lines": "10-11",
        "characterization": null
      },
      "comment": null,
      "source": {"kind": "paber", "ref": "7/1", "db_id": 83, "url": "https://paber.ut.ee/ET/vesimargid/eksemplar/7"},
      "added_by": "…", "at": "2026-12-…"
    }
  ]
}
```

- `id` — VUTT-i nanoid (6 märki, `[a-z0-9]`, nagu pildi id), püsiv. Allika ID on `source`-is.
- `kind` — `watermark` | `unmarked` (vesimärgita paber). `unmarked` korral `iph`, `description`,
  `text`, `placement` puuduvad (server lükkab tagasi, kui on antud).
- `locus` — vabatekst, **valikuline** (asukoht poognal: `a2, a3`, `fol. 10`, `eesleht`). *Minu otsus
  ehitaja kontrolli järel:* 31 vesimärgil 150-st puudub paber.ut.ee-s asukoht (kindlatest vastetest 6
  eksemplari) — kohustuslik väli tähendaks andmekadu. Vormil (2. samm) soovituslik.
- `pages` — valikulised teose lehetüved; lubatud ainult siis, kui eksemplar on transkriptsiooni alus
  (`text_witness`), ja tüvi peab olema `enumerate_page_images` loendis. 1. sammus import `pages`-i ei
  täida (paber.ut.ee ei seo vesimärki VUTT-i lehega).
- `iph` — loend `{code, label}`; `code` on IPH klassi kood stringina (praegu põhiklass `A`…`Z`), et
  hilisem puu (K7, alamklassid nagu `A.1`) ei vajaks migratsiooni. `label` = allika sõnastus.
- **Keel:** ainult eesti keel (kasutaja otsus 2026-12-03, „vähemalt esialgu"). paber.ut.ee ingliskeelne
  plokk (päris tõlked, ent hõre ja eestikeelsega mittekattuv) jääb paber-arhiivi andmestikku. **Ehitatakse
  inglise keelt arvestades:** paljas võti = eestikeelne väärtus; hilisem inglise keel tuleb kõrvale
  `*_en` võtmetena (eeskuju `abstract_en`, ADR 0063), kuva valib vaade (`en` → `*_en` olemasolul, muidu
  et). Import hoiab `source.db_id`-d, nii et ingliskeelse ploki saab hiljem allika identiteedi järgi juurde
  tuua. Valideerimine ja kaart ei tohi eeldada, et välju on ainult üks keel (kaardi väljade kuvamine käib
  ühe abifunktsiooni kaudu).
- Vesimärgi ja paberi väljad vastavad paber.ut.ee siltidele (vt tabel allpool); kõik vabatekst,
  kärbitud, tühi = võtit pole (nagu `exemplar_images`). Pikkuspiirid ehitaja määrata (vt Ehitaja otsustada).
- `source` — ainult impordist; `kind: "paber"`, `ref` = paber.ut.ee vesimärgi nr (`7/1`) või numbrita
  vesimärgi korral `db:<_db_id>`; `db_id` = saidi andmebaasi ID (püsiv võti), `url` = eksemplari leht.
  **Allika identiteet = (`source.kind`, `source.db_id`)** — numbrita vesimärkidel (nt eksemplar 2) on
  ainult `_db_id`.
- `added_by`, `at` — server paneb.
- Järjekord = paber.ut.ee järjekord impordil; hiljem toimetaja oma (2. samm).

**Sildid → väljad** (paber.ut.ee silt → võti):

| Silt (ET) | Võti |
|---|---|
| Vesimärgi asukoht | `locus` |
| Vesimärgi klassifikatsioon IPH järgi | `iph` (read „A Inimene; …" → `{code, label}`) |
| Vesimärgi kirjeldus | `description` |
| Tekst vesimärgil | `text` |
| Vesimärgi paigutus lehel | `placement` |
| Kommentaar | `comment` |
| Paberi tüüp | `paper.type` |
| Paberi kvaliteet | `paper.quality` |
| Paberisõela tüüp | `paper.mould` |
| Paberi äär | `paper.edge` |
| Poogna (lehe) suurus | `paper.sheet_size` |
| Aheljoonte vahekaugus | `paper.chain_lines` |
| Ribijoonte tihedus | `paper.laid_lines` |
| Paberi iseloomustus | `paper.characterization` (2 kirjet) |

Tundmatu silt impordil → import katkeb selle eksemplari jaoks (kuivkäivituse raportis „kahtlane"),
mitte vaikne kadu.

### 2. Server

Uus moodul `server/exemplar_observations.py` (eeskuju `exemplar_images.py`):
- `read_observations(work_dir, eid) -> dict` (puuduv fail = `{revision: 0, observations: []}`).
- Kirjutus `exemplar_locks` (`work_lock` → `metadata_lock`) all, `require_exemplar` sees, commit
  `save_with_git` kaudu; muutusteta = no-op (ADR 0012).
- `import_observations(work_dir, eid, items, username) -> dict` — korduskindel: allika identiteedi järgi
  olemasolev vaatlus jäetakse **puutumata** (ei uuendata ega kirjutata üle), uus lisatakse lõppu;
  tagastab `{added: [...], skipped: [...], revision}`. Üks commit eksemplari kohta.
- Valideerimine ühes funktsioonis (`clean_observation`), mida kasutab ka 2. sammu vorm.

Otspunktid (`server/routers/work_exemplars.py` või uus router):
- `GET /works/{work_id}/exemplars/{eid}/observations` — `optional_user`, `can_read_work`; sync `def`;
  EI `server/cache.py`-sse.
- `POST /admin/works/{work_id}/exemplars/{eid}/observations/import` — `require_role("admin")` +
  `can_write_work` (sama `_writable` mis pildid).
- `GET /works/{id}/exemplars` vastusesse vaatluste arv eksemplari kohta (`observations: {eid: n}`),
  et vahekaardi silt ja nähtavus ei vajaks eraldi päringut (nagu `images` eelvaade).

Eksemplari kustutus/teose kustutus ja taastamine: `observations.json` käitub nagu `images.json`
(ADR 0079 tagajärjed — eksemplari kustutus eemaldab faili gitist; teose taastamine toob tagasi).
Lehtede poolitus/kustutus/asendus: vaatluse `pages` koristatakse sama reegliga nagu pildipaarid
(`prune_dangling_pairs` muster, `refresh_work_mentions` kaudu); 1. sammus `pages` on tühi, aga reegel
tuleb kohe (muidu jääb hiljem auk).

### 3. Lugemisvaade

`ExemplarMaterial` saab vahekaardid **„Pildid (N)" | „Paber (N)"**:
- Vahekaart on URL-is (`?tab=paper`; puudub = pildid), jagatav link.
- „Paber" nähtav lugejale ainult siis, kui vaatlusi on; toimetajale alati (2. sammus lisamiseks).
  Rida „Teose lehed" (alus märkimata): paberi vahekaarti ei ole.
- Vaatluse kaart: nr/järjekorranumber, liigi silt (vesimärk / vesimärgita paber), `locus` +
  (kui `pages`) lehelingid töölauale, IPH sildid, kirjeldus, tekst, paigutus, kommentaar
  (kollasel taustal nagu pildi märge), **paberiandmed kokkupandavalt** ühe reana
  („Paber: veržee, hea, kahekordne sõel, …"), allikalink „paber.ut.ee 7/1 ↗".
- `unmarked` kaart eristub (katkendjoon / hall silt), vesimärgi read puuduvad.
- Fotoriba koht kaardil jääb 2. sammuks (1. sammus ei renderdata).
- i18n et + en; ikoonid `icons.ts`-ist (uus mõiste „paber/vesimärk" → ADR 0086 tabel + valvur).

### 4. Import

Kohalik skript (`scripts/archive/paber_import.py`, ühekordne andmeskript, PR kaudu — kasutaja
reegel): sisend `~/kood/paber-arhiiv/andmed/eksemplarid.json` + `sobitus.csv`, VUTT avalik API
+ admini token.

1. **Sobitus eksemplarini.** Ainult `klass = kindel` read. Teose `GET /works/{id}/exemplars` hulgast
   otsitakse eksemplar, mille `holder` vastab paber.ut.ee „Asukoht"-ile (kaardistus: Tartu Ülikooli
   Raamatukogu, Tallinna Ülikooli Akadeemiline Raamatukogu, Eesti Kirjandusmuuseum, Ajalooarhiiv,
   Tartu Ülikooli ajaloo muuseum, Tallinna Linnaarhiiv → arhiivi võtmed `archives.json`-ist; kaardistus skriptis, kontrollitud
   `/config/archives` vastu) ja `shelfmark` normaliseeritult kohaviidaga (tühikud, kirjavahemärgid,
   sufiks „(konv)" / „(konvoluut)" eemaldatud — konvoluut on VUTT-is eksemplari väli).
2. **Kuivkäivitus** (vaikimisi) → **jagatav tabel** kahe lehega + kolmas kontrolliks:
   - **„Eksemplar puudub"** — doktorandi töönimekiri: teos (link), paber.ut.ee kirje (link), hoidja,
     kohaviit, vesimärkide arv, eksemplari tasemel paber.ut.ee väljad (formaat, seisund, tüpograafia,
     leidumus) abiks, veerg „tehtud". Vesimärgiga kirjed eespool; ka **vesimärgita kindlad vasted** on
     nimekirjas (25 / 48), eraldi märgitult nende järel — eksemplari kihi jaoks kasulikud, paberitööks
     mitte esmased (*minu otsus*; vesimärkide arvu veerg võimaldab filtreerida).
   - **„Teos puudub"** — paber.ut.ee kirjed, mille väljaannet VUTT-is ei ole (`vasteta`): pealkiri,
     aasta, hoidja, kohaviit, Jaansoni nr, digikoopia viide (DSpace), vesimärkide arv; vesimärgiga
     kirjed eespool; veerg „tehtud" (hankimiseks).
   - **„Kahtlane"** — mitu sobivat eksemplari, kohaviit sarnane aga mitte võrdne, tundmatu silt.
   - Lisaks „valmis" loend (eksemplar leitud) raportis.
3. **Import** (`--kirjuta`): ainult „valmis" eksemplarid, üks POST eksemplari kohta.
4. **Kordus:** sama käik pärast doktorandi tööd; juba imporditud vaatlused jäetakse vahele (allika
   identiteet). Olemasolevat vaatlust import ei muuda — uurija parandused on ohutud.
5. Sobitusraport (25.11) on PR #885/#887 eelne → skript arvutab teosevasted värskelt uuesti
   (`sobita.py` loogika) või `sobitus.csv` uuendatakse enne.

### Fotod (2. samm — koht reserveeritud)

Kasutaja ettepanek: **sama mehhanism mis eksemplari pildid, eraldi kogu** — `_exemplars/{eid}/watermarks/`
(pildifailid + `_thumbs/`), vaatlusel `photos: [{id, original?, label?}]` (sama `store_image`,
pisipildid, pildiserveri tee). Fotod EI ilmu eksemplari piltide ruudustikku ega paaridesse. See lahendab
arutelufaili Vastuolu p 1. Täpne kuju ja import (398 pilti, seos reast: `007_1(a2).jpg` → 7/1) 2. sammu
disainis.

## Piirangud ja invariandid

- Õigused: lugemine `can_read_work`, kirjutus admin + `can_write_work` (uut õigust ei tule, K9).
  Nähtavus = teose nähtavus (K8), peidetud olekut ei ole.
- Vaatlus eeldab teost ja eksemplari VUTT-is; lehtedeta teost ei looda.
- Muutusteta salvestus = no-op (ADR 0012). Blokeeriv I/O ainult sync `def` route'is (ADR 0002).
- `server/cache.py` ei hoia kasutajapõhist vastust.
- Meilisse 1. sammus midagi ei lähe.
- Uus arhitektuuriotsus → ADR (vaatluste hoidla, allika identiteet, kordusimpordi reegel).

## Ehitaja otsustada

- Väljade pikkuspiirid (ettepanek: `description`/`comment` 4000, muud 500).
- Kas otspunktid uude routerisse või `work_exemplars.py`-sse.
- Jagatava tabeli tehniline kuju (soovitus: claude.ai jagatav tabel / Artifact spreadsheet; CSV
  kõrval varuks).
- Kaardi täpne kujundus (eeskuju mockup `.superpowers/brainstorm/…/vaatlused-paigutus.html`, A-kaart).
- Kas eksemplari tasemel paber.ut.ee väli „Formaat" (K4 „trükise formaat") vajab eksemplari kirjes
  oma välja — 1. sammus ainult tabelis; eraldi otsus.

## Testid (ülevaade)

- Server: `clean_observation` (kind-reeglid, `pages` ainult alusel ja kehtiva tüvega, tühi = võtit
  pole), import korduskindel (sama `db_id` teist korda → skipped, olemasolev muutmata), üks commit,
  õigused (403 lugemisel privaatsel teosel, import ainult adminile), eksemplari kustutus eemaldab faili,
  `pages` koristus lehetoimingul; `locus`-ita vaatlus läbib valideerimise.
- Skript: sildi → välja kaardistus (kõik 14 silti, IPH parsimine, „-"/„?" säilivad, ingliskeelset plokki
  ei loeta), hoidja/kohaviida normaliseerimine
  (`I 6689 (konv)` ↔ `I 6689`), tundmatu silt → kahtlane.
- Frontend: vahekaart URL-is, nähtavus lugejale/toimetajale, kaart vesimärgile ja vesimärgita paberile,
  paberirida kokkupandav, allikalink.
