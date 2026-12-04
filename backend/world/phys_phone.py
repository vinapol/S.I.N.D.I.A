"""Ingest capteurs téléphone (IMU / orientation) — hors DigitalState."""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID

STORE_DIR = Path(
    os.getenv("PHYS_STORE_DIR")
    or (Path(__file__).resolve().parent.parent / "data" / "phys")
)
MAX_SAMPLES = int(os.getenv("PHYS_PHONE_MAX_SAMPLES", "500"))


def _uid(user_id: str | None) -> str:
    return (user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _path(user_id: str) -> Path:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    return STORE_DIR / f"{_uid(user_id)}_phone.json"


def _load(user_id: str) -> dict[str, Any]:
    p = _path(user_id)
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
    return {"user_id": _uid(user_id), "samples": [], "last": None}


def _save(user_id: str, data: dict[str, Any]) -> None:
    p = _path(user_id)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _derive_attitude(row: dict[str, Any]) -> dict[str, Any]:
    """Calcule pitch/roll/tilt depuis accel ou champs fournis."""
    out = dict(row)
    if out.get("pitch") is not None and out.get("roll") is not None:
        try:
            out["tilt"] = math.hypot(float(out["pitch"]), float(out["roll"]))
        except (TypeError, ValueError):
            pass
        return out
    ax = out.get("ax")
    ay = out.get("ay")
    az = out.get("az")
    if ax is None or ay is None or az is None:
        return out
    try:
        axf, ayf, azf = float(ax), float(ay), float(az)
        # Approx attitude depuis gravité
        pitch = math.atan2(-axf, math.sqrt(ayf * ayf + azf * azf))
        roll = math.atan2(ayf, azf) if azf != 0 else 0.0
        out["pitch"] = pitch
        out["roll"] = roll
        out["tilt"] = math.hypot(pitch, roll)
    except (TypeError, ValueError):
        pass
    return out


def ingest_samples(
    user_id: str | None,
    samples: list[dict[str, Any]] | dict[str, Any],
    *,
    symbolize: bool = False,
    obs_id: str | None = None,
) -> dict[str, Any]:
    """Ajoute un batch de samples IMU/orientation."""
    uid = _uid(user_id)
    data = _load(uid)
    rows_in = samples if isinstance(samples, list) else [samples]
    added: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc).isoformat()
    for raw in rows_in:
        if not isinstance(raw, dict):
            continue
        row = {
            "ts": raw.get("ts") or now,
            "capteur": str(raw.get("capteur") or "phone_imu"),
            "ax": raw.get("ax"),
            "ay": raw.get("ay"),
            "az": raw.get("az"),
            "gx": raw.get("gx"),
            "gy": raw.get("gy"),
            "gz": raw.get("gz"),
            "pitch": raw.get("pitch"),
            "roll": raw.get("roll"),
            "yaw": raw.get("yaw"),
            "obs_id": raw.get("obs_id") or obs_id,
        }
        row = _derive_attitude(row)
        added.append(row)
    buf = list(data.get("samples") or []) + added
    data["samples"] = buf[-MAX_SAMPLES:]
    data["last"] = added[-1] if added else data.get("last")
    data["updated_at"] = now
    data["user_id"] = uid
    _save(uid, data)

    symbols = None
    if symbolize and data.get("last"):
        from world.phys_symbols import symbolize_phone_attitude

        symbols = symbolize_phone_attitude(
            uid,
            data["last"],
            write=True,
            obs_id=obs_id or (data["last"] or {}).get("obs_id"),
        )

    return {
        "ok": True,
        "user_id": uid,
        "n_added": len(added),
        "n_total": len(data["samples"]),
        "last": data["last"],
        "symbols": symbols,
    }


def get_phone_status(user_id: str | None = None, limit: int = 20) -> dict[str, Any]:
    uid = _uid(user_id)
    data = _load(uid)
    samples = list(data.get("samples") or [])
    return {
        "ok": True,
        "user_id": uid,
        "n_samples": len(samples),
        "last": data.get("last"),
        "recent": samples[-max(1, min(limit, 100)) :],
        "updated_at": data.get("updated_at"),
    }
