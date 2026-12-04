"""Router domaine `code`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["code"])

from api.handlers.code.code_chat_endpoint import code_chat_endpoint as _code_chat_endpoint
router.add_api_route(
    '/code/chat',
    _code_chat_endpoint,
    methods=['POST'],
    name='code_chat_endpoint',
)

from api.handlers.code.code_chat_history import code_chat_history as _code_chat_history
router.add_api_route(
    '/code/chat/history',
    _code_chat_history,
    methods=['GET'],
    name='code_chat_history',
)

