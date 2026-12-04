"""Handler `POST /perception/alerts/{alert_id}/ack`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_alert_ack(alert_id: str):
    from perception.channels import ack_alert

    return ack_alert(alert_id)
