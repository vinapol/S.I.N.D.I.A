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
