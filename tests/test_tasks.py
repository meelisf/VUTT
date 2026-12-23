"""Ülesanded (#957, ADR 0095): nähtavus, õigused, samaaegsus ja objektide muutused."""
import json
import shutil
from types import SimpleNamespace

import pytest

import server.access_ops as access_ops
import server.tasks as tasks
import server.work_sets_access as wsa

ADMIN = {"username": "admin", "role": "admin"}
EDITOR = {"username": "editor", "role": "editor"}
INSIDER = {"username": "sees", "role": "editor", "allowed_collections": ["kinnine"]}
CONTRIB = {"username": "contrib", "role": "contributor"}


@pytest.fixture
def env(tmp_path, monkeypatch, prosopo_env):
    root = tmp_path / "teosed"
    root.mkdir()

    def find(work_id):
        path = root / str(work_id)
        return str(path) if path.is_dir() else None
    monkeypatch.setattr(wsa, "find_directory_by_id", find)
    monkeypatch.setattr(tasks, "find_directory_by_id", find)
    monkeypatch.setattr(tasks, "DB_PATH", str(tmp_path / "state" / "tasks.sqlite3"))
    monkeypatch.setattr(tasks, "load_users", lambda: {"editor": {"name": "Editor User"}})
    monkeypatch.setattr(access_ops, "get_cached_collections",
                        lambda: {"kinnine": {"visibility": "private"}})

    def work(work_id, pages=(), **meta):
        d = root / work_id
        d.mkdir()
        (d / "_metadata.json").write_text(json.dumps({"id": work_id, "title": f"Teos {work_id}", **meta}))
        for i, stem in enumerate(pages):
            page(d, stem, i * 10)
        return d

    def page(d, stem, seq, **extra):
        (d / f"{stem}.jpg").write_bytes(b"")
        (d / f"{stem}.json").write_text(json.dumps({"sequence": seq, **extra}))

    work("avalik", ["p1", "p2"])
    work("salajane", collections=["kinnine"])
    work("lingiga", collections=["kinnine"], shareable=True)
    for n in ("a", "b", "c"):
        prosopo_env.write(n)
    return SimpleNamespace(root=root, work=work, page=page, persons=prosopo_env)


def person(n):
    return {"kind": "person", "person_id": f"vutt:P{n}"}


def work_t(w):
    return {"kind": "work", "work_id": w}


def page_t(w, stem):
    return {"kind": "page", "work_id": w, "stem": stem}


def make(user=EDITOR, *targets, **data):
    return tasks.create_task(user, {"text": "Kontrolli", "targets": list(targets), **data})


def sees(task_id, user, closed=False):
    """Kolm vaadet peavad alati kokku langema: loend, loendur ja ID-päring."""
    listed = task_id in [t["id"] for t in tasks.list_tasks(user, closed=closed)]
    c = tasks.counts(user)
    counted = c["closed" if closed else "shared"] > 0
    try:
        tasks.get_task(task_id, user)
        by_id = True
    except tasks.TaskError as e:
        assert (str(e), e.status) == ("task_not_found", 404)
        by_id = False
    assert listed == counted == by_id
    return listed


def fails(code, fn, *args, status=None, **kw):
    with pytest.raises(tasks.TaskError) as e:
        fn(*args, **kw)
    assert str(e.value) == code
    if status:
        assert e.value.status == status


# ── Nähtavus ja teose elukäik ────────────────────────────────────────────────

@pytest.mark.parametrize("closed", [False, True])
def test_teose_kustutamine_ei_laienda_lugejaskonda(env, tmp_path, closed):
    t = make(INSIDER, person("a"), work_t("salajane"))["id"]
    if closed:
        tasks.close_task(t, INSIDER, "kept", "Eri isikud")

    def seis():
        return [sees(t, u, closed) for u in (EDITOR, INSIDER, ADMIN)]
    assert seis() == [False, True, True]
    shutil.move(env.root / "salajane", tmp_path / "trash")
    assert seis() == [False, False, True]
    assert [x["id"] for x in tasks.list_tasks(EDITOR, closed=closed, person_id="vutt:Pa")] == []
    # Taastamisel kehtivad taastatud metaandmete õigused.
    shutil.move(tmp_path / "trash", env.root / "salajane")
    assert seis() == [False, True, True]


