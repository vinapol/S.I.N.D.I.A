"""Handler `POST /exploration/start`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_start_api(req: ExplorationStartRequest | None = None):
    from exploration import engine as exploration_engine
    targets = req.targets if req else None
    sujets = req.sujets if req else None
    interval_s = req.interval_s if req else None
    return exploration_engine.start(
        targets=targets, interval_s=interval_s, sujets=sujets
    )
