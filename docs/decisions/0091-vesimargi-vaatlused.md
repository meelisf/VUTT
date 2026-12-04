# 0091 — Vesimärgi vaatlused: hoidla eksemplari juures, korduskindel paber.ut.ee import

**Staatus:** vastu võetud, 1. samm teostatud (2026-12-04). Issue #696 etapp 3.
Spets: [`2026-12-03-vesimargi-vaatlus-design.md`](../superpowers/specs/2026-12-03-vesimargi-vaatlus-design.md).

## Kontekst

Vesimärkide uurija võrdleb paberit vesimärgi nimetuse/kujundi ja aasta järgi. paber.ut.ee
(522 eksemplari, 150 vesimärki) on kraabitud (`~/kood/paber-arhiiv`); eksemplari kiht on
valmis (ADR 0076, 0079). Tööviis (2026-12-03): ehitatakse etappide kaupa, kindlast osast alates.

## Otsus

1. **Vaatlus kuulub eksemplarile**, fail `_exemplars/{eid}/observations.json` — gitis hoitav
   (nagu `images.json`), oma `revision`, kirjutus `exemplar_locks` all (`server/exemplar_observations.py`).
   EI `_metadata.json`-is (Meili sünk, eksemplari kirje tee) ega `state/` andmebaasis.
2. **Liik:** `watermark` (üks vesimärgitüüp eksemplari kindlates kohtades) või `unmarked`
   (vesimärgita paber, nt vahelehed). `unmarked` ei kanna vesimärgi välju. Tühi vaatlus on keelatud.
3. **Paberiandmed on vaatluse juures**, mitte eksemplari tasemel — eksemplar koosneb eri poognatest
   ja vahelehtedest, mis ei ole ühesugused (paber.ut.ee-s erinevad kvaliteet ja ribijooned sama
   eksemplari vaatluste vahel).
4. **Ainult eestikeelne sisu** (paljas võti); hilisem inglise keel `*_en` kõrvale, kuva valib vaade
   (`observationFields.ts`).
5. **Allika identiteet = (`source.kind`, `source.db_id`)**. Import on korduskindel: olemasolevat
   vaatlust EI muudeta (uurija parandused ohutud); kõik skipped → revision ja commit muutumata;
   `save_with_git(..., rollback_on_error=True)` — `added` alles pärast edukat commiti.
6. **Import ainult olemasolevatesse eksemplaridesse** (topeltide oht, eksemplaride liitmist pole) ja
   karmi sobitusega: hoidja JA kohaviit, täpselt üks eksemplar, vastuoludeta (sobitusrea märkus või
   erinev Jaansoni nr → käsitsi). Kirjutab ainult `POST /works/{id}/exemplars/{eid}/observations/import`
   (admin + `can_write_work`); puuduvad eksemplarid lähevad doktorandi tabelisse (`scripts/paber_import.py`).
7. **Lugemine:** `GET …/observations` (`can_read_work`, puuduv eksemplar 404); `GET /works/{id}/exemplars`
   kannab `observations: {eid: n}` (ainult `n > 0`). Eksemplari lehel vahekaardid „Pildid | Paber"
   (`?tab=paper`, otsus `materialTabs.ts`).

## Hilisemad sammud (mitte selles otsuses)

Fotod (eraldi `watermarks/` kogu eksemplari piltide mehhanismiga), vorm, leheviited (päritolu-teadlik
valideerimine ja koristus), kõrvutuse paberipaneel, „seotud vesimärk", korpuseülene vaade, IPH puu.

## Tagajärjed

- Eksemplari kustutus eemaldab gitist nii `images.json` kui `observations.json`;
  `exemplar_images._non_git_files` jätab mõlemad välja (`GIT_TRACKED_NAMES`).
- Meilisse ega MCP-sse vaatlusi ei viida.