def test_loetamatud_metaandmed_peidavad(env):
    t = make(EDITOR, work_t("avalik"))["id"]
    (env.root / "avalik" / "_metadata.json").write_text("{katki")
    assert not sees(t, EDITOR)
    assert sees(t, ADMIN)


def test_kaastooline_uhiseid_ei_nae(env):
    t = make(EDITOR, work_t("avalik"))["id"]
    assert not sees(t, CONTRIB)


def test_voeras_isiklik_on_404_koigis_toimingutes(env):
    t = make(EDITOR, private=True)["id"]
    for user in (ADMIN, INSIDER):
        assert tasks.list_tasks(user) == []
        assert tasks.counts(user) == {"mine": 0, "shared": 0, "closed": 0}
        for fn, *args in ((tasks.get_task,), (tasks.update_task, {"text": "x"}), (tasks.claim_task,),
                          (tasks.release_task,), (tasks.close_task, "done"), (tasks.reopen_task,),
                          (tasks.delete_task,)):
            fails("task_not_found", fn, t, user, *args, status=404)
    assert tasks.get_task(t, EDITOR)["text"] == "Kontrolli"


def test_isikliku_omanik_naeb_teksti_aga_mitte_kaotatud_teost(env):
    t = make(INSIDER, work_t("salajane"), private=True)["id"]
    got = tasks.get_task(t, {**INSIDER, "allowed_collections": []})
    assert got["text"] == "Kontrolli"
    assert got["targets"] == [{"kind": "work", "hidden": True}]


# ── Kirjutamisõigused ────────────────────────────────────────────────────────

def test_kaastooline_ei_saa_uhist_luua_ega_avaldada(env):
    fails("editor_required", make, CONTRIB, status=403)
    t = make(CONTRIB, private=True)
    assert t["can"]["publish"] is False
    fails("editor_required", tasks.update_task, t["id"], CONTRIB, {"private": False}, status=403)
    assert tasks.get_task(t["id"], CONTRIB)["private"] is True


@pytest.mark.parametrize("work_id", ["salajane", "lingiga", "puudub"])
@pytest.mark.parametrize("private", [False, True])
def test_nahtamatut_teost_ei_saa_siduda(env, work_id, private):
    fails("target_not_found", make, EDITOR, work_t(work_id), private=private, status=400)
    t = make(EDITOR, private=private)["id"]
    fails("target_not_found", tasks.update_task, t, EDITOR, {"targets": [work_t(work_id)]})


def test_can_add_jargib_lisamise_reeglit(env):
    assert tasks.can_add_to(EDITOR, work_id="avalik") and tasks.can_add_to(CONTRIB, person_id="vutt:Pa")
    assert tasks.can_add_to(INSIDER, work_id="lingiga")
    for work_id in ("lingiga", "salajane", "puudub"):
        assert not tasks.can_add_to(EDITOR, work_id=work_id)


def test_avaldamine_kontrollib_ka_muutmata_teoseid(env):
    t = make(INSIDER, work_t("salajane"), private=True)["id"]
    fails("target_not_found", tasks.update_task, t, {**INSIDER, "allowed_collections": []}, {"private": False})
    assert tasks.update_task(t, INSIDER, {"private": False})["private"] is False
    fails("cannot_make_private", tasks.update_task, t, INSIDER, {"private": True})


def test_teise_uhist_muudab_ainult_admin(env):
    t = make(EDITOR)["id"]
    fails("not_owner", tasks.update_task, t, INSIDER, {"text": "x"}, status=403)
    fails("not_owner", tasks.delete_task, t, INSIDER, status=403)
    assert tasks.update_task(t, ADMIN, {"text": "uus"})["text"] == "uus"
    tasks.delete_task(t, ADMIN)
    assert tasks.list_tasks(EDITOR) == []


