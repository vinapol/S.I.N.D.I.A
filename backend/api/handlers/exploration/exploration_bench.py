"""Handler `GET /exploration/bench`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_bench(user_id: str = DEFAULT_USER_ID):
    from exploration.derived_challenges import run_bench

    return run_bench(user_id)
