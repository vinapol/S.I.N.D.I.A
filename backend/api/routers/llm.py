"""Router domaine `llm`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["llm"])

from api.handlers.llm.llm_runtime_get import llm_runtime_get as _llm_runtime_get
router.add_api_route(
    '/llm/runtime',
    _llm_runtime_get,
    methods=['GET'],
    name='llm_runtime_get',
)

from api.handlers.llm.llm_runtime_mode import llm_runtime_mode as _llm_runtime_mode
router.add_api_route(
    '/llm/runtime/mode',
    _llm_runtime_mode,
    methods=['POST'],
    name='llm_runtime_mode',
)

from api.handlers.llm.llm_usage_get import llm_usage_get as _llm_usage_get
router.add_api_route(
    '/llm/usage',
    _llm_usage_get,
    methods=['GET'],
    name='llm_usage_get',
)

