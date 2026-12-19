"""
Git versioonihalduse operatsioonid.
"""
import copy
import os
import json
import re
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from git import Repo, Actor
from git.exc import InvalidGitRepositoryError, GitCommandError
from .config import BASE_DIR, get_logger
from .config_commit_report import note_config_commit_failed
from .keyed_locks import KeyedLocks
from .utils import atomic_write_json, atomic_write_text, sanitize_id

logger = get_logger(__name__)


def _parse_person_name_from_message(message: str) -> str:
    """Parsib isiku nime commit-sõnumist.
    'Prosopo muudatus: Hans Ludenius [vutt:Pabc]' → 'Hans Ludenius'
    'Prosopo liitmine: A → B' → 'A → B'
    """
    m = re.search(r':\s*(.+?)(?:\s*\[vutt:P[^\]]+\])?$', message.strip())
    return m.group(1).strip() if m else message.strip()


# Git repo globaalne muutuja (initsialiseeritakse esimesel kasutamisel)
_git_repo = None

# Git commit ebaõnnestumiste jälgimine (viimased 100)
_git_failures = deque(maxlen=100)
_git_failures_lock = threading.Lock()

# Gitil on kogu repo kohta üks index.lock. Kuuma salvestustee write+add+commit
# peab olema protsessi sees järjestatud, et samaaegsed salvestused ei saaks
# teineteise sisu vale autori commiti sisse stage'ida.
# KÕIK /data indeksit puudutavad kirjutajad (ka GitPythoni `repo.index`,
# `git add/rm/checkout`) võtavad selle luku: muidu kukub teine kirjutaja
# `index.lock: File exists` peale — upload'i import katkestas nii 2026-10-12
# 34. poolituse keset pakki (sy2y27).
class GitIndexSyncError(RuntimeError):
    """Ootel indeksi sünk ebaõnnestus — git-kirjutus keeldub (ADR 0089)."""


def _pending_file() -> str:
    from .config import STATE_DIR
    return os.path.join(STATE_DIR, "git_index_sync_pending.json")


# Testid patchivad; None = arvuta STATE_DIR-ist.
_PENDING_FILE = None


def _pending_path() -> str:
    return _PENDING_FILE or _pending_file()


def pending_index_syncs() -> list:
    try:
        with open(_pending_path(), encoding="utf-8") as f:
            data = json.load(f)
        return [s for s in data if isinstance(s, str)] if isinstance(data, list) else []
    except (FileNotFoundError, ValueError):
        return []


def _write_pending(slugs: list) -> None:
    from .utils import atomic_write_json
    path = _pending_path()
    if slugs:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        atomic_write_json(path, sorted(set(slugs)))
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def mark_index_sync_pending(slug: str) -> None:
    """Lehestiku asendus (ADR 0089): ühise indeksi teose kaust tuleb HEAD-iga sünkroonida.
    Märgitakse ENNE `update-ref`-i; kuni märge on, proovib iga git-kirjutus sünki ja keeldub,
    kui see ei õnnestu — vananenud indeksit ei tohi keegi commitida (tagasipööramine)."""
    _write_pending(pending_index_syncs() + [slug])


def clear_index_sync_pending(slug: str) -> None:
    _write_pending([s for s in pending_index_syncs() if s != slug])


def run_pending_index_syncs() -> None:
    """Ootel sünkid: `git reset -q HEAD -- slug` (ainult indeks). Viskab `GitIndexSyncError`."""
    slugs = pending_index_syncs()
    if not slugs:
        return
    repo = get_or_init_repo()
    for slug in slugs:
        try:
            repo.git.reset("-q", "HEAD", "--", slug)
        except Exception as e:
            raise GitIndexSyncError(f"Git-indeksi sünk ebaõnnestus ({slug}): {e}") from e
        clear_index_sync_pending(slug)


class _GitWriteLock:
    """Protsessi git-kirjutuste lukk (taassisenetav). Välimisel võtmisel tehakse esmalt
    ootel indeksi sünkid (ADR 0089): ebaõnnestumisel lukk vabaneb ja kirjutus keeldub."""

    def __init__(self):
        self._lock = threading.RLock()
        self._local = threading.local()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if not self._lock.acquire(blocking, timeout):
            return False
        depth = getattr(self._local, "depth", 0)
        self._local.depth = depth + 1
        if depth == 0 and os.path.exists(_pending_path()):
            try:
                run_pending_index_syncs()
            except Exception:
                self.release()
                raise
        return True

    def release(self) -> None:
        self._local.depth = getattr(self._local, "depth", 1) - 1
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


_git_write_lock = _GitWriteLock()
git_write_lock = _git_write_lock

# Cache teose ID-de jaoks (kausta nimi -> (work_id, slug))
_work_ids_cache = {}

# Cache teose info jaoks (kausta nimi -> {work_id, slug, title, year, author})
_work_info_cache = {}
_repo_init_lock = threading.Lock()

# Kasutajate viimane muudatus (#318). Kaart on kõigile adminidele SAMA, seega
# globaalne TTL-vahemälu; kasutajapõhist vastust siin ei hoita.
ACTIVITY_TTL_SECONDS = 300
_activity_cache = None       # autor -> ISO-aeg
_activity_cache_at = None
_activity_lock = threading.Lock()


def _decode_git_path(fp: str) -> str:
    """Dekodeerib git-i tsiteeritud tee.

    Git tsiteerib non-ASCII tähemärke sisaldavad teed jutumärkidega ja kodeerib
    need oktal-escape'idena (nt å → \\303\\245). Ilma dekodeerimiseta lõpeb
    fname jutumärgiga ja .txt/.json kontrollid ebaõnnestuvad.
    """
    if not (fp.startswith('"') and fp.endswith('"')):
        return fp
    raw = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), fp[1:-1])
    try:
        return raw.encode('latin-1').decode('utf-8')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return raw


def get_work_ids_from_folder(folder_name):
    """
    Leiab teose ID-d kausta nime järgi.

    Tagastab: (work_id, slug)
    - work_id: nanoid _metadata.json `id` väljast
    - slug: _metadata.json `slug` väljast

    Kasutab cache'i, et vältida korduvaid faililugemisi.
    """
    if folder_name in _work_ids_cache:
        return _work_ids_cache[folder_name]

    metadata_path = os.path.join(BASE_DIR, folder_name, '_metadata.json')
    work_id = None
    slug = None

    if os.path.exists(metadata_path):
        try:
            with open(metadata_path, 'r', encoding='utf-8') as f:
                meta = json.load(f)
                work_id = meta.get('id')
                slug = meta.get('slug')
        except (json.JSONDecodeError, IOError):
            pass

    # Fallback slug: sanitize kausta nimi (uute kaustade jaoks)
    if not slug:
        slug = sanitize_id(folder_name)

    _work_ids_cache[folder_name] = (work_id, slug)
    return work_id, slug


def get_work_info_from_folder(folder_name):
    """
    Tagastab teose põhiinfo kausta nime järgi.

    Tagastab dict:
    - work_id: nanoid
    - slug: human-readable ID
    - title: pealkiri
    - year: aasta
    - author: autor (praeses või auctor)
    - collections: teose kollektsioonide ID-d

    Kasutab cache'i.
    """
    if folder_name in _work_info_cache:
        return _work_info_cache[folder_name]

    metadata_path = os.path.join(BASE_DIR, folder_name, '_metadata.json')
    info = {
        'work_id': None,
        'slug': sanitize_id(folder_name),
        'title': None,
        'year': None,
        'author': None,
        'collections': []
    }

    if os.path.exists(metadata_path):
        try:
            with open(metadata_path, 'r', encoding='utf-8') as f:
                meta = json.load(f)
                info['work_id'] = meta.get('id')
                info['slug'] = meta.get('slug') or info['slug']
                info['title'] = meta.get('title')
                info['year'] = meta.get('year')
                info['collections'] = meta.get('collections') or []

                # Autor creators massiivist
                creators = meta.get('creators', [])
                if creators:
                    praeses = next((c for c in creators if c.get('role') == 'praeses'), None)
                    auctor = next((c for c in creators if c.get('role') == 'auctor'), None)
                    if auctor:
                        info['author'] = auctor.get('name')
                    elif praeses:
                        info['author'] = praeses.get('name')
                    elif creators:
                        info['author'] = creators[0].get('name')
        except (json.JSONDecodeError, IOError):
            pass

    _work_info_cache[folder_name] = info
    return info


