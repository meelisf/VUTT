# Joonlaud pildil ja aktiivse rea esiletõst — disainiettepanek

**Staatus: 1. etapp ehitamisel (2026-12-11), lokaalne proov ees.** Issue #897. Eelnev arutelu:
`2026-12-10-reakastide-ulevaatus-design.md`.

## Miks

Rea järgimine reakastidega (ADR 0092) oli mõeldud eelkõige käsikirjadele — seal on
transkribeerijal kõige raskem järge hoida. Partii 1 mõõtmine (2026-12-11, 1011 lehte) näitas,
et just seal see ei tööta:

| Rühm | Lehti | Kast tühjal paberil (≥1) | Kast kahe rea vahel > 30 % kastidest |
|---|---|---|---|
| kant (käsikiri) | 250 | 39 | 99 |
| vennastekogudus (käsikiri) | 150 | 14 | 74 |
| klinger (kurrent) | 100 | 1 | 38 |
| antiikva topelt | 100 | 26 | 7 |
| fraktuur | 196 | 4 | 6 |
| antiikva üksik | 130 | 0 | 2 |

Kaks eri viga: Gemini kastid nihkuvad või lagunevad (kast tühjal paberil, nt Kanti
1. lehe teine pool, `jqf1kj` 6. lehe parem leht), ja horisontaalne ristkülik ei taba
kaldus/kaarduvat käsikirjarida isegi õigesti tuvastatuna. Krakeni-laadne segmenteerimine
ei aita: tal tuleb pilt → read, meil on vaja olemasolev transkriptsioon ridadega klapitada.
(Näitaja skript ja tulemused: LOSS `~/Dokumendid/LLM/rea-joondus/kvaliteet/`.)

Kasutaja järeldus: kastipõhine automaatne järgimine on praegu läbikukkunud suund. Proovime
lihtsamat: **inimese juhitud joonlauda pildil** ja **selgelt nähtavat aktiivset rida tekstis**.

## Põhimõte: kõigepealt käsitsi, automaatika alles pärast proovi

Joonlaud võib paberil parem tunduda kui päriselt. Seepärast ehitatakse **1. etapp ilma
igasuguse automaatikata** ja proovitakse päris käsikirjalehtedel. Alles siis otsustatakse, kas
ja millist automaatikat lisada (2. etapp, allpool ainult ideede nimekiri).

## 1. etapp: joonlaud

### Mis see on

Pildi kohal on õhuke horisontaalne joon üle pildi laiuse. Transkribeerija lohistab selle
loetava rea alla, nagu paberjoonlaua. Joon on pildi koordinaatides (normaliseeritud
`[0, 1]`): liigub ja suumib koos pildiga. Seepärast elab ta samas teisendatud ümbrises kui
praegune `LineFollowOverlay` (`ImageViewer.tsx`).

- **Kuju:** joon (nt 2 px, kontrastne toon, kerge vari, et paistaks nii heledal paberil kui
  tumedal tindil). Pildi kohal on nähtav ainult joon, haaratav ala on paksem (~12 px,
  läbipaistev), et seda oleks kerge tabada. Tumendust ega vööd 1. etapis ei ole. Kas
  joonealune osa tumendada (paberjoonlaud katab järgmised read), otsustatakse proovi järel.
- **Lohistus:** joone keskosast üles-alla. Lohistus EI tohi käivitada pildi panoraamimist
  (`stopPropagation`; ImageViewer kasutab lohistust nihutamiseks).
- **Kalle:** joone MÕLEMAS otsas on pide. Otsa lohistamine liigutab ainult seda otsa,
  teine jääb paigale — nii saab joone panna kaldus käsikirjarea alla mõlemas suunas, ilma et
  midagi mõõdetaks ja ilma pöördepunkti valikuta. Poolitatud topeltlehtedel on vasaku ja
  parema poole kallak sageli vastassuunaline. Kalle on piiratud (nt ±30°).
- **Shift+klõps pildil** viib joone klõpsatud kohta (joon läbib klõpsupunkti, kalle jääb), et ei
  peaks lohistama. Tavaline klõps ja lohistus jäävad pildi panoraamimiseks. Alt ei sobinud:
  Firefoxis toob Alt menüüriba esile ja aken võpatab.
- **Klaviatuur:** 1. etapis ei ole. Kui proovis selgub, et liigutamine on liiga aeglane, on
  esimene kandidaat nihe klahviga (vt 2. etapp).
- **Lüliti:** pildi tööriistaribal (praeguse rea järgimise nupu kõrval) nupp „Joonlaud".
  Olek on `localStorage`-is, nagu `vutt_line_follow`. Esimesel sisselülitusel ilmub joon
  nähtava pildiosa keskele.
- **Lehevahetus:** kõrgus jääb alles, sest uue lehe esimene rida on üleval ja kasutaja
  lohistab niikuinii. Kalle **ei kandu** uuele lehele: poolitatud topeltlehtedel vahelduvad
  pooled vastassuunalise kallakuga. Iga lehe kalle jäetakse seansi mällu (tagasi minnes on
  sama), uus leht algab kaldeta. Kas eelmise sama poole lehe (n − 2) kalle oleks parem
  algväärtus, selgub proovis (2. etapp). Serverisse ei salvestata midagi.
