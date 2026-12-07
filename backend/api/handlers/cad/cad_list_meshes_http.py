"""Handler `GET /cad/meshes`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def cad_list_meshes_http(user_id: str = DEFAULT_USER_ID):
    from tools.cad_tools import cad_list_meshes

    return cad_list_meshes(user_id=user_id)
