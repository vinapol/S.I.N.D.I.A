"""L2 — API lexiques : auth/CSRF, pas de user_id client, isolation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import core.lexicon_entries as entries
from auth.tokens import issue_token
from core.lexicons import reload


UID = "lex-api-u1"
UID2 = "lex-api-u2"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    entries.set_backend("memory")
    entries.clear_memory()
    reload()
    monkeypatch.setenv("AUTH_ENABLED", "0")
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    yield
    entries.clear_memory()
    reload()
    entries.set_backend("auto")


def _client():
    from app.factory import create_app

    return TestClient(create_app())


def test_list_and_create_and_decide():
    client = _client()
    listed = client.get("/lexicons")
    assert listed.status_code == 200
    body = listed.json()
    assert body["ok"] is True
    names = {i["name"] for i in body["items"]}
    assert "plan_infeasible" in names

    created = client.post(
        "/lexicons/plan_infeasible/candidates",
        json={"grp": "celestial", "value": "pluton", "op": "add"},
    )
    assert created.status_code == 200
    data = created.json()
    assert data["ok"] is True
    assert data["entry"]["statut"] == "pending"
    eid = data["entry"]["id"]

    cands = client.get("/lexicons/candidates")
    assert cands.status_code == 200
    assert any(i["id"] == eid for i in cands.json()["items"])

    decided = client.post(
        f"/lexicons/candidates/{eid}/decide",
        json={"accept": True},
    )
    assert decided.status_code == 200
    assert decided.json()["ok"] is True
    assert decided.json()["entry"]["statut"] == "active"

    detail = client.get("/lexicons/plan_infeasible")
    assert detail.status_code == 200
    celestial = detail.json()["groups"]["celestial"]
    assert any(v.casefold() == "pluton" for v in celestial)


def test_client_user_id_ignored_with_auth(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "1")
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)
    token = issue_token(UID, ttl_s=120, token_version=1)
    client = _client()

    created = client.post(
        "/lexicons/plan_infeasible/candidates",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "grp": "celestial",
            "value": "pluton",
            "op": "add",
            "user_id": UID2,  # doit être ignoré / réécrit
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["ok"] is True
    assert body["entry"]["user_id"] == UID

    # U2 ne voit pas
    token2 = issue_token(UID2, ttl_s=120, token_version=1)
    listed = client.get(
        "/lexicons/candidates",
        headers={"Authorization": f"Bearer {token2}"},
    )
    assert listed.status_code == 200
    assert listed.json()["items"] == []


def test_csrf_cookie_required_for_post(monkeypatch):
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient as SC

    from auth.config import COOKIE_NAME
    from auth.middleware import AuthMiddleware

    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)
    token = issue_token(UID, ttl_s=60, token_version=1)

    async def create(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[
            Route(
                "/lexicons/plan_infeasible/candidates",
                create,
                methods=["POST"],
            )
        ]
    )
    app.add_middleware(AuthMiddleware)
    client = SC(app)
    cookies = {COOKIE_NAME: token}
    denied = client.post(
        "/lexicons/plan_infeasible/candidates",
        cookies=cookies,
        json={"grp": "celestial", "value": "pluton"},
    )
    assert denied.status_code == 403

    ok = client.post(
        "/lexicons/plan_infeasible/candidates",
        cookies=cookies,
        headers={"X-SINDIA-Request": "1"},
        json={"grp": "celestial", "value": "pluton"},
    )
    assert ok.status_code == 200


def test_rollback_endpoint():
    client = _client()
    c = client.post(
        "/lexicons/plan_infeasible/candidates",
        json={"grp": "celestial", "value": "pluton"},
    ).json()
    client.post(
        f"/lexicons/candidates/{c['entry']['id']}/decide",
        json={"accept": True},
    )
    rb = client.post("/lexicons/plan_infeasible/rollback?to_version=0")
    assert rb.status_code == 200
    assert rb.json()["ok"] is True
