"""Palier 1 iPhone : résumé déterministe des capteurs en faits physiques."""

from __future__ import annotations

import math

import pytest

from world import physical_sensors as ps
from world.monde import Atom, assemble, project_physical

T0 = 1_765_000_000.0


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("SINDIA_HOME_LAT", "SINDIA_HOME_LON", "SINDIA_HOME_RADIUS_M"):
        monkeypatch.delenv(k, raising=False)
    ps.reset()
    yield
    ps.reset()


def accel(fn, seconds=5.0, hz=10.0):
    n = int(seconds * hz)
    return [{"t": T0 + i / hz, **dict(zip("xyz", fn(i / hz)))} for i in range(n)]


def still_portrait(t):
    # Bruit minuscule déterministe, gravité sur -y (téléphone debout).
    e = 0.002 * math.sin(7 * t)
    return (e, -1.0 + e, e)


def flat(t):
    return (0.0, 0.003 * math.sin(5 * t), -1.0)


def landscape(t):
    return (-1.0, 0.0, 0.05)


def walking(t):
    # ~1,8 pas par seconde, pics de 0,3 g.
    return (0.02, -1.0 - 0.3 * max(0.0, math.sin(2 * math.pi * 1.8 * t)) ** 3 * 3, 0.05)


def shaking(t):
    return (0.1 * math.cos(2 * math.pi * 5 * t), -1.0 + 0.4 * math.sin(2 * math.pi * 6 * t), 0.05)


def facts_by_attr(out):
    return {f["args"][1]: f for f in out["facts"]}


def test_still_phone_is_immobile_and_portrait():
    out = ps.summarize("iphone", {"accelerometer": accel(still_portrait)}, now=T0 + 5)
    f = facts_by_attr(out)
    assert f["mouvement"]["value"] == "immobile"
    assert f["mouvement"]["confidence"] >= 0.8
    assert f["orientation"]["value"] == "portrait"
    m = f["mouvement"]
    assert m["source"] == "iphone"
    assert m["expires_at"] == pytest.approx(m["observed_at"] + ps.TTL["mouvement"])
    assert out["contradictions"] == []


def test_orientation_flat_and_landscape():
    assert facts_by_attr(ps.summarize("iphone", {"accelerometer": accel(flat)}))["orientation"]["value"] == "a_plat"
    assert facts_by_attr(ps.summarize("iphone", {"accelerometer": accel(landscape)}))["orientation"]["value"] == "paysage"


def test_walking_detected_from_step_periodicity():
    out = ps.summarize("iphone", {"accelerometer": accel(walking, seconds=6, hz=20)})
    f = facts_by_attr(out)
    assert f["mouvement"]["value"] == "en_marche", f["mouvement"]
    assert 1.2 <= f["mouvement"]["detail"]["cadence_hz"] <= 2.8


def test_shaking_is_movement_not_walking():
    out = ps.summarize("iphone", {"accelerometer": accel(shaking, hz=20)})
    assert facts_by_attr(out)["mouvement"]["value"] == "en_mouvement"


def test_too_few_samples_give_no_motion_fact():
    out = ps.summarize("iphone", {"accelerometer": accel(still_portrait, seconds=0.3)})
    assert "mouvement" not in facts_by_attr(out)


def test_gyro_rotation_while_accel_still_is_reported_not_refused():
    gyro = [{"t": T0 + i / 10, "x": 0.0, "y": 0.0, "z": 1.5} for i in range(50)]
    out = ps.summarize("iphone", {"accelerometer": accel(still_portrait), "gyroscope": gyro})
    f = facts_by_attr(out)
    assert f["mouvement"]["value"] == "immobile"
    assert f["rotation"]["value"] == "tourne"
    assert any(c["kind"] == "capteurs_divergents" for c in out["contradictions"])


def test_gps_speed_while_accel_still_is_reported():
    loc = [{"t": T0 + 4, "lat": 48.0, "lon": 2.0, "accuracy_m": 10, "speed_ms": 12.0}]
    out = ps.summarize("iphone", {"accelerometer": accel(still_portrait), "location": loc})
    assert any("GPS" in c["detail"] for c in out["contradictions"])


def test_barometer_floor_change_across_batches():
    def baro(t, p):
        return [{"t": t + i, "pressure_hpa": p, "relative_altitude_m": None} for i in range(3)]

    first = ps.summarize("iphone", {"barometer": baro(T0, 1013.00)}, user_id="u")
    assert "etage" not in facts_by_attr(first)
    # -0,4 hPa ≈ +3,3 m : un étage plus haut.
    second = ps.summarize("iphone", {"barometer": baro(T0 + 30, 1012.60)}, user_id="u")
    f = facts_by_attr(second)["etage"]
    assert f["value"] == "monte_1"
    assert f["detail"]["delta_m"] == pytest.approx(3.32, abs=0.05)