- **Kõigile rollidele:** joonlaud ei vaja serverit ega andmeid. `LINE_FOLLOW_MIN_ROLE`-i ei
  rakendata ja kõrvutusvaates (`controlled`) on joonlaud väljas, nagu rea järgimine.
- **Ikoon:** uus mõiste → `icons.ts` (nt `RulerIcon` ← lucide `Ruler`) + ADR 0086 tabel +
  `iconVocabularyGuard` `VOCABULARY` (ADR 0086).

### Kood

- `src/components/ruler/RulerOverlay.tsx` — joon + pidemed (SVG/HTML pildi ümbrises).
- `src/components/ruler/rulerGeometry.ts` — puhas loogika: asukoht ja kalle → joone otspunktid,
  lohistuse ja pöörde arvutus, piirid (joon jääb pildile, kalle nt ±30°). Testid `node`-is.
- `src/components/ruler/rulerStore.ts` — lüliti (`localStorage`) + asukoht seansi mälus
  (sama muster kui `lineFollowStore.ts`).
- `ImageViewer.tsx` — nupp + overlay + Shift+klõps.
- i18n: et + en korraga (ADR 0011).

## 1. etapp: aktiivse rea esiletõst tekstis

Kursori rea tekst ja reanumber sinises toonis. Seda on juba kasutatud ja see oli hea: silm
leiab aktiivse rea kiiresti, eriti marginaaliaga ridadel, kus kursor kipub kaduma.

Praegu on see seotud rea järgimisega: `Workspace.tsx` lisab klassi `.vutt-line-follow` ainult
siis, kui rea järgimine on lubatud ja sisse lülitatud, ning `index.css` värvib
`.vutt-line-follow .cm-activeLine` / `.cm-activeLineGutter`. Kursori rea dekoratsioon ise
(`cursorLine.ts`) töötab juba kõigil lehtedel ja ka marginaaliaveerus.

Muudatus (kasutaja otsus 2026-12-11: lülitit pole vaja):
- klass `.vutt-active-line` (CSS sama mis varem), mille Workspace lisab **alati toimetusrežiimis**
  (`canEditWork`); lugemisvaates ei ole;
- ei sõltu reakastidest, rollist ega joonlauast;
- marginaaliaga real kadus esiletõst: suletud marginaaliagrupi block-replace lõpeb põhirea
  alguses ja neelab sinna pandud rea-dekoratsiooni. `cursorLine.ts` märgib rea lisaks
  mark-dekoratsiooniga üle rea teksti (`.cm-activeLineText`).

## Rea järgimine töölaualt maha (2026-12-11)

Kasutaja otsus proovi ajal: tumendus segab joonlaua hindamist, seega on töölaualt eemaldatud
kogu rea järgimine (lüliti, tumendus + vöö, automaatne pildinihe rea juurde, klass
`.vutt-line-follow`). Moodulid `src/components/lineFollow/` on alles (redaktor kutsub endiselt
`publishEditorState`-i, vaataja ei loe), samuti serveri andmed ja haldus.

## Mida see EI tee

- Reakastide andmeid, tuvastust, ülevaatusmodaali ega halduse nuppe ei puututa. Nende
  saatus (eemaldada või jätta) on **eraldi otsus pärast joonlaua proovi** → ADR, mis
  märgib ADR 0092 suuna peatatuks või asendatuks.
- Katseversiooni haru `feat/897-ulevaatuse-katse` (ülevaatusmodaal tekstiga ja nurgapidemetega)
  ei lähe edasi. Seda ei ole commit'itud; PR #913 (modaali klahviparandus) on avatud.

## Proov

**Kõigepealt lokaalselt** (arendusserver + tunnel tootmisandmetega), alles siis
transkribeerijatele. Enne seda midagi ei merge'ita ega deploy'ta.

Kasutaja ja 1–2 transkribeerijat töötavad joonlauaga päris lehtedel: Kant, vennastekogudus,
Klinger, vallakohtud ja võrdluseks üks trükis. Küsimused:
- Kas joonlauda kasutatakse või lülitatakse ära?
- Kas lohistamine reavahetuse järel segab (kui sageli, kui tüütu)?
- Kas kalle on vajalik ja kas pidemega on seda mugav seada?
- Kas joon on paberil ja tindil nähtav ega varja teksti?

## 2. etapp (alles pärast proovi) — automaatika ideed

Ainult ideed, mitte otsused:
1. **Nihe klahviga:** Alt+↓ / Alt+↑ liigutab joont ühe sammu. Samm = viimane käsitsi
   lohistuse pikkus või korra seatud reavahe.
2. **Kursoriga kaasas:** kui kursor läheb järgmisele reale, liigub joon sammu võrra.
   Marginaalia ja lõiguvahe juures läheb paigast; käsitsi nihutus ankurdab uuesti.
3. **Kaks ankrut:** kasutaja paneb joone esimese ja viimase rea alla, vahepealsed read
   interpoleeritakse (ka kalle).

## Lahtised küsimused

- Kas joone kõrval on reanumber? Pigem mitte: joonlaud ei tea, mis rida see on (see oli
  kastide ülesanne).
- Kui joonlaud töötab, kas rea järgimine (kastidega) eemaldatakse täielikult või jääb
  trükistele, kus kastid on enamasti korras?
