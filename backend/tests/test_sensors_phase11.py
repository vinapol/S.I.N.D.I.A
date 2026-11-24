"""Phase 11 — capteurs logiciels (logique pure + persistance FakeConn)."""

from __future__ import annotations

from datetime import datetime

import perception.sensors as sensors


def test_horloge_nuit_et_bureau(monkeypatch):
    captured = {}

    def fake_persist(user_id, capteur, lignes):
        captured["lignes"] = lignes
        return {"ok": True, "mesures": len(lignes), "anomalies": [], "evenements": []}

    class _Fixed(datetime):
        def astimezone(self, tz=None):
            return self

    fixed = _Fixed(2026, 11, 25, 23, 0, 0)  # mercredi 23 h

    class FakeDt:
        @staticmethod
        def now(tz=None):
            return fixed

    monkeypatch.setattr(sensors, "_persist", fake_persist)
    monkeypatch.setattr(sensors, "datetime", FakeDt)

    res = sensors.collect_horloge("moise")
    assert res["ok"] is True
    by = {L["metrique"]: L["valeur"] for L in captured["lignes"]}
    assert by["nuit"] == 1.0
    assert by["heure_bureau"] == 0.0
    assert by["weekend"] == 0.0


def test_flag_seuil():
    assert sensors._flag(150, "latence_ms", {"latence_ms": 100}) is True
    assert sensors._flag(50, "latence_ms", {"latence_ms": 100}) is False
    assert sensors._flag(0.2, "confiance_regles_moy", {"confiance_regles_moy": 0.3}, sens="<")


def test_meteo_kill_switch(monkeypatch):
    monkeypatch.setattr(sensors, "METEO_ENABLED", False)
    res = sensors.collect_meteo("moise")
    assert res.get("ok") is False
    assert "METEO" in (res.get("error") or "")