def _invalidate_work_info(relative_paths):
    """Unustab teose info cache'i, kui `_metadata.json` muutus.

    Cache kannab nüüd ka `collections`-i (Review kollektsioonifilter), seega
    aegunud kirje ei näitaks enam ainult vana pealkirja, vaid paigutaks teose
    muudatuste vaates valesse kollektsiooni.
    """
    for rel in relative_paths:
        parts = rel.replace(os.sep, '/').split('/')
        if len(parts) >= 2 and parts[-1] == '_metadata.json':
            _work_info_cache.pop(parts[0], None)


# Cache piltide nimekirja jaoks (kausta nimi -> sorteeritud piltide nimekiri)
_images_cache = {}


def _build_images_list(folder_path):
    """Lehejärjekord — sama reegel mis indekseerijal (`meili_doc.enumerate_page_images`, N19-07)."""
    # Laisk import: meili_doc → work_exemplars → … võib git_ops-i tagasi importida.
    from .meili_doc import enumerate_page_images
    return enumerate_page_images(folder_path)


def get_page_number_from_txt(folder_name, txt_filename):
    """
    Leiab lehekülje numbri txt-faili järgi.

    Kasutab sequence-põhist sortimist (sama mis meilisearch_ops), et numbrid
    klapsaksid Workspace URL-iga.

    Args:
        folder_name: Kausta nimi (nt "1632-1")
        txt_filename: Tekstifaili nimi (nt "lk_003.txt")

    Returns:
        int: Lehekülje number (1-indekseeritud) või 1 kui ei leia
    """
    if folder_name not in _images_cache:
        folder_path = os.path.join(BASE_DIR, folder_name)
        if os.path.exists(folder_path):
            _images_cache[folder_name] = _build_images_list(folder_path)
        else:
            _images_cache[folder_name] = []

    images = _images_cache[folder_name]
    if not images:
        return 1

    # Leia vastav pilt (sama base name)
    txt_base = txt_filename.rsplit('.', 1)[0]  # "lk_003.txt" -> "lk_003"

    for i, img in enumerate(images):
        img_base = img.rsplit('.', 1)[0]  # "lk_003.jpg" -> "lk_003"
        if img_base == txt_base:
            return i + 1  # 1-indekseeritud

    # Fallback: proovi number failinimest
    numbers = re.findall(r'\d+', txt_base)
    if numbers:
        return int(numbers[-1])

    return 1


def get_or_init_repo():
    """
    Tagastab Git repo objekti andmekausta jaoks.
    Initsialiseerib repo, kui see puudub.
    """
    global _git_repo

    if _git_repo is not None:
        return _git_repo

    with _repo_init_lock:
        if _git_repo is not None:
            return _git_repo
        return _init_repo_locked()


# Eksemplari pildid (ADR 0079): lähtefailid, impordi staging ja pisipildid gitist
# väljas. Serveri olemasolev `data/.gitignore` uuendatakse käsitsi enne deploy'd.
DATA_GITIGNORE_EXTRA: tuple[str, ...] = (
    "_imports/", "_thumbs/", "*.pdf", "*.tif", "*.tiff", "*.orig.*", "*.part", "*.tmp*",
)


def _init_repo_locked():
    global _git_repo
    try:
        _git_repo = Repo(BASE_DIR)
        logger.info(f"Git repo leitud: {BASE_DIR}")
    except InvalidGitRepositoryError:
        _git_repo = Repo.init(BASE_DIR)
        logger.info(f"Git repo initsialiseeritud: {BASE_DIR}")

        # Loome .gitignore, et ignoreerida pilte ja muid suuri faile
        gitignore_path = os.path.join(BASE_DIR, '.gitignore')
        if not os.path.exists(gitignore_path):
            with open(gitignore_path, 'w') as f:
                f.write("# VUTT Git versioonihaldus\n")
                f.write("# Jälgime .txt ja .json faile, ignoreerime pilte\n")
                f.write("*.jpg\n")
                f.write("*.jpeg\n")
                f.write("*.png\n")
                f.write("*.backup.*\n")  # Vanad backup failid
                for rida in DATA_GITIGNORE_EXTRA:
                    f.write(rida + "\n")
            logger.info("Loodud .gitignore")

    return _git_repo


def ensure_data_gitignore() -> bool:
    """Serveri stardil: olemasoleva repo `.gitignore` saab puuduvad `DATA_GITIGNORE_EXTRA`
    read (ADR 0079) ja commit'i. Ilma nendeta commit'iks `replace_work_content`-i
    `git add <kaust>` pooleli impordi staging'u (PDF-id, TIFF-id) ajalukku tagasivõtmatult.
    Tagastab, kas faili muudeti."""
    get_or_init_repo()
    path = os.path.join(BASE_DIR, '.gitignore')
    try:
        with open(path, 'r', encoding='utf-8') as f:
            current = f.read()
    except FileNotFoundError:
        current = ""
    have = {line.strip() for line in current.splitlines()}
    missing = [r for r in DATA_GITIGNORE_EXTRA if r not in have]
    if not missing:
        return False
    content = current + ("" if not current or current.endswith("\n") else "\n")
    content += "# Eksemplari pildid (ADR 0079)\n" + "".join(r + "\n" for r in missing)
    res = save_with_git(path, content, "Automaatne", message="data/.gitignore: eksemplari piltide read (ADR 0079)")
    if isinstance(res, dict) and res.get("success") is False:
        logger.error("data/.gitignore uuendus kirjutati, aga commit ebaõnnestus: %s", res.get("error"))
    else:
        logger.info("data/.gitignore: lisatud %s", ", ".join(missing))
    return True


def _record_git_failure(filepath, username, error):
    """Salvestab git commit ebaõnnestumise info."""
    with _git_failures_lock:
        _git_failures.append({
            "timestamp": datetime.now().isoformat(),
            "filepath": filepath,
            "username": username,
            "error": str(error)
        })


def get_git_failures():
    """Tagastab viimased git commit ebaõnnestumised."""
    with _git_failures_lock:
        return list(_git_failures)


def clear_git_failures():
    """Tühjendab ebaõnnestumiste nimekirja."""
    with _git_failures_lock:
        _git_failures.clear()


GIT_COMMIT_GRAPH_INTERVAL = int(os.getenv("GIT_COMMIT_GRAPH_INTERVAL", "300"))


def update_git_commit_graph():
    """Uuendab failiajaloo Bloom-filtritega commit-graph'i.

    ``--changed-paths`` kiirendab ``git log -- <fail>`` päringuid suures data-repos
    kümneid kordi. Split-režiim lisab tavaliselt ainult vahepealsed commitid ega
    kirjuta iga kord kogu graafi uuesti.
    """
    repo = get_or_init_repo()
    started = time.monotonic()
    try:
        repo.git.commit_graph("write", "--reachable", "--changed-paths", "--split")
        elapsed = time.monotonic() - started
        logger.info(f"Git commit-graph uuendatud: {elapsed:.2f}s")
        return True
    except Exception as e:
        logger.warning(f"Git commit-graph uuendamine ebaõnnestus: {e}")
        return False


def _git_commit_graph_loop():
    while True:
        update_git_commit_graph()
        time.sleep(GIT_COMMIT_GRAPH_INTERVAL)


def start_git_commit_graph_loop():
    """Hoiab failipõhise Git-ajaloo indeksi taustal värskena."""
    threading.Thread(
        target=_git_commit_graph_loop,
        daemon=True,
        name="git-commit-graph",
    ).start()


def warm_git_index():
    """Soojendab git-indeksi ja töökataloogi cache'i käivitusel.

    Esimene commit pärast serveri taaskäivitust maksis tootmises 14,7 s:
    `git add`/`git commit --only` värskendavad 60 000+ kirjega indeksit ja
    pärast buuti tuleb iga kirje kettalt stat'ida. Klient katkestas 10 s pealt
    ja teatas ebaõnnestumisest, kuigi töökollektsioon loodi ära (#318).

    `run_git_fsck` seda ei kata: fsck loeb objektibaasi, mitte töökataloogi.

    `GIT_OPTIONAL_LOCKS=0` on siin oluline: soojendus EI TOHI võtta
    `index.lock`-i, sest `save_with_git` kordab luku konflikti ainult 3×
    (0,15 s sammuga) ja samal ajal saabuv päris salvestus kukuks. Ilma lukuta
    jääb indeksi värskendus kettale kirjutamata, aga soojendus töötab ikka —
    kasu tuleb OS-i dentry/inode cache'ist, mitte git-i indeksifailist.
    """
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    algus = time.time()
    try:
        subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=BASE_DIR,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )
        logger.info("Git-indeks soojendatud: %.2fs", time.time() - algus)
    except Exception as e:
        # Jõudlusabi, mitte kirjutustee: tõrge ei tohi käivitust ega ühtki
        # salvestust mõjutada.
        logger.warning("Git-indeksi soojendus ebaõnnestus (%.2fs): %s",
                       time.time() - algus, e)


