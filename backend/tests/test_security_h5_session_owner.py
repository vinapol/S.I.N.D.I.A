"""H5 — isolation des conversations par propriétaire."""

from __future__ import annotations

import pytest

from session.history import get_conversation
from session.store import SessionForbidden


def test_get_conversation_refuses_foreign_owner(monkeypatch):
    monkeypatch.setattr(
        "session.store.get",
        lambda _sid: {
            "id": "victim-sess",
            "user_id": "victim",
            "title": "secret",
            "turns": [{"role": "user", "content": "privé"}],
            "project_id": None,
            "created_at": None,
            "updated_at": None,
        },
    )
    out = get_conversation("victim-sess", user_id="attacker")
    assert out.get("ok") is False
    assert out.get("forbidden") is True

    ok = get_conversation("victim-sess", user_id="victim")
    assert ok.get("ok") is True
    assert ok["data"]["user_id"] == "victim"


def test_ensure_refuses_foreign_session(monkeypatch):
    from session import store

    class FakeConn:
        def execute(self, sql, params=None):
            return self

        def fetchone(self):
            return {
                "id": "victim-sess",
                "user_id": "victim",
                "title": "x",
                "turns": [],
                "project_id": None,
                "created_at": None,
                "updated_at": None,
            }

        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr("session.store.get_connection", lambda: FakeConn())
    with pytest.raises(SessionForbidden):
        store.ensure("victim-sess", user_id="attacker")


def test_chat_impl_blocks_foreign_session(monkeypatch):
    from api.handlers.chat._chat_impl import _chat_impl
    from api.schemas import ChatRequest

    monkeypatch.setattr(
        "session.store.get",
        lambda _sid: {
            "id": "victim-sess",
            "user_id": "victim",
            "title": "x",
            "turns": [{"role": "user", "content": "hi"}],
            "project_id": None,
        },
    )
    body = ChatRequest(
        message="poison",
        user_id="attacker",
        session_id="victim-sess",
    )
    out = _chat_impl(body)
    assert out.get("ok") is False
    assert out.get("intent") == "FORBIDDEN"
    assert (out.get("result") or {}).get("forbidden") is True
