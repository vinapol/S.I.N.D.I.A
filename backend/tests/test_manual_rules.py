"""Phase 5 — règles causales manuelles (hors apprentissage auto)."""

from __future__ import annotations

import causality.manual_rules as mr


class _FakeCursor:
    def __init__(self, result):
        self._result = result

    def fetchone(self):
        return self._result

    def fetchall(self):
        return self._result if isinstance(self._result, list) else []


class FakeConn:
    def __init__(self, fetch_queue=None):
        self.executed: list[tuple] = []
        self._q = list(fetch_queue or [])
        self.committed = False
        self.closed = False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        sql_l = " ".join(sql.lower().split())
        if sql_l.startswith("select") or " returning " in f" {sql_l} ":
            res = self._q.pop(0) if self._q else None
            return _FakeCursor(res)
        return _FakeCursor(None)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def test_catalog_has_ram_mail_agenda():
    cat = mr.list_manual_catalog()
    keys = {r["key"] for r in cat["rules"]}
    assert {"ram_toast", "mail_utile_plan", "agenda_rappel"} <= keys
    assert len(cat["rules"]) >= 3


def test_seed_creates_missing_rules(monkeypatch):
    # Chaque règle : SELECT existing → None ; puis upsert mocké
    created = []

    def fake_upsert(**kwargs):
        created.append(kwargs)
        return {"ok": True, "id": f"id-{len(created)}"}

    monkeypatch.setattr(mr, "upsert_regle", fake_upsert)
    monkeypatch.setattr(mr, "_ensure_perception_jobs", lambda _uid: {"ok": True, "jobs": []})
    # _find_existing fait 1 SELECT fetchall (tool) ou fetchone (event)
    # On renvoie toujours « rien trouvé »
    conn = FakeConn(fetch_queue=[[] for _ in mr.MANUAL_RULES] + [None] * 5)
    monkeypatch.setattr(mr, "get_connection", lambda: conn)

    out = mr.seed_manual_rules("moise")
    assert out["ok"] is True
    assert set(out["created"]) == {r["key"] for r in mr.MANUAL_RULES}
    assert out["skipped"] == []
    assert any(c["tool_name"] == "desktop_notify" for c in created)
    assert any(c["tool_name"] == "ensure_world_plan" for c in created)
    ram = next(c for c in created if c["metrique"] == "ram_pct")
    assert ram["seuil"] == 85.0
    assert ram["args_json"]["manual_key"] == "ram_toast"


def test_seed_skips_existing(monkeypatch):
    monkeypatch.setattr(
        mr,
        "upsert_regle",
        lambda **kw: (_ for _ in ()).throw(AssertionError("ne doit pas créer")),
    )
    monkeypatch.setattr(mr, "_ensure_perception_jobs", lambda _uid: {"ok": True})

    def fake_find(conn, user_id, rule):
        return f"existing-{rule['key']}"

    monkeypatch.setattr(mr, "_find_existing", fake_find)
    monkeypatch.setattr(mr, "get_connection", lambda: FakeConn())
    out = mr.seed_manual_rules("moise")
    assert out["created"] == []
    assert set(out["skipped"]) == {r["key"] for r in mr.MANUAL_RULES}


def test_desktop_notify_safe(monkeypatch):
    from causality.engine import AUTO_SAFE_TOOLS
    from tools.notify import desktop_notify

    assert "desktop_notify" in AUTO_SAFE_TOOLS
    assert "ensure_world_plan" in AUTO_SAFE_TOOLS
    assert "ensure_daily_objectives" in AUTO_SAFE_TOOLS

    calls = []
    monkeypatch.setattr(
        "perception.desktop_toast.show_desktop_alert",
        lambda **kw: calls.append(kw),
    )
    out = desktop_notify("moise", title="RAM haute", body="test", manual_key="ram_toast")
    assert out["ok"] is True
    assert calls[0]["title"] == "RAM haute"


def test_ensure_world_plan_dedup(monkeypatch):
    from tools.notify import ensure_world_plan

    conn = FakeConn(fetch_queue=[{"id": "plan-1"}])
    monkeypatch.setattr("db.get_connection", lambda: conn)
    monkeypatch.setattr(
        "world.plan.propose_plan",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("pas de propose")),
    )
    out = ensure_world_plan("moise", goal="Traiter les mails utiles en attente (triage HITL)")
    assert out["ok"] is True
    assert out.get("deduplique") is True


def test_declenchee_ram_rule():
    from causality.engine import declenchee

    regle = {
        "declencheur": "anomalie",
        "metrique": "ram_pct",
        "op": ">",
        "seuil": 85.0,
        "periodes": 1,
    }
    anomalies = [{"metrique": "ram_pct", "valeur": 91.0}]
    mesures = [{"anomalie": True}]
    assert declenchee(regle, anomalies, mesures) is True
    assert declenchee(regle, [{"metrique": "ram_pct", "valeur": 40}], mesures) is False
