"""
Serveri konfiguratsioon.
Kõik seaded ja konstandid ühes kohas.
"""
import logging
import logging.handlers
import os
import sys
from datetime import timedelta

# =========================================================
# LOGIMINE
# =========================================================

# Logide kaust
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOGS_DIR = os.path.join(_PROJECT_ROOT, "logs")


def _read_dotenv() -> dict:
    """Loeb projekti `.env` faili sõnastikuks. Puuduv fail → {}.

    `VUTT_DOTENV_DIR` on ainult testide seam (import toimub üks kord, nii et
    faili teed ei saa hiljem monkeypatch'ida). Tootmises seda ei seata.
    """
    root = os.getenv("VUTT_DOTENV_DIR") or _PROJECT_ROOT
    path = os.path.join(root, ".env")
    values = {}
    if not os.path.exists(path):
        return values
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


# ÜKS lugeja (ADR 0021). Varem oli neid kaks — see siin ja `load_env_file()`
# allpool — eri reeglitega, mis oli üks põhjus, miks nimede segadus püsis.
_DOTENV = _read_dotenv()


# ADR 0021: üks nimi ühe seade kohta. Vana nimi → uus; None = surnud väli,
# mille väärtust ei loe keegi.
_LEGACY_ENV_NAMES = {
    "MEILISEARCH_URL": "MEILI_URL",
    "MEILISEARCH_MASTER_KEY": "MEILI_MASTER_KEY",
    # Nimi valetas: `config.py` omistas selle master-võtme pesasse.
    "MEILI_SEARCH_API_KEY": "MEILI_MASTER_KEY",
    # Ainus tarbija oli `vite.config.ts` define, mida ükski komponent ei kasutanud.
    "MEILI_API_KEY": None,
    # Frontend ei loe Meili võtit — ta küsib backendilt runtime'is tenant-tokeni.
    "VITE_MEILI_SEARCH_API_KEY": None,
}


def _fail_on_legacy_env_names():
    """Peatab käivituse, kui keskkonnas või `.env`-is on ADR 0021 eelne nimi.

    Vaikne fallback-ahel oli juurpõhjus: vale nimi ei andnud kunagi viga,
    vaid halvimal juhul jooksis backend otsinguvõtmega master-võtme pesas.
    Vali viga on parem kui vaikselt valede õigustega server.

    Käib ENNE os.environ-i süstimist — muidu jõuaks tagasi lükatud nimi
    protsessi keskkonda ja jääks sinna ka pärast veateadet.
    """
    found = []
    for legacy, canonical in sorted(_LEGACY_ENV_NAMES.items()):
        if legacy in os.environ or legacy in _DOTENV:
            target = canonical if canonical else "(surnud väli — eemalda)"
            found.append(f"  - {legacy} → {target}")
    if found:
        sys.exit(
            "FATAL: kasutusel on aegunud keskkonnamuutuja nimi (ADR 0021).\n"
            + "\n".join(found)
            + "\nParanda .env / docker-compose.yml ja käivita uuesti."
        )


_fail_on_legacy_env_names()

# Süstime puuduvad väärtused os.environ-i, sest osa mooduleid ja teeke loeb
# otse sealt. Süsteemi muutujad jäävad ülimuslikuks.
for _k, _v in _DOTENV.items():
    if _k not in os.environ:
        os.environ[_k] = _v


def env(name: str, default: str = "") -> str:
    """Seade väärtus: süsteemi keskkond → projekti `.env` → vaikeväärtus."""
    return os.getenv(name) or _DOTENV.get(name) or default


os.makedirs(_LOGS_DIR, exist_ok=True)

# Logging formaat
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Logifaili rotatsioon: max 10MB, hoiame 5 vana versiooni
# Kokku max ~60MB logisid (vutt.log + vutt.log.1 ... vutt.log.5)
_log_file_handler = logging.handlers.RotatingFileHandler(
    os.path.join(_LOGS_DIR, "vutt.log"),
    maxBytes=10 * 1024 * 1024,  # 10 MB
    backupCount=5,
    encoding="utf-8"
)
_log_file_handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))

