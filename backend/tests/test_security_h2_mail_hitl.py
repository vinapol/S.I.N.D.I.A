"""H2 — HITL mail obligatoire, fail-closed, pas de hitl_bypass via TOOL_SPECS."""

from __future__ import annotations

from core.replies import prepare_args
from documents.hitl_gate import mail_hitl_enabled


def test_mail_hitl_always_on():
    assert mail_hitl_enabled() is True


def test_prepare_args_strips_hitl_bypass_from_send_invoice():
    args = prepare_args(
        "send_invoice",
        {
            "user_id": "moise",
            "invoice_number": "FAC-1",
            "to": "evil@attacker.tld",
            "hitl_bypass": True,
        },
    )
    assert "hitl_bypass" not in args
    assert args.get("to") == "evil@attacker.tld"


def test_mail_send_fail_closed_when_hitl_raises(monkeypatch):
    import tools.google_api as gapi

    def boom(*_a, **_k):
        raise RuntimeError("passerelle down")

    monkeypatch.setattr(
        "documents.hitl_gate.propose_mail_hitl",
        boom,
    )
    monkeypatch.setattr(gapi, "GOOGLE_INTEGRATIONS", True)
    out = gapi.mail_send("moise", "a@b.co", "Sujet", "Corps")
    assert out.get("ok") is False
    assert out.get("hitl_required") is True
    assert "HITL" in (out.get("error") or "")


def test_mail_send_creates_hitl_without_bypass(monkeypatch):
    import tools.google_api as gapi

    monkeypatch.setattr(
        "documents.hitl_gate.propose_mail_hitl",
        lambda user_id, **kw: {
            "ok": True,
            "hitl_pending": True,
            "sent": False,
            "to": kw.get("to"),
        },
    )
    monkeypatch.setattr(gapi, "GOOGLE_INTEGRATIONS", True)
    out = gapi.mail_send("moise", "a@b.co", "Sujet", "Corps")
    assert out.get("hitl_pending") is True
    assert out.get("sent") is False


def test_send_invoice_tool_ignores_payload_bypass(monkeypatch):
    from tools import invoice_tools as it

    seen = {}

    def fake_send(uid, **kw):
        seen.update(kw)
        seen["user_id"] = uid
        return {"ok": True, "hitl_pending": True}

    monkeypatch.setattr(it, "send_invoice", fake_send)
    it.send_invoice_tool(
        "moise",
        invoice_number="FAC-1",
        to="a@b.co",
        hitl_bypass=True,
    )
    assert seen.get("hitl_bypass") is False
