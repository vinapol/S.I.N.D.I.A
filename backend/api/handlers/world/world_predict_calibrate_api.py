"""Handler `POST /world/predict/calibrate`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def world_predict_calibrate_api(user_id: str = DEFAULT_USER_ID):
    """P6 — calibre la confiance vs état observé actuel."""
    from world.predict import calibrate_against
    from world.state import get_world_state

    st = get_world_state(user_id)
    observed = st.get("state")
    if not observed:
        return {"ok": False, "error": "pas de DigitalState observé"}
    return calibrate_against(observed)
