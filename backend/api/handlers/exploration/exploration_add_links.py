"""Handler `POST /exploration/links`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_add_links(req: ExplorationLinksRequest):
    """Ajoute des URLs à la file d'errance web."""
    from exploration import engine as exploration_engine

    return exploration_engine.add_web_links(req.urls, start_if_idle=req.start)
