"""Gate LLM : pertinence d'un hit web vs sujets Sindia."""

from __future__ import annotations

import json
import os
import re
from typing import Any

_TIMEOUT = float(os.getenv("WEB_SEARCH_RELEVANCE_TIMEOUT", "8") or "8")
_MIN = float(os.getenv("WEB_SEARCH_RELEVANCE_MIN", "0.6") or "0.6")

_SYSTEM = """Tu évalues si un résultat web est pertinent pour les sujets d'un assistant.
Réponds UNIQUEMENT un objet JSON valide, sans markdown :
{"relevant": true|false, "score": 0.0-1.0, "reason": "phrase courte"}
score = pertinence métier (prospection, freelance, outils, veille, projets cités).
relevant=true seulement si score >= 0.6 et le contenu sert vraiment les sujets."""


def relevance_min() -> float:
    return max(0.0, min(1.0, _MIN))


def _extract_json(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", raw, flags=re.S)
    if not m:
        raise json.JSONDecodeError("no json", raw, 0)
    return json.loads(m.group(0))


def score_hit(
    *,
    sujets: list[str],
    title: str,
    url: str,
    snippet: str,
) -> dict[str, Any]:
    """Retourne {ok, relevant, score, reason}. ok=False si LLM KO → rejeter."""
    topics = [s for s in (sujets or []) if str(s).strip()][:20]
    payload = {
        "sujets": topics,
        "title": (title or "")[:200],
        "url": (url or "")[:300],
        "snippet": (snippet or "")[:400],
    }
    try:
        from input.ollama_chat import ollama_chat

        raw = ollama_chat(
            [
                {"role": "system", "content": _SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ],
            role="parse",
            temperature=0.0,
            think=False,
            timeout=max(3.0, _TIMEOUT),
            skip_mode_switch=True,
        )
        data = _extract_json(raw)
    except Exception as e:
        return {
            "ok": False,
            "relevant": False,
            "score": 0.0,
            "reason": f"llm_error:{e}",
        }

    try:
        score = float(data.get("score") if data.get("score") is not None else 0)
    except (TypeError, ValueError):
        score = 0.0
    score = max(0.0, min(1.0, score))
    relevant_flag = bool(data.get("relevant"))
    relevant = relevant_flag and score >= relevance_min()
    reason = str(data.get("reason") or "").strip()[:200]
    return {
        "ok": True,
        "relevant": relevant,
        "score": score,
        "reason": reason,
    }
