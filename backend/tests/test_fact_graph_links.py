"""Graphe d'abord — ancrage faits + REMEMBER content + chitchat grounding."""

from __future__ import annotations

from input.parse_guard import remember_content
from input.chitchat import filter_grounded_memory_facts, _build_messages
from memory.fact_graph_links import (
    commit_graph_for_fact,
    fallback_symbol,
    ensure_table,
)
from memory.create_memory import create_memory
from db import get_connection


def test_remember_content_strips_note_que():
    assert remember_content("note que j'habite à Lyon") == "j'habite à Lyon"
    assert "note que" not in remember_content("Note que les chats sont des félins").casefold()


def test_fallback_symbol_from_free_text():
    s = fallback_symbol("blabla something interesting about widgets")
    assert s and len(s) >= 3


def test_create_memory_writes_graph_and_links():
    out = create_memory(
        "les dauphins sont des mammiferes",
        tags=["test_graph_first"],
        user_id="moise",
        source="test:graph_first",
    )
    assert out.get("ok"), out
    assert int(out.get("graph_links") or 0) >= 1
    fid = str(out["data"]["id"])
    conn = get_connection()
    try:
        ensure_table(conn)
        rows = conn.execute(
            "SELECT kind, gauche, droite FROM fact_graph_links WHERE fact_id = %s",
            (fid,),
        ).fetchall()
        assert rows, "expected fact_graph_links"
        kinds = {(r["kind"] if isinstance(r, dict) else r[0]) for r in rows}
        assert "subset" in kinds or "symbol" in kinds
    finally:
        conn.close()


def test_create_memory_fallback_symbol_link():
    out = create_memory(
        "pense bêtement à acheter du pain demain soir",
        tags=["test_fallback"],
        user_id="moise",
        source="test:fallback",
    )
    assert out.get("ok"), out
    assert int(out.get("graph_links") or 0) >= 1
    fid = str(out["data"]["id"])
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT kind FROM fact_graph_links WHERE fact_id = %s LIMIT 1",
            (fid,),
        ).fetchone()
        assert row
        kind = row["kind"] if isinstance(row, dict) else row[0]
        assert kind in {"symbol", "pair", "instance", "subset"}
    finally:
        conn.close()


def test_chitchat_excludes_ungrounded_sql_facts(monkeypatch):
    facts = [
        {"id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "content": "secret orphelin", "source": "user"},
        {"content": "moise —construit→ sindia (vérifié par le graphe)", "source": "graphe"},
    ]

    monkeypatch.setattr(
        "memory.fact_graph_links.fact_ids_with_links",
        lambda user_id, ids: set(),
    )
    grounded = filter_grounded_memory_facts("moise", facts)
    blob = "\n".join(f.get("content") or "" for f in grounded)
    assert "secret orphelin" not in blob
    assert "vérifié par le graphe" in blob


def test_chitchat_prompt_marks_graph_as_truth(monkeypatch):
    monkeypatch.setattr(
        "memory.fact_graph_links.fact_ids_with_links",
        lambda user_id, ids: set(),
    )
    msgs = _build_messages(
        "parle-moi des projets",
        "moise",
        None,
        [{"content": "jean —construit→ parallel (vérifié par le graphe)", "source": "graphe"}],
    )
    sys = "\n".join(m["content"] for m in msgs if m["role"] == "system")
    assert "source de vérité" in sys.casefold() or "TRADUCTEUR" in sys


def test_backfill_dry_run():
    from memory.fact_graph_links import backfill_ungrounded

    out = backfill_ungrounded("moise", limit=5, dry_run=True)
    assert out.get("ok")
    assert out.get("dry_run") is True
    assert "pending" in out


def test_single_letter_instance_written(monkeypatch):
    """« X est un a1. » produit un lien instance x∈a1, pas un fallback symbol."""
    written: list[dict] = []

    def fake_write(user_id, cand, **kw):  # noqa: ARG001
        written.append(dict(cand))
        return {"ok": True}

    monkeypatch.setattr(
        "memory.fact_graph_links.write_candidate_to_graph", fake_write
    )
    monkeypatch.setattr("memory.fact_graph_links.upsert_link", lambda *a, **k: True)
    monkeypatch.setattr("memory.fact_graph_links.ensure_table", lambda conn: None)

    out = commit_graph_for_fact(
        object(),
        user_id="u_test",
        fact_id="f_single",
        content="X est un a1.",
        write_graph=True,
    )
    assert out.get("ok"), out
    assert any(
        c.get("kind") == "instance"
        and c.get("gauche") == "x"
        and c.get("droite") == "a1"
        for c in written
    ), written
    assert all(c.get("kind") != "symbol" for c in out.get("written") or [])