@pytest.mark.parametrize("targets", ["x", [1], [{"kind": "muu"}], [{"kind": "work"}],
                                     [{"kind": "page", "work_id": "avalik", "stem": ["p1"]}],
                                     [{"kind": "person", "person_id": "../x"}], [person("a")] * 11])
def test_vigased_objektid(env, targets):
    with pytest.raises(tasks.TaskError):
        tasks.create_task(EDITOR, {"text": "x", "targets": targets})


# ── Olekud ───────────────────────────────────────────────────────────────────

def test_votmine_ja_vabastamine(env):
    t = make(EDITOR)["id"]
    assert tasks.claim_task(t, INSIDER)["assignee"]["username"] == "sees"
    fails("not_claimable", tasks.claim_task, t, EDITOR, status=409)
    fails("not_assignee", tasks.release_task, t, EDITOR, status=403)
    assert tasks.counts(INSIDER)["mine"] == 1
    assert tasks.release_task(t, ADMIN)["assignee"] is None


def test_lopetamine(env):
    t = make(EDITOR)["id"]
    fails("reason_required", tasks.close_task, t, INSIDER, "kept", " ")
    got = tasks.close_task(t, INSIDER, "kept", "Eri isikud")
    assert (got["status"], got["reason"], got["closed_by"]["username"]) == ("kept", "Eri isikud", "sees")
    fails("task_closed", tasks.close_task, t, EDITOR, "done", status=409)
    assert tasks.list_tasks(EDITOR) == []
    assert tasks.reopen_task(t, EDITOR)["reason"] is None


# ── Lehed ────────────────────────────────────────────────────────────────────

def split(env, old, new, history):
    d = env.root / "avalik"
    for ext in (".jpg", ".json"):
        (d / (old + ext)).unlink()
    for i, stem in enumerate(new):
        env.page(d, stem, i, split_from=history)
    return str(d)


def stems(task_id):
    return [(x["stem"], x["page"]) for x in tasks.get_task(task_id, EDITOR)["targets"]]


def test_poolituse_sunk_taastub_ebaonnestunud_kirjutusest(env, monkeypatch):
    from server.prosopography import relations
    monkeypatch.setattr(relations, "update_page_person_mentions", lambda *a: None)
    t = make(EDITOR, page_t("avalik", "p1"))["id"]
    d = split(env, "p1", ["v", "w"], ["p1"])

    def katki(*a):
        raise tasks.sqlite3.OperationalError("database is locked")
    with monkeypatch.context() as m:
        m.setattr(tasks, "_write_targets", katki)
        relations.refresh_work_mentions(d, "avalik", renamed={"p1": ["v", "w"]})
    assert tasks.get_task(t, EDITOR)["targets"][0]["stem"] == "p1"
    for _ in range(2):  # järgmine kutse ei tea `renamed`-ist midagi; kordus ei lisa viiteid
        relations.refresh_work_mentions(d, "avalik")
        assert stems(t) == [("v", 1), ("w", 2)]


def test_kaks_poolitust_enne_sunki(env):
    t = make(EDITOR, page_t("avalik", "p1"))["id"]
    split(env, "p1", ["v", "w"], ["p1"])
    d = split(env, "v", ["x", "y"], ["p1", "v"])
    tasks.sync_pages(d, "avalik")
    assert sorted(s for s, _ in stems(t)) == ["w", "x", "y"]


def test_kustutatud_leht_jaab_viiteks_ja_taastub(env):
    t = make(EDITOR, page_t("avalik", "p1"))["id"]
    d = env.root / "avalik"
    sisu = (d / "p1.json").read_text()
    (d / "p1.jpg").unlink()
    (d / "p1.json").unlink()
    tasks.sync_pages(str(d), "avalik")
    assert tasks.get_task(t, EDITOR)["targets"][0]["missing"] is True
    (d / "p1.jpg").write_bytes(b"")
    (d / "p1.json").write_text(sisu)
    assert stems(t) == [("p1", 1)]