_log_stream_handler = logging.StreamHandler(sys.stdout)
_log_stream_handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))

# Konfigureeri juurlogger
logging.basicConfig(
    level=logging.INFO,
    handlers=[_log_file_handler, _log_stream_handler]
)

# Vähenda kolmandate osapoolte logimist
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("git").setLevel(logging.WARNING)

# Ekspordi logger teiste moodulite jaoks
def get_logger(name):
    """Tagastab loggeri antud nimega."""
    return logging.getLogger(name)

# =========================================================
# FAILISÜSTEEMI TEED
# =========================================================

# VUTT_DATA_DIR env variable allows overriding the path for Docker/Production
DEFAULT_DIR = "data"
BASE_DIR = os.getenv("VUTT_DATA_DIR", DEFAULT_DIR)

# JSON failide asukohad
# NB: _PROJECT_ROOT on defineeritud ülal logimise sektsioonis

# Runtime/tundlikud failid — projekti state/ kaustas (ei ole gitis).
# VUTT_STATE_DIR on testide isolatsiooniks (juur-conftest.py); tootmine seda ei sea.
_STATE_DIR = os.getenv("VUTT_STATE_DIR") or os.path.join(_PROJECT_ROOT, "state")
STATE_DIR = _STATE_DIR  # Ekspordi kasutamiseks teistes moodulites
USERS_FILE = os.path.join(_STATE_DIR, "users.json")
# Kasutusstatistika päevakokkuvõtted (#855). Kirjutab HOSTI cron (`scripts/usage_stats.py`,
# ei impordi server-it — tee arvutatakse seal sama reegliga), backend ainult loeb.
USAGE_STATS_FILE = os.path.join(_STATE_DIR, "usage_stats.json")
PENDING_REGISTRATIONS_FILE = os.path.join(_STATE_DIR, "pending_registrations.json")
INVITE_TOKENS_FILE = os.path.join(_STATE_DIR, "invite_tokens.json")
RESET_TOKENS_FILE = os.path.join(_STATE_DIR, "reset_tokens.json")
# Kustutatud kasutajanimede püsiv reserveering (ADR 0043 p8): nime
# taaskasutus pärandaks uuele kontole vanad access-kirjed.
DELETED_USERNAMES_FILE = os.path.join(_STATE_DIR, "deleted_usernames.json")
REOCR_LOG_FILE = os.path.join(_STATE_DIR, "reocr_log.json")

# Konfiguratsioonifailid — data/config/ kaustas (sisemises gitis)
_DATA_CONFIG_DIR = os.path.join(BASE_DIR, "config")
DATA_CONFIG_DIR = _DATA_CONFIG_DIR  # Ekspordi kasutamiseks teistes moodulites
COLLECTIONS_FILE = os.path.join(_DATA_CONFIG_DIR, "collections.json")
VOCABULARIES_FILE = os.path.join(_DATA_CONFIG_DIR, "vocabularies.json")
PERSON_ALIASES_FILE = os.path.join(_DATA_CONFIG_DIR, "person_aliases.json")
LABELS_FILE = os.path.join(_DATA_CONFIG_DIR, "labels.json")
# Kohalikud sildiülekirjutused Wikidata peale (ADR 0068) — autoriteetne, gitis
LABEL_OVERRIDES_FILE = os.path.join(_DATA_CONFIG_DIR, "label_overrides.json")
PLACES_FILE = os.path.join(_DATA_CONFIG_DIR, "places.json")
ORIGIN_GROUPS_FILE = os.path.join(_DATA_CONFIG_DIR, "origin_groups.json")
PROSOPOGRAPHY_INDEX_FILE = os.path.join(_DATA_CONFIG_DIR, "prosopography_index.json")
PERSON_TO_WORKS_FILE = os.path.join(_DATA_CONFIG_DIR, "person_to_works.json")
WORKS_CREATORS_INDEX_FILE = os.path.join(_DATA_CONFIG_DIR, "works_creators_index.json")
WORK_COLLECTIONS_INDEX_FILE = os.path.join(_DATA_CONFIG_DIR, "work_collections_index.json")
# Konvoluudi võti → liikmeteosed (ADR 0076 p 6) — tuletatud read-model, ei ole gitis
CONVOLUTE_INDEX_FILE = os.path.join(_DATA_CONFIG_DIR, "convolute_index.json")
ARCHIVES_FILE = os.path.join(_DATA_CONFIG_DIR, "archives.json")

