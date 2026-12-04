"""Handler `POST /world/simulate`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def world_simulate_api(body: WorldSimulateBody):
    """Projette les conséquences d'une hypothèse — aucune écriture mémoire."""
    from world.simulate import format_simulation_reply, simulate

    res = simulate(
        user_id=body.user_id,
        hypothesis=body.hypothesis,
        text=body.text,
        horizon_s=body.horizon_s,
    )
    out = dict(res)
    out["reply"] = format_simulation_reply(res)
    return out
