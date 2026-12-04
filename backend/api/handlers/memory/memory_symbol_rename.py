"""Handler `PATCH /memory/relations/symbol`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def memory_symbol_rename(body: SymbolRename):
    """Renomme un symbole partout (correction d'orthographe, UI Phase 6)."""
    return rename_symbol(
        user_id=body.user_id, ancien=body.ancien, nouveau=body.nouveau
    )