# Kasutaja runtime seaded — state/user_settings/ kaustas (ei ole gitis)
USER_SETTINGS_DIR = os.path.join(_STATE_DIR, "user_settings")
NOTIFICATIONS_DIR = os.path.join(_STATE_DIR, "notifications")

# Re-OCR ülekirjutatud .ocr tulemuste varukoopiad (katkestamisel taastatakse).
# EI TOHI olla teose kaustas: data/.gitignore ignoreerib *.ocr, aga varukoopia
# nimi ei vastaks mustrile ja ilmuks git status'isse (#217).
REOCR_BACKUPS_DIR = os.path.join(_STATE_DIR, "reocr_backups")

# OCR-jooksude kaugkataloogide HILINE eemaldamine (#225). Katkestamise koristus
# kustutab failid kohe (see peatab GPU-töö), aga kataloogi ennast mitte: kui
# batch on juba GPU-s, kirjutab OCR-valvur .txt ilma veakäsitluseta ja kadunud
# kataloog kukutaks kogu teenuse. Kataloog eemaldatakse alles siis, kui ükski
# batch ei saa enam lennus olla.
OCR_RUN_REAPS_FILE = os.path.join(_STATE_DIR, "ocr_run_reaps.json")
RUN_DIR_REAP_GRACE = 600   # s; mõõdetud batch (4 lk) ≈ 100 s, varu on tahtlik

# Prosopograafia: ÜKS juur, selle all varatüübid (#221).
# Kaardid on gitis, pildid mitte (data/.gitignore → *.jpg), aga MÕLEMAD elavad
# siin — pildid olid varem state/-is ja see lahknemine tekitas kolm koopiat.
# Pildi-tee tuletatakse juurest: kaks sõltumatut liitmist lahkneksid uuesti.
PROSOPOGRAPHY_DIR = os.path.join(_DATA_CONFIG_DIR, "prosopography")
PROSOPOGRAPHY_IMAGES_DIR = os.path.join(PROSOPOGRAPHY_DIR, "images")

# Töökollektsioonid (#354, ADR 0042): kureeritud teoste valikud. Liikmesus on
# autoriteetne konfiguratsioon (commititakse), MITTE tuletatud read-model.
WORK_SETS_DIR = os.path.join(_DATA_CONFIG_DIR, "work_sets")
# Mõõdetud tootmises (#354 Task 1): 1000 liiget = ~36 ms ID-loend + ~4 ms Meili
# filtrit. Lagi ei ole jõudluspiirang, vaid kaitse ühe filtripäringu suuruse vastu.
WORK_SET_MAX_MEMBERS = 1000
# Kirjete kaitsepiir `access`-kaardil — EI OLE mõõdetud kasutajate mahutavus.
# Üle piiri uut kaarti ei salvestata; pärandkaart tohib ainult VÄHENEDA.
WORK_SET_MAX_ACCESS = 1000

# Album Academicum referentsandmed
AA_FILE = os.path.join(_PROJECT_ROOT, "reference_data", "album_academicum.json")

# =========================================================
# SERVERI SEADED
# =========================================================

PORT = 8002

# =========================================================
# SESSIOONID
# =========================================================

# Sessiooni kehtivus (ADR 0081): libisev aegumine ülempiiriga.
# Tegevusetus (viimasest autenditud päringust, sh UserContexti 5-min verify-token)
SESSION_IDLE_TIMEOUT = timedelta(hours=24)
# Absoluutne lagi sisselogimisest — siis tuleb igal juhul uuesti sisse logida
SESSION_MAX_AGE = timedelta(days=14)
# Püsikiht: deploy/restart ei logi välja. Võti = tokeni SHA-256, mitte toortoken.
SESSIONS_FILE = os.path.join(_STATE_DIR, "sessions.json")

