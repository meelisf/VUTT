# Üleslaadimine ja OCR — invariandid

Kehtib ka failidele `server/upload_ops.py`, `server/reocr*.py`, `server/ocr_*.py` ja `src/pages/upload/`. Lehe teisendus ja lehestiku asendus: `server/CLAUDE.md`.
Juurfail: `/CLAUDE.md` (üks rida reegli kohta). Põhjendused: `docs/decisions/`.

**Upload (admin, `/upload`)** — neljaastmeline viisard: metaandmed → fail → **poolitamine**
→ ülevaatus. Failitüüp tuvastatakse magic byte'idest (mitte laiendist). Üksikfail tuleb
**tükkidena** (`/chunk`, ADR 0047): jätkamise tõde on `source.part` suurus, poolik elab
`pending` all väljal `partial_upload` — uut staatust EI OLE. Fail salvestatakse
esmalt VUTT-i poolele (`uploads/{id}/source.pdf` või `source/`) ja läheb OCR-serverisse alles
sammu 3 otsuse järel — ALATI lehthaaval materialiseerituna work-kausta (ADR 0028). Import: SFTP alla →
`_metadata.json` + lehe-JSON-id →
git commit → **sünkroonne** Meili sünk → navigeerimine teosele. Staging `uploads/{upload_id}/`
säilib üle seansi. Kausta nimi = `{slug}-{work_id}`.

**Lehtede materialiseerimine (ADR 0028; varem 0017, 0026)** — **üks tee: VUTT
materialiseerib OCR-i lehed ja avaldab lehthaaval; LOSS ainult OCR-ib.** 300 DPI
EI OLE enam opt-in ja `admin_prepress_apply` ei hargne `is_trivial_plan` järgi.
Pildikausta leht, millel teisendust ei ole, kopeeritakse baithaaval
(`can_copy_source_bytes` — identity-lõige + JPEG + EXIF orientation 1/puudub;
PIL viskaks EXIF-i ära ja pöördega pilt näeks kahel teel erinev välja).

Kolm invarianti, iga rikkumine on nähtav viga:
- **I1** — kuni staatus on `applying`, ei muuda `poll_and_sync_thumbs` upload'i
  põhistaatust. Ilma selleta kirjutab juba esimene JPG-d näinud poll staatuse
  `reviewing`-uks keset apply't (`elif all_page_nums`). Poll ei tohi staatust ka
  **taastada**: lõppkirjutus on CAS (`s.get("status") == current_status`), mitte
  paljas `!=`. Aeglase tsükli algusest pärit hetktõmmis on vananenud — apply
  jõuab vahepeal `processing` kirjutada ja paljas võrdlus pani `applying`
  tagasi, kust CAS ei lasknud enam läbi ühtki „Rakenda" (y5fcky, 2026-09-15).
- **I2** — `applying` ajal ei laadi poll ühtki kaug-JPG-d alla; pisipildid
  kirjutab `prepress_apply` kohapeal (mitte-fataalselt: kaugpilt on juba
  avaldatud). Aken `publish_atomic` ja `write_thumbnail` vahel on reaalne.
- **I3** — apply ja poll ei jaga sama `SFTPClient`-i; jagatud on ainult
  `paramiko.Transport`.

`expected_pages` on ÜKS tähendus: `awaiting_split`/`prepping` → lähte-lehtede arv,
`applying`-ust alates → väljund-lehtede arv (`try_begin_applying` seab).
`PREPRESS_IDLE_STATUSES` ei sisalda `applying`-ut.

Katkenud apply kordus puhastab kaugtöökausta **failid** (`cleanup_run_files`,
mitte `rm -rf`) — muidu jääks muutunud pildile eelmise katse `.txt`.
`RENDER_SEMAPHORE(1)` on protsessi-lokaalne ja nüüd KRIITILINE (kõik upload'id
läbivad selle) — enne workerite lisamist vaja protsessideülene lukk;
`config.check_render_concurrency()` hoiatab käivitusel.

100 DPI ülevaatus renderdatakse endiselt igal upload'il.
`FULL_DPI`/`JPEG_QUALITY` (`server/upload/page_source.py`) PEAVAD kattuma
OCR-serveri `PDF_DPI = 300` / `quality=95` väärtustega. OCR-serverisse
avaldatakse **failipõhise `.tmp`+rename-ga** — valvuril pole piltidele
stabiilsuskontrolli. `prepress` alamvälju muudetakse AINULT `mutate_prepress`
kaudu (`set_upload_state(**extra)` seab terve ülemise taseme võtme ja pühiks
paralleelse muudatuse). `apply` on ühekordne CAS
(`awaiting_split | prepping | error → applying`, kordus = 409).

Plaani semantika: vaikimisi on kõik lehed `mode: "nosplit"`; `default_split_x` on
üldjoone VÄÄRTUS, mis rakendub alles „Poolita kõik" käsuga. `excluded` ja `mode` on
**risti** — väljajätmine domineerib väljundi koostamisel, aga EI kustuta poolitusolekut.
`ocr_model` on töötlusotsus omas state-väljas; `meta.type` on bibliograafiline väide ja
seda EI muudeta vaikselt. `preview_cancel` on ühe tsükli lipp (apply seab, `prepress/start`
nullib) ja seda kontrollitakse IGA lehe alguses — apply ja eelvaade jagavad
`RENDER_SEMAPHORE(1)`-i. Renderdaja tohib staatust lähtestada ainult siis, kui ta on
selle omanik (`_reset_status_if_prepping`), muidu lubaks ta teise apply CAS-i sisse.

**Kaugkoristus (ADR 0024)** — katkestamine kustutab OCR-serveris ainult **failid**
(`ocr_client.cleanup_run_files`), kataloog jääb alles: `rm -rf`/`rmdir` lennusoleva batchi
alt annab OCR-valvuri veakäsitluseta `.txt`-kirjutusele `FileNotFoundError`, mis kukutab
KOGU teenuse (#225). Tühja kataloogi eemaldab `server/ocr_reaper.py` armuaja
(`RUN_DIR_REAP_GRACE` = 600 s) järel; `reocr_recovery` jätab ajastatud kataloogi vahele.
Eduka impordi järgne koristus tohib jääda `rm -rf`-iks — seal ei ole ühtki pilti, millest
batch tekiks.

**`page_map` (ADR 0030)** — `_transfer_pages` kirjutab iga avaldatud lähtelehe kohta
listi temast tekkinud väljundlehtedest, MÕLEMAS kohas kus `out_index` kasvab, ja kaart
nullitakse apply alguses. `int` ei kõlba: sammu 4 `deleted` käib väljundlehe kohta ja
poolitatud lehe ühe poole kustutamine jätaks ankru kustutatud lehele.

**OCR vea-märgend (ADR 0025)** — OCR-server kirjutab ebaõnnestunud lehe kõrvale
`{tüvi}.err` (üks rida: `ErandiTüüp: sõnum`). Märgend on **lõplik**: `main_loop` ei võta
`.err`-iga lehte enam ette, kordus = märgendi kustutamine. Iga uus lugemistee peab `.err`-i
käsitlema nagu `.txt`-d: leht on **lahendatud**, mitte ootel — see puudutab ka
seisaku-tuvastust (`last_progress_at`, `is_stalled`) ja upload'i `done`-üleminekut.
Tühi väljund EI ole viga. Lugemiskohad: `reocr_ops` (üksik + batch poll),
`reocr_recovery`, `upload/thumbs.py`, `upload/import_work.py`.
