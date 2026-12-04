"""Handler `POST /assist/mail/triage/run`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_mail_triage_run(
    user_id: str = DEFAULT_USER_ID,
    force: bool = True,
    train: bool = False,
    limit: int | None = None,
    query: str | None = None,
):
    """Scan inbox → classifie → propose 1 plan HITL.

    ``train=true`` : jusqu'à TRAIN_MAX mails inbox (apprentissage historique).
    """
    from session.mail_triage import run_triage

    try:
        return run_triage(
            user_id,
            force=force or train,
            train=train,
            limit=limit,
            query=query,
        )
    except Exception as e:
        return {"ok": False, "error": f"triage interrompu : {e}", "reply": "Aucun mail scanné."}
