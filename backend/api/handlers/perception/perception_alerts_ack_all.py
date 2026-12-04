"""Handler `POST /perception/alerts/ack-all`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_alerts_ack_all():
    from perception.channels import ack_all

    return ack_all()
