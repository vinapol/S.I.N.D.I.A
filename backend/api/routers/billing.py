"""Router domaine `billing`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["billing"])

from api.handlers.billing.invoices_list import invoices_list as _invoices_list
router.add_api_route(
    '/invoices',
    _invoices_list,
    methods=['GET'],
    name='invoices_list',
)

from api.handlers.billing.prestations_list import prestations_list as _prestations_list
router.add_api_route(
    '/prestations',
    _prestations_list,
    methods=['GET'],
    name='prestations_list',
)

from api.handlers.billing.invoices_get import invoices_get as _invoices_get
router.add_api_route(
    '/invoices/{invoice_number}',
    _invoices_get,
    methods=['GET'],
    name='invoices_get',
)

