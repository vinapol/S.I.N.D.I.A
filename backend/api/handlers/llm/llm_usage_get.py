"""Handler `GET /llm/usage`."""
from __future__ import annotations

from fastapi import Request

from api._deps import *  # noqa: F403


def llm_usage_get(request: Request, user_id: str = DEFAULT_USER_ID):
    from input.llm_usage import usage_summary

    try:
        from auth.bind_user import current_user

        uid = current_user(request)
    except Exception:
        uid = user_id
    return usage_summary(uid)
