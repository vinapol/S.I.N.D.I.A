"""HITL_DOCS — gate mail_send (docs couverts dans test_structured_documents)."""

from __future__ import annotations


def test_mail_hitl_gate(monkeypatch):
    import documents.hitl_gate as gate
    import tools.google_api as gapi

    monkeypatch.setattr(gate, "mail_hitl_enabled", lambda: True)
    monkeypatch.setattr(
        gate,
        "propose_mail_hitl",
        lambda user_id, **kw: {
            "ok": True,
            "hitl_pending": True,
            "sent": False,
            "plan_id": "m1",
            "to": kw.get("to"),
        },
    )
    monkeypatch.setattr(gapi, "GOOGLE_INTEGRATIONS", True)

    out = gapi.mail_send("moise", "a@b.co", "Sujet", "Corps")
    assert out.get("hitl_pending") is True
    assert out.get("sent") is False

    calls: list[int] = []

    def fake_propose(*_a, **_k):
        calls.append(1)
        return {"ok": True, "hitl_pending": True}

    monkeypatch.setattr(gate, "propose_mail_hitl", fake_propose)
    monkeypatch.setattr(
        gapi,
        "_get_service",
        lambda *_a, **_k: (None, "no service"),
    )
    out2 = gapi.mail_send(
        "moise", "a@b.co", "Sujet", "Corps", hitl_bypass=True
    )
    assert calls == []
    assert out2.get("hitl_pending") is not True
    assert out2.get("ok") is False
