# VUTT-i koodiülevaade 11.12.2026

Aluseks on `3ad83300`. Vaatasin esmalt redaktori, lehefailide, Giti, kogude, otsingu ja kontode töövooge ning seejärel võrdlesin leide varasemate ülevaadetega. Tegemist on valikulise kohaliku ülevaatega. Tootmiskeskkonda, tegelikke logisid ega andmete avalikuks saamist ma ei kontrollinud. P1 tähistab siin võimaliku andmekao või ligipääsu laienemise tõttu esimesena parandatavat kohta. P2 tähistab harvemaid või väiksema mõjuga juhtumeid.

## Esimesed parandused

### D11-01 · P1 · Kogude faili lugemisviga muudab ligipääsuotsuse lubavaks

[Vahemälu](../../server/cache.py#L35) alustab tühja sõnastikuga. Faili puudumisel või JSON-i lugemisvea järel salvestab ta selle värske tulemusena. [Nähtavusreegel](../../server/collection_tree.py#L23) käsitleb tundmatut kogu avalikuna. Seega võib [lugemisõiguse kontroll](../../server/access_ops.py#L32) lubada ligipääsu ka seni piiratud teosele. Samuti tagastab [indekseerija laadija](../../server/meilisearch_ops.py#L95) vea korral tühja sõnastiku. Kui sel ajal toimub sünkroonimine, võib [otsingudokument](../../server/meili_doc.py#L556) jääda avalikuks ka pärast faili taastamist.

Eristada lugemisviga edukalt loetud tühjast konfiguratsioonist. Kui õiguseid ei saa kindlaks teha, peatada vastav indekseerimine ja tagastada lugemisel ajutine viga. Säilitada teadlikult kogudeta teoste senine reegel. Testida eraldi puuduvat faili, vigast JSON-i ja taastumist.

### D11-02 · P1 · Ühe kogu värvimuutus võib teise kogu piirangu tagasi pöörata

[Kogu muutmine](../../server/routers/collections.py#L165) loeb terve faili ja [salvestab](../../server/routers/collections.py#L215) selle hiljem tervikuna. [Giti kirjutuslukk](../../server/git_ops.py#L786) ei hõlma algseisu lugemist.

**Korduskatse** kasutas ajutist faili ja kaht päringukäsitleja väljakutset. Asendasin lõimekäivituse kontrollitud ajastusega ning Giti lihtsa failikirjutusega. Mõlemad lugesid algseisu. Esimene seadis B piiratud koguks, teine muutis A värvi. Mõlemad tagastasid edu. Lõppfailis oli A sinine ja B taas avalik. Eeldus on kahe administraatoripäringu kattumine.

Koondada loomine, muutmine ja kustutamine ühise failipõhise muutmisfunktsiooni alla. Lugeda värske seis, kontrollida ja rakendada muudatus ning salvestada sama luku all. [Kustutus](../../server/routers/collections.py#L396) loeb ka teoste metaandmed enne nende lukku ja kirjutab need otse üle. Seal tuleks kasutada olemasolevat hulgiuuendust, mis loeb värske seisu luku all.

### D11-03 · P1 · Piirangu jõustumist otsingus ei kontrollita

[Haldusliides](../../server/routers/collections.py#L221) teatab edust pärast taustatöö kavandamist. [Lehtede massuuendus](../../server/meilisearch_ops.py#L635) jätab vigased teosed vahele, logib töö ID ja ei kontrolli lõppolekut. [Meilisearchi töö](https://www.meilisearch.com/docs/reference/api/async-task-management/list-tasks) võib pärast vastuvõtmist ebaõnnestuda. [Avaliku otsingu filter](../../server/meilisearch_ops.py#L755) kasutab indeksis olevat väärtust. Sama piirangu uuesti salvestamine uut tööd ei käivita, sest faili väärtus enam ei muutu.

Kasutada olemasolevat `_meili_task` kontrolli. Hoida ebaõnnestunud tööd korduskatseks alles ning näidata haldurile ootel, jõustunud või ebaõnnestunud olekut. Kontrollida nii lehti kui kirju. [Kirjade päring](../../server/meilisearch_ops.py#L316) loeb praegu kuni 1000 vastet teose kohta ilma jätkuta. Testida ka olukorda, kus indeks võtab töö vastu ja tagastab hiljem vea.

### D11-04 · P1 · Salvestamise ajal kirjutatud tekst võib jääda lahkumishoiatuseta

[Redaktori salvestus](../../src/components/editor/useEditorSave.ts#L109) kontrollib vahepeal kirjutatut ainult siis, kui server liitis teise muudatuse. Tavaline vastus seab muutmislipu vääraks. [Workspace](../../src/pages/Workspace.tsx#L348) nullib samuti hoiatuse ja [redaktori olek](../../src/components/editor/useEditorState.ts#L40) ei võrdle enam teksti salvestatud väärtusega.

**Korduskatse** ühendas `useEditorState` ja `useEditorSave` ajutises Vitesti testis. Saatsin „AB“, muutsin dokumendi vastust oodates „ABC“-ks ja lõpetasin päringu vastusega `merged: null`. Tulemuseks oli tekst „ABC“, salvestatud „AB“ ja `hasUnsavedChanges === false`. Viimane täht on veel redaktoris, kuid lehelt lahkumisel võib see kaduda.

Võrrelda mõlemas vastuseharus praegust teksti saadetud tekstiga. Jätta hoiatuse juhtimine ühte kohta. „Salvesta ja jätka“ peab enne lahkumist kontrollima, kas uuemaid muudatusi jäi alles. Lisada viivitatud vastusega test mõlema haru kohta.

### D11-05 · P1 · Lehtede ümberjärjestamine võib kustutada kommentaari

[Järjestamine](../../server/admin_page_ops.py#L181) hoiab teose lukku ja kirjutab järjekorranumbri muutmiseks tagasi kogu lehe JSON-i. [Tavaline salvestus](../../server/routers/editing.py#L193) hoiab lehe lukku. Need lukud ei välista teineteist. Samuti võib hilisema lehe lugemisviga jätta esimesed lehed juba ümber nummerdatuks.

**Korduskatse** kasutas kahte ajutist lehte ja asendatud Giti hoidlat. Järjestamise lugemise ja kirjutamise vahele lisasin leheluku all kommentaari. Järjestamine tagastas edu, uus järjekorranumber jäi alles ja kommentaaride loend oli taas tühi.

Lugeda kõik muudetavad failid enne esimest kirjutust, võtta lehelukud püsivas järjekorras teose luku all ning hoida neid läbi kirjutuse ja Giti toimingu. Lisada tagasipööre osalise vea korral. Kontrollida sama mustrit ka funktsioonides `rebalance_sequences` ja lehtede lisamisel.

## Muud parandused

### D11-06 · P2 · Kutse ja paroolitaaste lingid võivad jõuda ligipääsulogi

[Admini lingid](../../server/routers/admin.py#L158) sisaldavad koodi päringuparameetris ka [parooli lähtestamisel](../../server/routers/admin.py#L337). [Kutse valideerimine](../../src/pages/SetPassword.tsx#L53) saadab koodi lisaks URL-i teerajas. [Hosti konfiguratsioon](../../nginx.host.conf#L91) kasutab [nginxi vaikimisi logivormingut](https://nginx.org/en/docs/http/ngx_http_log_module.html), mis sisaldab päringurida ja viitavat aadressi. Rakenduse vealogide puhastamine seda kihti ei kata. Mõju eeldab ligipääsu logidele koodi kehtivusajal. Tegelikku tootmise seadistust ega logisisu ei kontrollitud.

Kasutada lingis [URL-i fragmenti](https://developer.mozilla.org/en-US/docs/Web/URI/Reference/Fragment), eemaldada see pärast lugemist brauseriajaloost ning saata kutse valideerimisel kood POST-i kehas nagu lähtestamisel. Üleminekul arvestada ka varem väljastatud linkidega. Kontrollida sünteetilise väärtusega mõlema veebiserveri ja rakenduse logisid.

### D11-07 · P2 · Piiratud kogu kustutamine võib teose avalikustada ilma selge hoiatuseta

Kui seni piiratud teos kuulus ainult kustutatavasse kogusse, jääb see [kustutamisel](../../server/routers/collections.py#L404) kogudeta ja on [kehtiva reegli järgi avalik](../../server/collection_tree.py#L35). [Kinnitus](../../src/components/CollectionEditor.tsx#L460) kirjeldab üksnes seose eemaldamist ja teoste arvu. See on haldustoimingu tagajärg, mis vajab teadlikku otsust.

Näidata enne kustutamist eraldi avalikuks muutuvate teoste arvu ja nimekirja. Pakkuda võimalust need esmalt teise piiratud kogusse tõsta. Kontrollida kinnitamisel serveris uuesti, et mõjutatud teoste hulk pole muutunud.

### D11-08 · P2 · Lehe salvestuse tulemus kaotab kasutajale olulise info

[Leheteenus](../../src/services/pageService.ts#L136) tagastab eduga sama tulemuse ka puuduva failitee või pildi URL-i korral, kuigi serveripäring jääb tegemata. See eeldab puudulikke lähteandmeid. Teine olukord on [Giti hoiatus](../../src/services/pageService.ts#L75), mis jõuab ainult konsooli. Siis on sisu kettal, kuid ajalookirje võib puududa.

Puuduliku aadressi korral katkestada salvestus veaga. Kettale jõudnud muudatuse korral kuvada puuduvast ajalookirjest hoiatus nagu metaandmete salvestamisel. Testida mõlemat tulemust eraldi.

### D11-09 · P2 · Lehe tekst ja annotatsioonid võivad pärast kirjutusviga jääda eri versioonidesse

[Lehe salvestus](../../server/routers/editing.py#L226) annab JSON-i kaasa lisafailina. [Kirjutaja](../../server/git_ops.py#L631) asendab kõigepealt tekstifaili ja siis JSON-i. [Tagasipööre](../../server/git_ops.py#L582) on vaikimisi väljas.

**Korduskatse** tekitas ajutises kataloogis teise faili kirjutamisel kontrollitud `OSError`-i. Pärast erandit oli tekst „B“, kuid kommentaarid olid endiselt versioonist „A“. Kui tekstis muutusid annotatsioonide viited, ei pruugi need enam JSON-iga kokku sobida.

Taastada osalise failikirjutuse korral eelmine paar. Eristada seda olukorrast, kus mõlemad failid said kettale ja üksnes Git ebaõnnestus. Olemasoleva `rollback_on_error` valimatu sisselülitamine muudaks ka viimase olukorra tähendust.

## Hallatavus ja võrdlus varasemaga

Kõige rohkem aitaks kolm ühist reeglit. Igal redaktori salvestusel peaks olema üks koht, mis otsustab, kas lahkuda tohib. Sama faili kõik muutjad peaksid kasutama ühist lugemise ja kirjutamise funktsiooni. Kogu nähtavuse muutmisel peaks olema üks kontrollitav tulemus, mis hõlmab nii faili kui mõlemat otsinguindeksit. Nende piiride juures tasub lisada veaolukordade testid enne suurte moodulite tükeldamist.

- [Septembri koondülevaade](2026-09-24-koodibaasi-koondylevaade.md) ja [oktoobri järelkontroll](2026-10-16-turva-ja-koodibaasi-ulevaade.md) käsitlesid lehelukke ning alamkogude õiguste pärimist. Praegused leiud puudutavad järjestamise kirjutusteed, konfiguratsiooni kättesaadavust ja muudatuste jõustumist.
- [Novembri URL-i leid N10-09](2026-11-10-kiiruse-ja-turva-ulevaade.md) käsitles sessioonitokenit. Kutse ja lähtestamise töövoog on eraldi. [19. novembri ülevaate](2026-11-19-koodiulevaade.md) vahemäluviivitusest erineb siin olukord, kus indeksi muudatus ei pruugi üldse lõpule jõuda.
- [Dubleerimise järelkontroll](2026-10-28-dubleerimise-jarelkontroll.md) märkas Giti hoiatuste erinevat käsitlust. D11-08 täpsustab selle mõju redaktoris.

## Kontrollid

Ajutised katsed kasutasid sünteetilisi andmeid ja asendatud sõltuvusi. Need kontrollisid konkreetseid toimingute järjestusi. Need ei mõõda juhtumite sagedust. Katsed ei jäänud projekti testikomplekti.

- `.venv/bin/python -m pytest -q` läbis 5074 testi, 8 jäid valikust välja. Kaks hoiatust puudutasid Starlette’i testikliendi aeguvat liidest ja ühes testis kasutatud lühikest HMAC-võtit.
- `npm test` läbis 321 faili ja 2705 testi.
- `npm run typecheck` läbis vigadeta.
- `npm run lint:ci` läbis 41 hoiatusega, täpselt lubatud piiril. Näiteks `EntityPicker.tsx` real 236 puudub sõltuvuste loetelust `token`. Hoiatus üksi ei tõenda käitumisviga.
- Testide eraldatuse tähelepanek. Pythoni tavakomplekti väljundisse ilmus kahel korral [Wikidata taustapäringu](../../server/entity_labels_ops.py#L345) käivitamise teade. Vastuse saabumist ei kontrollinud. Asendada välispäring tavakomplektis kohaliku testivastusega.