def run_git_fsck():
    """
    Käivitab 'git fsck' repo terviklikkuse kontrolliks.

    Returns:
        dict: {"ok": bool, "output": str, "errors": str}
    """
    repo = get_or_init_repo()
    try:
        result = subprocess.run(
            ["git", "fsck", "--full"],
            cwd=repo.working_dir,
            capture_output=True,
            text=True,
            timeout=300  # 5 min max
        )
        ok = result.returncode == 0
        if not ok:
            logger.error(f"Git fsck leidis vigu: {result.stderr}")
        else:
            logger.info("Git fsck: repo terviklikkus OK")
        return {
            "ok": ok,
            "output": result.stdout,
            "errors": result.stderr
        }
    except subprocess.TimeoutExpired:
        logger.error("Git fsck aegus (>5 min)")
        return {"ok": False, "output": "", "errors": "Aegunud (timeout 5 min)"}
    except Exception as e:
        logger.error(f"Git fsck viga: {e}")
        return {"ok": False, "output": "", "errors": str(e)}


def _read_snapshot(paths):
    """Failide algne toorsisu (baidid); puuduv fail = None."""
    snapshot = {}
    for path in paths:
        try:
            with open(path, "rb") as f:
                snapshot[path] = f.read()
        except FileNotFoundError:
            snapshot[path] = None
    return snapshot


def _restore_files(snapshot):
    """Kirjutab failid hetktõmmisest baithaaval tagasi (puuduv = kustuta). Viskab vea korral."""
    for path, data in snapshot.items():
        if data is None:
            if os.path.exists(path):
                os.remove(path)
            continue
        tmp_path = f"{path}.rollback.tmp"
        with open(tmp_path, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)


def _restore_snapshot(snapshot, relative_paths, git_env):
    """Taastab failid baithaaval ja eemaldab need indeksist. Tagastab, kas õnnestus.

    Kutsuja hoiab `_git_write_lock`-i: indeks ei tohi staged olekus jääda ühelegi
    teisele kirjutajale, kes commitib kogu indeksi (`repo.index.commit`).
    """
    try:
        _restore_files(snapshot)
        tracked = [rel for rel, path in zip(relative_paths, snapshot) if snapshot[path] is not None]
        if tracked:
            subprocess.run(["git", "reset", "-q", "--", *tracked], cwd=BASE_DIR, env=git_env,
                           check=True, capture_output=True, text=True)
        untracked = [rel for rel, path in zip(relative_paths, snapshot) if snapshot[path] is None]
        if untracked:
            # Uus fail: `git reset` ei tunne teed HEAD-is — eemaldame ainult indeksist.
            subprocess.run(["git", "rm", "-q", "--cached", "--ignore-unmatch", "--", *untracked],
                           cwd=BASE_DIR, env=git_env, check=True, capture_output=True, text=True)
        return True
    except Exception as e:
        logger.error(f"Git tagasipööramine EBAÕNNESTUS: {relative_paths}: {e}")
        try:
            from .client_errors import record_server_error
            record_server_error("server:thread", e)
        except Exception:
            pass
        return False