# =========================================================
# CORS - lubatud päritolud
# =========================================================

ALLOWED_ORIGINS = [
    'https://vutt.utlib.ut.ee',
    'http://vutt.utlib.ut.ee',
    'http://localhost:5173',      # Vite dev server
    'http://localhost:3000',      # Alternatiivne dev port
    'http://127.0.0.1:5173',
    'http://127.0.0.1:3000',
]

# =========================================================
# AVALIK AADRESS (kirjades olevad lingid)
# =========================================================

# Kirjas peab olema klõpsatav täisaadress — kasutaja postkastis ei ole
# `/set-password?token=...` millegi suhtes suhteline. Trailing slash
# eemaldatakse, et `f"{PUBLIC_BASE_URL}{invite_url}"` ei annaks kahekordset
# kaldkriipsu.
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", "https://vutt.utlib.ut.ee").rstrip("/")

# =========================================================
# KIRJADE SAATMINE (SMTP)
# =========================================================

# Saatmine käib hosti postfixi kaudu, mis releeb `mailhost.ut.ee`-le (ADR 0034).
# Autentimist EI OLE — relee usaldab IP-d, seega siin ei ole ühtki saladust.
#
# Tühi `SMTP_HOST` või `MAIL_FROM` = saatmine välja lülitatud. See on KEHTIV
# seisund (arendus, testid), mitte viga: admini ekraanile jääb kopeeritav link.
# Vaikeväärtust „localhost" siin ei ole — see prooviks arenduses igal kutsel
# ühendust ja peidaks tootmises seadistamata jäänud hosti vea müra sisse.
SMTP_HOST = env("SMTP_HOST", "")
SMTP_PORT = int(env("SMTP_PORT", "25"))
# Postfix võtab kirja järjekorda kohe (relee poole liigub see ise, hiljem),
# seega on see lühike ega tohi olla pikk: HTTP-päring ootab selle taga.
SMTP_TIMEOUT = int(env("SMTP_TIMEOUT", "10"))

# Peab olema @ut.ee — ülikooli relee lubab ainult seda domeeni ja ainult siis
# joondub SPF/DMARC. `vutt-abi@ut.ee` suunab elavasse postkasti, et bounce'id
# oleksid nähtavad; suunamiseta no-reply neelaks need vaikselt.
MAIL_FROM = env("MAIL_FROM", "")
MAIL_FROM_NAME = env("MAIL_FROM_NAME", "VUTT")


def mail_enabled() -> bool:
    """Kas kirju saab saata. Loeb globaale KUTSE HETKEL (testid patch'ivad neid)."""
    return bool(SMTP_HOST and MAIL_FROM)


# =========================================================
# RATE LIMITING
# =========================================================

