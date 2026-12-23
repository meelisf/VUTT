# 0095 — Ülesanded: VUTT-i sisene tegemata andmetööde nimekiri

**Staatus:** vastu võetud, serveri osa teostatud (2026-12-23). Issue: #957.
**Seotud:** ADR 0031/0069 (õigused), ADR 0042 (töökollektsioonid), ADR 0055/0057 (lehetoimingud),
ADR 0058 (MCP ettepanekud), ADR 0043 (kontode kustutus)

## Kontekst

Andmetes koguneb väikesi tegemata töid (topeltkaardi kahtlus, kontrollimata tsitaat, sidumata isik).
Need ei ole koodi küsimused, käivad kindla isiku, teose või lehe kohta, ja neid teevad ka inimesed,
kes GitHubi ei kasuta.

## Otsus

1. **Üks hoidla `state/tasks.sqlite3`, mitte git.** Isiklik märkus ei sobi andmete ajalukku.
   Ülesandel on 0–10 sihtobjekti: isik, teos või leht. Leht on seotud **tüvega**, mitte numbriga.
2. **Ülesanne on ühine või isiklik (`private`).** Isiklikku näeb ainult lisaja, ka admin mitte: vastus
   on 404 nii lugemisel, muutmisel, lõpetamisel kui ka kustutamisel. Ühist näeb toimetaja (`editor`+).
   Isiklikuks tagasi ühist teha ei saa.
3. **Ühine ülesanne on nähtav ainult siis, kui kõik selle teosed läbivad `is_search_visible`-i.**
   Mitte `can_read_work`: lingiga jagatav teos ei tohi nimekirjast välja paista. Loend, loendur ja
   ID-päring kasutavad ÜHTE funktsiooni (`tasks.is_visible`), arvutatuna iga päringu ajal.
4. **Kustutatud teose viide jääb alles.** Viite eemaldamine laiendaks lugejaskonda: avaliku isiku ja
   piiratud teosega ülesanne muutuks nähtavaks neile, kes teost ei näinud. Kui teose metaandmeid ei
   ole või neid ei saa lugeda, näeb ühist ülesannet ainult admin. Taastamisel ei ole eraldi sammu
   vaja: järgmine päring arvestab taastatud metaandmete õigusi.
5. **Kirjutamisel kontrollitakse samu õigusi.** Lisada, sihtobjekte muuta ja ühiseks teha saab ainult
   siis, kui kõik teosed läbivad `is_search_visible`-i; puuduv ja nähtamatu teos annavad sama vastuse.
   Ühise loomine ja „Tee ühiseks" nõuavad `editor`+ rolli.
6. **Isikliku ülesande omanik näeb alati oma teksti,** ka siis, kui ta õigus teosele hiljem kaob või
   teos kustutatakse; muidu ei saaks ta seda kustutada. Nähtamatu teose silti ja ID-d talle ei anta.
7. **Poolituse seos elab lehe JSON-is: `split_from`** (algse lehe tüved, vanim ees). See kirjutatakse
   poolitusega samas commit'is, ja on serveri väli (`SERVERIPOOLSED_LEHE_VALJAD`).
   - `refresh_work_mentions` neelab sünkroonimisvead ja `renamed` antakse edasi ainult üks kord.
     `tasks.sync_pages` ei kasuta seepärast `renamed`-it, vaid loeb seose kettalt: iga järgmine
     kutse või serveri käivitus teeb vahele jäänud töö ära, ka mitme järjestikuse poolituse järel.
   - **Puuduv tüvi üksi EI tähenda kustutust.** Ilma järglasteta viide jääb muutmata alles ja
     vastuses on `missing: true`. Taastatud leht töötab kohe jälle.
8. **Isikute liitmisel tõstetakse viited ümber hauakivi `merged_into` järgi** (`tasks.sync_persons`,
   samuti olekupõhine). Korduvad viited eemaldatakse. Automaatselt suletakse AINULT lahtine
   topeltkaardi kontroll (`check_kind = "duplicate"`, täpselt kaks isikut), põhjusega `merged`.
   Muu kahe isikuga ülesanne jääb lahti. Lõpetatud ülesande olekut ja põhjust ei muudeta.
9. **„Võtan endale" ja lõpetamine on tingimuslikud `UPDATE`-id;** teine samaaegne katse saab 409.
   Lõpetada võib iga toimetaja. Teksti ja sihtobjekte muudab ning kustutab lisaja või admin.
   Teise inimese võetud ülesande vabastab admin.
10. **„Jäta nii" (`kept`) nõuab põhjust.** Lõpetatud ühised ülesanded säilivad tähtajatult.
11. **Konto kustutamisel** kustutatakse kasutaja kõik isiklikud ülesanded, ka lõpetatud, ja
    vabastatakse tema võetud lahtised ühised. Serveri käivitus kordab seda kustutatud nimede
    registri (`deleted_usernames`) järgi, MITTE `users.json`-ist puudumise järgi: loetamatu
    kasutajafail ei tohi ülesandeid kustutada. Varukoopiatest kaovad need koopiate vananedes.

## Tagajärjed

- Iga uus tee, mis poolitab või ühendab lehti, peab `split_from`-i kirjutama. Lehestiku täielik
  asendus (ADR 0089) toob uued tüved: vanad leheviited jäävad `missing` olekusse.
- Enne seda otsust tehtud poolitustel `split_from`-i ei ole; ülesandeid siis veel ei olnud.
- Teostus: `server/tasks.py`, `server/routers/tasks.py`, `server/page_split.py`.

## Lahti

Agendi ülesanded (#957, viimane etapp) vajavad eraldi otsust: kelle õigustes MCP ühiseid ülesandeid
loeb ja kes ettepaneku kinnitab. ADR 0058 seob üleandmise ühe objekti ja toimetaja sessiooniga;
mitme sihtobjektiga ülesandel tuleb kinnitamisel kõigi nähtavus uuesti kontrollida.
