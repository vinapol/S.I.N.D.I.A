"""Planification dynamique HITL (LLM, sans templates)."""

from __future__ import annotations

from uuid import uuid4

from input.parse_guard import fast_path
from world import plan as wp
from world import plan_generate as pg


def test_detect_scenario_is_org_label():
    assert wp.detect_scenario("stabiliser le cpu") == "organisation"
    assert wp.detect_scenario("apprendre le code python") == "organisation"
    assert wp.detect_scenario("organiser ma semaine") == "organisation"


def test_is_plan_utterance_and_fast_path():
    assert wp.is_plan_utterance("prépare un plan pour baisser le cpu")
    i, p = fast_path("prépare un plan pour stabiliser la machine")
    assert i == "PLANIFY"
    assert "stabiliser" in (p.get("goal") or "").casefold()


def test_freeform_plan_utterance_urls_relations():
    msg = (
        "à partir de ce fichier récupère les adresses web "
        "et crée des relations"
    )
    assert wp.is_plan_utterance(msg)
    i, p = fast_path(msg)
    assert i == "PLANIFY"


def test_extract_sujet_ignores_a_partir_de():
    phrase = (
        "à partir du document « prospects_freelance » "
        "(id=98ca7f23-a86b-4603-a3e4-198d4a1523d6) fichier prospects_freelance.xlsx : "
        "dans ce fichier extrait les startup top priorité et note les dan un .md"
    )
    sujet = wp.extract_sujet_from_goal(phrase)
    assert sujet == "prospects_freelance"
    assert sujet.casefold() != "partir"
    assert wp.extract_sujet_from_goal("apprendre le code au lieu de rust") != "lieu"
    assert "partir" not in wp.extract_sujet_from_goal(
        "à partir de ce fichier analyse le graphe"
    ).casefold()


def test_validate_steps_rejects_unknown_tool():
    steps = pg.validate_steps(
        [
            {
                "kind": "bad",
                "label": "hack",
                "action": {"type": "tool", "name": "rm_rf", "args": {}},
            },
            {
                "kind": "ok",
                "label": "lire",
                "action": {
                    "type": "tool",
                    "name": "read_page",
                    "args": {"url": "https://example.com"},
                },
            },
        ]
    )
    assert len(steps) == 1
    assert steps[0]["action"]["name"] == "read_page"


def test_fast_plan_enrich_no_llm():
    steps, sim = wp.build_steps(
        "moise",
        "récupère les adresses web du fichier et crée des relations",
        "llm",
        doc_hints={"document_id": "doc-1", "filename": "sites.xlsx"},
    )
    assert sim and sim.get("source") == "fast_plan:v2"
    assert sim.get("plan_intent") == "doc_enrich_urls"
    assert len(steps) == 1
    assert steps[0]["action"]["type"] == "enrich_doc_urls"
    assert steps[0]["action"]["document_id"] == "doc-1"


def test_fast_plan_emails_not_web_crawl():
    steps, sim = wp.build_steps(
        "moise",
        "Dans ce document extrait les adresses mail des startup et ajoute les au graph de relation",
        "llm",
        doc_hints={
            "document_id": "b29e51f6-728b-46ae-8670-1f2c5aec356b",
            "filename": "extrait_tableur.md",
        },
    )
    assert sim and sim.get("source") == "fast_plan:v2"
    assert sim.get("plan_intent") == "doc_extract_emails"
    assert len(steps) == 1
    assert steps[0]["action"]["type"] == "fill_doc_relations"
    assert steps[0]["action"]["document_id"] == "b29e51f6-728b-46ae-8670-1f2c5aec356b"


def test_build_steps_from_llm_mock():
    def fake_llm(_uid, _goal, hints):
        return [
            {
                "kind": "enrich",
                "label": "Enrichir depuis le fichier",
                "action": {
                    "type": "enrich_doc_urls",
                    "document_id": hints.get("document_id") or "doc-1",
                    "max_urls": 2,
                },
            }
        ]

    steps, sim = wp.build_steps(
        "moise",
        "récupère les urls et crée des relations",
        "llm",
        doc_hints={"document_id": "doc-1"},
        llm_call=fake_llm,
    )
    assert sim and sim.get("source") == "llm_plan:v1"
    assert len(steps) == 1
    assert steps[0]["action"]["type"] == "enrich_doc_urls"
    assert steps[0]["action"]["document_id"] == "doc-1"


def test_build_steps_llm_failure_no_template():
    def boom(*_a, **_k):
        raise RuntimeError("llm down")

    steps, sim = wp.build_steps("moise", "organiser ma semaine", llm_call=boom)
    assert steps == []
    assert sim and "llm down" in str(sim.get("error") or "")


