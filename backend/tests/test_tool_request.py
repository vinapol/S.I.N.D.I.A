"""Demandes d'outils HITL — propose, dédup, export md, fulfill."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from world import tool_request as tr


@pytest.fixture()
def tmp_requests(tmp_path, monkeypatch):
    root = tmp_path / "sindia"
    pending = root / "tool_requests" / "pending"
    fulfilled = root / "tool_requests" / "fulfilled"
    rejected = root / "tool_requests" / "rejected"
    pending.mkdir(parents=True)
    fulfilled.mkdir(parents=True)
    rejected.mkdir(parents=True)
    monkeypatch.setattr(tr, "_SINDIA_ROOT", root)
    monkeypatch.setattr(tr, "_REQUESTS_ROOT", root / "tool_requests")
    monkeypatch.setattr(tr, "_PENDING_DIR", pending)
    monkeypatch.setattr(tr, "_FULFILLED_DIR", fulfilled)
    monkeypatch.setattr(tr, "_REJECTED_DIR", rejected)
    monkeypatch.setattr(tr, "_INBOX_MD", root / "tool_requests" / "PENDING.md")
    return root


def test_slugify():
    assert tr.slugify("Lire PDF Factures!") == "lire_pdf_facture"
    assert tr.slugify("123go").startswith("tool_")


def test_is_tool_request_utterance():
    assert tr.is_tool_request_utterance(
        "J'ai besoin d'un outil pour lire des PDF"
    )
    assert tr.is_tool_request_utterance("crée un outil qui scrape LinkedIn")
    assert not tr.is_tool_request_utterance("trie mes mails")


def test_propose_dedup_and_export(tmp_requests, monkeypatch):
    stored: dict[str, dict] = {}

    class FakeConn:
        def execute(self, sql, params=None):
            s = " ".join(sql.split()).lower()
            if "create table" in s or "create index" in s:
                return self
            if "select" in s and "statut in" in s:
                slug = params[1] if params else ""
                for row in stored.values():
                    if row["name_slug"] == slug and row["statut"] in (
                        "pending",
                        "approved",
                    ):
                        return _FakeResult(row)
                return _FakeResult(None)
            if "insert into tool_requests" in s:
                rid = "11111111-1111-1111-1111-111111111111"
                row = {
                    "id": rid,
                    "user_id": params[0],
                    "name_slug": params[1],
                    "intent": params[2],
                    "args_schema": json.loads(params[3]),
                    "why": params[4],
                    "priority": params[5],
                    "source": params[6],
                    "context": json.loads(params[7]),
                    "statut": "pending",
                    "created_at": None,
                    "md_path": None,
                }
                stored[rid] = row
                return _FakeResult(row)
            if "update tool_requests set md_path" in s:
                rid = params[1]
                if rid in stored:
                    stored[rid]["md_path"] = params[0]
                return _FakeResult(None)
            return _FakeResult(None)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    class _FakeResult:
        def __init__(self, row):
            self._row = row

        def fetchone(self):
            return self._row

        def fetchall(self):
            return [self._row] if self._row else []

    monkeypatch.setattr(tr, "get_connection", lambda: FakeConn())
    monkeypatch.setattr(tr, "_SCHEMA_READY", True)

    out = tr.propose_request(
        "u",
        intent="lire des factures PDF",
        why="besoin extraction texte",
        name_hint="read_pdf_invoice",
        source="explicit",
    )
    assert out["ok"]
    assert not out.get("deduped")
    data = out["data"]
    md = tmp_requests / data["md_path"]
    assert md.exists()
    text = md.read_text(encoding="utf-8")
    assert "read_pdf_invoice" in text
    assert "lire des factures PDF" in text
    inbox = tmp_requests / "tool_requests" / "PENDING.md"
    assert inbox.exists()
    inbox_txt = inbox.read_text(encoding="utf-8")
    assert "read_pdf_invoice" in inbox_txt
    assert "file d'attente" in inbox_txt.casefold() or "File d'attente" in inbox_txt or "attente" in inbox_txt

    out2 = tr.propose_request(
        "u",
        intent="autre chose",
        why="x",
        name_hint="read_pdf_invoice",
        source="explicit",
    )
    assert out2["ok"]
    assert out2.get("deduped") is True


def test_rebuild_inbox_from_disk(tmp_requests, monkeypatch):
    monkeypatch.setattr(tr, "_SCHEMA_READY", True)

    def boom():
        raise RuntimeError("no db")

    monkeypatch.setattr(tr, "get_connection", boom)
    (tmp_requests / "tool_requests" / "pending" / "aaa_foo.md").write_text(
        "# Tool request — `foo`\n\nintent foo\n", encoding="utf-8"
    )
    (tmp_requests / "tool_requests" / "pending" / "bbb_bar.md").write_text(
        "# Tool request — `bar`\n\nintent bar\n", encoding="utf-8"
    )
    rel = tr.rebuild_inbox()
    assert rel.endswith("PENDING.md")
    text = (tmp_requests / "tool_requests" / "PENDING.md").read_text(encoding="utf-8")
    assert "foo" in text and "bar" in text
    assert "2" in text.split("demande")[0][-20:] or "**2**" in text


def test_fulfill_moves_md_and_seeds_triggers(tmp_requests, monkeypatch):
    stored: dict[str, dict] = {}
    triggers: list[tuple] = []

    rid = "22222222-2222-2222-2222-222222222222"
    md_rel = f"tool_requests/pending/{rid}_scan_qr.md"
    (tmp_requests / "tool_requests" / "pending" / f"{rid}_scan_qr.md").write_text(
        "# scan\n", encoding="utf-8"
    )
    stored[rid] = {
        "id": rid,
        "statut": "pending",
        "md_path": md_rel,
        "name_slug": "scan_qr",
        "intent": "scanner un QR",
    }

    class FakeConn:
        def execute(self, sql, params=None):
            s = " ".join(sql.split()).lower()
            if "select" in s and "from tool_requests" in s:
                return _R(stored.get(params[1] if params else ""))
            if "update tool_requests" in s and "fulfilled" in s:
                stored[rid]["statut"] = "fulfilled"
                stored[rid]["md_path"] = params[0]
                return _R(None)
            return _R(None)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    class _R:
        def __init__(self, row):
            self._row = row

        def fetchone(self):
            return self._row

    monkeypatch.setattr(tr, "get_connection", lambda: FakeConn())
    monkeypatch.setattr(tr, "_SCHEMA_READY", True)

    def fake_add(uid, c, t):
        triggers.append(("add", c, t))
        return {"ok": True}

    def fake_bump(uid, c, t, d):
        triggers.append(("bump", c, t, d))
        return {"ok": True, "poids": 1.15}

    monkeypatch.setattr(tr, "add_tool_trigger", fake_add)
    monkeypatch.setattr(tr, "bump_tool_trigger", fake_bump)

    out = tr.fulfill(
        "u",
        rid,
        tool_name="scan_qr_code",
        conditions=["qr", "scan"],
    )
    assert out["ok"]
    assert out["statut"] == "fulfilled"
    assert (tmp_requests / "tool_requests" / "fulfilled" / f"{rid}_scan_qr.md").exists()
    assert not (tmp_requests / "tool_requests" / "pending" / f"{rid}_scan_qr.md").exists()
    assert any(t[0] == "add" and t[1] == "qr" for t in triggers)
    assert any(t[0] == "bump" for t in triggers)


def test_note_code_failure_threshold(monkeypatch):
    calls = []

    def fake_propose(uid, **kw):
        calls.append(kw)
        return {"ok": True, "data": {"name_slug": "x"}}

    monkeypatch.setattr(tr, "propose_request", fake_propose)
    tr._FAIL_COUNTS.clear()
    assert tr.note_code_failure("u", message="m", path="a.py", kind="discard") is None
    out = tr.note_code_failure("u", message="m", path="a.py", kind="discard")
    assert out and out["ok"]
    assert len(calls) == 1
