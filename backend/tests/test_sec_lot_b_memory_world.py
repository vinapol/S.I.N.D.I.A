"""Lot B — F1 F2 F5–F9 F18 F19 F32 F33."""

from __future__ import annotations

import shutil

import pytest

from memory.conflicts import _conflict_between, signature
from ide.batterie_cap13 import CASES, score_cap13
from ide.paths import PathError
from ide.project_notes import save_notes
from session import code_edit


def test_f1_client_results_ignored_outside_runner(monkeypatch):
    monkeypatch.setattr("ide.batterie_cap13._testing_context", lambda: False)
    monkeypatch.setattr("ide.batterie_cap13.podman_ready", lambda: True)
    out = score_cap13(results={cid: 2 for cid, _ in CASES})
    assert out["score"] == 0
    assert all(r["score"] == 0 for r in out["results"])


def test_f1_runner_scores_server_side(monkeypatch):
    monkeypatch.setattr("ide.batterie_cap13.podman_ready", lambda: True)

    def runner():
        return {cid: 2 for cid, _ in CASES}

    out = score_cap13(runner=runner)
    assert out["score"] == 10


def test_f1_non_numeric_coerced(monkeypatch):
    monkeypatch.setattr("ide.batterie_cap13.podman_ready", lambda: True)
    out = score_cap13(runner=lambda: {"13.1": "nope", "13.2": 2})
    assert out["results"][0]["score"] == 0
    assert out["results"][1]["score"] == 2


def test_f2_slug_invalid_refused():
    out = save_notes("../etc", "u1", {"stack": "x"}, explicit_user=True)
    assert out.get("ok") is False
    assert out.get("error") == "slug_invalide"


def test_f5_health_public_under_auth(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.handlers.health.health import health
    from auth.bind_user import reset_bound_user, set_bound_user

    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    app = FastAPI()
    app.add_api_route("/health", health, methods=["GET"])
    client = TestClient(app)

    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}

    tok = set_bound_user("moise")
    try:
        r2 = client.get("/health")
        # ContextVar may not propagate via TestClient middleware — handler
        # lit peek_bound_user dans le même thread si on appelle directement.
    finally:
        reset_bound_user(tok)

    from starlette.requests import Request

    scope = {"type": "http", "method": "GET", "path": "/health", "headers": []}
    req = Request(scope)
    tok = set_bound_user("moise")
    try:
        detail = health(req)
    finally:
        reset_bound_user(tok)
    assert detail["status"] == "ok"
    assert "tool_index" in detail
    assert "layers" in detail


def test_f6_polarity_est_vs_est_un():
    a = signature("Paris ≠ capitale")
    b = signature("Paris est une capitale")
    assert a and b
    assert _conflict_between(a, b, source_a="web", source_b="web") is True


def test_f7_chat_message_max_length():
    from pydantic import ValidationError

    from api.schemas import ChatRequest

    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 9000)


def test_f8_plan_infeasible_remove_refused():
    from core.lexicon_entries import create_candidate
    import core.lexicon_entries as le

    le.set_backend("memory")
    le.clear_memory()
    out = create_candidate(
        "u-f8",
        lexicon="plan_infeasible",
        grp="celestial",
        value="mars",
        op="remove",
        source="user_chat",
    )
    assert out.get("ok") is False
    assert out.get("error") == "remove_refuse"


def test_f8_kepler_in_celestial():
    from core.lexicons import get_lexicon

    lex = get_lexicon("plan_infeasible", user_id=None)
    celestial = {x.casefold() for x in lex.groups.get("celestial", frozenset())}
    assert "kepler" in celestial
    assert any("kepler" in x for x in celestial)


def test_f18_learn_recipe_no_llm_glue(monkeypatch):
    calls: list[dict] = []

    def fake_learn(user_id, **kwargs):
        calls.append(kwargs)
        return {"ok": True}

    monkeypatch.setattr("world.compose_graph.learn_recipe", fake_learn)
    # apply_pending path uses empty glue — vérifier le source
    src = open(code_edit.__file__, encoding="utf-8").read()
    assert 'glue=""' in src
    assert 'hypothesis=""' in src


def test_f19_env_diff_mentions_password_rotation():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "scripts" / "env-diff.sh").read_text(
        encoding="utf-8"
    )
    assert "POSTGRES_PASSWORD" in text
    assert "rotation" in text.casefold() or "rotator" in text


def test_f32_proposals_ignore_client_digital(monkeypatch):
    from api.handlers.world.monde_proposals_api import (
        MondeProposalBody,
        monde_proposals_submit,
    )

    seen: list[str] = []

    def fake_live(uid):
        seen.append(uid)
        return {"digital": {"cpu_pct": 1.0}, "graph": {}, "physical": []}

    def fake_submit(uid, action, monde):
        return {"ok": True, "monde_digital": monde.get("digital"), "uid": uid}

    monkeypatch.setattr("world.monde.assemble_live", fake_live)
    monkeypatch.setattr("world.monde_hitl.submit_action", fake_submit)
    monkeypatch.setattr(
        "world.monde_hitl.atom_from_dict",
        lambda d: d,
    )
    monkeypatch.setattr(
        "world.monde.Action",
        lambda name, **kw: type("A", (), {"name": name})(),
    )

    body = MondeProposalBody(
        user_id="u1",
        name="test",
        digital={"cpu_pct": 99.0},
        graph={"subsets": [["a", "b"]]},
    )
    out = monde_proposals_submit(body)
    assert seen == ["u1"]
    assert out["ok"] is True
    assert out["monde_digital"] == {"cpu_pct": 1.0}


def test_f33_ingest_defaults_doc_upload():
    from api.handlers.memory.memory_ingest import memory_ingest
    from api.schemas import MemoryIngestRequest

    src = open(
        __import__("api.handlers.memory.memory_ingest", fromlist=["x"]).__file__,
        encoding="utf-8",
    ).read()
    assert 'channel="doc"' in src
    assert "doc:upload" in src or 'claimed or "upload"' in src
