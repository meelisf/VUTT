# Rea joondus pildil: katsed (2026-12-02)

**Staatus: suund otsustatud 2026-12-03 (vt [Otsus](#otsus-2026-12-03)), süsteem ehitamata.** Eesmärk on näha töölaual kursori rida skännil
(eScriptoriumi „rida pildil + transkriptsioon“ moodi), ilma et VUTT-il oleks reatuvastust.
Kasutus: GT kontroll ja mugavam toimetamine — „silm kaotab koha“ pildi ja teksti vahel.

## Kokkuvõte

- **Klassikaline pildianalüüs (projektsiooniprofiil) EI tööta.** Varauusaegne trükis
  on liiga mürarohke: ornamendid, initsiaalid, läbipaistev tekst, kustos, tabelid.
  Kinnitab kraken jt kogemust.
- **VL-mudel joondusülesandena töötab.** Mudelile antakse pilt + nummerdatud
  transkriptsiooniread ja küsitakse iga rea kast. See EI OLE reatuvastus: mudel teab
  teksti ette, nii et ornament, initsiaal ja transkribeerimata ala (tabel topeltlehel)
  ei sega.
- Kurrent jääb kõigil mudelitel ~poole rea täpsusse — joonlauale piisab, rea
  väljalõikamiseks (treeningmaterjal) mitte.
- Kõrvaltulem: Gemini kastid sobiksid oma mudeli (Qwen 3.5 9B LoRA) treeningmaterjaliks.

## Katse 1: projektsiooniprofiil + pikkusejoondus (läbi kukkunud)

Taustanormaliseeritud tint → kalde otsing → reavöödid profiilist → iga vöödi oma kalle
raskuskeskmetest → tekstiridade joondus vöötidega **pikkuse järgi** (järjestust säilitav DP,
lubab vahelejätu ja mitu rida ühele vöödile). Pikkusejoondus hoidis vead paiksena
(arvu järgi joondus libises pärast esimest viga terve lehe), aga tuvastus ise kukkus
läbi: occgcn/2 (ornament + initsiaal + läbipaistvus), lühikesed pealkirjad sulasid
naaberreaga, 8tmwgd_002 summaveerg tuvastati topeltlehena. Brauseriport proovitud
harus `spike/rea-jargimine` — tuvastuskood visatakse ära, lüliti + tumendus + kerimine
on taaskasutatavad.

## Katse 2: VL-mudelid (12 lehte)

Lehed: occgcn/1 (Relatio tiitelleht), occgcn/2 (ornament + initsiaal), or8dxu/1, or8dxu/4,
zyxaki/5, wm6fhd/6 (trükised), szbnsm/20 (Klinger, kurrent), jbc88t/10, klwtxd/8 (protokollid),
o17ekb/415 (kiri), 8tmwgd/1 (tabel: read + summaveerg), j3u24o/21 (topeltleht, paremal
transkribeerimata tabel). Pilt pikem külg 1600 px.

| Mudel | Kaste | Järjestus | Aeg/leht | Märkus |
|---|---|---|---|---|
| Gemini 3.8 Flash | 12/12 täielik | 1 viga (topeltleht) | 7–36 s | Parim. Tabelis ka „Dnca“, summad, vahelisandid eraldi. Kurrent kohati ½ rida nihkes |
| Qwen3-VL 8B (OpenRouter) | 12/12 täielik | 1 viga (topeltleht) | 18–33 s | Kohalikest stabiilseim, üks prompt töötab kõigil lehtedel |
| Qwen3-VL 30B-A3B | 3 lehel −1 rida | 1 viga | 22–49 s | Ei ole 8B-st oluliselt parem; kohati vigane JSON |
| Qwen 3.5 9B (meie OCR-alus), mõtlemisega | 8tmwgd/1 40/40 | — | **133 s** | Liiga aeglane (19k tokenit) |
| Qwen 3.5 9B, mõtlemiseta, tavaline prompt | trükis ok | — | 3–13 s | Tabelis kordamine (110 kasti / 40 rida), occgcn/2 pealkiri vales kohas |
| Qwen 3.5 9B, mõtlemiseta, oma vorming (`bbox_2d` + `label`) | tabel ok | wm6fhd 4 viga | 2,5–20 s | occgcn/2 kastid kokku surutud. **Ebastabiilne: kumbki prompt ei tööta kõigil lehtedel** |

Tehnilised leiud:

- **Qwen annab kastid alati `[x1,y1,x2,y2]` (0–1000)**, ka siis, kui küsida `[ymin,xmin,ymax,xmax]`.
  Gemini annab küsitud kujul. Parser peab vormingu mudeli järgi valima.
- Qwen 3.5 läheb vaikimisi mõtlemisrežiimi — OpenRouteris `reasoning: {enabled: false}`.
- Qwen 3.5 eelistab oma vormingut `{"bbox_2d", "label"}` ja jätab rea numbri ära või paneb
  `label`-isse teksti → parsida järjekorra järgi, kontrollida arvu.
- Väikese mudeli JSON vajab leebet parsimist (objekt korraga, mitte `json.loads` tervikule).

Skriptid: `scripts/archive/rea_joondus/` (`vlm_lines.py` — stdlib, jookseb ka LOSSis;
`draw.py` — kastid pildile). Võtmed keskkonnast või `--env=`-failist, mitte koodis.

## Katse 3: meie LOSSi mudelid (2026-12-03)

Samad 12 lehte, LOSSis llama.cpp kaudu (`vlm_lines.py local`, temperatuur 0, mõtlemine väljas),
kumbki prompt (`std` = Gemini kuju `{"i","box"}`, `native` = Qwen kuju `{"bbox_2d","label"}`).
Mõõt: osa ridadest, mille kasti keskpunkt on Gemini kasti omast < ½ rea kõrguse kaugusel
(Gemini = võrdlusalus, mitte tõde; töölaual silma järgi enam-vähem õige).

| Mudel | Geminiga ½ rea piires | Märkus |
|---|---|---|
| Kurrent `kurrent-20261124` (tootmine) | — | Ignoreerib korraldust ja transkribeerib lehe; kaste 4 lehel 12-st |
| Trükk `print-base-r64-mi-vl-20261102` (tootmine), `std` | 37/341 (10 %) | Vorm õige, kastid paigast ära; szbnsm/20 väljamõeldud ühtlane ruudustik |
| Sama, `native` | 74/341 (21 %) | Sama |
| Qwen 3.5 9B alus (Q8_0), `std` | 244/341 (71 %) | 8tmwgd/1 (tabel) 0/40, wm6fhd/zyxaki pooled valed |
| Sama, `native` | 247/341 (72 %) | Tabel 38/40, aga wm6fhd/6 1/34, klwtxd/8 pooled valed |

- **OCR-i LoRA kustutab joondusoskuse** (katastroofiline unustamine): reajoondust EI saa lisada
  praegustele OCR-mudelitele, vaid eraldi adapterina alusmudeli peale. llama.cpp laeb mitu
  `--lora` adapterit ja valib päringu kaupa — LOSSi jääks üks alus + OCR- ja joonduse adapter
  (#858: adapter vs ühendatud mudel +16 % aega).
- **Alusmudelil oskus on, aga ebastabiilne**: promptid kukuvad läbi ERI lehtedel; sama
  muster mis OpenRouteris (katse 2), seega mitte kvantimise viga. Kiirus täielikult GPU-l
  3–15 s/leht (osalise offload'iga tootmise kõrval ~10 t/s, 2–4 min/leht — kõlbmatu).
- Töölaual (harus `spike/rea-jargimine`) on kõik viis allikat valitavad; sidumine redaktori
  rea ↔ mudeli rea vahel käib TEKSTI järgi (järjestust säilitav DP, Dice tähepaaridel),
  mitte järjekorra järgi — marginaalia ja tühjad read ei nihuta.
- Alusmudeli GGUF: LOSS `~/Dokumendid/LLM/rea-joondus/alus/` (Q8_0 + mmproj), katse
  väljundid samas kaustas.

## Kulu (Gemini 3.8 Flash, 2026-12-03)

Keskmine leht (12 lehe tegelik kasutus): sisend ~1 800 tokenit, väljund ~900, mõtlemine
~1 100 (arveldatakse väljundina; pooltel lehtedel 0). Hind kõrvalsaitide järgi $0.75 / $3.75
miljoni kohta (sissejuhatav), 1. jaanuarist 2027 kõrgem (mitu allikat: kahekordne) — Google'i
enda hinnalehte EI kontrollitud.

| | Leht | Teos (~25 lk) | 3 042 Valmis lehte | Korpus (39 201 lk) |
|---|---|---|---|---|
| nagu katses, praegune hind | ~0,9 senti | ~0,23 $ | ~27 $ | ~350 $ |
| nagu katses, jaanuarist | ~1,8 senti | ~0,45 $ | ~55 $ | ~700 $ |

Mõtlemine väljas + Batch API võiks kulu umbes poole võrra alandada — mõlemad testimata
(tabelilehel mõtles mudel 4 500 tokenit).

## Otsus (2026-12-03)

1. **Kastid teeb Gemini, hiljem treenime oma mudeli** (valik 2 alt, vahepeal 3).
2. **Tööprotsess:** admin käivitab teose halduses „Tuvasta read" (Gemini) — taustatöö nagu
   lehe-operatsioonid (`page_ops_jobs`). Tulemus vaadatakse ühtlasi silmaga üle; üle vaadatud
   kastid on treeningmaterjal.
3. **Kui koguneb piisavalt**, treenitakse Qwen 3.5 9B peale eraldi reajoonduse LoRA (mitte
   OCR-adapterisse).
4. Kastid salvestatakse mudelist sõltumatul kujul, et allika saaks hiljem vahetada ilma
   kasutajaliidest muutmata.

Lahtine enne ehitamist: privaatsete kogude lehtede saatmine Google'ile; kuhu kastid salvestada
(lehe JSON vs eraldi fail — lehe JSON nõuab `SERVERIPOOLSED_LEHE_VALJAD`-i); kastide aegumine
teksti muutumisel (tekstipõhine sidumine talub sisuparandust, mitte ridade ümberjaotust);
enne hinnatõusu üks partii — **kihitatud valim, MITTE Valmis lehed**: Valmis on suuresti
oratsioonide topeltlehed (kasutaja 2026-12-03); treeninguks on vaja ühtlast materjali —
käsikirjad (kurrent, protokollid, kirjad), üksikud lehed, tabelid, marginaaliaga lehed,
ornament/initsiaal, eri sajandid ja keeled.

## Partii 1 (2026-12-03, enne hinnatõusu)

**Valim ainult kinnitatud lehtedest** (Valmis/Annoteeritud/Parandatud; kasutaja: Toores tekstis on
vana mudeli valed reavahetused ja Valmis õpetab marginaalia käitumist). `valim_kinnitatud.py`:
Kantiana 250 (ühtlaselt üle köite — eri kirjutajad), Klinger 100, Tartu konstitutsioonid 33 (kõik),
EMIL-i sedelkataloog 40, vennastekogudus 150 (privaatne, kasutaja lubas), muu käsikiri 12,
**trükis fraktuur 196 (kõik) ≈ antiikva 230** (130 üksik + 100 topelt). Kokku **1011 lehte**, 244 teost,
holdout 50 lehte / 20 tervet teost. Nõrk koht: tabeleid/arveid ~25 (kinnitatud hulgas peaaegu pole).
Esimene, Toores-põhine valim (`valim.py`) jäeti kõrvale.

**Eksport** (`eksport.py`, tootmise konteineris, ainult loeb): pilt 1600 px, `.lines` (märgendid maha,
iga `<m>` plokk eraldi rida), `.meta.json` (teksti SHA-256, originaalmõõdud, rida → doc-rida + liik).
**Tulemus:** 1011/1011, **8,12 $** (sisend 1,87 M, väljund 1,0 M, mõtlemine 0,8 M tokenit), mediaan
13 s/lk, 4 paralleelset protsessi ~1 h. Gemini vigane JSON 39 lehel (`{"i": 96, 387, 122, 914]}` —
`"box"` puudu, juhtub ilma mõtlemiseta) → `paranda.py` (4 arvu = kast, rida järjekorrast). 29 lehte
korrati; **1005 täielikku**, 6 jäi kahel jooksul lahknema (tõenäoliselt tekst ≠ pilt, ülevaatusse):
kkrxpe/1, 4, 8; 1c2590/6; 65fgpj/401; 04na2fu4/121. Töölaua sidumine (`editorRows` + `matchLines`)
partii peal: 31 838 reast 1 vale. Andmed LOSS `~/Dokumendid/LLM/rea-joondus/partii/`
(`in/`, `out_gemini/`, toorvastused `out_gemini.toores/`).

### Pistekontroll ja järgmised sammud

- [ ] Kasutaja pistekontroll töölaual (allikas `partii`, lingileht rühmade kaupa). Vigased lehed →
      ülevaatusnimekiri; korduv muster (kogu, fraktuur, marginaalia, topeltleht) → kiht välja või uuesti.
- [ ] 6 lahknevat lehte üle vaadata (tekst ≠ pilt?) — treeningust välja kuni selgumiseni.
- [ ] Treeningandmed LOSSis: 950 treening + 50 holdout (`osa` veerg `valim_kp.tsv`-s), sisend = pilt +
      nummerdatud read, väljund = Gemini kastid (mudelist sõltumatul kujul).
- [ ] Joonduse-LoRA Qwen 3.5 9B peale (eraldi adapter, mitte OCR-i oma); hindamine holdout'il vs Gemini.
- [ ] Süsteem VUTT-is (#897): haldusnupp, salvestus, ülevaatus, töölaua kuvamine; partii import räsi järgi.

## Lahtised valikud (2026-12-02 seis)

1. **Qwen3-VL 8B LOSSis eraldi mudelina** — töötab kohe, aga teine mudel OCR-i kõrval.
2. **Qwen 3.5 9B + reajoonduse LoRA, õpetatud Gemini kastidest** — üks alusmudel LOSSis,
   ülesanne stabiilseks ilma mõtlemiseta; rohkem tööd, aga treeningtorustik olemas.
3. **Gemini Flash partiina** — parim kvaliteet, vähim töö; sõltuvus välisteenusest ja
   hind iga uue/muutunud lehe eest.

Arutelus kaalutud soovitus: 2, vahepeal 3 (Gemini märgendused on niikuinii treeningmaterjal).
Kiirus on oluline, aga kastid arvutatakse ette partiina — kasutaja ei oota mudeli järel,
loeb läbilase (lehti × s/leht). Kordamisse jooksev vastus on ka kiirusprobleem.

Kansallisarkisto `court-records-textline-detection` (YOLOv8x-seg, 19. saj Soome
kohtuprotokollid, AGPL-3.0) jäi proovimata: puhas tuvastus ilma tekstiseoseta, toob tagasi
seose probleemi; täpsem rea kuju muutub oluliseks alles rea väljalõikamisel.
Sama organisatsiooni `estonian-large-handwritten` on treenitud RA andmestikul, mille GT
on teadaolevalt vigane — mitte kasutada.

## Kasutajaliides (arutelu seis)

Kasutaja tagasiside 2026-12-03 (Gemini kastid töölaual): kurrendil on kastid suuremad, aga
tabavad õige rea enam-vähem ära. Tootmises: oranži raami asemel lihtsalt heledam ala tumedal
taustal; liikumine sujuvaks (praegu järsk hüpe).


- Töölaual lüliti „Järgi rida pildil“, vaikimisi VÄLJAS.
- Kursori rea kast pildil esile, ülejäänu tumendatud, pilt kerib kaasa.
- Kastid = ankrud; kus kasti pole (või tekst muutunud), interpoleeritakse ankrute vahelt.
- Käsitsi parandus (Alt+klõps) jääb kurrendi jaoks.
- Topeltleht: mitte arvata; VL-joondus käsitles j3u24o vasakut poolt õigesti.
- Hiljem võimalik eraldi modaal „pildiriba + rida üksteise all“ (eScriptoriumi stiilis).
