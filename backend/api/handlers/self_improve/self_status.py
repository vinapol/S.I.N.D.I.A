"""Handler `GET /self/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def self_status(user_id: str = DEFAULT_USER_ID):
    from self_improve.audit import budget_limits, current_usage
    from self_improve.config import (
        SELF_IMPROVE_CRITIC_LLM,
        hitl_self_model_required,
        interval_s,
        is_enabled,
        refresh,
        scheduler_enabled,
    )
    from self_improve.scheduler import scheduler_running
    from self_improve.telemetry import list_traces
    from self_improve.weaknesses import count_by_statut

    refresh()
    enabled = is_enabled()
    counts = count_by_statut(user_id) if enabled else {}
    n_traces = len(list_traces(user_id, limit=500)) if enabled else 0
    return {
        "ok": True,
        "enabled": enabled,
        "scheduler": scheduler_enabled(),
        "scheduler_running": scheduler_running() if enabled else False,
        "interval_s": interval_s(),
        "critic_llm": SELF_IMPROVE_CRITIC_LLM,
        "hitl_self_model": hitl_self_model_required(),
        "weaknesses": counts,
        "n_traces": n_traces,
        "usage": current_usage() if enabled else {},
        "limits": budget_limits() if enabled else {},
    }
