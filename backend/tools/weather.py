"""Météo gratuite — Open-Meteo (géocodage + forecast, sans clé API)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

_UA = "SINDIA-weather/1.0"


def _get_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"ok": True, "data": json.loads(resp.read().decode("utf-8"))}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}: {e.read()[:200]!r}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def weather_free(
    user_id: str,
    query: str | None = None,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict[str, Any]:
    """Prévisions courtes pour une ville ou des coordonnées."""
    place = (city or query or "").strip()
    lat, lon = latitude, longitude
    label = place or "coords"

    if lat is None or lon is None:
        if not place:
            return {
                "ok": False,
                "error": "ville (query/city) ou latitude+longitude requis",
            }
        geo = _get_json(
            "https://geocoding-api.open-meteo.com/v1/search?"
            + urllib.parse.urlencode({"name": place, "count": 1, "language": "fr"})
        )
        if not geo.get("ok"):
            return geo
        results = (geo.get("data") or {}).get("results") or []
        if not results:
            return {"ok": False, "error": f"ville introuvable : {place}"}
        hit = results[0]
        lat = float(hit["latitude"])
        lon = float(hit["longitude"])
        label = ", ".join(
            p
            for p in (
                hit.get("name"),
                hit.get("admin1"),
                hit.get("country"),
            )
            if p
        )

    fc = _get_json(
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum",
                "timezone": "auto",
                "forecast_days": 3,
            }
        )
    )
    if not fc.get("ok"):
        return fc
    data = fc["data"]
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    days = []
    times = daily.get("time") or []
    for i, day in enumerate(times[:3]):
        days.append(
            {
                "date": day,
                "tmax": (daily.get("temperature_2m_max") or [None])[i],
                "tmin": (daily.get("temperature_2m_min") or [None])[i],
                "precip_mm": (daily.get("precipitation_sum") or [None])[i],
            }
        )
    summary = (
        f"{label} : {cur.get('temperature_2m')}°C, "
        f"humidité {cur.get('relative_humidity_2m')}%, "
        f"vent {cur.get('wind_speed_10m')} km/h"
    )
    return {
        "ok": True,
        "tool": "weather_free",
        "place": label,
        "latitude": lat,
        "longitude": lon,
        "current": cur,
        "daily": days,
        "summary": summary,
        "data": [{"title": label, "text": summary, **{k: v for k, v in cur.items()}}],
        "user_id": user_id,
    }
