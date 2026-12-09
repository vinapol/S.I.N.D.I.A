"""Handler `GET /llm/usage`."""
from __future__ import annotations

from fastapi import Request

from api._deps import *  # noqa: F403


def llm_usage_get(request: Request):
    """Usage du jeton uniquement — pas de repli sur un user_id client."""
    from auth.bind_user import current_user
    from input.llm_usage import usage_summary

    return usage_summary(current_user(request))