# (max_requests, window_seconds)
RATE_LIMITS = {
    '/login': (5, 60),              # 5 katset minutis
    '/register': (6, 3600),         # 6 taotlust tunnis
    '/invite/set-password': (5, 300),  # 5 katset 5 minuti jooksul
    '/reset/validate': (10, 300),       # 10 valideerimist 5 min jooksul IP kohta
    '/invite/validate': (10, 300),      # nagu reset/validate (D11-06)
    '/reset/set-password': (5, 300),    # 5 katset 5 min jooksul (nagu invite)
    # Kasutajanime eelvaade on avalik ja vastab ka hõivatuse kohta; lagi lai,
    # sest vorm küsib seda e-posti trükkimise ajal (debounce'itud).
    '/register/username-preview': (30, 60),
    '/download': (20, 60),          # 20 allalaadimist minutis IP kohta
    # Kliendivigade raport (#133): endpoint on avalik, sest vead tabavad ka
    # välja logimata kasutajaid. Lagi on lai, sest üks katkine leht võib
    # anda mitu viga järjest (boundary + window + promise), aga mitte
    # piiramatu — muidu saab logi täis kirjutada.
    '/client-error': (20, 300),     # 20 raportit 5 min jooksul IP kohta
    # Avalikke /meta/* SEO endpointe ei piirata IP järgi: Google'i sitemap'i
    # valideerimine küsib tuhandeid URL-e lühikese aja jooksul ning serverini
    # jõuavad ülikooli pöördproksi tõttu eri kliendid sama IP-ga.
    '/prosopography/wikidata': (30, 60),  # 30 Wikidata-proksi päringut minutis IP kohta (anonüümne)
    '/prosopography/map-regions': (120, 60),  # Kaardi liigutamine võib teha mitu cache'itud päringut
    # Tõlge: võti on KASUTAJANIMI, mitte IP (pöördproksi tõttu jagaksid kõik
    # toimetajad ühte eelarvet). 60 tõlget tunnis kasutaja kohta.
    '/prosopography/translate': (60, 3600),
    '/prosopography/enrichment-proposal-submit': (30, 300),
    # Ühtne agendikood /review-l (ADR 0058, 2026-10-20): võti on kasutajanimi.
    '/agent-handoff': (30, 3600),
    '/works/parts-proposals-submit': (30, 300),
    # Agendi eksemplari-ettepanekud (#703): submit on autentimata (kood on õigus).
    '/works/exemplar-proposals-submit': (30, 300),
    # Agendi lehe teksti ettepanekud (#641): source/submit on autentimata (kood on õigus).
    '/works/text-proposals-submit': (30, 300),
    '/works/text-proposals-source': (120, 300),
}

# =========================================================
# UPLOAD (admin teose lisamine PDF/piltidest OCR kaudu)
# =========================================================

UPLOAD_ENABLED = os.getenv("UPLOAD_ENABLED", "false").lower() == "true"

OCR_SERVER_HOST = os.getenv("OCR_SERVER_HOST", "172.17.120.11")
OCR_SERVER_USER = os.getenv("OCR_SERVER_USER", "mf")
# Juurkaust OCR serveris — AUTO-OCR/ ja VIGASED/ on selle alamkaustad
OCR_SERVER_PATH = os.getenv("OCR_SERVER_PATH", "/home/mf/Dokumendid/LLM")

# =========================================================
# GEMINI (teine OCR-pakkuja, superadmin-only)
# =========================================================
# Puuduv võti = funktsioon välja lülitatud. See on KEHTIV seisund, mitte viga —
# `check_production_secrets()` seda ei nõua.
# `temperature`/`top_p`/`top_k` jaoks nime EI OLE: Gemini 3.x-il on need deprecated
# ja asendaja on `thinking_level`.
GEMINI_API_KEY = env("GEMINI_API_KEY", "")
GEMINI_OCR_MODEL = env("GEMINI_OCR_MODEL", "gemini-3.8-flash")
GEMINI_THINKING_LEVEL = env("GEMINI_THINKING_LEVEL", "low")
# Lagi kehtib TÖÖDE ÜLESELT — üks töö on järjestikune (vt spekk). Piir on VUTT-i
# poole ettevaatus, MITTE Google'i rate limit (konto on Tier 2, 1000–1500 RPM).
GEMINI_MAX_INFLIGHT_REQUESTS = int(env("GEMINI_MAX_INFLIGHT_REQUESTS", "4"))
GEMINI_MAX_RETRIES = int(env("GEMINI_MAX_RETRIES", "3"))
GEMINI_REQUEST_TIMEOUT = int(env("GEMINI_REQUEST_TIMEOUT", "120"))
# Pealkirja tõlge (ADA lookup) on mugavus, mille järel kasutaja ootab vastust —
# OCR-i 120 s on liiga pikk. Frontendi `ADA_LOOKUP_TIMEOUT_MS` peab olema suurem
# kui ADA päringud + see (2026-11-25: esimene tõlge 19,8 s, järgmised ~2 s).
GEMINI_TITLE_TIMEOUT = int(env("GEMINI_TITLE_TIMEOUT", "15"))
# Hinnanguline SERIALISEERITUD päringu suurus, mitte pildibaitide summa:
# API 20 MB lagi katab kogu request'i.
GEMINI_MAX_REQUEST_BYTES = int(env("GEMINI_MAX_REQUEST_BYTES", str(15 * 1024 * 1024)))
GEMINI_MAX_PROMPT_BYTES = int(env("GEMINI_MAX_PROMPT_BYTES", "8192"))
GEMINI_MAX_FEW_SHOT = int(env("GEMINI_MAX_FEW_SHOT", "3"))

