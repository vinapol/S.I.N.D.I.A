"""Handler `GET /cad/atelier/backends`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403







def cad_atelier_backends_http():
    from tools.cad_atelier import cad_atelier_backends

    return cad_atelier_backends()
