"""Handler `POST /assist/briefing/announce`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_briefing_announce(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Rejoue le briefing du pack quotidien (toast + TTS)."""
    from world.briefing import announce_daily_pack
    from world.daily_objectives import pack_goals_for, self_improve_goal_for, status as daily_status

    st = daily_status(user_id)
    return announce_daily_pack(
        user_id,
        goals=st.get("goals") or pack_goals_for(),
        self_improve=st.get("self_improve") or self_improve_goal_for(),
        veille_seeds=10 if st.get("veille_seeded") else 0,
        open_plans=int(st.get("open") or 0),
        force=force,
    )
