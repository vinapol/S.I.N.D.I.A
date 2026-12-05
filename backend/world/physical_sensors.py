"""Capteurs du téléphone → faits symboliques du domaine ``physical``.

Palier 1 : lecture seule. Un lot d'échantillons (IMU, baromètre, GPS) est
résumé de façon déterministe en quelques faits ``etat(appareil, attribut) =
valeur``. Chaque fait porte une confiance, une source, la date d'observation
et une date d'expiration : un fait périmé n'est plus projeté dans le monde.

Les échantillons bruts ne sont pas gardés. Seule une petite mémoire de la
pression moyenne par lot (``_PRESSURE_RING``) sert à voir un changement
d'étage entre deux lots, et les derniers résumés restent en mémoire.

Deux capteurs qui se contredisent ne bloquent rien : la contradiction est
rapportée (``contradictions``) et les deux faits restent, chacun avec sa
confiance.

Formats acceptés par ``normalize_payload`` :

- SINDIA (app mobile) ::

    {"device": "iphone", "accel_unit": "g",
     "samples": {"accelerometer": [{"t": 1733320000.1, "x": 0, "y": -1, "z": 0}],
                 "gyroscope": [{"t": ..., "x": ..., "y": ..., "z": ...}],
                 "magnetometer": [...],
                 "barometer": [{"t": ..., "pressure_hpa": 1013.2,
                                "relative_altitude_m": 0.0}],
                 "location": [{"t": ..., "lat": 48.85, "lon": 2.35,
                               "accuracy_m": 12, "speed_ms": 0.0}]}}

- Sensor Logger (push HTTP) ::

    {"messageId": 1, "sessionId": "...", "deviceId": "...",
     "payload": [{"name": "accelerometer", "time": 1733320000123456789,
                  "values": {"x": .., "y": .., "z": ..}}, ...]}
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import deque
from typing import Any

G = 9.80665
SOURCE = "iphone"

# Durées de validité (secondes). Un état de mouvement vieillit vite, un lieu
# un peu moins.
TTL = {
    "mouvement": 30.0,
    "orientation": 30.0,
    "rotation": 30.0,
    "etage": 300.0,
    "lieu": 600.0,
}

# Seuils, en g (écart-type de la norme de l'accélération).
STILL_STD_G = 0.015
MOVING_STD_G = 0.04
STEP_PEAK_G = 0.12
STEP_MIN_GAP_S = 0.25
CADENCE_HZ = (1.2, 2.8)
ROTATION_RAD_S = 0.6
FLOOR_M = 3.0
FLOOR_TRIGGER_M = 2.2
HPA_TO_M = 8.3  # près du sol, 1 hPa ≈ 8,3 m
GPS_MOVING_MS = 1.5

_RING_SIZE = 120
_PRESSURE_RING: dict[tuple[str, str], deque] = {}
_FACTS: dict[str, dict[tuple, dict]] = {}
_CONTRADICTIONS: dict[str, deque] = {}
_LOCK = threading.Lock()


# --------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------

def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _ts(v: Any) -> float | None:
    """Secondes epoch. Accepte s, ms ou ns (Sensor Logger envoie des ns)."""
    f = _num(v)
    if f is None:
        return None
    if f > 1e17:
        return f / 1e9
    if f > 1e11:
        return f / 1e3
    return f


def _xyz(row: dict, scale: float = 1.0) -> dict | None:
    t = _ts(row.get("t", row.get("time")))
    vals = row.get("values") if isinstance(row.get("values"), dict) else row
    x, y, z = (_num(vals.get(k)) for k in ("x", "y", "z"))
    if t is None or x is None or y is None or z is None:
        return None
    return {"t": t, "x": x * scale, "y": y * scale, "z": z * scale}


def _empty() -> dict[str, list[dict]]:
    return {k: [] for k in ("accelerometer", "gyroscope", "magnetometer", "barometer", "location")}


def _from_sensor_logger(payload: list) -> dict[str, list[dict]]:
    out = _empty()
    user_acc: list[dict] = []
    gravity: list[dict] = []
    total: list[dict] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").lower()
        vals = item.get("values") if isinstance(item.get("values"), dict) else {}
        t = _ts(item.get("time"))
        if t is None:
            continue
        row = {"t": t, **vals}
        if name == "totalacceleration":
            s = _xyz(row, 1.0 / G)
            if s:
                total.append(s)
        elif name == "accelerometer":
            s = _xyz(row, 1.0 / G)
            if s:
                user_acc.append(s)
        elif name == "gravity":
            s = _xyz(row, 1.0 / G)
            if s:
                gravity.append(s)
        elif name == "gyroscope":
            s = _xyz(row)
            if s:
                out["gyroscope"].append(s)
        elif name == "magnetometer":
            s = _xyz(row)
            if s:
                out["magnetometer"].append(s)
        elif name == "barometer":
            p = _num(vals.get("pressure"))
            if p is not None:
                out["barometer"].append(
                    {"t": t, "pressure_hpa": p,
                     "relative_altitude_m": _num(vals.get("relativeAltitude"))}
                )
        elif name == "location":
            lat, lon = _num(vals.get("latitude")), _num(vals.get("longitude"))
            if lat is not None and lon is not None:
                out["location"].append(
                    {"t": t, "lat": lat, "lon": lon,
                     "accuracy_m": _num(vals.get("horizontalAccuracy")),
                     "speed_ms": _num(vals.get("speed"))}
                )
    if total:
        out["accelerometer"] = total
    elif user_acc and gravity:
        # Sensor Logger iOS sépare accélération utilisateur et gravité.
        n = min(len(user_acc), len(gravity))
        out["accelerometer"] = [
            {"t": user_acc[i]["t"],
             **{k: user_acc[i][k] + gravity[i][k] for k in ("x", "y", "z")}}
            for i in range(n)
        ]
    else:
        out["accelerometer"] = user_acc
    return out


def normalize_payload(body: dict) -> tuple[str, dict[str, list[dict]]]:
    """Retourne ``(appareil, échantillons triés par temps)``."""
    if not isinstance(body, dict):
        raise ValueError("corps JSON attendu")
    if isinstance(body.get("payload"), list):
        device = str(body.get("device") or SOURCE)
        samples = _from_sensor_logger(body["payload"])
    else:
        device = str(body.get("device") or SOURCE)
        raw = body.get("samples") or {}
        if not isinstance(raw, dict):
            raise ValueError("samples doit être un objet")
        unit = str(body.get("accel_unit") or "g").lower()
        scale = 1.0 if unit == "g" else 1.0 / G
        samples = _empty()
        for row in raw.get("accelerometer") or []:
            s = _xyz(row, scale) if isinstance(row, dict) else None
            if s:
                samples["accelerometer"].append(s)
        for key in ("gyroscope", "magnetometer"):
            for row in raw.get(key) or []:
                s = _xyz(row) if isinstance(row, dict) else None
                if s:
                    samples[key].append(s)
        for row in raw.get("barometer") or []:
            if not isinstance(row, dict):
                continue
            t, p = _ts(row.get("t")), _num(row.get("pressure_hpa"))
            if t is not None and p is not None:
                samples["barometer"].append(
                    {"t": t, "pressure_hpa": p,
                     "relative_altitude_m": _num(row.get("relative_altitude_m"))}
                )
        for row in raw.get("location") or []:
            if not isinstance(row, dict):
                continue
            t, lat, lon = _ts(row.get("t")), _num(row.get("lat")), _num(row.get("lon"))
            if t is not None and lat is not None and lon is not None:
                samples["location"].append(
                    {"t": t, "lat": lat, "lon": lon,
                     "accuracy_m": _num(row.get("accuracy_m")),
                     "speed_ms": _num(row.get("speed_ms"))}
                )
    device = "".join(c for c in device.lower() if c.isalnum() or c in "_-")[:40] or SOURCE
    for rows in samples.values():
        rows.sort(key=lambda r: r["t"])
    return device, samples


# --------------------------------------------------------------------------
# Résumé déterministe
# --------------------------------------------------------------------------

def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _std(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _fact(device: str, attr: str, value: str, conf: float, observed_at: float,
          **detail: Any) -> dict:
    ttl = TTL.get(attr, 60.0)
    return {
        "pred": "etat",
        "args": [device, attr],
        "value": value,
        "confidence": round(_clamp(conf), 2),
        "source": SOURCE,
        "observed_at": round(observed_at, 3),
        "ttl_s": ttl,
        "expires_at": round(observed_at + ttl, 3),
        "detail": detail,
    }


def count_steps(times: list[float], mags: list[float]) -> int:
    """Pics de la norme au-dessus de la moyenne + ``STEP_PEAK_G``."""
    if len(mags) < 3:
        return 0
    m = _mean(mags)
    steps, last = 0, -1e9
    for i in range(1, len(mags) - 1):
        v = mags[i] - m
        if v > STEP_PEAK_G and mags[i] >= mags[i - 1] and mags[i] > mags[i + 1]:
            if times[i] - last >= STEP_MIN_GAP_S:
                steps += 1
                last = times[i]
    return steps


def _motion(device: str, acc: list[dict]) -> tuple[dict | None, dict]:
    if len(acc) < 5:
        return None, {}
    times = [s["t"] for s in acc]
    mags = [math.sqrt(s["x"] ** 2 + s["y"] ** 2 + s["z"] ** 2) for s in acc]
    span = max(times[-1] - times[0], 1e-6)
    std = _std(mags)
    steps = count_steps(times, mags)
    cadence = steps / span if span > 0 else 0.0
    rate = (len(acc) - 1) / span
    stats = {"std_g": round(std, 4), "steps": steps, "cadence_hz": round(cadence, 2),
             "rate_hz": round(rate, 1), "span_s": round(span, 2), "n": len(acc)}
    obs = times[-1]
    if std < STILL_STD_G:
        conf = 0.6 + 0.4 * (1 - std / STILL_STD_G)
        conf *= _clamp(span / 3.0)  # un lot très court reste incertain
        return _fact(device, "mouvement", "immobile", conf, obs, **stats), stats
    if (
        rate >= 8
        and std >= MOVING_STD_G
        and steps >= 3
        and CADENCE_HZ[0] <= cadence <= CADENCE_HZ[1]
    ):
        conf = 0.55 + 0.1 * min(steps, 4)
        return _fact(device, "mouvement", "en_marche", conf, obs, **stats), stats
    if std >= MOVING_STD_G:
        conf = 0.5 + 0.4 * _clamp((std - MOVING_STD_G) / 0.1)
        return _fact(device, "mouvement", "en_mouvement", conf, obs, **stats), stats
    # Zone grise entre immobile et en mouvement : pas de fait.
    return None, stats


def _orientation(device: str, acc: list[dict]) -> dict | None:
    if len(acc) < 3:
        return None
    gx, gy, gz = (_mean([s[k] for s in acc]) for k in ("x", "y", "z"))
    norm = math.sqrt(gx * gx + gy * gy + gz * gz)
    if norm < 0.5 or norm > 1.5:
        return None  # pas de gravité nette (secousses, chute)
    ax, ay, az = abs(gx) / norm, abs(gy) / norm, abs(gz) / norm
    if az >= 0.8:
        value, dom = "a_plat", az
    elif ay >= ax:
        value, dom = "portrait", ay
    else:
        value, dom = "paysage", ax
    conf = _clamp((dom - 0.55) / 0.4) * (1.0 - _clamp(abs(norm - 1.0) * 2))
    if conf < 0.3:
        return None
    return _fact(device, "orientation", value, conf, acc[-1]["t"],
                 gravite=[round(gx, 3), round(gy, 3), round(gz, 3)])


def _rotation(device: str, gyro: list[dict]) -> dict | None:
    if len(gyro) < 3:
        return None
    rates = [math.sqrt(s["x"] ** 2 + s["y"] ** 2 + s["z"] ** 2) for s in gyro]
    mean = _mean(rates)
    if mean >= ROTATION_RAD_S:
        return _fact(device, "rotation", "tourne", 0.5 + 0.4 * _clamp(mean / 2),
                     gyro[-1]["t"], rad_s=round(mean, 3))
    if mean < 0.05:
        return _fact(device, "rotation", "stable", 0.8, gyro[-1]["t"], rad_s=round(mean, 3))
    return None


def _floor(device: str, user_id: str, baro: list[dict], now: float) -> dict | None:
    if not baro:
        return None
    p = _mean([b["pressure_hpa"] for b in baro])
    t = baro[-1]["t"]
    key = (user_id, device)
    with _LOCK:
        ring = _PRESSURE_RING.setdefault(key, deque(maxlen=_RING_SIZE))
        # Référence : la plus ancienne pression des 2 dernières minutes.
        ref = next(((rt, rp) for rt, rp in ring if t - rt <= 120.0), None)
        ring.append((t, p))
    within = [b["relative_altitude_m"] for b in baro if b.get("relative_altitude_m") is not None]
    delta_m = None
    if ref is not None:
        delta_m = (ref[1] - p) * HPA_TO_M
    elif len(within) >= 2:
        delta_m = within[-1] - within[0]
    if delta_m is None or abs(delta_m) < FLOOR_TRIGGER_M:
        return None
    floors = round(delta_m / FLOOR_M) or (1 if delta_m > 0 else -1)
    value = f"monte_{abs(floors)}" if floors > 0 else f"descend_{abs(floors)}"
    conf = 0.5 + 0.4 * _clamp((abs(delta_m) - FLOOR_TRIGGER_M) / FLOOR_M)
    return _fact(device, "etage", value, conf, t, delta_m=round(delta_m, 2),
                 pression_hpa=round(p, 2))


def home_zone() -> tuple[float, float, float] | None:
    lat = _num(os.getenv("SINDIA_HOME_LAT"))
    lon = _num(os.getenv("SINDIA_HOME_LON"))
    if lat is None or lon is None:
        return None
    radius = _num(os.getenv("SINDIA_HOME_RADIUS_M")) or 120.0
    return lat, lon, radius


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _place(device: str, loc: list[dict], zone: tuple[float, float, float] | None) -> dict | None:
    """``lieu`` seulement si une zone maison est configurée."""
    if not loc or zone is None:
        return None
    last = loc[-1]
    acc = last.get("accuracy_m")
    acc = 50.0 if acc is None or acc < 0 else acc
    if acc > 200:
        return None
    d = haversine_m(last["lat"], last["lon"], zone[0], zone[1])
    radius = zone[2]
    if d + acc <= radius:
        value, conf = "maison", 0.9
    elif d <= radius and acc <= radius / 2:
        value, conf = "maison", 0.65
    elif d - acc > radius:
        value, conf = "hors_maison", 0.85
    else:
        return None  # trop proche de la limite pour trancher
    # Coordonnées volontairement non recopiées dans le fait.
    return _fact(device, "lieu", value, conf, last["t"], distance_m=round(d),
                 precision_m=round(acc))


def _contradictions(facts: list[dict], gyro_fact: dict | None, loc: list[dict]) -> list[dict]:
    out: list[dict] = []
    motion = next((f for f in facts if f["args"][1] == "mouvement"), None)
    if motion and motion["value"] == "immobile" and gyro_fact and gyro_fact["value"] == "tourne":
        out.append({
            "kind": "capteurs_divergents",
            "attribut": "mouvement",
            "detail": "accéléromètre immobile mais gyroscope en rotation",
            "facts": [motion["value"], "rotation=tourne"],
        })
    speeds = [s["speed_ms"] for s in loc if s.get("speed_ms") is not None and s["speed_ms"] >= 0]
    if motion and motion["value"] == "immobile" and speeds and max(speeds) >= GPS_MOVING_MS:
        out.append({
            "kind": "capteurs_divergents",
            "attribut": "mouvement",
            "detail": f"accéléromètre immobile mais GPS à {max(speeds):.1f} m/s (véhicule ?)",
            "facts": [motion["value"], "gps_vitesse"],
        })
    floor = next((f for f in facts if f["args"][1] == "etage"), None)
    if floor and motion and motion["value"] == "immobile":
        # Un ascenseur garde le téléphone immobile : on le signale sans trancher.
        out.append({
            "kind": "a_confirmer",
            "attribut": "etage",
            "detail": "changement d'étage sans mouvement (ascenseur, ou météo ?)",
            "facts": [floor["value"], motion["value"]],
        })
    return out


def summarize(
    device: str,
    samples: dict[str, list[dict]],
    *,
    user_id: str = "default",
    zone: tuple[float, float, float] | None = None,
    now: float | None = None,
) -> dict:
    """Résumé pur (hors anneau de pression) : faits + contradictions."""
    now = time.time() if now is None else now
    acc = samples.get("accelerometer") or []
    gyro = samples.get("gyroscope") or []
    loc = samples.get("location") or []
    facts: list[dict] = []
    motion, stats = _motion(device, acc)
    if motion:
        facts.append(motion)
    orient = _orientation(device, acc)
    if orient:
        facts.append(orient)
    rot = _rotation(device, gyro)
    if rot:
        facts.append(rot)
    floor = _floor(device, user_id, samples.get("barometer") or [], now)
    if floor:
        facts.append(floor)
    place = _place(device, loc, zone)
    if place:
        facts.append(place)
    return {
        "facts": facts,
        "contradictions": _contradictions(facts, rot, loc),
        "stats": {"accelerometer": stats,
                  **{k: len(v) for k, v in samples.items()}},
    }


# --------------------------------------------------------------------------
# Mémoire courte (faits seulement) et lecture pour le monde
# --------------------------------------------------------------------------

def ingest(user_id: str, body: dict, *, now: float | None = None) -> dict:
    device, samples = normalize_payload(body)
    n = sum(len(v) for v in samples.values())
    if n == 0:
        return {"ok": False, "error": "aucun échantillon exploitable", "device": device}
    now = time.time() if now is None else now
    out = summarize(device, samples, user_id=user_id, zone=home_zone(), now=now)
    with _LOCK:
        store = _FACTS.setdefault(user_id, {})
        previous = {k: dict(v) for k, v in store.items()}
        for f in out["facts"]:
            store[(f["pred"], tuple(f["args"]))] = f
        ring = _CONTRADICTIONS.setdefault(user_id, deque(maxlen=50))
        for c in out["contradictions"]:
            ring.append({**c, "device": device, "at": round(now, 3)})
        current = [dict(f) for _, f in sorted(store.items())]
    _passive_after_ingest(user_id, previous, current, now=now)
    return {"ok": True, "device": device, "n_samples": n, **out}


def _passive_after_ingest(
    user_id: str,
    previous: dict,
    current: list[dict],
    *,
    now: float,
) -> None:
    """Observation passive : jamais bloquant, n'altère pas le retour d'``ingest``."""
    try:
        from world import passive_transitions as pt

        expired = [f for f in previous.values() if not is_live(f, now)]
        for row in expired:
            try:
                pt.observe_expiry(user_id, {**row, "domain": "physical"}, now=now)
            except Exception:
                pass
        live = [{**f, "domain": "physical"} for f in current if is_live(f, now)]
        try:
            pt.observe(user_id, live, source="physical", now=now)
        except Exception:
            pass
    except Exception:
        return


def is_live(row: dict, now: float | None = None) -> bool:
    exp = _num(row.get("expires_at")) if isinstance(row, dict) else None
    if exp is None:
        return True
    return exp > (time.time() if now is None else now)


def live_facts(user_id: str, now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    expired: list[dict] = []
    with _LOCK:
        store = _FACTS.get(user_id, {})
        for key in [k for k, f in store.items() if not is_live(f, now)]:
            expired.append(dict(store.pop(key)))
        live = [dict(f) for _, f in sorted(store.items())]
    for row in expired:
        try:
            from world import passive_transitions as pt

            pt.observe_expiry(user_id, {**row, "domain": "physical"}, now=now)
        except Exception:
            pass
    return live


def recent_contradictions(user_id: str) -> list[dict]:
    with _LOCK:
        return list(_CONTRADICTIONS.get(user_id, ()))


def reset(user_id: str | None = None) -> None:
    """Tests : vide la mémoire courte."""
    with _LOCK:
        if user_id is None:
            _FACTS.clear()
            _CONTRADICTIONS.clear()
            _PRESSURE_RING.clear()
            return
        _FACTS.pop(user_id, None)
        _CONTRADICTIONS.pop(user_id, None)
        for k in [k for k in _PRESSURE_RING if k[0] == user_id]:
            _PRESSURE_RING.pop(k, None)
