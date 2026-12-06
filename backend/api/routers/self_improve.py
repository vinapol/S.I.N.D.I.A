"""Router domaine `self_improve` (S1–S3)."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["self_improve"])

from api.handlers.self_improve.self_weaknesses_list import (
    self_weaknesses_list as _self_weaknesses_list,
)
router.add_api_route(
    "/self/weaknesses",
    _self_weaknesses_list,
    methods=["GET"],
    name="self_weaknesses_list",
)

from api.handlers.self_improve.self_status import self_status as _self_status
router.add_api_route(
    "/self/status",
    _self_status,
    methods=["GET"],
    name="self_status",
)
