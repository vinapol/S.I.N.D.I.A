"""Handler `POST /assist/daily/run-pack`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_daily_run_pack(
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
    slot: str = "auto",
):
    """Digest pack : matin (ensure+briefing) / soir / auto selon l'heure.

    Alias documenté de ``/assist/digest/run`` + ensure.
    slot=morning|evening|auto|both — voir ``world.digest.run_pack``.
    Scheduler optionnel : ``DIGEST_SCHEDULER=1`` (heures DIGEST_MORNING_HOUR /
    DIGEST_EVENING_HOUR, défaut 8h / 18h Europe/Paris).
    """
    from world.digest import run_pack

    return run_pack(user_id, slot=slot, force=force)
