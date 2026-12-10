# Reakastide ülevaatus ja kohendamine — arutelu seis

**Staatus: ARUTELU POOLELI (2026-12-10), ehitamata.** Issue #897, ADR 0092.
Järgmine samm: pistekontroll, et mõõta ühe lehe ülevaatuse + kohendamise aega (vt lõppu).

## Miks

Partii 1 (1009 lehte, 244 teost) on tootmises üle vaatamata. Treeningusse (joonduse-LoRA) tohib
minna ainult `review.state == "ok"` (ADR 0092 p 6). Praegune ülevaatus on nii tülikas, et
seda ei saa järjest teha:

- **Teksti ei näe.** Modaal näitab pilti, kaste ja reanumbreid, aga mitte transkriptsiooni —
  ilma tekstita ei saa adekvaatselt otsustada, kas kast on õige rea peal.
- **Kohendada ei saa.** Leht on kas Sobib või Vigane. Tüüpiline viga on üksik rida, mille kast
  ei ulatu lõpuni (eesti-naiste-kirjad ks6h…-001, rida 15: kast lõpeb „Ihnen,“ juures, kolmandik
  reast). Terve lehe vigaseks märkimine viskaks ära ka 39 head rida.
- **Liikumine pole nähtav.** Lehtede vahel liigub ainult ←/→ klahviga (kasutajaliides seda ei
  ütle) ja ainult ühe teose tuvastatud lehtede vahel.
- **Kastid on lilla kiht** — kurrendil katavad kastid peaaegu kogu lehe ja kattuvad, üksikut rida
  ei erista.
- **Teose halduses** sulavad „Tuvasta read“ ja „Vaata üle“ lehetoimingute nuppudega kokku — ei ole
  aru saada, et see on täiesti eraldi toiming.

Kasutaja hinnangul on treeningmaterjal suures osas korras; kohendada on vaja üksikuid ridu.

## Otsustatud

1. **Treeningusse läheb terve leht, iga kast õige.** Vigast rida EI jäeta välja (mudel õpiks
   nähtavaid ridu vahele jätma; tootmises saab ta alati terve lehe teksti). Vigane rida
   parandatakse.
2. **Kuju jääb ristkülikuks** `[x0,y0,x1,y1]`. Kaldus rea ristkülik on kuju piires õige (katab
   rea), naabrite otste katmine on kuju piirang, mitte viga. Nelinurk / kaldus vöö oleks kaldus
   kurrendile parem, aga: Gemini ja Qwen on õppinud ristkülikuid, nelinurk on mõõtmata, partii 1
   tuleks uuesti teha ja LoRA õpib ainult seda kuju, mis treeningmaterjalis on. Võimalik hilisem
   eraldi samm.
3. **Ülevaatus jääb eraldi modaaliks** (mitte töölauale): kastide kohendamine ei ole tavatöö ja
   töölaud jääks liiga prügiseks. Töölaud jääb transkribeerijale lihtsaks — ainult lüliti
   „Järgi rida pildil“ (transkribeerijad pidasid rea järgimist tööks väga kasulikuks).
4. **Modaali sisu:**
   - pildi kõrval lehe tekst ridade kaupa redaktori reanumbritega (ainult lugemiseks);
     klõps tekstireal või kastil valib rea ja tõstab paarilise teisel pool esile;
   - kastid õhukese kontuurina, valitud kast selgelt esile (mitte lilla kiht);
   - **valitud kasti kohendamine pidemetest: vasak ülanurk ja parem alanurk** (mitte uue kasti
     joonistamine);
   - nähtavad nooled eelmine/järgmine leht (+ ←/→), Sobib/Vigane klahvidega 1/2 nagu praegu;
   - vigane leht → uus tuvastus.
5. **Teose halduses oma sakk „Reakastid“** („Osad“, „Asenda leheküljed“, „Prügikast“ kõrval):
   lehtede loend reakastide olekuga (tuvastamata / üle vaatamata / sobib / vigane / aegunud),
   koondarv, kulu, „Tuvasta read“ ja „Vaata üle“; lehtede valik selles sakis.
   ≡ märk lehtede ruudustikust (`PageCard.tsx`) eemaldatakse — lehtede sakk jääb lehetoimingutele.
   Töölaua lülitit see ei puuduta.
6. **Põhimõte:** ei mingeid kellasid ja vilesid, mis muutuvad hallatamatuks. Üks modaal, üks sakk.

## Lahtine

- **Partii läbimine üle teoste.** Sakk ja modaal on teose kaupa; partii on 244 teose peal
  (~4 lk teose kohta). Kas teose kaupa piisab, või on vaja adminilehte „Reakastide ülevaatus“,
  mis avab sama modaali järjekorraga üle kõigi teoste? Sõltub sellest, kas kogu partii vaadatakse
  üle või tehakse pistekontroll.
- **Kogu partii vs pistekontroll** — otsustatakse pärast ajamõõtmist.
- **Töölaua tumendus.** Praegu on kõik peale aktiivse rea kaetud tumeda kihiga
  (`LineFollowOverlay.tsx`, `rgba(15,23,42,0.45)`) ja muud teksti on halb jälgida, aga vahel on
  seda vaja. Arutamata: mida on vaja ülejäänud lehest näha (naaberread konteksti jaoks / kogu
  leht ülevaateks) → heledam tumendus või hoopis teine esiletõst (joon rea all, õhuke raam).
- **Kastide parandamise salvestus** — uus PUT kirje `rows[].box` jaoks (`entry_id`
  konfliktikaitsega), käsitsi parandatud rea märge kirjes (kas treeningus vaja eristada?).
- **Vigase lehe käsitlus** — uus tuvastus maksab ~1 sent, kurrendis võib viga korduda.

## Järgmine samm: ajamõõtmine

Kasutaja tahab enne otsustamist näha, kaua kulub ühe lehe ülevaatamiseks ja kohendamiseks.
Praeguse modaaliga seda mõõta ei saa (teksti ei näe, kohendada ei saa). Võimalus: kiire
katseversioon modaalist (tekst kõrval + nurgapidemed, salvestus võib olla esialgu kohalik), millega
vaadatakse läbi ~20 eri tüüpi lehte (kurrent, trükis, topeltleht, marginaalia) ja võetakse aeg.
