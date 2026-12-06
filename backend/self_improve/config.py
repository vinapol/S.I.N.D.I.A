"""Kill switches et budgets d'auto-amélioration."""

from __future__ import annotations

import os


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() not in ("", "0", "false", "no", "off")


# Défaut OFF — non négociable (plan §B5).
SELF_IMPROVE_ENABLED = _flag("SELF_IMPROVE_ENABLED", "0")
SELF_IMPROVE_CRITIC_LLM = _flag("SELF_IMPROVE_CRITIC_LLM", "0")
SELF_IMPROVE_HITL_SELF_MODEL = _flag("SELF_IMPROVE_HITL_SELF_MODEL", "1")

# Rétention télémétrie (jours).
SELF_TRACES_TTL_DAYS = float(os.getenv("SELF_TRACES_TTL_DAYS", "30") or "30")
SELF_TRACES_DEFAULT_CONFIDENCE = float(
    os.getenv("SELF_TRACES_DEFAULT_CONFIDENCE", "0.85") or "0.85"
)


def is_enabled() -> bool:
    """Relecture dynamique (tests / flip env sans rechargement)."""
    return _flag("SELF_IMPROVE_ENABLED", "0")


def critic_llm_enabled() -> bool:
    return _flag("SELF_IMPROVE_CRITIC_LLM", "0")


def hitl_self_model_required() -> bool:
    """Acceptation HITL des mises à jour du graphe de soi (stub flag)."""
    return _flag("SELF_IMPROVE_HITL_SELF_MODEL", "1")


def refresh() -> None:
    """Resynchronise les constantes de module après un setenv (tests)."""
    global SELF_IMPROVE_ENABLED, SELF_IMPROVE_CRITIC_LLM, SELF_IMPROVE_HITL_SELF_MODEL
    global SELF_TRACES_TTL_DAYS, SELF_TRACES_DEFAULT_CONFIDENCE
    SELF_IMPROVE_ENABLED = is_enabled()
    SELF_IMPROVE_CRITIC_LLM = critic_llm_enabled()
    SELF_IMPROVE_HITL_SELF_MODEL = hitl_self_model_required()
    SELF_TRACES_TTL_DAYS = float(os.getenv("SELF_TRACES_TTL_DAYS", "30") or "30")
    SELF_TRACES_DEFAULT_CONFIDENCE = float(
        os.getenv("SELF_TRACES_DEFAULT_CONFIDENCE", "0.85") or "0.85"
    )
