"""Exécuteurs : effets mockés, métriques machine hors cible, monde = observation."""

from __future__ import annotations

from pathlib import Path

from world.executors import execute_and_verify, known_executors, preview_for
from world.monde import Action, Atom, assemble
from world.monde_hitl import (
    clear_proposals,
    decide_proposal,
    list_proposals,
    set_queue_backend,
    submit_action,
)
from world.plan_actions import action_for_goal


def setup_function():
    set_queue_backend("memory")
    clear_proposals()


def _writers():
    calls = []

    def wrap(name):
        def _fn(*args, **kwargs):
            calls.append(name)
            return {"ok": True}

        return _fn

    writers = {
        name: wrap(name)
        for name in (
            "add_instance", "add_subset", "add_negative", "add_pair",
            "delete_instance", "delete_subset", "delete_pair",
        )
    }
    writers["calls"] = calls
    return writers


def test_registry_drops_machine_actions():
    names = set(known_executors())
    for gone in ("reduire_cpu", "reduire_ram", "verifier_batterie", "traiter_mails"):
        assert gone not in names
    for kept in (
        "ajouter_fait", "corriger_fait", "verifier_fait",
        "classer_mails", "archiver_mails", "etiqueter_mails",
        "creer_note", "deplacer_fichier", "resumer_document",
        "creer_rappel", "supprimer_rappel", "explorer_code", "lancer_tests",
    ):
        assert kept in names


def test_source_never_kills_or_renices():
    import world.executors as ex

    text = Path(ex.__file__).read_text(encoding="utf-8")
    for token in (
        ".kill(", ".terminate(", "gc.collect(", "proc.nice", "psutil",
        "os.remove", ".unlink(", "rmtree",
    ):
        assert token not in text


def test_machine_goals_are_not_actions():
    assert action_for_goal("baisser le cpu", "organisation") is None
    assert action_for_goal("libérer la mémoire vive", "organisation") is None
    assert action_for_goal("vérifier la batterie", "organisation") is None
    plan = preview_for("reduire_cpu", "u")
    assert plan["model_only"] is True
    out = execute_and_verify({"name": "reduire_cpu", "user_id": "u", "execution": plan, "add": []})
    assert out["status"] == "model_only"
    assert out["run"] is None


def test_fact_is_asserted_with_source_and_not_via_generic_writer(monkeypatch):
    seen = {}

    def fake_assert(user_id, kind, left, right, source):
        seen["call"] = (user_id, kind, left, right, source)
        return {"ok": True}

    monkeypatch.setattr("world.executors._assert_fact", fake_assert)
    monkeypatch.setattr("world.executors._read_fact", lambda *a: "hitl:owner")
    action = action_for_goal("ajouter le fait Platon est un humain", "organisation")
    queued = submit_action("ada", action, assemble())
    assert "assert_instance(platon, humain)" in queued["proposal"]["summary"]
    assert "contradiction" in queued["proposal"]["summary"]
    writers = _writers()
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=writers)
    assert seen["call"] == ("ada", "in", "platon", "humain", "hitl:owner")
    assert writers["calls"] == []
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == "hitl:owner"


def test_contradiction_is_refused_before_assert(monkeypatch):
    called = []
    monkeypatch.setattr(
        "world.executors._assert_fact",
        lambda *a, **k: called.append(a) or {"ok": True},
    )
    monde = assemble(graph={"negatives": {("not_instance", "platon", "humain")}})
    action = action_for_goal("ajouter le fait Platon est un humain", "organisation")
    queued = submit_action("ada", action, monde)
    assert queued["queued"] is False
    assert called == []


def test_verify_fact_attaches_search_source(monkeypatch):
    monkeypatch.setattr(
        "world.executors._search",
        lambda user_id, query: {
            "ok": True,
            "data": [
                {"title": "A", "url": "https://a.example/platon"},
                {"title": "A bis", "url": "https://www.a.example/autre"},
                {"title": "B", "url": "https://b.example/platon"},
                {"title": "C", "url": "https://c.example/platon"},
                {"title": "D", "url": "https://d.example/platon"},
            ],
        },
    )
    seen = {}

    def fake_assert(*args):
        seen["call"] = args
        return {"ok": True}

    monkeypatch.setattr("world.executors._assert_fact", fake_assert)
    provenance = (
        "web:https://a.example/platon | web:https://b.example/platon | "
        "web:https://c.example/platon"
    )
    monkeypatch.setattr("world.executors._read_fact", lambda *a: provenance)
    action = action_for_goal("vérifier le fait Platon est un humain", "organisation")
    queued = submit_action("ada", action, assemble())
    summary = queued["proposal"]["summary"]
    assert "https://a.example/platon" in summary
    assert "https://b.example/platon" in summary
    assert "https://c.example/platon" in summary
    assert "d.example" not in summary
    assert "www.a.example" not in summary
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert seen["call"][4] == provenance
    assert decided["outcome"]["status"] == "success"
    assert [item["domain"] for item in decided["outcome"]["sources"]] == [
        "a.example",
        "b.example",
        "c.example",
    ]


