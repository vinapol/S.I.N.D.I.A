"""Handler `POST /files/list`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def files_list(body: FileListBody):
    """Arborescence projet pour l'éditeur Code."""
    from tools.file_ops import list_project_tree

    return list_project_tree(
        body.user_id,
        path=body.path,
        max_entries=body.max_entries,
        max_depth=body.max_depth,
    )
