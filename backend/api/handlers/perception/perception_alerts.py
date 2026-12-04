"""Handler `GET /perception/alerts`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def perception_alerts(include_acked: bool = False, limit: int = 30):
    """Alertes channels bureau (mail + Slack) non acquittées par défaut."""
    from perception.channels import list_alerts

    return list_alerts(include_acked=include_acked, limit=limit)
