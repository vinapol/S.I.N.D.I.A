"""Handlers ``/ide/approvals`` — file HITL IDE."""
from __future__ import annotations

from fastapi import HTTPException

from api._deps import *  # noqa: F403
from core.identity import DEFAULT_USER_ID


def _ide_guard() -> None:
    from ide import config

    if not config.IDE_ENABLED:
        raise HTTPException(status_code=503, detail="IDE désactivé (IDE_ENABLED=0)")


def ide_approvals_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
):
    """Demandes d'approbation IDE en attente."""
    _ide_guard()
    from ide.approvals import list_approvals

    return list_approvals(user_id, statut=statut or "pending")


def ide_approvals_accept(
    approval_id: str,
    user_id: str = DEFAULT_USER_ID,
):
    """Accepte : relit args, vérifie hash, exécute une fois via IdeService."""
    _ide_guard()
    from ide.approvals import decide_approval

    out = decide_approval(user_id, approval_id, accept=True)
    status = out.pop("http_status", None)
    if status == 404:
        raise HTTPException(status_code=404, detail=out.get("error") or "introuvable")
    return out


def ide_approvals_reject(
    approval_id: str,
    user_id: str = DEFAULT_USER_ID,
):
    """Refuse : archive sans exécuter (préférence, pas échec)."""
    _ide_guard()
    from ide.approvals import decide_approval

    out = decide_approval(user_id, approval_id, accept=False)
    status = out.pop("http_status", None)
    if status == 404:
        raise HTTPException(status_code=404, detail=out.get("error") or "introuvable")
    return out
