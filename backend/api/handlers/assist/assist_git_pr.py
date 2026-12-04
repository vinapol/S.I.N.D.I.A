"""Handler `POST /assist/git/pr`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_git_pr(body: GitPRBody):
    """HITL : branche + commit + push optionnel + PR/MR."""
    from session.git_remote import create_branch_commit_push, open_merge_request

    step = create_branch_commit_push(
        body.user_id,
        branch=body.branch,
        commit_message=body.commit_message,
        push=body.push,
    )
    if not step.get("ok"):
        return step
    if not body.open_mr:
        return step
    mr = open_merge_request(
        body.user_id,
        title=body.title,
        body=body.body,
        head_branch=body.branch,
    )
    return {"ok": mr.get("ok") and step.get("ok"), "git": step, "mr": mr}
