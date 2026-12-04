"""Filet parse : JSON LLM cassé → CHITCHAT (y compris messages longs)."""

from __future__ import annotations

import importlib

# input/__init__ fait `from input.parse import parse` → shadow le sous-module
parse_mod = importlib.import_module("input.parse")


def test_extract_json_trailing_comma():
    data = parse_mod._extract_json('{"intent": "CHITCHAT", "payload": {},}')
    assert data["intent"] == "CHITCHAT"


def test_parse_json_failure_long_message_rescues_chitchat(monkeypatch):
    long_msg = (
        "Création d'une application web santé avec IA – hébergement HDS. "
        * 20
        + "écris une réponse qui correspond au profile de techer jean sébastien"
    )
    assert len(long_msg) > 180

    monkeypatch.setattr(parse_mod, "fast_path", lambda _m: None)
    monkeypatch.setattr(
        parse_mod,
        "ollama_chat",
        lambda *a, **k: '{"intent": "CHITCHAT" "payload": {"content": "x"}}',
    )

    out = parse_mod.parse(long_msg, user_id="moise")
    assert out.get("ok") is True
    assert out.get("intent") == "CHITCHAT"
    assert out.get("parse_rescue") is True
    assert "parse failed" not in str(out.get("error") or "")
