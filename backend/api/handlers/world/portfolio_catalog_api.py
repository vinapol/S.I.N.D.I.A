"""Handler `GET /world/portfolio`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def portfolio_catalog_api():
    from world.portfolio_graph import portfolio_catalog

    return portfolio_catalog()