# Rea järgimine (#897): Gemini joondab transkriptsiooniread lehe pildil kastidega.
# Mõtlemistase "medium": mõõdetud 2026-12-04 partii 1 15 lehel Interactions API kaudu —
# low 13/15 täielikku lehte (mõtlemistokeneid 0), medium 15/15 (mõtlemine ~pooltel
# lehtedel, keskmiselt ~660 tokenit lehe kohta).
GEMINI_ALIGN_THINKING_LEVEL = env("GEMINI_ALIGN_THINKING_LEVEL", "medium")
# Joondus jagab semafori OCR-iga; üks pesa jäetakse OCR-ile.
GEMINI_ALIGN_PARALLEL = int(env("GEMINI_ALIGN_PARALLEL",
                                str(max(1, GEMINI_MAX_INFLIGHT_REQUESTS - 1))))
# Hinnang USD / 1M tokenit (kulu näitamiseks): Google'i standardhind
# gemini-3.8-flash-ile alates 2027-01-01 (sissejuhatav 0.75/3.75 kuni 2026-12-31;
# partii 1: 8.12 $ / 1011 lehte klappis sissejuhatava hinnaga).
# Allikas ai.google.dev/pricing, kontrollitud 2026-12-04.
GEMINI_PRICE_INPUT_PER_M = float(env("GEMINI_PRICE_INPUT_PER_M", "1.5"))
GEMINI_PRICE_OUTPUT_PER_M = float(env("GEMINI_PRICE_OUTPUT_PER_M", "7.5"))
# Kasutajale näidatakse eurosid: Google'i hinnakiri on USD-s, arve tuleb EUR-is.
# Ligikaudne kurss — hinnang on niikuinii ligikaudne; muuda env-iga, kui kurss nihkub.
GEMINI_EUR_PER_USD = float(env("GEMINI_EUR_PER_USD", "0.86"))
# Minimaalne roll rea järgimise käivitamiseks
LINE_FOLLOW_MIN_ROLE = "admin"

# Tõlkemudel omas env-nimes (ADR 0021: üks nimi ühe seade kohta). Võti, timeout
# ja korduste arv jagatakse OCR-poolega — need on pakkuja, mitte kasutuskoha seaded.
GEMINI_TRANSLATE_MODEL = env("GEMINI_TRANSLATE_MODEL", "gemini-3.8-flash")


def gemini_enabled() -> bool:
    """Kas Gemini-tee on kasutatav? Ainus tingimus on seatud võti."""
    return bool(GEMINI_API_KEY)

# Uploads staging kaust VUTT juurkataloogis (väljaspool data/)
UPLOADS_DIR = os.path.join(_PROJECT_ROOT, "uploads")

# =========================================================
# MEILISEARCH
# =========================================================

# Vaikimisi väärtused (arenduseks)
_DEFAULT_MEILI_URL = "http://127.0.0.1:7700"

INDEX_NAME = "teosed"


MEILI_URL = env("MEILI_URL", _DEFAULT_MEILI_URL)
MEILI_KEY = env("MEILI_MASTER_KEY")
MEILI_SEARCH_KEY = env("MEILI_SEARCH_KEY")
MEILI_SEARCH_KEY_UID = env("MEILI_SEARCH_KEY_UID")

# Pildi-HMAC allkirjastamise saladus (image_server + main.py jagavad sama saladust)
IMAGE_TOKEN_SECRET = env("IMAGE_TOKEN_SECRET", "dev-image-secret-change-in-production")