def test_verify_without_source_does_not_write(monkeypatch):
    monkeypatch.setattr("world.executors._search", lambda *a, **k: {"ok": True, "data": []})
    called = []
    monkeypatch.setattr(
        "world.executors._assert_fact",
        lambda *a, **k: called.append(a) or {"ok": True},
    )
    action = action_for_goal("vérifier le fait Platon est un humain", "organisation")
    queued = submit_action("ada", action, assemble())
    assert queued["proposal"]["execution"]["model_only"] is True
    decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert called == []


def test_mail_lists_messages_and_reject_does_nothing(monkeypatch):
    monkeypatch.setattr(
        "world.executors._list_mail",
        lambda user_id, kind: {
            "ok": True,
            "data": [{
                "id": "m1",
                "item_id": "row-1",
                "from": "ada@exemple.test",
                "subject": "Facture mars",
                "guess": "incertain",
            }],
        },
    )
    applied = []
    monkeypatch.setattr(
        "world.executors._apply_mail",
        lambda kind, row, extra: applied.append((kind, row["item_id"], extra)) or {"ok": True},
    )
    action = action_for_goal("classer les mails comme utiles", "mail")
    queued = submit_action("ada", action, assemble())
    summary = queued["proposal"]["summary"]
    assert "Facture mars" in summary
    assert "ada@exemple.test" in summary
    assert "row-1" in summary
    assert "set_guess" in summary
    decide_proposal("ada", queued["proposal"]["id"], accept=False, writers=_writers())
    assert applied == []


def test_archive_uses_mail_archive_on_listed_ids(monkeypatch):
    monkeypatch.setattr(
        "world.executors._list_mail",
        lambda user_id, kind: {
            "ok": True,
            "data": [{"id": "m9", "from": "bob@exemple.test", "subject": "Pub", "labels": ["INBOX"]}],
        },
    )
    applied = []
    monkeypatch.setattr(
        "world.executors._apply_mail",
        lambda kind, row, extra: applied.append(kind) or {"ok": True},
    )
    monkeypatch.setattr("world.executors._read_mail", lambda kind, row: "archived")
    action = action_for_goal("archiver les mails", "mail")
    queued = submit_action("ada", action, assemble())
    assert "mail_archive(m9)" in queued["proposal"]["summary"]
    assert "Pas d'envoi" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert applied == ["archiver"]
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == "archived"


def test_note_preview_names_path_and_keeps_observed_hash(monkeypatch):
    stored = {}

    def write(path, content):
        stored[str(path)] = content
        return {"ok": True, "path": str(path)}

    monkeypatch.setattr("world.executors._write_text", write)
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))
    action = action_for_goal("créer une note courses : lait et pain", "organisation")
    queued = submit_action("ada", action, assemble())
    summary = queued["proposal"]["summary"]
    assert "courses.txt" in summary
    assert "data/notes" in summary
    assert "Aucune suppression" in summary
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == decided["outcome"]["checks"][0]["expected"]
    assert stored


def test_move_outside_notes_is_model_only(monkeypatch):
    called = []
    monkeypatch.setattr(
        "world.executors._move_path",
        lambda src, dest: called.append((src, dest)) or {"ok": True},
    )
    action = Action(
        "deplacer_fichier",
        add=(Atom("digital", "file", ("../../etc/passwd",), "from:secret.txt"),),
    )
    queued = submit_action("ada", action, assemble())
    assert queued["proposal"]["execution"]["model_only"] is True
    decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert called == []


def test_calendar_without_integration_is_model_only(monkeypatch):
    monkeypatch.setattr("world.executors._calendar_ready", lambda: (False, "GOOGLE_INTEGRATIONS=0"))
    called = []
    monkeypatch.setattr(
        "world.executors._calendar_create",
        lambda *a, **k: called.append(a) or {"ok": True},
    )
    action = action_for_goal("rappel standup 2026-12-05T09:00", "organisation")
    queued = submit_action("ada", action, assemble())
    assert queued["proposal"]["execution"]["model_only"] is True
    assert "Aucun événement" in queued["proposal"]["summary"]
    decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert called == []


def test_calendar_creates_only_the_named_event(monkeypatch):
    monkeypatch.setattr("world.executors._calendar_ready", lambda: (True, ""))
    monkeypatch.setattr(
        "world.executors._calendar_create",
        lambda user_id, title, start: {
            "ok": True,
            "id": "evt-9",
            "title": title,
            "start": start,
        },
    )
    monkeypatch.setattr("world.executors._calendar_seen", lambda *a, **k: True)
    action = action_for_goal("rappel standup 2026-12-05T09:00", "organisation")
    queued = submit_action("ada", action, assemble())
    assert "agenda_create" in queued["proposal"]["summary"]
    assert "standup" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == "2026-12-05T09:00"
    assert decided["outcome"]["event_id"] == "evt-9"
    assert "evt-9" in " ".join(decided["outcome"]["notes"])


