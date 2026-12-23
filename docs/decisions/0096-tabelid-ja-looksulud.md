# 0096 — Tabelid ja looksulud: `<tab>` ja `<brace>`

**Staatus:** kehtib (2026-12-23), tootmises. Treeningu filter paigas, OCR-i juhis tegemata (otsus 7).
Täiendatud 2026-12-23: sulg sulu sees (otsus 3). Issue: #871.
**Seotud:** ADR 0003/0009 (marginaalia), ADR 0053 (lehe JSON), ADR 0070/0071 (tägiregister),
ADR 0077 (`<f>` ja reapiir)

## Kontekst

Tabelite järjekorral ei ole praegu reeglit: mudel loeb kord veeruti, kord rida-realt, ja summa satub
vale nimetuse kõrvale (`8tmwgd` lk 1). Looksuluga rühmad (`ywsnfc` lk 10) näevad välja tabeli moodi,
aga neid loetakse plokk-plokilt; rea kaupa kirjutades laguneks lause ja otsingutekst.

Paljas markdowni torutabel ei sobi: `|` on muus tähenduses 64 lehel ja md nõuab päiserida.

## Otsus

1. **Kaks tägi, sest lugemisjärjekord on erinev.** Tabel on rida-realt, looksulud plokk-plokilt.
2. **`<tab>` … `</tab>`, kumbki täg omaette real.** Iga rida on üks tabelirida, lahtrite vahel
   ` | `. Rea alguses ja lõpus piirdetoru ei ole: `|` rea alguses tähendab tühja esimest lahtrit.
   - **Mitmerealine lahter: `<lb/>` lahtri sees** (`Jaan Tamm<lb/>Pärnust | 5`). Jätkurida, mille
     teised lahtrid on tühjad, jäeti kõrvale: seda ei saa eristada uuest kirjest.
   - Ühendatud lahtreid ei ole: silt on real, kus ta füüsiliselt seisab.
   - **Rida ilma `|`-ta mitmeveerulises tabelis on üle kogu laiuse** (vahetekst, vahepealkiri).
   - Literaalne `|` lahtri sees kirjutatakse `¦`.
   - Täitekriipse ei transkribeerita. Päiserida ei ole kohustuslik ega eraldi märgitud.
   - **Lehel võib olla mitu tabelit. Uus tabel algab seal, kus muutub veergude jaotus,** mitte iga
     tühja vahe või alajaotuse juures: samade joonte vahel jätkuv loend on üks tabel.
3. **`<brace>` … `</brace>`.** Rida, millel on ainult `{` või `}`, on trükitud sulg ja alustab
   järgmist plokki.
   - **Sulg sulu sees = `<brace>` teise `<brace>`-i sees** (`ywsnfc` lk 17). Sisemine rühm on
     välimises tulbas nagu üks rida ja loeb reanumbrites oma kõrguse. Kõrvuti veerg ilma
     pesastamiseta kaotaks seose, mille juurde sisemised valikud käivad. Redaktor laseb luua ühe
     sisemise taseme; rohkem siis, kui leidub leht, kus seda on vaja.
   - Kui trükikoda on sulu tükid segamini ladunud, on see ikka üks sulg ja suuna annab keskmine
     teravik (`ywsnfc` lk 19).
4. **Kumbki täg ei ületa `<pb/>`-d ega lehe piiri:** suletakse ja avatakse uuesti.
   Stiilitägid ei ületa lahtri piiri.
5. **Otsing:** `|`, `{` ja `}` eemaldatakse AINULT nende tägide sees. Rea lõpu poolitus liidetakse
   tabelis sama veeru järgmise reaga.
6. **Redaktor:** tekst jääb dokumendis tekstiks. Lahter on mark-dekoratsioon veeru laiusega,
   eraldaja on `atomicRanges`; lahtris EI kasutata `Decoration.replace`-i (erand: `<lb/>`). Joonistatud looksulud
   on toimetajale eelvaade ploki all, lugejale ploki asemel. Eelvaate vahe on padding, mitte margin:
   CodeMirror ei mõõda ploki välisveerist ja klõps läheks rea võrra mööda.
   Klõps jääb alati lahtrisse, mille kohal hiir on. Kursor ei peatu sulu ega tägi real; `{` või `}`
   läheb ise omaette reale ja kursor järgmisele. Sulu kustutus ei liida plokkide teksti.
   **Reanumber = rida paberil** (`paperLines`): tägi- ja suluread numbrit ei saa, looksulgude
   numbrid on joonise kõrval ja ridade arvu annab kõrgeim tulp, `<lb/>` lahtris annab kaks
   numbrit. Number on ainult kuva; ilma tabeli ja looksulgudeta lehel ei muutu midagi.
   Salvestus ühtlustab eraldajad kujule ` | ` (`table_markup.normalize_table_rows`).
   Toimingud on lohistataval paneelil nagu lehe tähistusel (ADR 0070), mis ilmub, kui kursor on
   tabelis. Muudatus tehakse ridade, mitte ploki kaupa, et marginaaliaread jääksid puutumata.
7. **Treening:** LOSSi ehitajad jätavad `<tab>`- ja `<brace>`-lehed välja, kuni on eraldi
   treeninguring. Filter peab olema paigas ENNE esimest sellist Valmis lehte.

## Lahti

- Annotatsiooni klõps ja otsingu esiletõst lugeja joonistatud looksulgudes.
- Rasvane/kaldkiri üle mitme lahtri korraga; väga lai tabel kitsas paanis.
- Vanas kujus Valmis tabelilehtede leidmine ja ümbertegemine.
