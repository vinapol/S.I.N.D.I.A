"""Handler `GET /cad/backends`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403



def cad_backends_http():
    from tools.cad_tools import cad_backends

    return cad_backends()