def test_explore_starts_only_on_approve(monkeypatch):
    state = {"active": False}

    monkeypatch.setattr(
        "world.executors._explore_status",
        lambda: {"active": state["active"], "targets": ["backend"]},
    )

    def start(targets):
        state["active"] = True
        return {"ok": True, "targets": targets}

    monkeypatch.setattr("world.executors._explore_start", start)
    action = action_for_goal("explorer le code", "code")
    queued = submit_action("ada", action, assemble())
    assert state["active"] is False
    assert "exploration.engine.start()" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert state["active"] is True
    assert decided["outcome"]["status"] == "success"


def test_pytest_report_records_counts(monkeypatch):
    stored = {}

    def write(path, content):
        stored[str(path)] = content
        return {"ok": True}

    monkeypatch.setattr("world.executors._run_pytest", lambda path: {"ok": True, "passed": 4, "failed": 1})
    monkeypatch.setattr("world.executors._write_text", write)
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))
    action = action_for_goal(
        "lancer les tests backend/tests/test_compare.py",
        "code",
    )
    queued = submit_action("ada", action, assemble())
    assert "pytest backend/tests/test_compare.py" in queued["proposal"]["summary"]
    assert "passed" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == "passed=4 failed=1"


def test_move_enqueues_one_inverse(monkeypatch):
    from pathlib import Path

    files = {"a.txt": "bonjour\n"}

    def read(path):
        return files.get(Path(path).name)

    def move(src, dest):
        files[Path(dest).name] = files.pop(Path(src).name, "bonjour\n")
        return {"ok": True, "path": str(dest)}

    monkeypatch.setattr("world.executors._read_text", read)
    monkeypatch.setattr("world.executors._move_path", move)
    action = Action(
        "deplacer_fichier",
        add=(Atom("digital", "file", ("b.txt",), "from:a.txt"),),
    )
    queued = submit_action("ada", action, assemble())
    assert "chemin inverse" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "success"
    pending = list_proposals("ada")["data"]
    assert len(pending) == 1
    undo = pending[0]
    assert "Annuler" in undo["summary"]
    assert undo["add"][0]["high"] == "undo"
    assert "b.txt" in undo["summary"] and "a.txt" in undo["summary"]
    second = decide_proposal("ada", undo["id"], accept=True, writers=_writers())
    assert second["outcome"]["status"] == "success"
    assert list_proposals("ada")["count"] == 0
    assert "undo_proposal" not in second


def test_delete_event_observes_absence(monkeypatch):
    state = {"found": True}
    monkeypatch.setattr("world.executors._calendar_ready", lambda: (True, ""))

    def get(user_id, event_id):
        return {
            "ok": True,
            "found": state["found"],
            "id": event_id,
            "title": "standup",
            "start": "2026-12-05T09:00",
        }

    def delete(user_id, event_id):
        state["found"] = False
        return {"ok": True, "id": event_id}

    monkeypatch.setattr("world.executors._calendar_get", get)
    monkeypatch.setattr("world.executors._calendar_delete", delete)
    action = action_for_goal("supprimer le rappel evt-9", "organisation")
    assert action is not None and action.name == "supprimer_rappel"
    queued = submit_action("ada", action, assemble())
    assert "agenda_delete(evt-9)" in queued["proposal"]["summary"]
    assert "standup" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "success"
    assert decided["outcome"]["checks"][0]["observed"] == "absent"


def test_project_and_env_roots_stay_inside(tmp_path, monkeypatch):
    from world.executors import resolve_allowed

    proj = tmp_path / "repo"
    proj.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    (proj / "escape").symlink_to(outside / "secret.txt")
    extra = tmp_path / "archivebox"
    extra.mkdir()
    monkeypatch.setattr(
        "world.executors._active_project_root",
        lambda user_id=None: proj.resolve(),
    )
    monkeypatch.setenv("SINDIA_FILE_ROOTS", str(extra))
    note = resolve_allowed("projet/note.txt", kind="notes", user_id="ada")
    assert note == (proj / "note.txt").resolve()
    boxed = resolve_allowed("archivebox/note.txt", kind="notes", user_id="ada")
    assert boxed == (extra / "note.txt").resolve()
    assert resolve_allowed("projet/../outside/secret.txt", kind="notes", user_id="ada") is None
    assert resolve_allowed("projet/escape", kind="notes", user_id="ada") is None
    assert resolve_allowed("/etc/passwd", kind="notes", user_id="ada") is None
    action = Action(
        "creer_note",
        add=(Atom("digital", "file", ("projet/note.txt",), "hello"),),
    )
    queued = submit_action("ada", action, assemble())
    assert str(proj / "note.txt") in queued["proposal"]["summary"]
    assert queued["proposal"]["execution"]["model_only"] is False
