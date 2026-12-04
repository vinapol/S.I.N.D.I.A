"""Endpoints ``/world/physical/sensors`` et ``/world/physical/facts``."""

from __future__ import annotations

import math
import time

import pytest
from fastapi.testclient import TestClient

from main import app
from world import physical_sensors as ps

client = TestClient(app)


@pytest.fixture(autouse=True)
def _no_auth(monkeypatch):
    # backend/.env peut poser AUTH_ENABLED=1 (override) : on teste la route, pas l'auth.
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)


def _batch(n=50, hz=10.0):
    t0 = time.time() - n / hz
    acc = [{"t": t0 + i / hz, "x": 0.001 * math.sin(i), "y": -1.0, "z": 0.0} for i in range(n)]
    return {"device": "iphone", "accel_unit": "g", "samples": {"accelerometer": acc}}


def test_post_sensors_then_read_live_facts():
    ps.reset("api_test")
    r = client.post("/world/physical/sensors?user_id=api_test", json=_batch())
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    values = {f["args"][1]: f["value"] for f in data["facts"]}
    assert values == {"mouvement": "immobile", "orientation": "portrait"}

    r = client.get("/world/physical/facts?user_id=api_test")
    assert r.status_code == 200
    out = r.json()
    assert {f["value"] for f in out["facts"]} == {"immobile", "portrait"}
    assert {"domain": "physical", "pred": "etat", "args": ["iphone", "orientation"],
            "value": "portrait"} in out["atoms"]
    ps.reset("api_test")


def test_post_sensor_logger_push():
    ps.reset("api_test")
    now_ns = int(time.time() * 1e9)
    payload = [
        {"name": "totalacceleration", "time": now_ns - (50 - i) * 100_000_000,
         "values": {"x": 0.0, "y": 0.0, "z": -9.81}}
        for i in range(50)
    ]
    r = client.post("/world/physical/sensors?user_id=api_test",
                    json={"messageId": 3, "sessionId": "s", "deviceId": "d", "payload": payload})
    assert r.status_code == 200, r.text
    values = {f["args"][1]: f["value"] for f in r.json()["facts"]}
    assert values["orientation"] == "a_plat"
    ps.reset("api_test")


def test_empty_batch_is_400():
    r = client.post("/world/physical/sensors?user_id=api_test", json={"samples": {}})
    assert r.status_code == 400