def test_small_pressure_drift_is_ignored():
    ps.summarize("iphone", {"barometer": [{"t": T0, "pressure_hpa": 1013.0}]}, user_id="u")
    out = ps.summarize("iphone", {"barometer": [{"t": T0 + 30, "pressure_hpa": 1012.9}]}, user_id="u")
    assert "etage" not in facts_by_attr(out)


def test_place_only_with_configured_home_zone():
    loc = [{"t": T0, "lat": 48.8566, "lon": 2.3522, "accuracy_m": 10, "speed_ms": 0}]
    assert "lieu" not in facts_by_attr(ps.summarize("iphone", {"location": loc}, zone=None))
    home = (48.8566, 2.3522, 120.0)
    f = facts_by_attr(ps.summarize("iphone", {"location": loc}, zone=home))["lieu"]
    assert f["value"] == "maison"
    assert "lat" not in str(f["detail"])  # pas de coordonnées dans le fait
    far = [{"t": T0, "lat": 48.8666, "lon": 2.3522, "accuracy_m": 10}]
    assert facts_by_attr(ps.summarize("iphone", {"location": far}, zone=home))["lieu"]["value"] == "hors_maison"
    edge = [{"t": T0, "lat": 48.8576, "lon": 2.3522, "accuracy_m": 100}]
    assert "lieu" not in facts_by_attr(ps.summarize("iphone", {"location": edge}, zone=home))


def test_sensor_logger_format_is_normalized():
    payload = []
    for i in range(50):
        ns = int((T0 + i / 10) * 1e9)
        payload.append({"name": "accelerometer", "time": ns, "values": {"x": 0.0, "y": 0.0, "z": 0.0}})
        payload.append({"name": "gravity", "time": ns, "values": {"x": 0.0, "y": -9.80665, "z": 0.0}})
    payload.append({"name": "barometer", "time": int(T0 * 1e9), "values": {"pressure": 1010.0, "relativeAltitude": 0}})
    payload.append({"name": "location", "time": int(T0 * 1e9),
                    "values": {"latitude": 1.0, "longitude": 2.0, "horizontalAccuracy": 5, "speed": 0}})
    device, samples = ps.normalize_payload({"messageId": 1, "sessionId": "s", "deviceId": "d", "payload": payload})
    assert device == "iphone"
    assert len(samples["accelerometer"]) == 50
    assert samples["accelerometer"][0]["y"] == pytest.approx(-1.0)
    assert samples["accelerometer"][0]["t"] == pytest.approx(T0)
    assert len(samples["barometer"]) == 1 and len(samples["location"]) == 1
    out = ps.summarize(device, samples)
    assert facts_by_attr(out)["orientation"]["value"] == "portrait"


def test_ingest_keeps_facts_not_raw_samples_and_expires():
    body = {"device": "iphone", "samples": {"accelerometer": accel(still_portrait)}}
    out = ps.ingest("u", body, now=T0 + 5)
    assert out["ok"] and out["n_samples"] == 50
    live = ps.live_facts("u", now=T0 + 6)
    assert {f["args"][1] for f in live} == {"mouvement", "orientation"}
    assert all("x" not in f and "samples" not in f for f in live)
    assert ps.live_facts("u", now=T0 + 5 + ps.TTL["mouvement"] + 1) == []


def test_ingest_rejects_empty_batch():
    assert ps.ingest("u", {"samples": {}})["ok"] is False


def test_expired_facts_are_not_projected_in_the_world():
    fresh = {"pred": "etat", "args": ["iphone", "orientation"], "value": "portrait",
             "expires_at": T0 + 30}
    stale = {"pred": "etat", "args": ["iphone", "mouvement"], "value": "immobile",
             "expires_at": T0 - 1}
    atoms = project_physical([fresh, stale], now=T0)
    assert atoms == [Atom("physical", "etat", ("iphone", "orientation"), "portrait")]
    monde = assemble(physical=[fresh, stale], now=T0)
    assert monde.holds(Atom("physical", "etat", ("iphone", "orientation"), "portrait"))
    assert not monde.holds(Atom("physical", "etat", ("iphone", "mouvement")))
    # Une ligne sans expires_at reste projetée (compatibilité).
    assert project_physical([{"pred": "entity", "args": ["tasse"]}]) == [
        Atom("physical", "entity", ("tasse",))
    ]