def save_with_git(filepath, content, username, message=None, additional_files=None, *,
                  rollback_on_error=False):
    """Salvestab failid ja teeb path-skoobitud native Git CLI commiti.

    GitPythoni ``repo.index.commit`` kirjutas suure repo indeksi puhtas Pythonis
    läbi ja võttis /data repos ~1,8 s. Native git teeb sama töö ~0,15 s-ga.
    Kogu write+stage+commit tsükkel on lukus, et samaaegsed salvestused ei saaks
    teineteise faili vale autori commiti sisse stage'ida.

    `rollback_on_error=True` (ADR 0075): kirjutus-, add- või commiti vea korral
    kirjutatakse failid baithaaval algseisu ja eemaldatakse indeksist samas
    lukus; tulemus kannab `rolled_back`-i. Vaikimisi jääb fail kettale (#418).
    """
    get_or_init_repo()  # Initsialiseerib/valideerib repo nagu varem.
    relative_path = os.path.relpath(filepath, BASE_DIR)
    extra = additional_files or []
    files_to_add = [relative_path] + [os.path.relpath(path, BASE_DIR) for path, _ in extra]
    _invalidate_work_info(files_to_add)
    git_env = os.environ.copy()
    git_env.update({
        "GIT_AUTHOR_NAME": username,
        "GIT_AUTHOR_EMAIL": f"{username}@vutt.local",
        "GIT_COMMITTER_NAME": username,
        "GIT_COMMITTER_EMAIL": f"{username}@vutt.local",
    })

    with _git_write_lock:
        # HEAD-puu kontroll vastab otse küsimusele, kas fail on juba jälgitud.
        exists_result = subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{relative_path}"],
            cwd=BASE_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        is_first_commit = exists_result.returncode != 0

        if not message:
            message = (
                f"Originaal OCR: {relative_path}"
                if is_first_commit else f"Muuda: {relative_path}"
            )

        # Hetktõmmis ka ilma `rollback_on_error`-ita, kui faile on mitu (D11-09, #921):
        # tekst + JSON on paar ja pooleldi kirjutatud paar (uus tekst, vanad
        # annotatsioonid) ei tohi kettale jääda. Git-tõrke korral jäävad failid alles
        # nagu varem — see eristus on `rollback_on_error`-i tähendus.
        snapshot = (_read_snapshot([filepath] + [path for path, _ in extra])
                    if rollback_on_error or extra else None)

        def _rolled_back(error_text):
            ok = _restore_snapshot(snapshot, files_to_add, git_env)
            return {"success": False, "error": error_text, "rolled_back": ok}

        # Kirjutamine peab olema sama luku sees kui stage'imine: muidu võiks
        # teine lõim faili kahe sammu vahel üle kirjutada.
        try:
            atomic_write_text(filepath, content)
            for add_filepath, add_content in extra:
                atomic_write_text(add_filepath, add_content)
        except Exception as e:
            if not rollback_on_error:
                if snapshot is not None:
                    try:
                        _restore_files(snapshot)
                        logger.error(f"Failipaari kirjutus EBAÕNNESTUS, eelmine paar taastatud: {relative_path}: {e}")
                    except Exception as restore_error:
                        logger.critical(f"Failipaari taastamine EBAÕNNESTUS: {relative_path}: {restore_error}")
                raise
            logger.error(f"Faili kirjutus EBAÕNNESTUS, pööran tagasi: {relative_path}: {e}")
            return _rolled_back(str(e))

        max_retries = 3
        for attempt in range(max_retries):
            try:
                subprocess.run(
                    ["git", "add", "--", *files_to_add],
                    cwd=BASE_DIR,
                    env=git_env,
                    check=True,
                    capture_output=True,
                    text=True,
                )

                # Muutusteta Ctrl+S ei tekita tühja commiti.
                changed = subprocess.run(
                    ["git", "diff", "--cached", "--quiet", "--", *files_to_add],
                    cwd=BASE_DIR,
                    env=git_env,
                ).returncode
                if changed == 0:
                    head = subprocess.run(
                        ["git", "rev-parse", "HEAD"],
                        cwd=BASE_DIR,
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout.strip()
                    logger.info(f"Git commit vahele jäetud (muutusteta): {relative_path}")
                    return {
                        "success": True,
                        "commit_hash": head,
                        "is_first_commit": is_first_commit,
                        "is_noop": True,
                    }
                if changed != 1:
                    raise RuntimeError(f"git diff --cached ebaõnnestus (exit {changed})")

                # --only jätab kõik varasemad mitteseotud staged failid indeksisse.
                subprocess.run(
                    [
                        "git", "commit", "--only", "--no-verify", "--no-gpg-sign",
                        "-m", message, "--", *files_to_add,
                    ],
                    cwd=BASE_DIR,
                    env=git_env,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                commit_hash = subprocess.run(
                    ["git", "rev-parse", "HEAD"],
                    cwd=BASE_DIR,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip()
                logger.info(f"Git commit: {commit_hash[:8]} - {message} (autor: {username})")
                return {
                    "success": True,
                    "commit_hash": commit_hash,
                    "is_first_commit": is_first_commit,
                }
            except (subprocess.CalledProcessError, RuntimeError) as e:
                stderr = getattr(e, "stderr", "") or ""
                error_text = f"{e}: {stderr.strip()}".strip()
                if attempt < max_retries - 1 and "index.lock" in error_text:
                    logger.warning(
                        f"Git index lukus, proovin uuesti ({attempt + 1}/{max_retries}): {relative_path}"
                    )
                    time.sleep(0.15 * (attempt + 1))
                    continue
                logger.error(
                    f"Git commit EBAÕNNESTUS: {relative_path} (kasutaja: {username}): {error_text}"
                )
                _record_git_failure(relative_path, username, e)
                if rollback_on_error:
                    return _rolled_back(error_text)
                return {"success": False, "error": error_text}


def uncommitted_paths(filepaths):
    """Tagastab need failid, mille kettal olev sisu erineb HEAD-ist (või on jälgimata).

    Kasutus: muutusteta salvestus kontrollib, kas varasem commit ebaõnnestus ja
    sisu jäi kettale ajaloota (#418). Ainult lugemine — ei kirjuta ega stage'i.
    Repost väljaspool olevad teed jäetakse vahele; git-viga → tühi loend + logi
    (kontroll on lisakaitse, salvestus ei tohi selle pärast kukkuda).
    """
    rel_to_abs = {}
    for path in filepaths:
        rel = os.path.relpath(path, BASE_DIR)
        if rel.startswith(".."):
            continue
        rel_to_abs[rel] = path
    if not rel_to_abs:
        return []
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--", *rel_to_abs],
            cwd=BASE_DIR, check=True, capture_output=True, text=True,
        ).stdout
    except (subprocess.CalledProcessError, OSError) as e:
        logger.warning(f"Git status ebaõnnestus ({len(rel_to_abs)} faili): {e}")
        return []
    dirty = {entry[3:] for entry in out.split("\0") if len(entry) > 3}
    return [abs_path for rel, abs_path in rel_to_abs.items() if rel in dirty]


def committed_state(filepaths):
    """{absoluutne tee: kas kettal on sama mis HEAD-is}. Erinevalt
    `uncommitted_paths`-ist on git-viga `None`, mitte „kõik commit'itud" —
    tekstiettepaneku taaste (#641) ei tohi viga commit'iks tõlgendada."""
    rel_to_abs = {}
    for path in filepaths:
        rel = os.path.relpath(path, BASE_DIR)
        if rel.startswith(".."):
            return None
        rel_to_abs[rel] = path
    if not rel_to_abs:
        return {}
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--", *rel_to_abs],
            cwd=BASE_DIR, check=True, capture_output=True, text=True,
        ).stdout
    except (subprocess.CalledProcessError, OSError) as e:
        logger.warning(f"Git status ebaõnnestus ({len(rel_to_abs)} faili): {e}")
        return None
    dirty = {entry[3:] for entry in out.split("\0") if len(entry) > 3}
    return {abs_path: rel not in dirty for rel, abs_path in rel_to_abs.items()}


def head_bytes(relative_path):
    """Faili sisu HEAD-is toorbaitidena (GitPythoni `git.show` lõikab lõpu-
    reavahetuse ära). Puudub / viga → None."""
    try:
        # `HEAD:<tee>` on puu-tee, mitte pathspec — `:(literal)` siia ei sobi.
        r = subprocess.run(["git", "show", f"HEAD:{relative_path}"],
                           cwd=BASE_DIR, capture_output=True)
    except OSError as e:
        logger.warning(f"Git show ebaõnnestus ({relative_path}): {e}")
        return None
    return r.stdout if r.returncode == 0 else None


def save_config_with_git(filepath, data, username, message=None, indent=2):
    """Kirjutab autoriteetse konfiguratsioonifaili ja commitib selle (#346).

    `data/config/` sisaldab kolme eri liiki faile. Autoriteetsed — kollektsioonid,
    arhiivid, kohad, päritolugrupid — on admini otsused ja käivad siit läbi, et
    igal muudatusel oleks autor, põhjus ja taastepunkt. Tuletatud read-modelid
    (ADR 0007) ja välised cache'id ei ole gitis ega kasuta seda teed.

    Vorming on sama mis `atomic_write_json`-il, et üleminek ei tekitaks
    tervikfaili diffi. Commiti ebaõnnestumine EI kaota muudatust: fail on
    kettale kirjutatud enne commiti ja viga läheb logisse.
    """
    content = json.dumps(data, ensure_ascii=False, indent=indent)
    try:
        return save_with_git(filepath, content, username, message=message)
    except Exception as e:
        # Commit võib kukkuda ka enne kirjutamist (repo puudub või on katki).
        # Konfiguratsioonimuudatus ei tohi sellest kaduda: kirjuta fail ja
        # jäta viga logisse. Git on siin ajalugu, mitte kirjutustee lüliti.
        logger.error(f"Konfi commit EBAÕNNESTUS, kirjutan ilma gitita: {filepath}: {e}")
        atomic_write_json(filepath, data, indent=indent)
        return {"success": False, "error": str(e)}


class ConfigUnreadable(RuntimeError):
    """Autoriteetset konfiguratsioonifaili ei saa lugeda — üle ei kirjutata."""


class ConfigChangeRejected(Exception):
    """Muudatus lükati tagasi (valideerimine luku all); midagi ei kirjutatud."""


# Faili kaupa lukk (D11-02, #917). Protsessi-lokaalne nagu teised lukud.
# Luuakse mooduli laadimisel: laisk loomine lukuta võis anda kaks registrit (D19-04).
# RLock: kohtade ja registrite varasemad lukud olid taassisenetavad.
_config_locks = KeyedLocks(factory=threading.RLock)


def _config_lock(path):
    return _config_locks.get(os.path.realpath(path))


def mutate_config(filepath, mutate, username, message, *, missing_ok=False):
    """ÜKS tee autoriteetse konfiguratsiooni muutmiseks (D11-02, #917).

    Faili lukk → VÄRSKE lugemine → `mutate(data)` muudab kohapeal → salvestus
    `save_config_with_git`-iga sama luku all. Kaks samaaegset admin-toimingut ei
    kirjuta teineteise muudatust üle (varem loeti algseis lukuta ja salvestati
    hiljem tervikuna).

    Lugemine on RANGE: loetamatu fail → `ConfigUnreadable` (tühja registri
    salvestus pühiks faili). Puuduv fail → `{}` ainult `missing_ok=True` korral.
    `mutate` võib visata (nt `ConfigChangeRejected`, `HTTPException`) — siis ei
    kirjutata midagi. Muutusteta tulemus ei kirjuta ega commiti (ADR 0012).
    `message` võib olla funktsioon `(data) -> str`.
    Tagastab `mutate` tulemuse. Commiti tõrge ei ole erind: fail jääb kettale ja
    vastus kannab päist `X-Vutt-Git-Committed: false` (`config_commit_report`, D19-01).
    Lukkude järjekord: konfi lukk → `metadata_lock` /
    kasutajate lukk → git; vastupidist ei tohi tekkida.
    """
    with _config_lock(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            if not missing_ok:
                raise ConfigUnreadable(f"{os.path.basename(filepath)} puudub")
            data = {}
        except (OSError, ValueError) as e:
            raise ConfigUnreadable(f"{os.path.basename(filepath)} loetamatu: {e}") from e
        if not isinstance(data, dict):
            raise ConfigUnreadable(f"{os.path.basename(filepath)} ei ole objekt")
        before = copy.deepcopy(data)
        result = mutate(data)
        if data == before:
            return result
        msg = message(data) if callable(message) else message
        saved = save_config_with_git(filepath, data, username, msg)
        if isinstance(saved, dict) and saved.get("success") is False:
            # Fail on kettal, ajalugu jäi vahele: klient saab päise ja näitab hoiatust (D19-01).
            note_config_commit_failed(filepath)
        return result


def get_file_git_history_window(paths, max_count=50):
    """
    Tagastab faili(de) Git ajaloo akna ja lipu, kas aknast jäi vanemaid välja.

    Loeb ühe commiti rohkem kui aken: nii eristub „ajalugu mahtus täpselt"
    olukorrast „aknast jäi vanemaid välja". Viimasel juhul ei ole akna vanim
    kirje originaal ja `is_original` jääb kõigil vääraks (#412 p2; sama
    parandus lehe ajaloos `page_history.py`, PR #409).

    Args:
        paths: Suhteline tee failini või failide list (BASE_DIR suhtes)
        max_count: Maksimaalne commitide arv

    Returns:
        tuple: (commitide nimekiri, has_more)
    """
    repo = get_or_init_repo()

    try:
        commits = _read_commit_meta(repo, max_commits=max_count + 1, paths=paths)
    except Exception:
        return [], False

    has_more = len(commits) > max_count
    commits = commits[:max_count]
    if not commits:
        return [], False

    # Kõige vanem commit on originaal — ainult siis, kui ta aknasse mahtus
    original_hash = None if has_more else commits[-1]["hexsha"]

    history = []
    for commit in commits:
        history.append({
            "hash": commit["hexsha"][:8],
            "full_hash": commit["hexsha"],
            "author": commit["author"],
            "date": commit["date"].isoformat(),
            "formatted_date": commit["date"].strftime("%d.%m.%Y %H:%M"),
            "message": commit["message"],
            "is_original": commit["hexsha"] == original_hash
        })

    return history, has_more


def get_file_git_history(paths, max_count=50):
    """Faili(de) Git ajalugu ilma `has_more` liputa (vt `get_file_git_history_window`)."""
    return get_file_git_history_window(paths, max_count=max_count)[0]


# Kliendilt tulev commiti viide on AINULT räsi (valikuliselt vanem `^`).
# Revisjoniavaldised (`HEAD~3`, `main@{..}`) ja `-`-ga algavad väärtused
# lähevad git'ile argumendina ja annaksid ligi suvalisele commitile.
_COMMIT_REF_RE = re.compile(r"[0-9a-fA-F]{7,40}\^?")


def is_valid_commit_ref(commit_hash) -> bool:
    return isinstance(commit_hash, str) and bool(_COMMIT_REF_RE.fullmatch(commit_hash))


def _literal_pathspec(path: str) -> str:
    """Tee ilma pathspec-maagiata: `:(exclude)…` vms prefiks ei laiendaks valikut."""
    return path if path.startswith(":(literal)") else f":(literal){path}"


def get_file_at_commit(relative_path, commit_hash):
    """
    Tagastab faili sisu kindlas commitist.

    Args:
        relative_path: Suhteline tee failini
        commit_hash: Commiti hash (lühike või täispikk)

    Returns:
        str: Faili sisu või None kui ei leidnud
    """
    if not is_valid_commit_ref(commit_hash):
        logger.warning("Vigane commiti viide: %r", commit_hash)
        return None
    repo = get_or_init_repo()

    try:
        content = repo.git.show(f"{commit_hash}:{relative_path}")
        return content
    except GitCommandError as e:
        logger.error(f"Git show viga: {e}")
        return None


def get_file_diff(relative_path, hash1, hash2):
    """
    Tagastab diff kahe commiti vahel.

    Args:
        relative_path: Suhteline tee failini
        hash1: Esimene commit hash
        hash2: Teine commit hash

    Returns:
        str: Diff tekst
    """
    repo = get_or_init_repo()

    try:
        diff = repo.git.diff(hash1, hash2, '--', relative_path)
        return diff
    except GitCommandError as e:
        logger.error(f"Git diff viga: {e}")
        return None


def get_commit_diff(commit_hash, filepaths=None):
    """
    Tagastab ühe commiti diff'i (võrreldes parent commitiga).

    Args:
        commit_hash: Commit hash (täis- või lühike)
        filepaths: Valikuline failirada või list radadest, et näidata ainult nende muutusi

    Returns:
        dict: {"diff": str, "additions": int, "deletions": int, "files": list}
    """
    if not is_valid_commit_ref(commit_hash):
        logger.warning("Vigane commiti viide: %r", commit_hash)
        return None
    if filepaths:
        filepaths = ([_literal_pathspec(p) for p in filepaths]
                     if isinstance(filepaths, list) else _literal_pathspec(filepaths))
    repo = get_or_init_repo()

    # Git "empty tree" hash - kasutatakse esimese commiti võrdluseks
    EMPTY_TREE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'

    try:
        # Vanem loetakse TEKSTINA, mitte `commit.parents` kaudu: see on laisk
        # lugemine jagatud objektibaasist ja võib samaaegsel päringul anda
        # võõra commiti andmed (#337).
        resolved = repo.git.rev_parse("--verify", "--end-of-options", f"{commit_hash}^{{commit}}").strip()
        parents = repo.git.log("-1", "--format=%P", resolved).split()
        parent_hash = parents[0] if parents else EMPTY_TREE

        # Koosta argumentide list
        args = [parent_hash, resolved, '--']
        if filepaths:
            if isinstance(filepaths, list):
                args.extend(filepaths)
            else:
                args.append(filepaths)
        
        # Käivita git diff
        diff_text = repo.git.diff(*args)
        
        # Loe statistika
        # numstat puhul peame samuti failid ette andma
        stat_args = [parent_hash, resolved, '--numstat', '--']
        if filepaths:
            if isinstance(filepaths, list):
                stat_args.extend(filepaths)
            else:
                stat_args.append(filepaths)
                
        stat = repo.git.diff(*stat_args)
        
        additions = 0
        deletions = 0
        files = []
        
        for line in stat.strip().split('\n'):
            if line:
                parts = line.split('\t')
                if len(parts) >= 3:
                    try:
                        additions += int(parts[0]) if parts[0] != '-' else 0
                        deletions += int(parts[1]) if parts[1] != '-' else 0
                        files.append(parts[2])
                    except ValueError:
                        pass
        
        return {
            "diff": diff_text,
            "additions": additions,
            "deletions": deletions,
            "files": files
        }
    except GitCommandError as e:
        logger.error(f"Git commit diff viga: {e}")
        return None
    except Exception as e:
        logger.error(f"Commiti diff viga: {e}")
        return None


def commit_new_work_to_git(dir_name, username=None):
    """Lisab uue teose txt ja json failid Git reposse originaal-OCR commitina.

    Args:
        dir_name: Kausta nimi (nt "1632-1")
        username: Commit'i autor. Kui None, kasutatakse "Automaatne" (automaatne import).
    """
    with _git_write_lock:
        try:
            repo = get_or_init_repo()
            dir_path = os.path.join(BASE_DIR, dir_name)

            # Leia kõik txt ja json failid kaustas
            files_to_add = []
            txt_count = 0
            json_count = 0
            for f in os.listdir(dir_path):
                if f.endswith('.txt'):
                    relative_path = os.path.join(dir_name, f)
                    files_to_add.append(relative_path)
                    txt_count += 1
                elif f.endswith('.json'):
                    relative_path = os.path.join(dir_name, f)
                    files_to_add.append(relative_path)
                    json_count += 1

            if not files_to_add:
                return False

            # Lisa failid indeksisse
            repo.index.add(files_to_add)

            # Tee commit
            author_name = username if username else "Automaatne"
            author = Actor(author_name, f"{author_name}@vutt.local")
            repo.index.commit(
                f"Originaal OCR: {dir_name} ({txt_count} lehekülge, {json_count} json)",
                author=author,
                committer=author
            )
            logger.info(f"GIT: Lisatud uus teos {dir_name} ({txt_count} txt, {json_count} json)")
            return True
        except Exception as e:
            logger.error(f"GIT viga uue teose lisamisel ({dir_name}): {e}")
            _record_git_failure(dir_name, username or "Automaatne", e)
            return False


def delete_work_from_git(folder_name, work_title, work_id, username="VUTT Server"):
    """
    Eemaldab teose jälgitud failid gitist ja teeb commit.
    JPG-d peavad olema ENNE seda liigutatud prügikasti.
    Kasutab git add -u (ainult jälgitud failid: txt, json, _metadata.json).
    """
    with _git_write_lock:
        try:
            repo = get_or_init_repo()
            # Stage deletions (ainult jälgitud failid)
            repo.git.add('-u', folder_name)
            # Kontrolli kas on midagi stageitud
            if not repo.index.diff('HEAD'):
                logger.info(f"GIT: Teosel {folder_name} polnud jälgitud faile, commit vahele jäetud")
                return False
            actor = Actor(username, f"{username}@vutt.local")
            msg = f"Kustuta teos: {work_title} [{work_id}]"
            repo.index.commit(msg, author=actor, committer=actor)
            logger.info(f"GIT: Kustutatud teos {folder_name} [{work_id}]")
            return True
        except Exception as e:
            logger.error(f"GIT viga teose kustutamisel ({folder_name}): {e}")
            return False


def commit_add_and_remove(add_files, remove_paths, message, username="VUTT Server"):
    """Kirjutab + lisab failid JA eemaldab teised ÜHE native git-commitiga (#431).

    Lehe poolitus tegi varem kaks commitit, millest teine käis GitPythoni
    ``repo.index.remove`` + ``repo.index.commit`` kaudu (~2 s /data repos, sama
    põhjus nagu ``save_with_git``-i docstringis) ja ILMA ``_git_write_lock``-ita.
    65-leheline pakk võttis nii ~5 min. Siin on kogu tsükkel üks path-skoobitud
    ``git commit --only`` luku all.

    Args:
        add_files: [(absoluutne_tee, sisu), ...] — kirjutatakse atomaarselt.
        remove_paths: [absoluutne_tee, ...] — jälgitud failid; kustutatakse
            tööpuust ja commit salvestab kustutuse.
        message: commiti sõnum (prügikasti liigitus loeb selle ALGUST,
            vt ``trash_reason``).

    Viga: skoobitud rollback (ainult need teed) ja erind edasi.
    """
    get_or_init_repo()
    adds = [os.path.relpath(p, BASE_DIR) for p, _ in add_files]
    removes = [os.path.relpath(p, BASE_DIR) for p in remove_paths if os.path.exists(p)]
    paths = adds + removes
    if not paths:
        return {"success": True, "is_noop": True}
    _invalidate_work_info(paths)
    git_env = os.environ.copy()
    git_env.update({
        "GIT_AUTHOR_NAME": username,
        "GIT_AUTHOR_EMAIL": f"{username}@vutt.local",
        "GIT_COMMITTER_NAME": username,
        "GIT_COMMITTER_EMAIL": f"{username}@vutt.local",
    })

    def _git(*args, check=True):
        return subprocess.run(["git", *args], cwd=BASE_DIR, env=git_env,
                              check=check, capture_output=True, text=True)

    with _git_write_lock:
        for path, content in add_files:
            atomic_write_text(path, content)
        try:
            if adds:
                _git("add", "--", *adds)
            if removes:
                # --cached: fail kaob indeksist; tööpuust eemaldame ise, et
                # rollback saaks ta HEAD-ist tagasi tuua.
                _git("rm", "--cached", "--quiet", "--", *removes)
                for rel in removes:
                    os.remove(os.path.join(BASE_DIR, rel))
            _git("commit", "--only", "--no-verify", "--no-gpg-sign", "-m", message, "--", *paths)
            commit_hash = _git("rev-parse", "HEAD").stdout.strip()
        except (subprocess.CalledProcessError, OSError) as e:
            stderr = getattr(e, "stderr", "") or ""
            logger.error(f"GIT: commit_add_and_remove ebaõnnestus: {e} {stderr.strip()}")
            _git("reset", "-q", "--", *paths, check=False)
            if removes:
                _git("checkout", "HEAD", "--", *removes, check=False)
            raise
    logger.info(f"Git commit: {commit_hash[:8]} - {message} (autor: {username})")
    return {"success": True, "commit_hash": commit_hash}


def delete_page_from_git(folder_name: str, base_name: str, commit_msg: str, username: str = "VUTT Server") -> bool:
    """
    Stage'ib lehe .txt ja .json kustutamise gitist ja teeb commit.
    .jpg peab olema ENNE seda liigutatud prügikasti (ei ole git-tracked).

    Args:
        folder_name: Kausta nimi (nt "1632-1")
        base_name: Faili põhinimi ilma laiendita (nt "lk_003")
        commit_msg: Commit sõnum
        username: Commit'i autor (vaikimisi "VUTT Server")

    Returns:
        bool: True kui õnnestus
    """
    with _git_write_lock:
        try:
            repo = get_or_init_repo()
            # Stage ainult selle lehe failid (txt + json)
            files_to_remove = []
            for ext in ['.txt', '.json']:
                rel_path = os.path.join(folder_name, base_name + ext)
                abs_path = os.path.join(BASE_DIR, rel_path)
                if os.path.exists(abs_path):
                    # Eemalda failisüsteemist ja stage kustutamine
                    try:
                        repo.index.remove([rel_path])
                        os.remove(abs_path)
                        files_to_remove.append(rel_path)
                    except Exception as e:
                        logger.warning(f"GIT: Ei saanud eemaldada {rel_path}: {e}")
                        # Proovi git rm otse
                        try:
                            repo.git.rm('--cached', rel_path)
                            os.remove(abs_path)
                            files_to_remove.append(rel_path)
                        except Exception as e2:
                            logger.error(f"GIT: Faili eemaldamine ebaõnnestus {rel_path}: {e2}")

            if not files_to_remove:
                logger.info(f"GIT: Teosel {folder_name}/{base_name} polnud jälgitud faile, commit vahele jäetud")
                return False

            actor = Actor(username, f"{username}@vutt.local")
            repo.index.commit(commit_msg, author=actor, committer=actor)
            logger.info(f"GIT: Kustutatud leht {folder_name}/{base_name}")
            return True
        except Exception as e:
            logger.error(f"GIT viga lehe kustutamisel ({folder_name}/{base_name}): {e}")
            return False


def delete_pages_from_git(folder_name, base_names, commit_msg, username="VUTT Server"):
    """Stage'ib mitme lehe .txt ja .json kustutamise ja teeb ÜHE commiti.

    .jpg-d peavad olema ENNE liigutatud prügikasti (ei ole git-tracked).
    Commiti ebaõnnestumisel lähtestab staging'u SKOOBITULT (ainult need teed),
    et repo ei jääks poolikusse seisu, ja viskab erindi edasi.

    Returns: eemaldatud relatiivsete teede list.
    """
    with _git_write_lock:
        repo = get_or_init_repo()
        removed = []
        for base in base_names:
            for ext in ('.txt', '.json'):
                rel_path = os.path.join(folder_name, base + ext)
                abs_path = os.path.join(BASE_DIR, rel_path)
                if os.path.exists(abs_path):
                    try:
                        repo.index.remove([rel_path])
                        os.remove(abs_path)
                        removed.append(rel_path)
                    except Exception:
                        repo.git.rm('--cached', rel_path)
                        os.remove(abs_path)
                        removed.append(rel_path)

        if not removed:
            return []

        try:
            actor = Actor(username, f"{username}@vutt.local")
            repo.index.commit(commit_msg, author=actor, committer=actor)
        except Exception:
            # Skoobitud rollback: un-stage ainult need teed ja taasta tööpuu failid HEAD-ist.
            try:
                repo.git.reset('--', *removed)
                repo.git.checkout('HEAD', '--', *removed)
            except Exception as re:
                logger.error(f"GIT: batch-kustutuse rollback ebaõnnestus: {re}")
            raise

        logger.info(f"GIT: batch-kustutatud {len(removed)} faili kaustast {folder_name}")
        return removed


def delete_file_from_git(absolute_path: str, commit_msg: str, username: str = "VUTT Server") -> bool:
    """
    Eemaldab faili gitist ja teeb commit.
    Erinevalt delete_page_from_git()-st võtab absoluutse tee (mitte folder/base).
    """
    with _git_write_lock:
        repo = get_or_init_repo()
        relative_path = os.path.relpath(absolute_path, BASE_DIR)
        staged = False
        try:
            if os.path.exists(absolute_path):
                try:
                    repo.index.remove([relative_path])
                    staged = True
                except Exception as e:
                    logger.warning(f"GIT: index.remove ebaõnnestus ({relative_path}): {e}")
                    try:
                        repo.git.rm("--cached", relative_path)
                        staged = True
                    except Exception as e2:
                        logger.error(f"GIT: git rm --cached ebaõnnestus ({relative_path}): {e2}")
                if staged:
                    os.remove(absolute_path)
            else:
                try:
                    repo.git.rm("--cached", relative_path)
                    staged = True
                except Exception:
                    logger.info(f"GIT: Fail pole gitis jälgitud, kustutamine vahele jäetud: {relative_path}")
                    return False

            if not staged:
                logger.info(f"GIT: Midagi ei staged, commit vahele jäetud: {relative_path}")
                return False

            actor = Actor(username, f"{username}@vutt.local")
            repo.index.commit(commit_msg, author=actor, committer=actor)
            logger.info(f"GIT: Kustutatud {relative_path} ({username})")
            return True
        except Exception as e:
            logger.error(f"GIT viga faili kustutamisel ({relative_path}): {e}")
            return False


_COMMIT_FIELD_SEP = "\x1f"


def _parse_commit_meta(output):
    """Parsib ``git log`` metaandmete väljundi kirjeteks.

    Vorming: ``%H<US>%an<US>%cI<US>%B<NUL>``. Kirje lõpetab NUL, sest ``%B``
    võib sisaldada reavahetusi — reapõhine parsimine murduks mitmerealise
    commit-sõnumi peal. NUL-i ei saa commit-sõnumis olla.

    Tagastab listi ``{hexsha, author, date, message}``, git-i järjestuses.
    """
    records = []
    for chunk in output.split("\0"):
        chunk = chunk.lstrip("\n")
        if not chunk:
            continue
        fields = chunk.split(_COMMIT_FIELD_SEP, 3)
        if len(fields) < 3:
            continue
        hexsha, author, iso = fields[0].strip(), fields[1], fields[2].strip()
        # Python 3.9 `fromisoformat` EI aktsepteeri `Z`-lõppu, git aga väljastab
        # UTC-commiti just nii (`2026-09-08T14:39:33Z`). Ilma teisenduseta jäi
        # KOGU nimekiri tühjaks — iga kirje kukkus vaikselt välja.
        if iso.endswith(("Z", "z")):
            iso = iso[:-1] + "+00:00"
        try:
            date = datetime.fromisoformat(iso)
        except ValueError:
            continue
        records.append({
            "hexsha": hexsha,
            "author": author,
            "date": date,
            "message": (fields[3] if len(fields) > 3 else "").strip(),
        })
    return records


def _read_commit_meta(repo, max_commits=None, username=None, paths=None):
    """Loeb commitite metaandmed ÜHE git-protsessiga.

    Miks mitte ``repo.iter_commits`` + ``commit.author`` (#337): GitPythoni
    Commit loeb autori, kuupäeva ja sõnumi **laisalt**, alles kasutamise
    hetkel, jagatud objektibaasi (püsiv ``git cat-file --batch``) kaudu.
    Review ja ajalugu jooksevad threadpool'is ühe jagatud ``Repo`` peal, seega
    kaks samaaegset päringut said sama torust vahetusse: Commit-objekt jäi
    õige hashiga, aga sai VÕÕRA commiti autori ja kuupäeva. Teos ja failitee
    olid õiged, sest need tulevad eraldi ``git log`` tekstiväljundist — just
    see kombinatsioon tegi vea nii segaseks.

    Tekstiväljundis ei ole midagi laiska: mis loetakse, see on kirjas.
    """
    args = [f"--format=%H{_COMMIT_FIELD_SEP}%an{_COMMIT_FIELD_SEP}%cI{_COMMIT_FIELD_SEP}%B%x00"]
    if max_commits is not None:
        args.insert(0, f"--max-count={max_commits}")
    args.extend(_author_log_args(username))
    if paths:
        args.append("--")
        args.extend(paths if isinstance(paths, (list, tuple)) else [paths])
    return _parse_commit_meta(repo.git.log(*args))


def _reset_activity_cache():
    """Ainult testidele: TTL-vahemälu nullimine."""
    global _activity_cache, _activity_cache_at
    with _activity_lock:
        _activity_cache = None
        _activity_cache_at = None


def _read_author_dates(repo):
    """(autor, ISO-aeg) paarid ÜHE git-protsessiga, uuemast vanemani.

    Commiti sõnumit siin ei loeta — vaja on ainult „kes, millal". Mõõdetud
    tootmises: 12 060 commiti läbimine ~0,13 s, seega piisab ühest korrast
    TTL kohta ja partii-akent (`--max-count`) pole vaja.
    """
    out = repo.git.log(f"--format=%an{_COMMIT_FIELD_SEP}%cI")
    paarid = []
    for rida in out.split("\n"):
        if _COMMIT_FIELD_SEP not in rida:
            continue
        autor, iso = rida.split(_COMMIT_FIELD_SEP, 1)
        iso = iso.strip()
        if autor and iso:
            paarid.append((autor, iso))
    return paarid


def _latest_by_author(paarid):
    """Autor → uusim aeg. Git log on uuemast vanemani, seega esimene võidab.

    „Automaatne" on taustatee autor (vt `save_config_with_git`) — see ei ole
    ühegi inimese muudatus.
    """
    out = {}
    for autor, iso in paarid:
        if autor == "Automaatne":
            continue
        if autor not in out:
            out[autor] = iso
    return out


def get_user_activity(usernames):
    """username → viimase commiti ISO-aeg; puuduv vaste jääb kaardist välja.

    Vaste leitakse TÄPSE kasutajanime järgi: VUTT-i commitides on `%an`
    kasutajanimi (vt `save_page_to_git`). Ligikaudne vaste (git `--author`
    on substring) annaks vale inimese aktiivsuse.

    Viga EI muutu tühjaks kaardiks — tühi kaart tähendaks „keegi ei ole midagi
    teinud" ja oleks katkisest git-ist eristamatu. Kutsuja otsustab, kuidas
    seda kuvada.
    """
    global _activity_cache, _activity_cache_at
    with _activity_lock:
        vana = (_activity_cache is None or _activity_cache_at is None
                or (datetime.now() - _activity_cache_at).total_seconds()
                > ACTIVITY_TTL_SECONDS)
        if vana:
            repo = get_or_init_repo()
            _activity_cache = _latest_by_author(_read_author_dates(repo))
            _activity_cache_at = datetime.now()
        kaart = _activity_cache
    return {u: kaart[u] for u in usernames if u in kaart}


def _get_changed_paths_by_commit(repo, max_commits, username=None):
    """Loeb commitite failiteed ühe git-protsessiga.

    ``Commit.stats`` käivitab iga commiti kohta eraldi ``git diff`` protsessi;
    Review-vaates tähendas see tavaliselt üle saja protsessi. NUL-eraldajaga
    log säilitab ka tühikute ja mitte-ASCII märkidega failinimed.

    ``username`` antakse gitile edasi (``--author``), et skanniaken loeks
    kasutaja ENDA commite, mitte kõiki. Vt ``get_recent_commits``.
    """
    marker = "VUTT_COMMIT:"
    args = [f"--format={marker}%H", "--name-only", "-z"]
    if max_commits is not None:
        args.insert(0, f"--max-count={max_commits}")
    args.extend(_author_log_args(username))
    output = repo.git.log(*args)
    paths_by_hash = {}
    current_hash = None
    for raw_part in output.split("\0"):
        part = raw_part.lstrip("\n")
        if not part:
            continue
        if part.startswith(marker):
            current_hash = part[len(marker):].strip()
            paths_by_hash[current_hash] = []
        elif current_hash is not None:
            paths_by_hash[current_hash].append(part)
    return paths_by_hash


def _author_log_args(username):
    """git log argumendid autori järgi filtreerimiseks.

    ``--fixed-strings`` on tahtlik: ``--author`` on muidu regex ja nimest
    tehtud muster võiks vaikselt MITTE sobituda (kasutaja näeks tühja ajalugu).
    Fikseeritud string sobitub alati üle, mitte alla — täpse nime kontrolli
    teeb niikuinii Python (``commit["author"] == username``).
    """
    if not username:
        return []
    return ["--fixed-strings", f"--author={username}"]


def _collection_scope_ids(collection_id):
    """Valitud kollektsioon + kõik selle alamkollektsioonid.

    Sama semantika mis Meili ``collections_hierarchy`` filtril: teos kuulub
    valikusse, kui mõni ta kollektsioonidest on valitu ise või selle järglane.
    Autoriteet teose kuuluvuse üle jääb ``_metadata.json``-ile (ADR 0007) —
    siin loetakse ainult kollektsioonipuu kuju.
    """
    # Laisk import: server.cache → meilisearch_ops → git_ops oleks tsükkel.
    from .cache import get_cached_collections

    scope = {collection_id}
    try:
        collections = get_cached_collections() or {}
    except Exception as e:
        logger.warning(f"Kollektsioonipuu lugemine ebaõnnestus: {e}")
        return scope

    changed = True
    while changed:  # puu on madal, praktikas paar iteratsiooni
        changed = False
        for cid, col in collections.items():
            if cid not in scope and (col or {}).get("parent") in scope:
                scope.add(cid)
                changed = True
    return scope


def _scan_commits(repo, window, username, collection_ids, limit, skip, work_ids=None):
    """Skannib `window` commiti (None = kogu ajalugu) ja koostab tulemused.

    Tagastab (results, has_more, scanned), kus `scanned` on läbi vaadatud
    commitite arv — kutsuja järeldab sellest, kas ajalugu sai otsa.
    """
    # Metaandmed ja failiteed tulevad KAHEST git-protsessist, aga mõlemad
    # tekstina ja mõlemad hashi järgi seotud — mitte järjekorra järgi ja mitte
    # laisalt jagatud objektibaasist (#337).
    try:
        all_commits = _read_commit_meta(repo, max_commits=window, username=username)
    except Exception:
        return [], False, 0

    try:
        changed_paths = _get_changed_paths_by_commit(repo, window, username)
    except Exception as e:
        logger.warning(f"Git failiteede koondlugemine ebaõnnestus: {e}")
        changed_paths = {}

    results = []
    seen_files = set()  # Vältimaks duplikaate sama faili kohta
    skipped = 0
    has_more = False

    for commit in all_commits:
        # Filtreeri kasutaja järgi (kui määratud). Git on juba kitsendanud,
        # aga --fixed-strings sobitub üle: siin käib täpne kontroll.
        if username and commit["author"] != username:
            continue

        # Jäta vahele automaatsed commitid
        if commit["author"] == "Automaatne":
            continue

        # Leia muudetud failid selles commitis
        try:
            # Tavatee kasutab ülal ühe git-protsessiga loetud failinimesid.
            # Fallback käivitab vana GitPythoni stats-päringu commiti kaupa.
            file_paths = changed_paths.get(commit["hexsha"], [])

            # Impordi commit: sisaldab kõiki lehe txt-faile + _metadata.json.
            # Näitame ainult ÜHT kirjet teose kohta (change_type="import").
            is_import_commit = commit["message"].startswith("Originaal OCR:")

            for filepath in file_paths:
                filepath = _decode_git_path(filepath)
                if not filepath:
                    continue

                # Parsi kausta nimi failiteest
                parts = filepath.split('/')
                if len(parts) < 2:
                    continue

                folder_name = parts[0]
                filename = parts[-1]

                # Käsitle erinevaid failitüüpe
                is_txt = filename.endswith('.txt')
                is_metadata = filename == '_metadata.json'

                # Prosopo failid: config/prosopography/{nanoid}.json
                is_prosopo = (
                    len(parts) >= 3
                    and parts[0] == "config"
                    and parts[1] == "prosopography"
                    and filename.endswith(".json")
                    and filename not in ("prosopography_index.json",)
                )

                if is_prosopo:
                    # Isikukaart ei kuulu ühtegi kollektsiooni — kollektsiooni
                    # valides jääb ta välja, „Kõik tööd" toob tagasi.
                    if collection_ids or work_ids is not None:
                        continue
                    nanoid = filename.removesuffix(".json")
                    person_id = f"vutt:P{nanoid}"
                    file_key = f"prosopo/{commit['hexsha'][:8]}"  # üks kirje per commit (merge puhuks)
                    if file_key in seen_files:
                        continue
                    seen_files.add(file_key)
                    if skipped < skip:
                        skipped += 1
                        continue
                    results.append({
                        "commit_hash": commit["hexsha"][:8],
                        "full_hash": commit["hexsha"],
                        "author": commit["author"],
                        "date": commit["date"].isoformat(),
                        "formatted_date": commit["date"].strftime("%d.%m.%Y %H:%M"),
                        "message": commit["message"],
                        "work_id": None,
                        "title": None,
                        "year": None,
                        "work_author": None,
                        "lehekylje_number": None,
                        "filepath": filepath,
                        "change_type": "person",
                        "person_id": person_id,
                        "person_name": _parse_person_name_from_message(commit["message"]),
                    })
                    if len(results) >= limit:
                        has_more = True
                        break
                    continue

                if not is_txt and not is_metadata:
                    continue

                # Leia teose info _metadata.json failist
                work_info = get_work_info_from_folder(folder_name)

                # Kollektsioonifilter: teose praegune kuuluvus _metadata.json-is
                if collection_ids and not (set(work_info.get('collections') or ()) & collection_ids):
                    continue

                if work_ids is not None and work_info['work_id'] not in work_ids:
                    continue

                if is_import_commit:
                    # Impordi commit: emit ainult _metadata.json kirje, txt-failid vahele
                    if not is_metadata:
                        continue
                    page_num = None
                    file_key = f"{work_info['work_id']}/_import"
                    change_type = "import"
                elif is_txt:
                    # Lehekülje muudatus
                    page_num = get_page_number_from_txt(folder_name, filename)
                    file_key = f"{work_info['work_id']}/{page_num}"
                    change_type = "page"
                else:
                    # Metaandmete muudatus
                    page_num = None
                    file_key = f"{work_info['work_id']}/_metadata"
                    change_type = "metadata"

                # Unikaalne võti (et vältida duplikaate)
                if file_key in seen_files:
                    continue
                seen_files.add(file_key)

                # Jäta esimesed `skip` tulemust vahele
                if skipped < skip:
                    skipped += 1
                    continue

                results.append({
                    "commit_hash": commit["hexsha"][:8],
                    "full_hash": commit["hexsha"],
                    "author": commit["author"],
                    "date": commit["date"].isoformat(),
                    "formatted_date": commit["date"].strftime("%d.%m.%Y %H:%M"),
                    "message": commit["message"],
                    "work_id": work_info['work_id'],
                    "title": work_info['title'],
                    "year": work_info['year'],
                    "work_author": work_info['author'],  # NB: 'author' on juba commit author
                    "lehekylje_number": page_num,
                    "filepath": filepath,
                    "change_type": change_type  # "page", "metadata" või "import"
                })

                # Kui limit täis, proovi leida veel üks tulemus has_more jaoks
                if len(results) >= limit:
                    has_more = True
                    break

            if len(results) >= limit:
                break

        except Exception as e:
            logger.warning(f"Viga commiti {commit['hexsha'][:8]} töötlemisel: {e}")
            continue

    return results, has_more, len(all_commits)


def get_recent_commits(username=None, limit=50, skip=0, collection=None, work_ids=None):
    """
    Tagastab viimased commitid, valikuliselt filtreerituna kasutaja ja
    kollektsiooni järgi.

    Args:
        username: Kui määratud, tagastab ainult selle kasutaja commitid
        limit: Maksimaalne tulemuste arv
        skip: Mitu tulemust algusest vahele jätta (pagineerimine)
        work_ids: Teoste ID-d; None = filtrita, tühi hulk = tühi tulemus
        collection: Kui määratud, ainult selle kollektsiooni (ja ta
            alamkollektsioonide) teoste muudatused; isikukaardid jäävad välja

    Returns:
        dict: {"commits": list, "has_more": bool}

    Skanniaken: alustame kitsalt (kiire tavajuht) ja laieneme, kuni tulemusi
    on `limit` jagu või ajalugu saab otsa. Ilma laienemiseta näeks filtriga
    kasutaja tühja nimekirja lihtsalt sellepärast, et ta muudatused jäid
    akna taha — täpselt see viga, mida see funktsioon parandab.
    """
    # None = filtrita; tühi hulk = tühi töökollektsioon.
    if work_ids is not None:
        work_ids = set(work_ids)
        if not work_ids:
            return {"commits": [], "has_more": False}
    repo = get_or_init_repo()
    collection_ids = _collection_scope_ids(collection) if collection else None

    base_window = (skip + limit) * 3 + 50
    windows = [base_window, base_window * 4, base_window * 16, None]  # None = kogu ajalugu

    results, has_more = [], False
    for window in windows:
        results, has_more, scanned = _scan_commits(
            repo, window, username, collection_ids, limit, skip, work_ids
        )
        if len(results) >= limit or has_more:
            break
        if window is None or scanned < window:
            break  # ajalugu otsas — laiem aken ei annaks midagi juurde

    return {"commits": results, "has_more": has_more}
