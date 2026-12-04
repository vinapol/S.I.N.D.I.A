"""Router domaine `health`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["health"])

from api.handlers.health.health import health as _health
router.add_api_route(
    '/health',
    _health,
    methods=['GET'],
    name='health',
)

