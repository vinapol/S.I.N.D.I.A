"""Handler `POST /world/phys/phone/sample`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def phys_phone_sample_api(body: PhysPhoneSampleBody):
    from world.phys_phone import ingest_samples

    return ingest_samples(
        body.user_id,
        body.samples,
        symbolize=body.symbolize,
        obs_id=body.obs_id,
    )
