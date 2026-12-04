"""Handler `POST /exploration/challenges/retry/{challenge_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def exploration_challenges_retry_api(challenge_id: str, user_id: str = DEFAULT_USER_ID):
    """Relance manuellement un challenge spécifique (par son UUID builtins)."""
    from exploration.code_challenges import get_all_challenges
    from exploration import engine as exploration_engine

    challenges = {c["id"]: c for c in get_all_challenges()}
    if challenge_id not in challenges:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Challenge {challenge_id!r} introuvable.")

    # Retire le challenge de la file « done » puis le rejoue explicitement
    state = exploration_engine._load_state()
    done = state.get("done_challenges")
    if isinstance(done, dict):
        done.pop(challenge_id, None)
        state["done_challenges"] = done
        exploration_engine._save_state(state)

    return exploration_engine.step_challenge_isolated(
        user_id=user_id, challenge_id=challenge_id
    )
