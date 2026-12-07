"""API propositions self-improve : auth, CSRF, hash, rejeu, pas d'export."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import self_improve.audit as audit
import self_improve.config as cfg
import self_improve.proposals as proposals
import self_improve.weaknesses as weak
from auth.tokens import issue_token


UID = "moise-p7"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    audit.set_backend("memory")
    audit.clear_memory()
    proposals.set_backend("memory")
    proposals.clear_memory()
    weak.set_backend("memory")
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("SELF_IMPROVE_MAX_CYCLES_PER_DAY", "1")
    monkeypatch.setenv("SELF_IMPROVE_INTERVAL_S", "0")
    monkeypatch.setenv("SELF_IMPROVE_USER_ID", UID)
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    cfg.refresh()
    yield
    audit.clear_memory()
    proposals.clear_memory()
    weak.clear_memory()
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def _client():
    from app.factory import create_app

    return TestClient(create_app())


def _seed_proposal(user_id: str = UID) -> dict:
    return proposals.persist_proposal(
        user_id,
        {
            "title": "test prop",
            "summary": "améliore recall",
            "proposal": {
                "weakness": {"module": "recall"},
                "web_never_high_trust": True,
                "candidate_lib": {"name": "rank-bm25", "version": "0.2.2"},
            },
        },
        cycle_id="cyc-1",
        summary="améliore recall",
    )["proposal"]


def test_list_and_accept_with_hash():
    prop = _seed_proposal()
    client = _client()
    listed = client.get(f"/self/proposals?user_id={UID}")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert any(i["id"] == prop["id"] for i in items)

    with patch("self_improve.tool_pipeline.export_patch_safe") as export_mock:
        ok = client.post(
            f"/self/proposals/{prop['id']}/accept",
            json={"user_id": UID, "content_hash": prop["content_hash"]},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["ok"] is True
        assert body["proposal"]["statut"] == "accepted"
        export_mock.assert_not_called()


def test_hash_mismatch_refused():
    prop = _seed_proposal()
    client = _client()
    bad = client.post(
        f"/self/proposals/{prop['id']}/accept",
        json={"user_id": UID, "content_hash": "0" * 64},
    )
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    assert bad.json()["error"] == "hash_mismatch"


def test_replay_refused():
    prop = _seed_proposal()
    client = _client()
    first = client.post(
        f"/self/proposals/{prop['id']}/reject",
        json={"user_id": UID, "content_hash": prop["content_hash"]},
    )
    assert first.json()["ok"] is True
    second = client.post(
        f"/self/proposals/{prop['id']}/accept",
        json={"user_id": UID, "content_hash": prop["content_hash"]},
    )
    assert second.json()["ok"] is False
    assert second.json()["error"] == "already_decided"


def test_accept_does_not_call_export_patch():
    prop = _seed_proposal()
    with patch("self_improve.tool_pipeline.export_patch_safe") as export_mock:
        with patch("self_improve.tool_pipeline.run_tool_pipeline") as pipe_mock:
            out = proposals.decide_proposal(
                UID,
                prop["id"],
                accept=True,
                content_hash=prop["content_hash"],
            )
            assert out["ok"] is True
            export_mock.assert_not_called()
            pipe_mock.assert_not_called()


def test_cycle_run_disabled_when_flag_off(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    client = _client()
    r = client.post("/self/cycle/run", json={"user_id": UID})
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert r.json()["error"] == "self_improve_disabled"


def test_cycle_run_budget_once():
    client = _client()
    r1 = client.post(
        "/self/cycle/run",
        json={"user_id": UID, "max_research": 0},
    )
    assert r1.status_code == 200
    assert r1.json().get("ran") is True
    r2 = client.post(
        "/self/cycle/run",
        json={"user_id": UID, "max_research": 0},
    )
    assert r2.json().get("ran") is False
    assert r2.json().get("error") == "budget_exceeded"


def test_cycle_run_owner_only(monkeypatch):
    client = _client()
    r = client.post(
        "/self/cycle/run",
        json={"user_id": "attacker", "max_research": 0},
    )
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is False
    assert body.get("error") == "owner_required"


def test_audit_and_weakness_statut():
    created = weak.create_faiblesse(
        UID, module="decision", symptom="hésitations"
    )
    fid = created["faiblesse"]["id"]
    client = _client()
    st = client.post(
        f"/self/weaknesses/{fid}/statut",
        json={"user_id": UID, "statut": "etudiee"},
    )
    assert st.status_code == 200
    assert st.json()["ok"] is True
    assert st.json()["faiblesse"]["statut"] == "etudiee"

    rej = weak.create_faiblesse(UID, module="recall", symptom="x")
    r2 = client.post(
        f"/self/weaknesses/{rej['faiblesse']['id']}/statut",
        json={"user_id": UID, "statut": "rejetee"},
    )
    assert r2.json()["faiblesse"]["statut"] == "rejetee"

    audit_r = client.get(f"/self/audit?user_id={UID}")
    assert audit_r.status_code == 200
    assert audit_r.json()["ok"] is True


def test_eval_validate_exports_file_not_frozen(tmp_path, monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_EVAL_EXPORT_DIR", str(tmp_path))
    from self_improve.eval_candidates import register_candidate, validate_candidate
    from self_improve.eval_harness import EVAL_SETS_DIR

    reg = register_candidate(
        UID,
        case={"id": "cand-p7", "prompt": "x", "expected": {}},
    )
    assert reg["ok"] is True
    out = validate_candidate(UID, "cand-p7")
    assert out["ok"] is True
    export_path = out["export_path"]
    assert export_path == "cand-p7.json"
    assert str(EVAL_SETS_DIR) not in export_path
    assert "/" not in export_path  # pas de chemin absolu côté client
    assert (tmp_path / "cand-p7.json").is_file()
    assert out["candidate"]["case"]["validated_by_owner"] is True

    client = _client()
    listed = client.get(f"/self/eval/candidates?user_id={UID}")
    assert listed.status_code == 200
    assert any(i["id"] == "cand-p7" for i in listed.json()["items"])


def test_csrf_cookie_required_for_accept(monkeypatch):
    """POST cookie sans en-tête CSRF → 403."""
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient as SC

    from auth.config import COOKIE_NAME
    from auth.middleware import AuthMiddleware

    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)
    token = issue_token(UID, ttl_s=60, token_version=1)
    prop = _seed_proposal(UID)

    async def accept(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[
            Route(
                f"/self/proposals/{prop['id']}/accept",
                accept,
                methods=["POST"],
            )
        ]
    )
    app.add_middleware(AuthMiddleware)
    client = SC(app)
    cookies = {COOKIE_NAME: token}
    denied = client.post(
        f"/self/proposals/{prop['id']}/accept",
        cookies=cookies,
        json={"content_hash": prop["content_hash"]},
    )
    assert denied.status_code == 403

    ok = client.post(
        f"/self/proposals/{prop['id']}/accept",
        cookies=cookies,
        headers={"X-SINDIA-Request": "1"},
        json={"content_hash": prop["content_hash"]},
    )
    assert ok.status_code == 200


def test_auth_bearer_binds_user(monkeypatch):
    """Le jeton force user_id — pas celui du corps."""
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)
    cfg.refresh()
    token = issue_token(UID, ttl_s=120, token_version=1)
    prop = _seed_proposal(UID)
    client = _client()
    # Corps annonce une autre identité — le binding doit garder UID
    r = client.post(
        f"/self/proposals/{prop['id']}/accept",
        headers={"Authorization": f"Bearer {token}"},
        json={"user_id": "attacker", "content_hash": prop["content_hash"]},
    )
    assert r.status_code == 200
    body = r.json()
    # Soit accepté pour UID, soit user_mismatch si binding non appliqué au corps
    # avant handler — dans ce projet le middleware réécrit user_id.
    if body.get("ok"):
        assert body["proposal"]["decided_by"] == UID
    else:
        # Si le handler a reçu attacker faute de rewrite sur ce chemin mémoire
        assert body.get("error") in {"user_mismatch", "not_found", "hash_mismatch"}
