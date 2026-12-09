"""Comptage tokens LLM payants (API Scaleway / openai_compat) — facturation mensuelle.

Seul le provider distant facturé est compté. Ollama local = 0 € → ignoré.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from db import get_connection
from core.identity import DEFAULT_USER_ID

_log = logging.getLogger("sindia.llm.usage")

# Providers dont les tokens sont facturés (abonnement / usage API)
PAID_PROVIDERS = frozenset(
    {"openai_compat", "openai", "scaleway", "mistral", "remote"}
)

# Total tokens payants de la requête HTTP en cours
_REQUEST_TOTAL: ContextVar[int] = ContextVar("sindia_llm_req_tokens", default=0)
_REQUEST_PROMPT: ContextVar[int] = ContextVar("sindia_llm_req_prompt", default=0)
_REQUEST_COMPLETION: ContextVar[int] = ContextVar(
    "sindia_llm_req_completion", default=0
)


def is_paid_provider(provider: str | None) -> bool:
    return (provider or "").strip().casefold() in PAID_PROVIDERS


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_token_usage (
            id UUID PRIMARY KEY,
            user_id TEXT NOT NULL,
            model TEXT,
            provider TEXT,
            prompt_tokens INT NOT NULL DEFAULT 0,
            completion_tokens INT NOT NULL DEFAULT 0,
            total_tokens INT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS llm_token_usage_user_day
        ON llm_token_usage (user_id, created_at DESC)
        """
    )


def reset_request_usage() -> None:
    _REQUEST_TOTAL.set(0)
    _REQUEST_PROMPT.set(0)
    _REQUEST_COMPLETION.set(0)


def peek_request_usage() -> dict[str, int]:
    return {
        "prompt_tokens": int(_REQUEST_PROMPT.get() or 0),
        "completion_tokens": int(_REQUEST_COMPLETION.get() or 0),
        "total_tokens": int(_REQUEST_TOTAL.get() or 0),
    }


def usage_dict_from_response(resp: Any) -> dict[str, int] | None:
    """Normalise ``usage`` depuis réponse OpenAI SDK / dict HTTP."""
    usage = resp
    if resp is not None and not isinstance(resp, dict):
        usage = getattr(resp, "usage", None)
        if usage is None and hasattr(resp, "model_dump"):
            try:
                dumped = resp.model_dump()
                if isinstance(dumped, dict):
                    usage = dumped.get("usage")
            except Exception:
                usage = getattr(resp, "usage", None)
    if isinstance(resp, dict) and "usage" in resp:
        usage = resp.get("usage")
    if usage is None:
        return None
    if hasattr(usage, "model_dump"):
        try:
            usage = usage.model_dump()
        except Exception:
            pass
    if not isinstance(usage, dict):
        usage = {
            "prompt_tokens": getattr(usage, "prompt_tokens", None)
            or getattr(usage, "input_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None)
            or getattr(usage, "output_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        }
    try:
        prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion = int(
            usage.get("completion_tokens") or usage.get("output_tokens") or 0
        )
        total = int(usage.get("total_tokens") or (prompt + completion))
    except (TypeError, ValueError):
        return None
    if total <= 0 and prompt <= 0 and completion <= 0:
        return None
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total or (prompt + completion),
    }


def estimate_usage(
    *,
    prompt_chars: int = 0,
    completion_chars: int = 0,
) -> dict[str, int]:
    """Filet si l'API ne renvoie pas ``usage`` (~4 chars / token)."""
    prompt = max(0, (int(prompt_chars) + 3) // 4)
    completion = max(0, (int(completion_chars) + 3) // 4)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
    }


def record_openai_response(
    *,
    user_id: str | None = None,
    model: str | None,
    provider: str = "openai_compat",
    response: Any = None,
    usage: dict[str, Any] | None = None,
    estimate_prompt_chars: int = 0,
    estimate_completion_chars: int = 0,
) -> dict[str, int] | None:
    """Compte une réponse API payante (usage réel, sinon estimation)."""
    block = usage_dict_from_response(usage if usage is not None else response)
    if block is None and (
        estimate_prompt_chars > 0 or estimate_completion_chars > 0
    ):
        block = estimate_usage(
            prompt_chars=estimate_prompt_chars,
            completion_chars=estimate_completion_chars,
        )
        if (block.get("total_tokens") or 0) <= 0:
            return None
    return record_usage(
        user_id=user_id, model=model, provider=provider, usage=block
    )


def record_usage(
    *,
    user_id: str | None,
    model: str | None,
    provider: str,
    usage: dict[str, Any] | None,
) -> dict[str, int] | None:
    """Enregistre un bloc ``usage`` API **payant**. Retourne les deltas ou None."""
    if not usage or not is_paid_provider(provider):
        return None
    try:
        prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion = int(
            usage.get("completion_tokens") or usage.get("output_tokens") or 0
        )
        total = int(usage.get("total_tokens") or (prompt + completion))
    except (TypeError, ValueError):
        return None
    if total <= 0 and prompt <= 0 and completion <= 0:
        return None

    uid = (user_id or "").strip() or DEFAULT_USER_ID
    _REQUEST_PROMPT.set(int(_REQUEST_PROMPT.get() or 0) + prompt)
    _REQUEST_COMPLETION.set(int(_REQUEST_COMPLETION.get() or 0) + completion)
    _REQUEST_TOTAL.set(int(_REQUEST_TOTAL.get() or 0) + total)

    conn = None
    try:
        conn = get_connection()
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO llm_token_usage
              (id, user_id, model, provider, prompt_tokens, completion_tokens, total_tokens)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(uuid4()),
                uid,
                (model or "")[:120] or None,
                (provider or "")[:40] or None,
                prompt,
                completion,
                total,
            ),
        )
        conn.commit()
    except Exception as exc:
        _log.warning("llm_usage record failed: %s", type(exc).__name__)
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }


