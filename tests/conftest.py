import hashlib
import importlib
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture(autouse=True)
def _koha_wikidata_ilma_vorguta(monkeypatch):
    """Automaatrikastus lahendab sünni-/surmakoha registrisse (#427): ilma selleta
    läheks iga kohaga rikastustest päris Wikidatasse ja võiks kirjutada päris
    `places.json`-i. Tõrge (`None`) = koht jääb lahendamata, midagi ei kirjutata.
    Test, mis kohta lahendab, asendab selle ise (`test_place_resolve.py`)."""
    from server.prosopography import places_ops
    monkeypatch.setattr(places_ops, "fetch_place_wikidata", lambda qid: None)


@pytest.fixture(autouse=True)
def _sildid_wikidata_ilma_vorguta(monkeypatch):
    """Siltide taustapärimine (`entity_labels_ops`) läks muidu päris Wikidatasse
    (koodiülevaade 11.12). Asendus on võrgupiiril: ülekirjutuste kiht
    (`_fetch_wikidata_labels`) jääb testitavaks. Tühi vastus = midagi ei saabunud,
    `labels.json`-i ei kirjutata. Test, mis vastust vajab, asendab selle ise."""
    from server import entity_labels_ops
    monkeypatch.setattr(entity_labels_ops, "_fetch_wikidata_labels_raw", lambda qcodes: {})


@pytest.fixture(scope="session", autouse=True)
def _ops_fassaadi_valvur():
    """Testid ei patchi `server.prosopography.ops`-i (#690 samm 3).

    Fassaad on ainult re-eksport: tema atribuudi asendus ei jõua domeenikoodini
    (sild `_compat` eemaldati sammus 4), nii et patch oleks vaikselt surnud.
    Patchi `state`-il (teed, git) või kasuta
    `prosopo_env`-i (kaardid, indeksid). Kirjutus viskab kohe, nii et
    jälg osutab patchi reale. Algväärtuse tagasipanek on lubatud.
    """
    from server.prosopography import ops

    algne = dict(vars(ops))
    vana_klass = type(ops)

    class _Valvur(vana_klass):
        def __setattr__(self, name, value):
            if name != "__class__" and algne.get(name, _Valvur) is not value:
                raise AssertionError(
                    f"Test patchib server.prosopography.ops.{name} — patchi `state`-il "
                    "või kasuta `prosopo_env`-i (#690)."
                )
            super().__setattr__(name, value)

        def __delattr__(self, name):
            raise AssertionError(f"Test kustutab server.prosopography.ops.{name} (#690).")

    ops.__class__ = _Valvur
    yield
    ops.__class__ = vana_klass


@pytest.fixture(autouse=True)
def _agendikoodi_hoidla_tmp(tmp_path, monkeypatch):
    """Agendikoodi hoidla (ADR 0058, #675) elab `state/`-is ja iga ettepanekute
    hoidla ühendab selle — ilma selleta kirjutaks iga ettepanekutest päris faili."""
    from server import agent_handoff
    monkeypatch.setattr(agent_handoff, "DB_PATH", str(tmp_path / "agent_handoff.sqlite3"))


@pytest.fixture(autouse=True)
def _asendusmargid_tmp(tmp_path, monkeypatch):
    """Asendusmärgid (ADR 0089) iga testi oma kausta: sessiooni ühine STATE_DIR jättis
    eelmise testi märgi järgmisele, mis sama slug'iga teose eel-taastes reageeris."""
    from server import replace_marker
    monkeypatch.setattr(replace_marker, "MARKER_DIR", str(tmp_path / "_work_replacing"))


