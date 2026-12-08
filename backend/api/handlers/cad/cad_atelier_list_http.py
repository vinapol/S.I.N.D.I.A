"""Handler `GET /cad/atelier/parts`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403
from auth.bind_user import current_user


def cad_atelier_list_http(request: Request):
    from tools.cad_atelier import cad_atelier_list

    return cad_atelier_list(user_id=current_user(request))
