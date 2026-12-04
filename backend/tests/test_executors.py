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


def test_outcome_keeps_status_and_adds_comparison(monkeypatch):
    stored = {}

    def write(path, content):
        stored[str(path)] = content
        return {"ok": True}

    monkeypatch.setattr("world.executors._write_text", write)
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))
    action = action_for_goal("créer une note bilan : tout va bien", "organisation")
    queued = submit_action("ada", action, assemble())
    pred = queued["proposal"]["prediction"]
    assert pred and pred["basis"] == "prior" and pred["expected_add"]
    assert "Je m'attends à" in queued["proposal"]["summary"]
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    outcome = decided["outcome"]
    assert outcome["status"] == "success"
    assert outcome["comparison"]["class"] == "confirmed"
    assert outcome["comparison"]["surprise_bits"] < 1.0


def test_machine_action_comparison_is_unverifiable():
    plan = preview_for("reduire_ram", "u")
    out = execute_and_verify({"name": "reduire_ram", "user_id": "u", "execution": plan, "add": []})
    assert out["status"] == "model_only"
    assert out["comparison"]["class"] == "unverifiable"


def test_run_failure_is_not_a_wrong_prediction(monkeypatch):
    monkeypatch.setattr("world.executors._run_pytest", lambda path: {"ok": False, "error": "pytest absent"})
    monkeypatch.setattr("world.executors._write_text", lambda p, c: {"ok": False, "error": "disque"})
    monkeypatch.setattr("world.executors._read_text", lambda path: None)
    action = action_for_goal("lancer les tests backend/tests/test_compare.py", "code")
    queued = submit_action("ada", action, assemble())
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    assert decided["outcome"]["status"] == "failed"
    assert decided["outcome"]["comparison"]["class"] == "run_failed"


def test_world_snapshots_feed_side_effects(monkeypatch):
    import world.monde_hitl as hitl

    stored = {}
    worlds = iter(
        [
            assemble(graph={"instances": set()}),
            assemble(graph={"instances": {("intrus", "ensemble")}}),
        ]
    )
    monkeypatch.setattr("world.executors._write_text", lambda p, c: stored.update({str(p): c}) or {"ok": True})
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))
    monkeypatch.setattr(hitl, "_observe_world", lambda uid: next(worlds))
    action = action_for_goal("créer une note intrus : rien", "organisation")
    queued = submit_action("ada", action, assemble())
    decided = decide_proposal("ada", queued["proposal"]["id"], accept=True, writers=_writers())
    comp = decided["outcome"]["comparison"]
    assert decided["outcome"]["status"] == "success"
    assert comp["side_effects"] is True
    assert comp["side_effect_atoms"][0]["args"] == ["intrus", "ensemble"]


def test_submit_action_passive_drift_explained(monkeypatch):
    """Intégration : explains passive → check drift_explained, status inchangé (vocabulaire)."""
    import world.monde_hitl as hitl
    import world.passive_transitions as pt

    uid = "test-exec-passive"
    stored = {}
    monkeypatch.setattr("world.executors._write_text", lambda p, c: stored.update({str(p): c}) or {"ok": True})
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))

    # Entraîne une dérive mail pour explains (hors chemin action).
    for i in range(8):
        pt.observe(
            uid,
            [{"domain": "digital", "pred": "slot", "args": ["mail.pending_total"], "value": 10 + i}],
            source="train",
            now=1_800_000_000.0 + i * 3600,
        )

    before = assemble(digital={"slots": {"mail.pending_total": {"value": 18, "confidence": 1}}})
    after = assemble(
        digital={"slots": {"mail.pending_total": {"value": 19, "confidence": 1}}},
        graph={"instances": set()},
    )
    worlds = iter([before, after])
    monkeypatch.setattr(hitl, "_observe_world", lambda u: next(worlds))

    action = action_for_goal("créer une note passif : ok", "organisation")
    queued = submit_action(uid, action, before)
    assert queued["queued"] is True
    pred = queued["proposal"]["prediction"]
    assert "expected_passive" in pred
    decided = decide_proposal(uid, queued["proposal"]["id"], accept=True, writers=_writers())
    outcome = decided["outcome"]
    assert outcome["status"] in {"success", "partial", "failed", "model_only"}
    comp = outcome["comparison"]
    assert "n_drift_explained" in comp
    assert "passive_changes" in comp
