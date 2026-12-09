"""Sélection du provider LLM : Ollama local vs API OpenAI-compatible (Scaleway…).

La clé API ne doit jamais apparaître dans les logs.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Literal

import httpx

Provider = Literal["ollama", "openai_compat"]

_log = logging.getLogger("sindia.llm")


def llm_provider() -> Provider:
    raw = (os.getenv("LLM_PROVIDER") or "ollama").strip().casefold()
    if raw in {"openai_compat", "openai", "scaleway", "remote", "mistral"}:
        return "openai_compat"
    return "ollama"


def local_ollama_base_url() -> str:
    """Base OpenAI-compat **locale** uniquement (jamais EMBEDDING_BASE_URL)."""
    raw = (os.getenv("OLLAMA_LOCAL_URL") or "http://127.0.0.1:11434").strip()
    base = raw.rstrip("/")
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return base


def is_remote_provider(
    user_id: str | None = None,
    *,
    project_id: str | None = None,
) -> bool:
    """True seulement si provider distant **et** contexte projet lisible / non sensible.

    Fail-closed local si :
    - ``user_id`` absent (on ne peut pas savoir si le projet est sensible) ;
    - ``project_forces_local_llm`` True (flag sensible, project_id inconnu, ou lecture DB KO).

    ``project_id`` : si une portée ``conversation_llm_scope`` est active (dispatch),
    le claim explicite / client est ignoré au profit de ``conversations.project_id``.
    """
    if llm_provider() != "openai_compat":
        return False
    if not user_id:
        _log.warning(
            "is_remote_provider: user_id manquant — fail-closed local"
        )
        return False
    from session.llm_scope import resolved_project_id
    from session.projects import project_forces_local_llm

    pid = resolved_project_id(project_id)
    if project_forces_local_llm(user_id, project_id=pid):
        return False
    return True


def fallback_local_enabled() -> bool:
    return (os.getenv("LLM_FALLBACK_LOCAL") or "1").strip().lower() not in {
        "",
        "0",
        "false",
        "no",
        "off",
    }


def openai_compat_base(base_url: str | None = None) -> str:
    """Base …/v1 pour /chat/completions."""
    base = (base_url or os.getenv("LLM_BASE_URL") or "").rstrip("/")
    if not base:
        return "https://api.scaleway.ai/v1"
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return base


def api_key() -> str:
    return (os.getenv("LLM_API_KEY") or "").strip()


def _timeout() -> float:
    raw = (os.getenv("LLM_REMOTE_TIMEOUT") or os.getenv("LLM_TIMEOUT") or "90").strip()
    try:
        return max(5.0, float(raw))
    except ValueError:
        return 90.0


def _max_retries() -> int:
    raw = (os.getenv("LLM_REMOTE_RETRIES") or "3").strip()
    try:
        return max(1, min(int(raw), 6))
    except ValueError:
        return 3


def _redact_headers(headers: dict[str, str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in (headers or {}).items():
        if k.casefold() in {"authorization", "x-api-key", "api-key"}:
            out[k] = "***"
        else:
            out[k] = v
    return out


def openai_compat_chat(
    messages: list[dict[str, Any]],
    *,
    model: str,
    temperature: float = 0.0,
    timeout: float | None = None,
    base_url: str | None = None,
) -> str:
    """POST {base}/chat/completions (Bearer). Ne logue jamais la clé."""
    key = api_key()
    if not key:
        raise RuntimeError(
            "LLM_PROVIDER=openai_compat mais LLM_API_KEY est vide "
            "(mets la clé dans backend/.env uniquement)"
        )
    url = f"{openai_compat_base(base_url)}/chat/completions"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    to = timeout if timeout is not None else _timeout()
    retries = _max_retries()
    last_err: Exception | None = None

    for attempt in range(retries):
        try:
            with httpx.Client(timeout=to) as client:
                r = client.post(url, headers=headers, json=payload)
            if r.status_code in {429, 500, 502, 503, 504}:
                _log.warning(
                    "llm remote %s (attempt %s/%s) headers=%s",
                    r.status_code,
                    attempt + 1,
                    retries,
                    _redact_headers(dict(r.request.headers)),
                )
                last_err = httpx.HTTPStatusError(
                    f"HTTP {r.status_code}",
                    request=r.request,
                    response=r,
                )
                time.sleep(min(2 ** attempt, 8))
                continue
            data: dict[str, Any] = {}
            try:
                data = r.json() or {}
            except Exception:
                data = {}
            recorded = False
            try:
                from input.llm_usage import record_openai_response

                uid = None
                try:
                    from auth.bind_user import peek_bound_user

                    uid = peek_bound_user()
                except Exception:
                    uid = None
                # usage réel si présent (y compris body d'erreur facturé)
                recorded = bool(
                    record_openai_response(
                        user_id=uid,
                        model=model,
                        provider="openai_compat",
                        response=data if isinstance(data, dict) else None,
                    )
                )
            except Exception:
                recorded = False
            if not r.is_success:
                r.raise_for_status()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"openai_compat: pas de choices ({model})")
            msg = choices[0].get("message") or {}
            content = (msg.get("content") or "").strip()
            if content:
                if not recorded:
                    try:
                        from input.llm_usage import record_openai_response

                        uid = None
                        try:
                            from auth.bind_user import peek_bound_user

                            uid = peek_bound_user()
                        except Exception:
                            uid = None
                        prompt_chars = sum(
                            len(str((m or {}).get("content") or ""))
                            for m in messages
                        )
                        record_openai_response(
                            user_id=uid,
                            model=model,
                            provider="openai_compat",
                            estimate_prompt_chars=prompt_chars,
                            estimate_completion_chars=len(content),
                        )
                    except Exception:
                        pass
                return content
            raise RuntimeError(f"openai_compat: content vide ({model})")
        except httpx.HTTPStatusError as exc:
            last_err = exc
            code = exc.response.status_code if exc.response is not None else 0
            if code in {429, 500, 502, 503, 504} and attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
                continue
            raise
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_err = exc
            _log.warning(
                "llm remote transport error attempt %s/%s: %s",
                attempt + 1,
                retries,
                type(exc).__name__,
            )
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
                continue
            raise

    assert last_err is not None
    raise last_err
