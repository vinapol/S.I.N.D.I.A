"""Handler `POST /exploration/curriculum/seed`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_curriculum_seed(force: bool = False):
    from exploration.code_challenges import seed_curriculum

    return seed_curriculum(force=force)
