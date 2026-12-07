"""Handlers candidats d'évaluation (export fichier, jamais jeu figé)."""
from __future__ import annotations

from api._deps import *  # noqa: F403


def self_eval_candidates_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str | None = None,
    limit: int = 50,
):
    from self_improve.eval_candidates import list_candidates

    return list_candidates(user_id, statut=statut, limit=limit)


def self_eval_candidates_validate(
    candidate_id: str,
    user_id: str = DEFAULT_USER_ID,
):
    from self_improve.eval_candidates import validate_candidate

    return validate_candidate(user_id, candidate_id)
