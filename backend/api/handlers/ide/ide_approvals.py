"""Handlers ``/ide/approvals`` — file HITL IDE."""
from __future__ import annotations

from fastapi import HTTPException, Query

from api._deps import *  # noqa: F403


def _ide_guard() -> None:
    from ide import config

    if not config.IDE_ENABLED:
        raise HTTPException(status_code=503, detail="IDE désactivé (IDE_ENABLED=0)")


def resolve_user_id(user_id: str | None) -> str:
    """Refuse uid vide ; préfère l'uid lié au jeton si auth active.

    Pas de défaut ``DEFAULT_USER_ID`` sur le query param.
    """
    try:
        import auth.bind_user as bu
        from auth.config import AUTH_ENABLED

        bound = bu._BOUND_UID.get()  # noqa: SLF001
        if bound and str(bound).strip():
            return str(bound).strip()
        if AUTH_ENABLED:
            raise HTTPException(status_code=401, detail="non authentifié")
    except HTTPException:
        raise
    except Exception:
        pass
    uid = (user_id or "").strip()
    if not uid:
        raise HTTPException(status_code=400, detail="user_id requis")
    return uid


def ide_approvals_list(
    user_id: str | None = Query(default=None),
    statut: str = "pending",
):
    """Demandes d'approbation IDE en attente."""
    _ide_guard()
    from ide.approvals import list_approvals

    uid = resolve_user_id(user_id)
    return list_approvals(uid, statut=statut or "pending")


def ide_approvals_accept(
    approval_id: str,
    user_id: str | None = Query(default=None),
):
    """Accepte : relit args, vérifie hash, exécute une fois via IdeService."""
    _ide_guard()
    from ide.approvals import decide_approval

    uid = resolve_user_id(user_id)
    out = decide_approval(uid, approval_id, accept=True)
    status = out.pop("http_status", None)
    if status == 404:
        raise HTTPException(status_code=404, detail=out.get("error") or "introuvable")
    return out


def ide_approvals_reject(
    approval_id: str,
    user_id: str | None = Query(default=None),
):
    """Refuse : archive sans exécuter (préférence, pas échec)."""
    _ide_guard()
    from ide.approvals import decide_approval

    uid = resolve_user_id(user_id)
    out = decide_approval(uid, approval_id, accept=False)
    status = out.pop("http_status", None)
    if status == 404:
        raise HTTPException(status_code=404, detail=out.get("error") or "introuvable")
    return out
