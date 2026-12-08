"""Router domaine `lexicons` (L2 — surcouche + candidates)."""
from __future__ import annotations

from fastapi import APIRouter, Request

from api._deps import *  # noqa: F403

router = APIRouter(tags=["lexicons"])

from api.handlers.lexicons.lexicons_api import (  # noqa: E402
    candidate_create as _candidate_create,
    candidate_decide as _candidate_decide,
    candidates_list as _candidates_list,
    lexicon_get as _lexicon_get,
    lexicon_rollback as _lexicon_rollback,
    lexicons_list as _lexicons_list,
)

# Ordre : chemins fixes avant {name}
router.add_api_route(
    "/lexicons",
    _lexicons_list,
    methods=["GET"],
    name="lexicons_list",
)
router.add_api_route(
    "/lexicons/candidates",
    _candidates_list,
    methods=["GET"],
    name="lexicons_candidates_list",
)
router.add_api_route(
    "/lexicons/candidates/{entry_id}/decide",
    _candidate_decide,
    methods=["POST"],
    name="lexicons_candidate_decide",
)
router.add_api_route(
    "/lexicons/{name}/candidates",
    _candidate_create,
    methods=["POST"],
    name="lexicons_candidate_create",
)
router.add_api_route(
    "/lexicons/{name}/rollback",
    _lexicon_rollback,
    methods=["POST"],
    name="lexicons_rollback",
)
router.add_api_route(
    "/lexicons/{name}",
    _lexicon_get,
    methods=["GET"],
    name="lexicon_get",
)
