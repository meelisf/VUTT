# ADR 0097 — Isiku võrgustik on rühmade kaupa: teos või roll

**Kuupäev:** 2027-01-02
**Staatus:** kehtib
**Täpsustab:** ADR 0056 (seose liik). **Asendab:** lähikonna ringi (#812)

## Kontekst

Ring seob isikuid fookusega. 16. isikust alates said nime ainult sugulased ja vähemalt
kahe ühise teosega isikud. Ludwig Duntel (16 isikut, kõigiga üks ühine teos) oli pilt
tühi: nimetud heledad täpid. Ringilt ei olnud ka näha, et üheksa neist on koos ühe
1617. aasta matusetrükise pärast — isikuid seob meie andmetes teos.

Mõõdetud tootmises 2027-01-02 (696 seostega isikut, trükkalid välja arvatud):
499-l ei ole ühtegi sugulast ega korduvat kaaslast; 668-l (96 %) on kuni 8 ühist teost.
Ülejäänud 28 on enamasti professorid (Ludenius: 216 isikut, 228 teost), kelle seosed
jagunevad väheste rollide vahel.

## Otsus

1. Üks paigutus (`RelationsNetwork`): keskel fookus, tema all „Perekond / muu" ja
   „Korduvad seosed", kahel pool rühmad nimedega.
2. **Kuni 8 ühist teost → rühm on teos**, aasta järjekorras. Liigimärk on tugevaim liik
   SELLES teoses, ×n loeb kõiki ühiseid teoseid.
3. **Üle 8 → rühm on roll** fookuse vaatest (respondendid, ees-/järelsõnad, kaasautorid …),
   isikute arvu järjekorras. ×n loeb selle rolli teoseid. Vähemalt 6 teosega rühmal on
   aastatulbad kõigile rühmadele ühisel teljel; aastata teosed on eraldi loendatud.
4. **Liigi otsustab endiselt ainult server** (`network_rules.classify_pair`).
   `roleGroupKey` valib liigi sees sõnastuse; uut liiki ta ei tuleta.
5. **Kordumine ei ole lähedus.** Sõna „lähikond" ei kasutata: Timotheus Poluse all oli
   Gustav II Adolf, kellest ta kirjutas kaks teost pärast kuninga surma. „Perekond / muu" =
   isikukaardi seosed (ja teoseta seosega isikud); „Korduvad seosed" = vähemalt 2 ühist
   teost, nime all seose sisu (`personTies`). Kedagi seisuse järgi välja ei jäeta. Nii on iga nähtav isik pildil nimega või nupu „veel n" taga.
6. Üle 12 nimega loend volditakse 10 peale.

## Tagajärjed

- Ring, `closeCircle.ts` ja kaasosaliste kaared on eemaldatud. Teoste kaupa vaates on
  koosesinemine rühmast näha; rollide kaupa vaates ei ole seda, kes kellega koos esines.
- Trükkali filter võib teoste arvu üle 8 viia; siis vahetub rühmitus.
- Serveri leping, ajatelg, kaart ja loend ei muutu.