@pytest.fixture
def backend_env(tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    user_settings_dir = state_dir / "user_settings"
    user_settings_dir.mkdir()
    notifications_dir = state_dir / "notifications"
    notifications_dir.mkdir()
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    users_file = state_dir / "users.json"
    pending_registrations_file = state_dir / "pending_registrations.json"
    invite_tokens_file = state_dir / "invite_tokens.json"
    reset_tokens_file = state_dir / "reset_tokens.json"
    deleted_usernames_file = state_dir / "deleted_usernames.json"
    collections_file = state_dir / "collections.json"

    users_file.write_text(
        json.dumps(
            {
                "admin": {
                    "password_hash": _sha256("adminpass"),
                    "name": "Admin User",
                    "email": "admin@example.test",
                    "role": "admin",
                    "created_at": "2026-01-01T00:00:00",
                },
                "editor": {
                    "password_hash": _sha256("editorpass"),
                    "name": "Editor User",
                    "email": "editor@example.test",
                    "role": "editor",
                    "created_at": "2026-01-01T00:00:00",
                },
                "contrib": {
                    "password_hash": _sha256("contribpass"),
                    "name": "Contributor User",
                    "email": "contrib@example.test",
                    "role": "contributor",
                    "edit_collections": ["oma"],
                    "created_at": "2026-01-01T00:00:00",
                },
                "contrib_muu": {
                    "password_hash": _sha256("contribpass"),
                    "name": "Contributor Other",
                    "email": "contrib2@example.test",
                    "role": "contributor",
                    "edit_collections": ["muu"],
                    "created_at": "2026-01-01T00:00:00",
                },
                "superadmin": {
                    "password_hash": _sha256("superpass"),
                    "name": "Super Admin",
                    "email": "super@example.test",
                    "role": "superadmin",
                    "created_at": "2026-01-01T00:00:00",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    pending_registrations_file.write_text('{"registrations": []}', encoding="utf-8")
    invite_tokens_file.write_text('{"tokens": []}', encoding="utf-8")
    reset_tokens_file.write_text('{"tokens": []}', encoding="utf-8")
    collections_file.write_text(
        json.dumps(
            {
                "sample": {
                    "name": {"et": "Näidis", "en": "Sample"},
                    "color": "#cccccc",
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    archives_file = state_dir / "archives.json"
    archives_file.write_text(
        json.dumps({"RA": {"name": "Rahvusarhiiv", "url": "https://ais.ra.ee"}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    auth = importlib.import_module("server.auth")
    registration = importlib.import_module("server.registration")
    password_reset = importlib.import_module("server.password_reset")
    main = importlib.import_module("server.main")
    cache_invalidation = importlib.import_module("server.cache_invalidation")
    rate_limit = importlib.import_module("server.rate_limit")

    monkeypatch.setattr(auth, "USERS_FILE", str(users_file))
    monkeypatch.setattr(auth, "_users_cache", None)
    monkeypatch.setattr(auth, "DELETED_USERNAMES_FILE", str(deleted_usernames_file))
    monkeypatch.setattr(auth, "_deleted_usernames_cache", None)
    auth.sessions.clear()

    monkeypatch.setattr(registration, "USERS_FILE", str(users_file))
    monkeypatch.setattr(registration, "PENDING_REGISTRATIONS_FILE", str(pending_registrations_file))
    monkeypatch.setattr(registration, "INVITE_TOKENS_FILE", str(invite_tokens_file))
    monkeypatch.setattr(password_reset, "RESET_TOKENS_FILE", str(reset_tokens_file))

    # Refaktoreering Faas 0 (docs/REFACTOR_main_py_2026-06-25.md): ``main.py``-s
    # defineeritud konstandid (COLLECTIONS_FILE, ARCHIVES_FILE, ...) rändavad
    # faaside käigus routers/*.py-sse. ``_patch_config_const`` patchib neid
    # kõigis asjakohastes moodulites ühe helperiga JA nõuab, et vähemalt üks
    # moodul konstandi omaks (turvavõrk vaikse testi-katkemise vastu).
    #
    # NB: konstandi routerisse tõstmisel lisatakse vastav moodul siia loetellu.
    # Näiteks Faas 2 tõstab upload-endpointid ``server.routers.upload`` alla,
    # seega UPLOADS_DIR patchitakse ops-moodulis, routeris ja upload/state-moodulis
    # (viimane loeb UPLOADS_DIR-i otse oma moodulimuutujana).
    # ``server.work_meta`` pole siin, sest see impordib ainult BASE_DIR (mitte
    # ühtegi neist konstantidest) — tõstaksime selle siia alles siis, kui work_meta
    # hakkaks mõnda neist importima.
    monkeypatch.setattr(cache_invalidation, "invalidate_cache", lambda: None)
    _patch_config_const(
        monkeypatch,
        {
            "COLLECTIONS_FILE": str(collections_file),
            "ARCHIVES_FILE": str(archives_file),
        },
        modules=["server.routers.collections"],
    )
    _patch_config_const(
        monkeypatch,
        {"NOTIFICATIONS_DIR": str(notifications_dir)},
        modules=["server.notifications_ops"],
    )
    _patch_config_const(
        monkeypatch,
        {"USER_SETTINGS_DIR": str(user_settings_dir)},
        modules=["server.user_settings_ops"],
    )
    _patch_config_const(
        monkeypatch,
        {"UPLOADS_DIR": str(uploads_dir)},
        modules=["server.main", "server.upload_ops", "server.routers.upload", "server.upload.state"],
    )

    upload_ops = importlib.import_module("server.upload_ops")
    upload_ops.upload_progress.clear()

    rate_limit._rate_limit_store.clear()
    # Konto-lukustus on moodulitasandi olek nagu IP-loendurid: ühe testi valed
    # paroolid ei tohi järgmise testi sisselogimist 429-ga lukku panna.
    rate_limit._account_failures.clear()

    @asynccontextmanager
    async def _noop_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", _noop_lifespan)

    with TestClient(main.app) as client:
        yield {
            "client": client,
            "auth": auth,
            "registration": registration,
            "main": main,
            "state_dir": state_dir,
            "users_file": users_file,
            "invite_tokens_file": invite_tokens_file,
            "reset_tokens_file": reset_tokens_file,
            "deleted_usernames_file": deleted_usernames_file,
            "password_reset": password_reset,
            "collections_file": collections_file,
            "archives_file": archives_file,
            "user_settings_dir": user_settings_dir,
            "notifications_dir": notifications_dir,
            "uploads_dir": uploads_dir,
            "upload_ops": upload_ops,
        }

    auth.sessions.clear()
    rate_limit._rate_limit_store.clear()
    rate_limit._account_failures.clear()
    upload_ops.upload_progress.clear()


def _patch_config_const(monkeypatch, name_value: dict, *, modules):
    """Patchib konstandi(d) vaid moodulites, mis seda TEGELIKULT impordivad.

    Refaktoreering Faas 0 infra (docs/REFACTOR_main_py_2026-06-25.md).
    ``modules`` on otsiruum: helper patchib ainult need moodulid, mis konstandi
    ``hasattr`` kaudu omavad (``raising=True`` vaikimisi — iga omanik peab ikka
    eksisteerima). Mitte-omanikke ignoreeritakse (nende jaoks ei looda
    fantoomatribuute).

    Turvavõrk (peamine): kui konstant on KÕIGIST loetletud moodulitest eemaldatud
    — nt keegi tõstis selle routerisse, aga unustas siia mooduli juurde lisada —
    viskab see ``AttributeError``. Ilma selleta patchituks vaikse no-op-ina ja
    testid jookseksid päris produktsiooni konstandi vastu. See on just see signaal,
    mida see refaktoreering lubab vältida (vaikne testi-katkemine).
    """
    for name, value in name_value.items():
        loaded = [importlib.import_module(m) for m in modules]
        owners = [m for m in loaded if hasattr(m, name)]
        if not owners:
            raise AttributeError(
                f"Konstant {name!r} puudub kõikidest moodulitest {modules!r} — "
                f"mingi refaktoreeringu faas on selle eemaldanud ilma conftesti "
                f"moodulite loetelu uuendamata (vaikse testi-katkemise kaitse)."
            )
        for mod in owners:
            monkeypatch.setattr(mod, name, value)


@pytest.fixture
def client(backend_env):
    return backend_env["client"]


@pytest.fixture
def login(client):
    def _login(username: str, password: str) -> str:
        response = client.post("/login", json={"username": username, "password": password})
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        return data["token"]

    return _login


@pytest.fixture
def make_upload(backend_env):
    def _make_upload(
        upload_id: str = "upl123",
        *,
        status: str = "pending",
        expected_pages: int = 2,
        files=None,
        meta=None,
    ):
        upload_dir = backend_env["uploads_dir"] / upload_id
        thumbs_dir = upload_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)

        state = {
            "id": upload_id,
            "status": status,
            "meta": {
                "title": "Test Upload",
                "year": "1690",
                "slug": "test-upload",
            },
            "created_at": "2026-03-21T12:00:00",
            "expected_pages": expected_pages,
            "files": files or [],
        }
        if meta:
            state["meta"].update(meta)

        (upload_dir / "state.json").write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return upload_dir, state

    return _make_upload


@pytest.fixture
def prosopo_env(tmp_path, monkeypatch):
    """Isoleeritud prosopograafia: kaardid tmp-kaustas, git = failikirjutus, indeksid tmp-is.

    Patch käib otse `state`-il: kõik teed ja `save_with_git` elavad seal ja
    domeenikood loeb neid `state.X` kaudu (#690). Laadureid ei patchita: kood loeb tmp-faile.
    """
    import json as _json
    from types import SimpleNamespace
    from server.prosopography import ext_id_index, state

    d = tmp_path / "prosopography"
    d.mkdir()
    cfg = tmp_path / "config"
    cfg.mkdir()
    monkeypatch.setattr(state, "PROSOPOGRAPHY_DIR", str(d))
    monkeypatch.setattr(state, "PROSOPOGRAPHY_IMAGES_DIR", str(d / "images"))
    monkeypatch.setattr(state, "PROSOPOGRAPHY_INDEX_FILE", str(cfg / "prosopography_index.json"))
    monkeypatch.setattr(state, "PERSON_TO_WORKS_FILE", str(cfg / "person_to_works.json"))
    monkeypatch.setattr(state, "PERSON_ALIASES_FILE", str(cfg / "person_aliases.json"))
    monkeypatch.setattr(state, "WORK_COLLECTIONS_INDEX_FILE", str(cfg / "work_collections_index.json"))

    def fake_save(path, content, username, message=None, additional_files=None):
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        for p, c in additional_files or []:
            with open(p, "w", encoding="utf-8") as f:
                f.write(c)
        return {"success": True}

    monkeypatch.setattr(state, "save_with_git", fake_save)
    ext_id_index.invalidate()

    def write(nanoid, **fields):
        card = {
            "id": f"vutt:P{nanoid}", "name": {"label": f"Isik {nanoid}", "aliases": []},
            "identifiers": [], "updated_at": "2026-01-01T00:00:00+00:00",
            "record_status": "draft", "merged_into": None, **fields,
        }
        (d / f"{nanoid}.json").write_text(_json.dumps(card, ensure_ascii=False), encoding="utf-8")
        ext_id_index.invalidate()
        return card

    def read(nanoid):
        return _json.loads((d / f"{nanoid}.json").read_text(encoding="utf-8"))

    def index(data):
        """Kirjuta otsinguindeks (`prosopography_index.json`) — laadureid ei patchita."""
        (cfg / "prosopography_index.json").write_text(_json.dumps(data, ensure_ascii=False), encoding="utf-8")

    yield SimpleNamespace(dir=d, write=write, read=read, index=index)
    ext_id_index.invalidate()


@pytest.fixture
def exemplar_work(tmp_path, monkeypatch):
    """Päris git-repoga teos eksemplariga `a1b2c3` (ADR 0079 testid).

    `save_with_git`/`uncommitted_paths` jäävad päris — eksemplari piltide testid
    kontrollivad commit'e. Meili ja tuletatud indeksid on vaigistatud.
    """
    from git import Actor
    from PIL import Image
    from server import config, git_ops, metadata_ops

    data = tmp_path / "data"
    data.mkdir()
    work = data / "1640-test-w1"
    work.mkdir()
    stem = "1640-test-w1-001"
    Image.new("RGB", (8, 8), (9, 9, 9)).save(str(work / f"{stem}.jpg"), "JPEG")
    (work / f"{stem}.txt").write_text("tekst", encoding="utf-8")
    (work / f"{stem}.json").write_text(json.dumps({"status": "Toores"}), encoding="utf-8")
    meta = {"id": "w1", "title": "Test", "exemplars": [{"id": "a1b2c3", "holder": "TÜR"}]}
    (work / "_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                         encoding="utf-8")

    monkeypatch.setattr(config, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "BASE_DIR", str(data))
    monkeypatch.setattr(git_ops, "_git_repo", None)
    for name in ("sync_work_to_meilisearch", "sync_work_to_meilisearch_async",
                 "update_person_to_works", "update_work_collections", "update_work_facts"):
        monkeypatch.setattr(metadata_ops, name, lambda *a, **k: None)
    repo = git_ops.get_or_init_repo()
    actor = Actor("test", "test@vutt.local")
    repo.git.add(A=True)
    repo.index.commit("init", author=actor, committer=actor)
    return {"data": data, "work_dir": str(work), "work_id": "w1", "eid": "a1b2c3",
            "repo": repo, "meta_path": str(work / "_metadata.json")}
