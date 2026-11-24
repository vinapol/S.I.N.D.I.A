"""Suivi mail + relances datées via horloge propre."""

from __future__ import annotations

from datetime import datetime, timedelta

from input.parse_guard import fast_path
from memory import mail_threads as mt


def test_fast_path_mail_follow():
    i, _ = fast_path("quelles relances à faire ?")
    assert i == "MAIL_FOLLOW"


def test_record_and_due_with_sindia_now(monkeypatch):
    t0 = datetime(2026, 11, 20, 10, 0, 0)
    monkeypatch.setenv("SINDIA_NOW", t0.isoformat())
    monkeypatch.setenv("MAIL_RELANCE_DAYS", "3")

    # cleanup previous
    from db import get_connection

    conn = get_connection()
    try:
        conn.execute("DELETE FROM mail_threads WHERE user_id = %s", ("test-follow",))
        conn.commit()
    finally:
        conn.close()

    out = mt.record_sent(
        "test-follow",
        to="alice@domaine.com",
        subject="Prise de contact",
        body="Bonjour",
        gmail_id="msg-1",
    )
    assert out["ok"] is True
    due = datetime.fromisoformat(out["due_relance_at"])
    assert due.date() == (t0 + timedelta(days=3)).date()

    # Avant échéance : rien
    monkeypatch.setenv("SINDIA_NOW", (t0 + timedelta(days=1)).isoformat())
    early = mt.due_relances("test-follow")
    assert early["count"] == 0

    # Après échéance : due
    monkeypatch.setenv("SINDIA_NOW", (t0 + timedelta(days=4)).isoformat())
    late = mt.due_relances("test-follow")
    assert late["count"] >= 1
    assert late["data"][0]["subject"] == "Prise de contact"


def test_sync_replies_marque_replied(monkeypatch):
    from db import get_connection

    conn = get_connection()
    try:
        conn.execute("DELETE FROM mail_threads WHERE user_id = %s", ("test-reply",))
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setenv("SINDIA_NOW", "2026-11-24T10:00:00")
    created = mt.record_sent(
        "test-reply",
        to="alice@domaine.com",
        subject="Hello",
        body="Bonjour",
        gmail_id="sent-1",
        thread_id="thr-xyz",
    )
    assert created["ok"]

    def fake_detect(thread_id, our_message_id=None, our_email=None):
        assert thread_id == "thr-xyz"
        return {
            "ok": True,
            "replied": True,
            "reply": {
                "id": "r1",
                "from": "Alice <alice@domaine.com>",
                "date": "Mon, 24 Nov 2026 15:00:00 +0100",
                "snippet": "Reçu merci",
            },
        }

    monkeypatch.setattr("tools.google_api.mail_detect_reply", fake_detect)
    monkeypatch.setattr(
        "tools.google_api.mail_profile_email",
        lambda: {"ok": True, "email": "me@test.local"},
    )

    sync = mt.sync_replies("test-reply")
    assert sync["ok"] and sync["replied"] == 1

    listed = mt.list_threads("test-reply")
    row = next(r for r in listed["data"] if r["id"] == created["id"])
    assert row["statut"] == "replied"
    assert row.get("due_relance_at") in (None, "")

    # Plus dans les relances dues
    due = mt.due_relances("test-reply")
    assert all(r["id"] != created["id"] for r in due.get("data") or [])
