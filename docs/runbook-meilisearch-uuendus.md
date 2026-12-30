# Meilisearchi uuendamine (1.33.1 → 1.60.2)

**Miks:** CVE-2026-132750 (parandatud 1.55.1 / 1.56.1). `/meili/` on avalik ja iga külastaja saab
anonüümse tokeni, seega saab pika filtriga serveri mälu täis ajada. 1.60.2 sisaldab lisaks
CVE-2026-152861 järel välja antud turvaparandust.

## Proovitud 30.12.2026 LOSS-is tootmise andmekausta koopiaga

Binaaridega, mitte Dockeris (LOSS-is Dockerit ei ole). Tõmmise ehitus (entrypoint, töökaust, kasutaja)
on mõlemas versioonis sama.

- Andmekausta üleviimine (`MEILI_UPGRADE_DB`): alla 1 s (2,2 GB). Ilma selleta 1.60.2 ei käivitu, andmed jäävad muutmata.
- 302 päringut VUTT-i kujudega (avaleht, sisuotsing, kirjad, facetid, `distinct`, esiletõst): vastused
  identsed nii pärast üleviimist kui ka pärast täisreindeksit. Mediaan 8 → 6 ms.
- Tenant-tokenid: piiratud lehti ei näe, `/tasks`, `/keys`, dokumentide lugemine ja kirjutamine 403.
- Täisreindeks `scripts/2-1_upload_to_meili.py` funktsioonidega: 51 s, mälu tipp 3,3 GB.

LOSS on tootmisest kiirem; tootmise ajad on pikemad.

## Tootmises (vaiksel ajal, vutt, `~/VUTT`)

```bash
# 1. Tõmmis ette, otsing veel töötab
docker pull getmeili/meilisearch:v1.60.2

# 2. Peata Meili ja kopeeri andmekaust (sisaldab ka piiratud teoseid, seega 700)
mkdir -m 700 ~/meili-varukoopia
docker compose stop meilisearch
docker run --rm --entrypoint tar -v vutt_meili_data:/d:ro -v ~/meili-varukoopia:/b \
  getmeili/meilisearch:v1.33.1 -cf /b/meili-1.33.1.tar -C /d .

# 3. Uuenda (git pull + docker compose up -d)
./scripts/server_update.sh

# 4. Kontrolli
curl -s http://127.0.0.1:7700/health
docker exec vutt-meili cat /meili_data/data.ms/VERSION     # 1.60.2
docker logs --since 10m vutt-meili 2>&1 | grep -iE "upgrade|error"
```

Seejärel brauseris: avaleht, sisuotsing, kirjad, üks salvestus. Kui `server_update.sh` katkeb
(töö on lennus), käivita otsing uuesti: `docker compose start meilisearch`.

## Kui midagi läheb valesti

- **Üleviimine ebaõnnestub või otsing on vigane:** `./scripts/server_seed_data.sh` ehitab indeksid
  failidest uuesti. Indeks on tuletatud andmestik, teoste andmed on `data/` all.
- **Tagasi 1.33.1 peale:** uuendatud andmekausta vana versioon ei ava, seega taasta ka koopia.
  Pane `docker-compose.yml`-is tag tagasi `v1.33.1` ja siis:

```bash
docker compose stop meilisearch
docker run --rm --entrypoint sh -v vutt_meili_data:/d -v ~/meili-varukoopia:/b:ro \
  getmeili/meilisearch:v1.33.1 -c 'rm -rf /d/data.ms && tar -xf /b/meili-1.33.1.tar -C /d'
docker compose up -d meilisearch
```

  Pärast koopiat tehtud salvestused on failides alles, aga otsingust puudu kuni reindeksini.

Kui uus versioon on nädala töötanud, kustuta `~/meili-varukoopia` (fail kuulub root'ile, vaja `sudo`).
