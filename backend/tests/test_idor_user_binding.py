"""C1 — le user_id du client ne peut pas sortir du sujet du jeton."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.requests import Request as StarletteRequest

from auth.bind_user import current_user, rewrite_body, rewrite_query
from auth.middleware import AuthMiddleware, _is_public
from auth.tokens import issue_token

_ROOT = Path(__file__).resolve().parents[1]
_ROUTERS = _ROOT / "api" / "routers"
_ROUTE_RE = re.compile(
    r"add_api_route\(\s*['\"]([^'\"]+)['\"]\s*,.*?methods=\[([^\]]+)\]",
    re.S,
)
_SECRET = "test-only-hmac-secret"


def _enable_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SECRET", _SECRET)
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr(
        "auth.users.get_user",
        lambda uid: {
            "user_id": uid,
            "active": True,
            "token_version": 0,
            "display_name": uid,
        },
    )
    from auth.revoke import clear_memory_for_tests

    clear_memory_for_tests()


def _routes() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for path in sorted(_ROUTERS.glob("*.py")):
        if path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8")
        for match in _ROUTE_RE.finditer(text):
            url = match.group(1)
            methods = re.findall(r"['\"]([A-Z]+)['\"]", match.group(2))
            for method in methods:
                if method in {"HEAD", "OPTIONS"}:
                    continue
                found.append((method, url))
    return found


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> str:
    _enable_auth(monkeypatch)
    return issue_token("attacker", token_version=0)


def test_rewrite_query_replaces_and_injects():
    assert b"user_id=attacker" in rewrite_query(b"user_id=victim&q=1", "attacker")
    assert b"user_id=victim" not in rewrite_query(b"user_id=victim", "attacker")
    forced = rewrite_query(b"q=1", "attacker")
    assert b"user_id=attacker" in forced and b"q=1" in forced


def test_rewrite_json_body_overwrites_foreign_id():
    raw = json.dumps({"user_id": "victim", "content": "secret"}).encode()
    rewritten, content_type = rewrite_body(raw, "application/json", "attacker")
    out = json.loads(rewritten)
    assert content_type is None
    assert out["user_id"] == "attacker"
    assert out["content"] == "secret"
    plus, _ctype = rewrite_body(raw, "application/merge-patch+json", "attacker")
    assert json.loads(plus)["user_id"] == "attacker"


def test_current_user_requires_token_when_auth_on(monkeypatch: pytest.MonkeyPatch):
    _enable_auth(monkeypatch)
    empty = StarletteRequest({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})
    with pytest.raises(Exception) as exc:
        current_user(empty)
    assert getattr(exc.value, "status_code", None) == 401
    bound = StarletteRequest(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "state": {"user_id": "attacker"},
        }
    )
    assert current_user(bound) == "attacker"


def test_current_user_defaults_when_auth_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    empty = StarletteRequest({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})
    assert current_user(empty)


def _echo_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    async def echo(request: Request, user_id: str = "UNSET"):
        raw = await request.body()
        body = None
        if raw:
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = raw.decode("utf-8", "replace")
        return {
            "user_id": user_id,
            "query": request.query_params.get("user_id"),
            "body": body,
        }

    seen: set[tuple[str, str]] = set()
    for method, path in _routes():
        key = (method, path)
        if key in seen:
            continue
        seen.add(key)
        app.add_api_route(path, echo, methods=[method])
    return app


def test_every_route_binds_user_id_to_token(token: str):
    routes = _routes()
    assert len(routes) >= 150, len(routes)
    app = _echo_app()
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    checked = 0
    for method, path in routes:
        url = _fill(path)
        kwargs: dict = {"headers": headers}
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            kwargs["json"] = {"user_id": "victim", "content": "x"}
        else:
            kwargs["params"] = {"user_id": "victim"}
        response = client.request(method, url, **kwargs)
        if _is_public(path):
            assert response.status_code != 401, path
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                body = response.json().get("body") or {}
                if isinstance(body, dict) and "user_id" in body:
                    assert body["user_id"] == "victim", path
            continue
        assert response.status_code == 200, (path, method, response.status_code, response.text)
        payload = response.json()
        assert payload["user_id"] == "attacker", (method, path, payload)
        assert payload["query"] == "attacker", (method, path, payload)
        if isinstance(payload.get("body"), dict):
            assert payload["body"]["user_id"] == "attacker", (method, path, payload)
            assert "victim" not in json.dumps(payload["body"])
        checked += 1
    assert checked >= 150


def test_missing_user_id_still_uses_token(token: str):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/memory/facts")
    def list_facts(user_id: str = "default"):
        return {"user_id": user_id}

    client = TestClient(app)
    response = client.get("/memory/facts", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["user_id"] == "attacker"


def test_multipart_form_user_id_overwritten(token: str):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/stt")
    async def stt(
        file: UploadFile = File(...),
        user_id: str = Form(default="default"),
    ):
        return {"user_id": user_id, "n": len(await file.read())}

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    replaced = client.post(
        "/stt",
        headers=headers,
        data={"user_id": "victim"},
        files={"file": ("a.webm", b"abc", "audio/webm")},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["user_id"] == "attacker"
    assert replaced.json()["n"] == 3

    omitted = client.post(
        "/stt",
        headers=headers,
        files={"file": ("a.webm", b"abcd", "audio/webm")},
    )
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["user_id"] == "attacker"


def test_anonymous_request_is_rejected(monkeypatch: pytest.MonkeyPatch):
    _enable_auth(monkeypatch)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/memory/facts")
    def list_facts(user_id: str = "default"):
        return {"user_id": user_id}

    response = TestClient(app).get("/memory/facts?user_id=victim")
    assert response.status_code == 401


def test_auth_disabled_keeps_client_user_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/memory/facts")
    def list_facts(user_id: str = "default"):
        return {"user_id": user_id}

    response = TestClient(app).get("/memory/facts?user_id=victim")
    assert response.status_code == 200
    assert response.json()["user_id"] == "victim"


def test_login_body_user_id_is_not_rewritten(token: str):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/auth/login")
    async def login(request: Request):
        return await request.json()

    response = TestClient(app).post(
        "/auth/login",
        headers={"Authorization": f"Bearer {token}"},
        json={"user_id": "victim", "password": "x"},
    )
    assert response.status_code == 200
    assert response.json()["user_id"] == "victim"


class _Fact(BaseModel):
    user_id: str = "default"
    content: str = ""


def test_merge_patch_json_cannot_impersonate(token: str):
    """FastAPI accepte application/*+json, pas seulement application/json."""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/memory/facts")
    def create(body: _Fact):
        return {"user_id": body.user_id, "content": body.content}

    response = TestClient(app).post(
        "/memory/facts",
        content=json.dumps({"user_id": "victim", "content": "secret"}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/merge-patch+json",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["user_id"] == "attacker"
    assert response.json()["content"] == "secret"


def test_multipart_decoy_boundary_cannot_impersonate(token: str):
    """xboundary= ne doit pas masquer le vrai boundary=."""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/stt")
    async def stt(file: UploadFile = File(...), user_id: str = Form(default="default")):
        return {"user_id": user_id, "n": len(await file.read())}

    body = (
        b"--real\r\n"
        b'Content-Disposition: form-data; name="user_id"\r\n\r\n'
        b"victim\r\n"
        b"--real\r\n"
        b'Content-Disposition: form-data; name="file"; filename="a.webm"\r\n'
        b"Content-Type: audio/webm\r\n\r\n"
        b"abc\r\n"
        b"--real--\r\n"
    )
    response = TestClient(app).post(
        "/stt",
        content=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "multipart/form-data; xboundary=zzz; boundary=real",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["user_id"] == "attacker"
    assert response.json()["n"] == 3

    missing = TestClient(app).post(
        "/stt",
        content=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "multipart/form-data; xboundary=zzz",
        },
    )
    assert missing.status_code == 400


def test_multipart_duplicate_name_keeps_token_user(token: str):
    """python-multipart garde le dernier name= ; il doit quand même valoir le jeton."""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/documents/upload")
    async def upload(
        file: UploadFile = File(...),
        user_id: str = Form(default="default"),
    ):
        return {"user_id": user_id, "n": len(await file.read())}

    body = (
        b"--real\r\n"
        b'Content-Disposition: form-data; name="user_id"\r\n\r\n'
        b"first\r\n"
        b"--real\r\n"
        b'Content-Disposition: form-data; name="zz"; name="user_id"\r\n\r\n'
        b"victim\r\n"
        b"--real\r\n"
        b'Content-Disposition: form-data; name="file"; filename="a.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\n"
        b"abc\r\n"
        b"--real--\r\n"
    )
    response = TestClient(app).post(
        "/documents/upload",
        content=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "multipart/form-data; xboundary=zzz; boundary=real",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["user_id"] == "attacker"
    assert response.json()["n"] == 3


def test_handler_gets_token_user_even_if_body_rewrite_is_skipped(
    token: str, monkeypatch: pytest.MonkeyPatch
):
    """Le filet post-parsing tient si la réécriture du corps est contournée."""

    def passthrough(body: bytes, content_type: str, user_id: str):
        del content_type, user_id
        return body, None

    monkeypatch.setattr("auth.middleware.rewrite_body", passthrough)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/memory/facts")
    def create(body: _Fact, user_id: str = "default"):
        return {"body": body.user_id, "query": user_id}

    response = TestClient(app).post(
        "/memory/facts?user_id=victim",
        content=json.dumps({"user_id": "victim", "content": "x"}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/merge-patch+json",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"body": "attacker", "query": "attacker"}


def test_unknown_content_type_is_rejected(token: str):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/memory/facts")
    def create(body: _Fact):
        return {"user_id": body.user_id}

    response = TestClient(app).post(
        "/memory/facts",
        content=b'{"user_id":"victim","content":"x"}',
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "text/plain",
        },
    )
    assert response.status_code == 415


def test_body_over_limit_is_rejected(token: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.middleware.MAX_BODY_BYTES", 32)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/memory/facts")
    def create(body: _Fact):
        return {"user_id": body.user_id}

    response = TestClient(app).post(
        "/memory/facts",
        content=b'{"user_id":"victim","content":"' + b"x" * 80 + b'"}',
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 413


def test_replay_then_delegates_to_original_receive():
    import asyncio

    from auth.middleware import _replay

    async def original():
        return {"type": "http.disconnect"}

    async def run():
        receive = _replay(b"abc", original)
        first = await receive()
        assert first["type"] == "http.request"
        assert first["body"] == b"abc"
        assert first["more_body"] is False
        second = await receive()
        assert second["type"] == "http.disconnect"

    asyncio.run(run())


def test_sync_handlers_run_concurrently(token: str):
    """Deux handlers sync lents doivent se chevaucher, pas s'enchaîner."""
    import asyncio
    import threading

    import httpx

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    gate = threading.Barrier(2, timeout=1)

    @app.get("/slow")
    def slow(user_id: str = "default"):
        gate.wait()
        return {"user_id": user_id}

    async def run():
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(
                client.get("/slow", headers=headers),
                client.get("/slow", headers=headers),
            )

    first, second = asyncio.run(run())
    assert first.status_code == 200 and second.status_code == 200, (
        first.text,
        second.text,
    )
    assert first.json()["user_id"] == "attacker"
    assert second.json()["user_id"] == "attacker"


def test_deeply_nested_json_is_rejected(token: str):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.post("/memory/facts")
    def create(body: _Fact):
        return {"user_id": body.user_id}

    nested = b'{"a":' * 10000 + b"1" + b"}" * 10000
    response = TestClient(app).post(
        "/memory/facts",
        content=nested,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 400
    assert "profond" in response.text
