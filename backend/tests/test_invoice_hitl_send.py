"""HITL mail facture : PJ + n° dans le plan ; accept → send_invoice bypass."""

from __future__ import annotations

from documents.hitl_gate import propose_mail_hitl


def test_propose_mail_hitl_stores_invoice_attachment(monkeypatch):
    patched = {}

    def fake_ensure(uid, goal=None, **kw):
        return {
            "ok": True,
            "deduplique": False,
            "data": {"id": "11111111-1111-1111-1111-111111111111"},
        }

    class FakeConn:
        def execute(self, sql, params=None):
            patched["sql"] = sql
            patched["params"] = params
            return self

        def commit(self):
            patched["committed"] = True

        def rollback(self):
            patched["rollback"] = True

        def close(self):
            pass

        def fetchone(self):
            return {"id": "11111111-1111-1111-1111-111111111111"}

    monkeypatch.setattr("tools.notify.ensure_world_plan", fake_ensure)
    monkeypatch.setattr("db.get_connection", lambda: FakeConn())

    out = propose_mail_hitl(
        "moise",
        to="boss@acme.test",
        subject="Facture FAC-1",
        body="ci-joint",
        attachment="/tmp/FAC-1.pdf",
        invoice_number="FAC-202612-0001",
    )
    assert out.get("hitl_pending") is True
    assert out.get("invoice_number") == "FAC-202612-0001"
    assert out.get("attachment") == "/tmp/FAC-1.pdf"
    import json

    steps = json.loads(patched["params"][0])
    action = steps[0]["action"]
    assert action["type"] == "mail_send"
    assert action["invoice_number"] == "FAC-202612-0001"
    assert action["attachment"] == "/tmp/FAC-1.pdf"
    assert action.get("pending_send_invoice") is True


def test_execute_mail_send_routes_invoice(monkeypatch):
    from world import plan as wp

    calls = []

    def fake_send_invoice(uid, **kw):
        calls.append(kw)
        return {
            "ok": True,
            "invoice_number": kw.get("invoice_number"),
            "to": kw.get("to"),
            "id": "g1",
        }

    monkeypatch.setattr(
        "tools.invoice_lifecycle.send_invoice", fake_send_invoice
    )
    steps = [
        {
            "action": {
                "type": "mail_send",
                "to": "boss@acme.test",
                "subject": "Fac",
                "body": "x",
                "invoice_number": "FAC-202612-0001",
                "pending_send_invoice": True,
            }
        }
    ]
    out = wp._execute_accepted_steps("moise", "plan-test", steps)
    assert calls and calls[0].get("hitl_bypass") is True
    assert calls[0].get("invoice_number") == "FAC-202612-0001"
    assert out and out.get("ok") is True
    assert any(
        r.get("type") == "mail_send" and r.get("ok")
        for r in out.get("actions") or []
    )