def _paid_clause() -> tuple[str, tuple[str, ...]]:
    providers = tuple(sorted(PAID_PROVIDERS))
    placeholders = ", ".join(["%s"] * len(providers))
    return f"provider IN ({placeholders})", providers


def _bucket_from_row(row: Any, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {
        "prompt_tokens": int(row["prompt_tokens"] or 0) if row else 0,
        "completion_tokens": int(row["completion_tokens"] or 0) if row else 0,
        "total_tokens": int(row["total_tokens"] or 0) if row else 0,
        "calls": int(row["calls"] or 0) if row else 0,
    }
    if extra:
        out.update(extra)
    return out


def usage_summary(user_id: str | None = None) -> dict[str, Any]:
    """Totaux **payants** : requête, jour UTC, mois civil UTC, tout temps."""
    uid = (user_id or "").strip() or DEFAULT_USER_ID
    req = peek_request_usage()
    today = date.today()
    month_key = today.strftime("%Y-%m")
    empty = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "calls": 0,
    }
    out: dict[str, Any] = {
        "ok": True,
        "user_id": uid,
        "billable": True,
        "request": req,
        "today": {**empty, "day": today.isoformat()},
        "month": {**empty, "month": month_key},
        "all_time": dict(empty),
        "by_model": [],
    }
    conn = None
    try:
        conn = get_connection()
        _ensure(conn)
        paid_sql, paid_args = _paid_clause()
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        def _sum(since: datetime | None = None):
            if since is None:
                sql = f"""
                    SELECT
                      COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                      COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                      COALESCE(SUM(total_tokens), 0) AS total_tokens,
                      COUNT(*) AS calls
                    FROM llm_token_usage
                    WHERE user_id = %s AND {paid_sql}
                    """
                args: tuple[Any, ...] = (uid, *paid_args)
            else:
                sql = f"""
                    SELECT
                      COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                      COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                      COALESCE(SUM(total_tokens), 0) AS total_tokens,
                      COUNT(*) AS calls
                    FROM llm_token_usage
                    WHERE user_id = %s AND created_at >= %s AND {paid_sql}
                    """
                args = (uid, since, *paid_args)
            return conn.execute(sql, args).fetchone()

        out["today"] = _bucket_from_row(
            _sum(day_start), extra={"day": today.isoformat()}
        )
        out["month"] = _bucket_from_row(_sum(month_start), extra={"month": month_key})
        out["all_time"] = _bucket_from_row(_sum(None))

        models = conn.execute(
            f"""
            SELECT model,
              COALESCE(SUM(total_tokens), 0) AS total_tokens,
              COUNT(*) AS calls
            FROM llm_token_usage
            WHERE user_id = %s AND created_at >= %s AND {paid_sql}
            GROUP BY model
            ORDER BY total_tokens DESC
            LIMIT 12
            """,
            (uid, month_start, *paid_args),
        ).fetchall()
        out["by_model"] = [
            {
                "model": r["model"] or "?",
                "total_tokens": int(r["total_tokens"] or 0),
                "calls": int(r["calls"] or 0),
            }
            for r in models
        ]
    except Exception as exc:
        out["ok"] = False
        out["error"] = str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out
