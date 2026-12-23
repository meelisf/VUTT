# 0005 — Meilisearch: prefixSearch jääb sisse, cold-start lahendab keep-warm

**Staatus:** kehtib

## Kontekst

Pärast pikka indekseerimispausi võttis esimene Meilisearchi update ~60s
(cold-start). Põhjus: `prefixSearch: "indexingTime"` skaneerib kogu
sõnavara FST-i igal update'il ja esimesel korral pärast pausi on LMDB
B-puu külm.

Ahvatlev „fix" oleks `prefixSearch: "disabled"` — see kaotaks cold-starti,
AGA lõhuks otsingu: „risin" ei leiaks enam „Risingh" (2 editi ületab
typo-tolerantsi piiri; ainult prefiks-otsing katab selle).

## Otsus

- `prefixSearch` jääb sisse — otsingukvaliteet on tähtsam.
- Cold-start lahendatakse **keep-warm** tsükliga (`meilisearch_ops.py`
  `_keepwarm_loop`): iga 2h sync-itakse üks teos, mis hoiab B-puu soojas
  (`MEILI_KEEPWARM_INTERVAL`).

## Tagajärjed

- ÄRA lülita `prefixSearch`-i välja, isegi kui indekseerimise jõudlus
  näib probleemina — mõõda enne otsingukvaliteedi mõju.
- Keep-warm loop peab serveri restardil taas käivituma (daemon-lõim
  stardil); heartbeat jälgib taustatöid (`/admin/health/background`, #88).
- Kui indekseerimismaht kasvab oluliselt (5x+ korpus), on õige lahendus
  batch'imine, mitte prefixSearchi kaotamine.

## Täiendus 2026-12-23: indeksifailide ettelugemine

Keep-warm sünkib teose **muutmata** kujul ega kata sisulist muudatust. Pärast
hosti taaskäivitust võttis keep-warm 93 s ja 6 minutit hiljem esimene päris
muudatus (re-OCR, 34 lk) ikka 89 s; tavaline kestus on 0,6–1 s. Üle 30 s sünke
oli 11.11–23.12 logis viis, kõik taaskäivituspäevadel. Põhjus on tühi hosti
vahemälu ja aeglane ketas, mitte Meili ise.

- Meili konteiner loeb käivitusel taustal `indexes/*/data.mdb` failid korra läbi
  (`docker-compose.yml`, `command`). Mõõdetud 47 s / 1,8 GB; Meili start seda ei oota.
- Eeldus: indeks mahub vabasse mällu (praegu 1,8 GB, vaba ~11 GB). Kui see enam
  ei kehti, ettelugemine ei aita.
- `sync_work_to_meilisearch_and_wait` ootab 90 s asemel 150 s.
- Keep-warm jääb alles: hoiab lehed mälus ka pika pausi ajal.
- Mõju tootmises on kontrollimata kuni järgmise hosti taaskäivituseni.