print(f"Meilisearch: URL={MEILI_URL}, master-võti={'määratud' if MEILI_KEY else 'puudu'}")


# =========================================================
# TOOTMISE SALADUSTE KONTROLL (Leid 1)
# =========================================================

# Teadaolevad arendusvaikeväärtused — tootmises ei tohi nendega käivituda.
# Vt docker-compose.yml: MEILI_MASTER_KEY ja IMAGE_TOKEN_SECRET fallbackid.
_KNOWN_DEFAULT_SECRETS = {
    "vutt_master_key",
    "dev-image-secret-change-in-production",
}


def check_production_secrets(exit_on_fail=True):
    """Tootmises (VUTT_ENV=production) keeldu käivitumast teadaolevate arendussaladustega.

    Kontrollib backend-i kontrolli all olevaid saladusi (Meilisearch master key, pildi-HMAC).

    Tagastab probleemide nimekirja. exit_on_fail=True korral kutsub sys.exit, kui leidub.
    """
    if os.getenv("VUTT_ENV", "dev").lower() != "production":
        return []

    problems = []
    checks = [("IMAGE_TOKEN_SECRET", IMAGE_TOKEN_SECRET)]
    # Pildiserver (VUTT_SERVICE=images) ei kasuta Meilisearchi: peavõti on sealt
    # teadlikult eemaldatud (S27-05), et pildiserveri kompromiteerimine ei annaks
    # otsinguindeksile täisõigust.
    if os.getenv("VUTT_SERVICE", "backend").lower() != "images":
        checks.insert(0, ("MEILI_MASTER_KEY", MEILI_KEY))
    for name, val in checks:
        if not val:
            problems.append(f"  - {name}: puudub")
        elif val in _KNOWN_DEFAULT_SECRETS:
            problems.append(f"  - {name}: kasutab teadaolevat arendusvaikeväärtust")

    if problems and exit_on_fail:
        sys.exit(
            "FATAL: tootmises (VUTT_ENV=production) ei tohi käivituda arendussaladustega:\n"
            + "\n".join(problems)
            + "\nSea õiged saladused keskkonnamuutujatega ja käivita uuesti."
        )
    return problems


# Käivita kontroll kohe mooduli importimisel (enne serveri starti)
check_production_secrets()


def check_render_concurrency():
    """Hoiatab, kui veebiprotsesse on rohkem kui üks.

    `prepress.RENDER_SEMAPHORE(1)` piirab rasterdust ÜHE protsessi sees. Pärast
    ADR 0028 läbivad KÕIK upload'id rasterduse (varem ainult poolitatavad),
    seega mitu workerit tähendaks mitut samaaegset 300 DPI renderdust ilma
    ühegi piiranguta. Tagastab hoiatuse teksti või None.
    """
    for nimi in ("WEB_CONCURRENCY", "UVICORN_WORKERS", "GUNICORN_WORKERS"):
        try:
            workereid = int(os.getenv(nimi, "1") or "1")
        except ValueError:
            continue
        if workereid > 1:
            return (
                "{}={}: RENDER_SEMAPHORE(1) on protsessi-lokaalne. Enne mitme "
                "workeri kasutamist tuleb see asendada protsessideülese lukuga "
                "(ADR 0028), muidu renderdab masin korraga {} 300 DPI PDF-i."
            ).format(nimi, workereid, workereid)
    return None


# ADR 0077 üleminek: kuni trükimudeli vahetuseni kandis OCR-väljund (LOSSi trükimudel,
# Gemini trükijuhis) suhtelist <cs>-i ja teisendati importimisel <f>-iks
# (script_transition). Alates print-base-r64-mi-vl-20261102 (LOSS) ja <f>-ga Gemini
# juhisest on väljund absoluutne <f> → teisendus väljas. Uuesti True ainult koos
# vana mudeli + vana juhise tagasipööramisega (LOSS scripts/truki_v3_tootmisse.sh TAGASI).
OCR_OUTPUT_RELATIVE_CS = False
