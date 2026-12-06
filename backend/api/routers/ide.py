"""Router domaine `ide`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["ide"])

from api.handlers.ide.ide_status import ide_status as _ide_status
router.add_api_route(
    '/ide/status',
    _ide_status,
    methods=['GET'],
    name='ide_status',
)