def test_propose_plan_llm_ok(monkeypatch):
    uid = f"plan-test-{uuid4().hex[:8]}"

    def fake_llm(_uid, _goal, _hints):
        return [
            {
                "kind": "note",
                "label": "Noter l'objectif",
                "action": {"type": "noop"},
            }
        ]

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", lambda *_a, **_k: None)
    # Exercer le chemin pending (auto testé dans test_plan_gate)
    monkeypatch.setenv("WORLD_PLAN_AUTO", "0")
    import world.plan_gate as gate

    monkeypatch.setattr(gate, "AUTO_ENABLED", False)

    res = wp.propose_plan(uid, "prépare un plan pour voir mon agenda", llm_call=fake_llm)
    assert res["ok"] is True
    pid = res["data"]["id"]
    assert res["data"]["scenario"] == "organisation"
    assert res["data"].get("source") == "llm_plan:v1"
    assert res["data"]["steps"][0]["action"]["type"] == "noop"

    listed = wp.list_plans(uid, statut="pending")
    assert any(p["id"] == pid for p in listed.get("data") or [])

    dec = wp.decide_plan(uid, pid, accept=True)
    assert dec["ok"] is True
    assert dec["data"]["statut"] in {"accepted", "executed"}

    from db import get_connection

    conn = get_connection()
    try:
        conn.execute("DELETE FROM world_plans WHERE user_id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()


def test_propose_plan_llm_fail_no_insert(monkeypatch):
    inserted = {"n": 0}

    class _BoomConn:
        def execute(self, *_a, **_k):
            inserted["n"] += 1
            raise AssertionError("INSERT world_plans ne doit pas être appelé")

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", lambda *_a, **_k: None)
    monkeypatch.setattr(wp, "get_connection", lambda: _BoomConn())

    def boom(*_a, **_k):
        raise RuntimeError("nope")

    res = wp.propose_plan("moise", "organiser ma semaine demain", llm_call=boom)
    assert res["ok"] is False
    assert inserted["n"] == 0
    assert "impossible" in (res.get("error") or "").casefold() or "nope" in (
        res.get("error") or ""
    )


def test_execute_enrich_doc_urls(monkeypatch):
    monkeypatch.setattr(
        pg,
        "resolve_document_text",
        lambda *_a, **_k: {
            "ok": True,
            "data": {
                "id": "d1",
                "filename": "sites.txt",
                "text": "Voir https://a.example et https://b.example",
            },
        },
    )

    pages = {"https://a.example": "Alpha startup biotech", "https://b.example": "Beta SaaS"}

    def fake_read(*, user_id, url):
        del user_id
        return {
            "ok": True,
            "url": url,
            "title": url,
            "data": [{"text": pages[url]}],
        }

    fills = []

    def fake_fill(*, user_id, content=None, query=None):
        del user_id, query
        fills.append(content)
        return {"ok": True, "stored": {"count": 1, "items": []}}

    monkeypatch.setattr("tools.web_read.read_page", fake_read)
    monkeypatch.setattr("tools.fill_relations.fill_relations", fake_fill)

    out = pg.execute_enrich_doc_urls(
        "moise", {"document_id": "d1", "max_urls": 2}
    )
    assert out["ok"] is True
    assert len(out["urls"]) == 2
    assert len(fills) == 2


def test_format_plan_reply():
    text = wp.format_plan_reply(
        {
            "ok": True,
            "data": {
                "id": "plan-abc",
                "goal": "x",
                "scenario": "organisation",
                "steps": [{"label": "pas 1"}],
            },
        }
    )
    assert "Plan prêt" in text
    assert "hitl-plan" in text
    assert "plan-abc" in text
    assert "pas 1" in text


def test_plan_infeasible_mars_refuse(monkeypatch):
    queued = {"n": 0}
    inserted = {"n": 0}

    def _no_queue(*_a, **_k):
        queued["n"] += 1
        return {"queued": True, "proposal": {"id": "should-not"}}

    class _BoomConn:
        def execute(self, *_a, **_k):
            inserted["n"] += 1
            raise AssertionError("INSERT world_plans ne doit pas être appelé")

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", _no_queue)
    monkeypatch.setattr(wp, "get_connection", lambda: _BoomConn())

    res = wp.propose_plan("moise", "un voyage sur Mars demain")
    assert res["ok"] is False
    assert res.get("infeasible") is True
    assert queued["n"] == 0
    assert inserted["n"] == 0
    reply = wp.format_plan_reply(res)
    assert "Je ne peux pas planifier ça" in reply
    assert res.get("alternative")


def test_plan_voyage_lyon_ok(monkeypatch):
    from world.plan_feasibility import assess_feasibility
    import world.plan_gate as gate

    assert assess_feasibility("un voyage à Lyon demain")["feasible"] is True

    monkeypatch.setattr(wp, "ACTIVE", True)
    monkeypatch.setattr(wp, "_queue_plan_action", lambda *_a, **_k: None)
    monkeypatch.setattr(gate, "AUTO_ENABLED", False)

    def fake_llm(*_a, **_k):
        return [{"kind": "note", "label": "réserver", "action": {"type": "noop"}}]

    class _FakeConn:
        def execute(self, *_a, **_k):
            class _R:
                def fetchone(self_inner):
                    return {
                        "id": "11111111-1111-1111-1111-111111111111",
                        "created_at": "t",
                    }

            return _R()

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(wp, "get_connection", lambda: _FakeConn())
    res = wp.propose_plan("moise", "un voyage à Lyon demain", llm_call=fake_llm)
    assert res["ok"] is True
    assert not res.get("infeasible")


def test_plan_rust_3_mois_ok():
    from world.plan_feasibility import assess_feasibility

    feas = assess_feasibility("apprendre Rust en 3 mois")
    assert feas["feasible"] is True


def test_parse_doc_hints_joint():
    hints = pg.parse_doc_hints(
        "[joint: sites.xlsx | id=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee] enrichis"
    )
    assert hints["document_id"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    assert "sites.xlsx" in hints["filename"]
