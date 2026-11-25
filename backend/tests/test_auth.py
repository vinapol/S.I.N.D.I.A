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