# ── Isikute liitmine ─────────────────────────────────────────────────────────

def merge(env, source, target):
    env.persons.write(source, record_status="tombstone", merged_into=f"vutt:P{target}")
    tasks.sync_persons()


def test_liitmine_sulgeb_ainult_topeltkaardi_kontrolli(env):
    dup = make(EDITOR, person("a"), person("b"), check_kind="duplicate")["id"]
    muu = make(EDITOR, person("a"), person("b"))["id"]
    vana = make(EDITOR, person("a"), person("b"), check_kind="duplicate")["id"]
    tasks.close_task(vana, EDITOR, "kept", "Eri isikud")
    merge(env, "a", "b")
    got = tasks.get_task(dup, EDITOR)
    assert (got["status"], got["reason"]) == ("done", "merged")
    assert tasks.get_task(muu, EDITOR)["status"] == "open"
    assert [x["person_id"] for x in tasks.get_task(muu, EDITOR)["targets"]] == ["vutt:Pb"]
    got = tasks.get_task(vana, EDITOR)
    assert (got["status"], got["reason"]) == ("kept", "Eri isikud")


def test_liitmine_kolmandaga_jatab_kontrolli_lahti(env):
    t = make(EDITOR, person("a"), person("b"), check_kind="duplicate")["id"]
    merge(env, "a", "c")
    got = tasks.get_task(t, EDITOR)
    assert got["status"] == "open"
    assert [x["person_id"] for x in got["targets"]] == ["vutt:Pc", "vutt:Pb"]


def test_topeltkontroll_nouab_kaht_isikut(env):
    fails("invalid_check_kind", make, EDITOR, person("a"), check_kind="duplicate")


# ── Kontod ja API ────────────────────────────────────────────────────────────

def test_konto_kustutus(env, monkeypatch):
    for closed in (False, True):
        t = make(EDITOR, private=True)["id"]
        if closed:
            tasks.close_task(t, EDITOR, "done")
    oma = make(EDITOR)["id"]
    tasks.claim_task(oma, EDITOR)
    monkeypatch.setattr(tasks, "load_deleted_usernames", lambda: {"editor"})
    tasks.catch_up()
    with tasks._db() as db:
        rows = tasks._rows(db)
    assert [(r["id"], r["assignee"]) for r in rows] == [(oma, None)]


def test_konto_kustutamine_kutsub_koristust(env, backend_env):
    from server import auth
    make(EDITOR, private=True)
    ok, _ = auth.delete_user("editor", ADMIN)
    assert ok
    assert tasks.list_tasks(EDITOR) == []


def test_api(env, client, login):
    assert client.get("/tasks").status_code == 401
    h = {"Authorization": f"Bearer {login('editor', 'editorpass')}"}
    r = client.post("/tasks", json={"text": "Seo isik", "targets": [page_t("avalik", "p2")]}, headers=h)
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["targets"][0]["page"] == 2 and t["created_by"]["name"] == "Editor User"
    assert client.get("/tasks/counts", headers=h).json() == {"mine": 0, "shared": 1, "closed": 0}
    assert client.post(f"/tasks/{t['id']}/claim", headers=h).status_code == 200
    assert client.post(f"/tasks/{t['id']}/claim", headers=h).status_code == 409
    assert client.patch(f"/tasks/{t['id']}", json={"text": ""}, headers=h).status_code == 400
    assert client.post(f"/tasks/{t['id']}/close", json={"status": "done"}, headers=h).json()["status"] == "done"
    assert len(client.get("/tasks?closed=true&work_id=avalik", headers=h).json()["tasks"]) == 1
    assert client.get("/tasks?work_id=avalik", headers=h).json() == {"tasks": [], "can_add": True}
    assert client.delete(f"/tasks/{t['id']}", headers=h).status_code == 200
    assert client.get(f"/tasks/{t['id']}", headers=h).status_code == 404
