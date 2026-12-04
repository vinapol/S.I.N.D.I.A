"""Router domaine `chat`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["chat"])

from api.handlers.chat.chat import chat as _chat
router.add_api_route(
    '/chat',
    _chat,
    methods=['POST'],
    name='chat',
)

