"""Router domaine `media_io`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["media_io"])

from api.handlers.media_io.tts import tts as _tts
router.add_api_route(
    '/tts',
    _tts,
    methods=['POST'],
    name='tts',
)

from api.handlers.media_io.tts_audio import tts_audio as _tts_audio
router.add_api_route(
    '/tts/audio/{filename}',
    _tts_audio,
    methods=['GET'],
    name='tts_audio',
)

from api.handlers.media_io.files_write import files_write as _files_write
router.add_api_route(
    '/files/write',
    _files_write,
    methods=['POST'],
    name='files_write',
)

from api.handlers.media_io.files_read import files_read as _files_read
router.add_api_route(
    '/files/read',
    _files_read,
    methods=['POST'],
    name='files_read',
)

from api.handlers.media_io.files_list import files_list as _files_list
router.add_api_route(
    '/files/list',
    _files_list,
    methods=['POST'],
    name='files_list',
)

from api.handlers.media_io.stt_upload import stt_upload as _stt_upload
router.add_api_route(
    '/stt',
    _stt_upload,
    methods=['POST'],
    name='stt_upload',
)

from api.handlers.media_io.media_file import media_file as _media_file
router.add_api_route(
    '/media/{path:path}',
    _media_file,
    methods=['GET'],
    name='media_file',
)

