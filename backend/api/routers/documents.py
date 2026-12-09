"""Router domaine `documents`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["documents"])

from api.handlers.documents.documents_structured_templates import documents_structured_templates as _documents_structured_templates
router.add_api_route(
    '/documents/structured/templates',
    _documents_structured_templates,
    methods=['GET'],
    name='documents_structured_templates',
)

from api.handlers.documents.documents_upload import documents_upload as _documents_upload
router.add_api_route(
    '/documents/upload',
    _documents_upload,
    methods=['POST'],
    name='documents_upload',
)

from api.handlers.documents.documents_ingest import documents_ingest as _documents_ingest
router.add_api_route(
    '/documents/{document_id}/ingest',
    _documents_ingest,
    methods=['POST'],
    name='documents_ingest',
)

from api.handlers.documents.documents_list import documents_list as _documents_list
router.add_api_route(
    '/documents',
    _documents_list,
    methods=['GET'],
    name='documents_list',
)

from api.handlers.documents.documents_get import documents_get as _documents_get
router.add_api_route(
    '/documents/{document_id}',
    _documents_get,
    methods=['GET'],
    name='documents_get',
)

from api.handlers.documents.documents_preview import documents_preview as _documents_preview
router.add_api_route(
    '/documents/{document_id}/preview',
    _documents_preview,
    methods=['GET'],
    name='documents_preview',
)

from api.handlers.documents.documents_file import documents_file as _documents_file
router.add_api_route(
    '/documents/{document_id}/file',
    _documents_file,
    methods=['GET'],
    name='documents_file',
)

from api.handlers.documents.documents_delete import documents_delete as _documents_delete
router.add_api_route(
    '/documents/{document_id}',
    _documents_delete,
    methods=['DELETE'],
    name='documents_delete',
)

from api.handlers.documents.documents_structured_approve import documents_structured_approve as _documents_structured_approve
router.add_api_route(
    '/documents/structured/{plan_id}/approve',
    _documents_structured_approve,
    methods=['POST'],
    name='documents_structured_approve',
)

