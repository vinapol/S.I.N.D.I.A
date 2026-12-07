"""#28 — docs/openapi désactivés hors flag ; erreurs génériques côté client."""

from __future__ import annotations

import asyncio
import importlib

from starlette.requests import Request as StarletteRequest


def test_docs_disabled_by_default(monkeypatch):
    monkeypatch.setenv("ENABLE_API_DOCS", "0")
    import auth.config as cfg

    importlib.reload(cfg)
    assert cfg.ENABLE_API_DOCS is False
    assert "/docs" not in cfg.PUBLIC_EXACT
    assert "/openapi.json" not in cfg.PUBLIC_EXACT

    monkeypatch.setattr("app.startup_guard.check_startup_security", lambda: None)
    import app.factory as factory

    importlib.reload(factory)
    app = factory.create_app()
    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None


def test_docs_enabled_with_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_API_DOCS", "1")
    import auth.config as cfg

    importlib.reload(cfg)
    assert cfg.ENABLE_API_DOCS is True
    assert "/docs" in cfg.PUBLIC_EXACT

    monkeypatch.setattr("app.startup_guard.check_startup_security", lambda: None)
    import app.factory as factory

    importlib.reload(factory)
    app = factory.create_app()
    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"
    # Remettre le défaut pour les autres tests.
    monkeypatch.setenv("ENABLE_API_DOCS", "0")
    importlib.reload(cfg)
    importlib.reload(factory)


def test_unhandled_exception_hides_details():
    from app.errors import unhandled_exception

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/boom",
        "raw_path": b"/boom",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 123),
        "server": ("test", 80),
    }
    request = StarletteRequest(scope)
    resp = asyncio.run(unhandled_exception(request, RuntimeError("secret stacktrace xyz")))
    assert resp.status_code == 500
    body = resp.body.decode()
    assert "secret stacktrace" not in body
    assert "internal_error" in body


def test_chat_handler_generic_error(monkeypatch):
    chat_mod = importlib.import_module("api.handlers.chat.chat")
    from api.schemas import ChatRequest

    def boom(_body):
        raise RuntimeError("db password=hunter2")

    monkeypatch.setattr(chat_mod, "_chat_impl", boom)
    monkeypatch.setattr(
        chat_mod,
        "append_turn",
        lambda *a, **k: None,
    )

    body = ChatRequest(message="hi", user_id="moise", session_id="s1")
    out = asyncio.run(chat_mod.chat(body))
    assert out["ok"] is False
    assert out["result"]["error"] == "internal_error"
    assert "hunter2" not in str(out)
