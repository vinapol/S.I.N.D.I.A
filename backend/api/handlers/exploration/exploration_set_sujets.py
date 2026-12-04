"""Handler `POST /exploration/sujets`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_set_sujets(req: ExplorationSujetsRequest):
    """Désigne les sujets d'errance (filtre N1 fichiers + N2 challenges)."""
    from exploration import engine as exploration_engine

    return exploration_engine.set_sujets(req.sujets)
