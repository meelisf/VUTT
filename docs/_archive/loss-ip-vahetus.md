# LOSSi IP-aadressi vahetus — kontrollnimekiri

> **Tehtud 2026-12-08.** LOSS on `172.17.120.11` (hostivõti sama, `SHA256:mNwTfMUk…`).
> VUTTi OCR, uurimisbaasi MCP ja Rocketi ühendus kontrollitud. Öine varukoopia veel kontrollimata.
>
> Õppetund: `systemctl restart uurimisbaas` jäi 90 s rippuma (`deactivating`) — uvicorn ootas
> vana aadressi MCP-ühenduste sulgemist, mis ei sulgu kunagi; systemd tappis ta
> `TimeoutStopSec` (1 min 30 s) järel ja teenus tõusis korras. Järgmisel korral oota või pane
> unit'ile lühem `TimeoutStopSec`.

LOSS (`mf-lossis`, OCR-server + uurimisbaas) oli kuni 2026-12-08 `172.17.120.148/23`. IT lõi
2026-12-08 DHCP-reservatsiooni: uus aadress on **`172.17.120.11`** (allpool `UUS_IP`).

Inventuur tehtud 2026-12-08: otsiti sülearvutist, VUTTi serverist, LOSSist ja Rocketist.

**LOSS saab aadressi DHCP-st** (`netplan-enp4s0`, `ipv4.method auto`), seega IT muudab
reservatsiooni ja LOSSi võrgukonfi muutma ei pea. Teenused kuulavad `0.0.0.0` peal
(22, 8770), seega neid ei pea uue aadressiga siduma.

## 0. Enne vahetust

- [x] Lepi IT-ga kokku aeg ja küsi täpne `UUS_IP` kirjalikult.
- [x] VUTTis ei tohi olla pooleliolevaid OCR-töid:
      `ssh vutt 'cd ~/VUTT && python3 scripts/check_inflight.py'`
- [x] Kas Rocketis jookseb treening, mis vajab LOSSi? Rocket ei ühendu kunagi ise
      LOSSi poole, seega jooksev töö katki ei lähe. Takistus on ainult siis, kui mõni
      `rsync` LOSS → Rocket on just pooleli.
- [x] Pane kirja praegune ed25519 hostivõti, et uuelt aadressilt saaks seda võrrelda:
      `ssh-keygen -F 172.17.120.148 -f ~/.ssh/known_hosts`
      (VUTTis: `AAAAC3NzaC1lZDI1NTE5AAAAIBAovkMypp7sQg9GCm4gCNyzNRqrD…`)

## 1. LOSS ise

- [x] Kui IT on reservatsiooni muutnud, uuenda DHCP-rendi (või tee taaskäivitus):
      `sudo nmcli con up netplan-enp4s0` ja kontrolli: `ip -4 -br addr show enp4s0`
- [x] Uurimisbaasi avalik URL: `/etc/uurimisbaas.env`, rida
      `UURIMISBAAS_URL=http://172.17.120.148:8770` → `http://UUS_IP:8770`.
      Sealt tuleb `--avalik-url`, mida MCP-juhis kasutab (sh `curl …/laadi` käsk).
      Seejärel `sudo systemctl restart uurimisbaas`.
- [x] Kontrolli, et Host-päise valvur (`--luba-host localhost:8770`) laseb uue aadressi
      läbi: `curl -sS -o /dev/null -w '%{http_code}\n' http://UUS_IP:8770/mcp`
      (403/421 = host pole lubatud, 405/406/200 on korras).

## 2. VUTTi server (`ssh vutt`) — ilma selleta OCR seiskub

- [x] `~/VUTT/.env` rida 9:
      `sed -i 's/^OCR_SERVER_HOST=.*/OCR_SERVER_HOST=UUS_IP/' ~/VUTT/.env`
- [x] `known_hosts`: lisa uue IP kirjed, **`>>`-ga** (fail on backendi mountitud inode'i
      järgi, `docker-compose.yml:96`; `ssh-keygen -R` või asendamine annaks konteinerile
      vana faili):
      `ssh-keyscan -t ed25519,ecdsa,rsa UUS_IP >> ~/.ssh/known_hosts`
      Võrdle ed25519 võtit sammu 0 omaga. Vanu kirjeid kustutama ei pea.
- [x] Backend uuesti (loeb `.env`-i):
      `cd ~/VUTT && docker compose up -d --no-deps backend`
- [x] Kontroll konteinerist (range hostivõtme kontroll):
      `docker exec vutt-backend ssh -o BatchMode=yes mf@UUS_IP true && echo OK`
      (`restrict` lubab käske, PTY-d ei anna. Backend kasutab paramikot; kui konteineris
      `ssh` käsku pole, jää lõppkontrolli re-OCR-i juurde, p 6.)
- [x] Vaja ei ole: LOSSi `authorized_keys` rida `from="193.40.22.30"` (see on VUTTi
      aadress) ega VUTTi `authorized_keys` (öine `vutt_backup.py` pull töötab LOSSi
      poolt ja `from=`-piirangut ei ole). Tulemüüri ei õnnestunud ilma sudota
      lugeda, kontrolli üle: `sudo nft list ruleset | grep 172.17`

## 3. Sülearvuti

- [x] `~/.ssh/config`: `Host loss` → `HostName UUS_IP`
- [x] Uurimisbaasi MCP aadress (`http://172.17.120.148:8770/mcp`):
  - [x] `~/.claude.json` (2 kohta) — või `claude mcp remove/add uurimisbaas`
  - [x] `~/.codex/config.toml`
  - [x] `~/.gemini/settings.json`
  - [x] `~/.gemini/config/mcp_config.json` (Antigravity CLI; algses inventuuris puudu) ja
        puhverdatud juhis `~/.gemini/antigravity-cli/mcp/uurimisbaas/instructions.md`
- [x] `~/.ssh/known_hosts`: esimesel `ssh loss` ühendusel küsitakse uut kirjet,
      võrdle sõrmejälge.
- [x] Mugavus: `~/.config/gtk-3.0/bookmarks`, `~/.config/gtk-4.0/servers`,
      `~/.config/nomacs/Image Lounge.conf`.
- [x] Kontroll: `ssh loss hostname` ja uurimisbaasi tööriist (nt `otsi`) Claude Code'ist.

## 4. Rocket

- [x] Midagi muuta ei ole: Rocketis LOSSi aadressi ei leidu (`~/.ssh`, `~/.bashrc`,
      `~/qwen3.5` skriptid). Ühendus algab alati LOSSist/sülearvutist.
- [x] Kontrolli LOSSist, et Rocket laseb uue aadressi sisse: `ssh -A loss`, siis
      `ssh hpc_vutt_meelisfriedenthal@rocket.hpc.ut.ee true`.

## 5. Repo

- [x] `docs/ocr-ssh-key.md` — aadress.
- [x] `server/config.py:329` ja `docker-compose.yml:46` — `OCR_SERVER_HOST` vaikeväärtus
      oli `172.17.120.146` (juba vale), nüüd `UUS_IP`.
- [x] Pärast vahetust tõsta see fail `_archive/`-sse.


## 6. Lõppkontroll

- [x] VUTTis üks väike re-OCR (üks leht) jõuab lõpuni.
- [ ] Hommikul: öine varukoopia (`vutt_backup.py`, LOSS) jooksis.
