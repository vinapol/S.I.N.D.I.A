"""Handlers ``/world/physical/*`` : capteurs du téléphone → faits physiques."""
from __future__ import annotations

from fastapi import HTTPException

from core.identity import DEFAULT_USER_ID


def world_physical_sensors(body: dict, user_id: str = DEFAULT_USER_ID):
    """Lot IMU / baromètre / GPS (app SINDIA ou Sensor Logger) → faits physiques.

    Les échantillons bruts ne sont pas gardés : seuls les faits résumés
    (confiance, source, observed_at, expires_at) restent en mémoire courte.
    """
    from world.physical_sensors import ingest

    uid = str(body.get("user_id") or user_id) if isinstance(body, dict) else user_id
    try:
        out = ingest(uid, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "lot vide")
    return out


def world_physical_facts(user_id: str = DEFAULT_USER_ID):
    """Faits physiques encore valides + contradictions récentes entre capteurs."""
    from world.monde import project_physical
    from world.physical_sensors import live_facts, recent_contradictions

    facts = live_facts(user_id)
    return {
        "ok": True,
        "facts": facts,
        "atoms": [
            {"domain": a.domain, "pred": a.pred, "args": list(a.args), "value": a.value}
            for a in project_physical(facts)
        ],
        "contradictions": recent_contradictions(user_id),
    }
