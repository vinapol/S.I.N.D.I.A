"""Router domaine `ide`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["ide"])

from api.handlers.ide.ide_preview import ide_preview as _ide_preview
from api.handlers.ide.ide_status import ide_status as _ide_status
from api.handlers.ide.ide_approvals import (
    ide_approvals_accept as _ide_approvals_accept,
    ide_approvals_list as _ide_approvals_list,
    ide_approvals_reject as _ide_approvals_reject,
)

router.add_api_route(
    '/ide/preview/{slug}/{path:path}',
    _ide_preview,
    methods=['GET'],
    name='ide_preview',
)
router.add_api_route(
    '/ide/preview/{slug}',
    _ide_preview,
    methods=['GET'],
    name='ide_preview_index',
)
router.add_api_route(
    '/ide/status',
    _ide_status,
    methods=['GET'],
    name='ide_status',
)
router.add_api_route(
    '/ide/approvals',
    _ide_approvals_list,
    methods=['GET'],
    name='ide_approvals_list',
)
router.add_api_route(
    '/ide/approvals/{approval_id}/accept',
    _ide_approvals_accept,
    methods=['POST'],
    name='ide_approvals_accept',
)
router.add_api_route(
    '/ide/approvals/{approval_id}/reject',
    _ide_approvals_reject,
    methods=['POST'],
    name='ide_approvals_reject',
)
