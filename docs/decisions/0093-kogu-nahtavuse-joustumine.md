# 0093 — Kogude konfiguratsiooni lugemisviga ei ole luba; nähtavus jõustub kontrollitult

**Staatus:** vastu võetud, teostatud (2026-12-11). Issued #916, #918; koondissue #922.
**Seotud:** ADR 0007 (read-modelid), ADR 0013 (sünk koondatakse teose kaupa), ADR 0031, ADR 0065 (kirjaindeks), ADR 0069 (alamkogu pärib privaatsuse)
**Ülevaade:** [`2026-12-11-koodibaasi-ulevaade.md`](../reviews/2026-12-11-koodibaasi-ulevaade.md) D11-01, D11-03

## Kontekst

`collection_tree` loeb tundmatu kogu avalikuks (ADR 0069). `collections.json`-i
lugejad (`cache._load_cache_internal`, `meilisearch_ops.load_collections`, seed-skript)
andsid lugemisvea või puuduva faili korral `{}` — ja vahemälu hoidis seda 5 minutit
värske tulemusena. Seega muutis lugemisviga ligipääsuotsuse lubavaks: `can_read_work`
lubas piiratud teose ja samal ajal jooksnud sünk kirjutas Meilisse `is_public: true`,
mis jäi alles ka pärast faili taastumist.

Kogu nähtavuse muutus jõudis otsingusse eraldi massuuendusega
(`update_collection_is_public_async`): dokumendi-ID-d tuletati piltide arvust, PUT-i
taski tulemust ei kontrollitud, teose vead neelati, kirjade päring luges kuni 1000
vastet. Haldur sai „success" kohe pärast taustatöö kavandamist ja sama nähtavuse
uuesti salvestamine kordust ei käivitanud (fail enam ei muutunud).

## Otsus

1. **Lugemisviga on erand, mitte tühi konfiguratsioon.** Üks range lugeja
   `server/collections_file.read_collections` — puuduv, loetamatu või mitte-objekt →
   `CollectionsUnavailable`. Päriselt tühi `{}` on kehtiv konfiguratsioon.
   Kogudeta teos jääb avalikuks (konfiguratsiooni ei loeta).
2. **Vahemälu jääb viimase loetud seisu juurde.** `cache` hoiab
   `_collections_last_good`-i (invalideerimine seda ei nulli) ja proovib vea järel
   uuesti `COLLECTIONS_RETRY_SECONDS` pärast. Ilma varasema seisuta viskab ta ja HTTP
   vastab **503** (`main.py` handler, kirje admini vealogisse).
3. **Indekseerija ei kirjuta tühja konfiguratsiooniga.** `load_collections` viskab →
   teose sünk ebaõnnestub ja indeksisse jääb vana nähtavus. Täisreindeks (seed) katkeb.
4. **Nähtavuse jõustamine on üks tee: tavaline teosesünk.** `server/visibility_sync.py`
   leiab mõjutatud teosed `_metadata.json`-ist (kogu + järglased) ja sünkroonib need
   `meilisearch_ops.sync_works_and_wait` kaudu (ADR 0013 koondamine) — dokumendid
   ehitatakse kettalt, mõlemad indeksid, taskide tulemus kontrollitud. Eraldi
   `is_public` massuuendust ei ole.
5. **Olek on püsiv ja nähtav.** `state/visibility_sync.json`: kogu →
   `pending | running | succeeded | failed` (+ `total`, `failed_count`, `failed`,
   `error`). PUT vastus kannab `visibility_sync`-i; `GET|POST
   /admin/collections/{id}/visibility-sync` (admin loeb, superadmin kordab). Sama
   nähtavuse salvestus kordab, kui eelmine jõustamine ei õnnestunud. Stardil jätkab
   `resume_unfinished` kõik, mis ei ole `succeeded`. Jooksva töö ajal tulnud päring →
   üks järeljooks (loeb kõik uuesti).

## Tagajärjed

- Uus `collections.json`-i lugeja kasutab `read_collections`-it või `get_cached_collections`-it;
  `except: return {}` on keelatud. Ligipääsu mitte otsustav lugeja (dashboardi soojendus)
  võib vea ise neelata.
- Testikeskkonnas loob juur-`conftest.py` sessiooni `collections.json`-i (`{}`).
- Jõustamine on täissünk iga mõjutatud teose kohta (sekundid kuni paar minutit suure
  kogu puhul); haldur näeb olekut kogu seadetes.
- Kogu kustutamine sünkroonib mõjutatud teosed endiselt eraldi (`admin_delete_collection`);
  selle ühtlustamine käib #917/#921 all.
