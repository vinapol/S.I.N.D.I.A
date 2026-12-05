"""Auth — hash + jetons."""

from __future__ import annotations

from auth.passwords import hash_password, verify_password
from auth.tokens import issue_token, verify_token


def test_password_roundtrip():
    h = hash_password("correct-horse-battery")
    assert verify_password("correct-horse-battery", h)
    assert not verify_password("wrong", h)


def test_token_roundtrip():
    tok = issue_token("moise", ttl_s=60)
    payload = verify_token(tok)
    assert payload is not None
    assert payload["user_id"] == "moise"
    assert verify_token(tok + "x") is None
    assert verify_token("") is None


def test_cookie_identifie_sans_bearer():
    """Le middleware accepte le cookie de session sans en-tête Authorization.

    C'est le contrat du desktop : le jeton n'est plus dans le Web Storage,
    le navigateur envoie seulement le cookie HttpOnly.
    """
    from starlette.requests import Request

    from auth.config import COOKIE_NAME
    from auth.middleware import resolve_user

    token = issue_token("moise", ttl_s=60)

    def _req(headers: list[tuple[bytes, bytes]]) -> Request:
        return Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/auth/me",
                "headers": headers,
                "query_string": b"",
            }
        )

    via_cookie = resolve_user(
        _req([(b"cookie", f"{COOKIE_NAME}={token}".encode())])
    )
    assert via_cookie is not None
    assert via_cookie["user_id"] == "moise"

    via_bearer = resolve_user(
        _req([(b"authorization", f"Bearer {token}".encode())])
    )
    assert via_bearer is not None
    assert via_bearer["user_id"] == "moise"

    assert resolve_user(_req([])) is None


def test_expose_bearer_token_seulement_sans_origin():
    """Expo n'envoie pas Origin. Le navigateur l'envoie et JS ne peut pas l'ôter."""
    from auth.config import expose_bearer_token

    assert expose_bearer_token(None) is True
    assert expose_bearer_token("") is False
    assert expose_bearer_token("   ") is False
    assert expose_bearer_token("http://127.0.0.1:5175") is False
    assert expose_bearer_token("http://tauri.localhost") is False
    assert expose_bearer_token("null") is False


def test_logout_n_est_plus_public():
    from auth.middleware import _is_public

    assert _is_public("/auth/login")
    assert not _is_public("/auth/logout")
    assert not _is_public("/documents")
    assert not _is_public("/perception/vision/observe")
    assert not _is_public("/tts/stt")


def test_csrf_cookie_accepte_et_refuse(monkeypatch):
    """POST cookie sans en-tête → 403. Avec l'en-tête, ou avec un Bearer, → 200.

    Couvre logout et les routes Form (upload, vision, stt) : elles passent
    toutes par le même middleware avant le handler. Le middleware est l'ASGI
    de main (réécriture de user_id) ; l'appel passe donc par ``__call__``.
    """
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from auth.config import COOKIE_NAME
    from auth.middleware import AuthMiddleware
    from auth.tokens import issue_token

    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    token = issue_token("moise", ttl_s=60)

    async def ok(request):
        return JSONResponse({"ok": True, "user": request.state.user_id})

    app = Starlette(
        routes=[
            Route("/documents", ok, methods=["GET", "POST"]),
            Route("/perception/vision/observe", ok, methods=["POST", "PUT"]),
            Route("/media/stt", ok, methods=["DELETE"]),
            Route("/auth/logout", ok, methods=["POST"]),
        ]
    )
    app.add_middleware(AuthMiddleware)
    client = TestClient(app)
    cookies = {COOKIE_NAME: token}
    csrf = {"X-SINDIA-Request": "1"}
    bearer = {"Authorization": f"Bearer {token}"}
    bad_bearer = {"Authorization": "Bearer pas-un-jeton"}

    denied = client.post("/documents", cookies=cookies)
    assert denied.status_code == 403

    form_denied = client.post("/perception/vision/observe", cookies=cookies)
    assert form_denied.status_code == 403

    stt_denied = client.delete("/media/stt", cookies=cookies)
    assert stt_denied.status_code == 403

    logout_denied = client.post("/auth/logout", cookies=cookies)
    assert logout_denied.status_code == 403

    accepted = client.post("/documents", cookies=cookies, headers=csrf)
    assert accepted.status_code == 200

    logout_ok = client.post("/auth/logout", cookies=cookies, headers=csrf)
    assert logout_ok.status_code == 200

    mobile = client.post("/documents", headers=bearer)
    assert mobile.status_code == 200

    mobile_no_csrf_on_form = client.put(
        "/perception/vision/observe", headers=bearer
    )
    assert mobile_no_csrf_on_form.status_code == 200

    get_ok = client.get("/documents", cookies=cookies)
    assert get_ok.status_code == 200

    bypass = client.post("/documents", cookies=cookies, headers=bad_bearer)
    assert bypass.status_code == 403

    anon = client.post("/auth/logout")
    assert anon.status_code == 401
