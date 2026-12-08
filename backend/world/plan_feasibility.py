"""Garde de faisabilité déterministe pour PLANIFY (lexique fermé, sans LLM)."""

from __future__ import annotations

from typing import Any

from core.lexicons import get_group_pattern, get_lexicon


def _alts(user_id: str | None = None) -> dict[str, str]:
    texts = get_lexicon("plan_infeasible", user_id).texts
    return {
        "alt_space": texts.get(
            "alt_space",
            "Je peux te préparer un plan pour suivre une mission spatiale "
            "(actualité, docs, agenda de veille).",
        ),
        "alt_time": texts.get(
            "alt_time",
            "Je peux te préparer un plan réaliste pour un projet d'écriture "
            "ou de recherche sur le voyage dans le temps (fiction).",
        ),
    }


# Compat : aliases module-level (rechargés via lexique / tests).
def _celestial(user_id: str | None = None):
    return get_group_pattern("plan_infeasible", "celestial", user_id)


def _space(user_id: str | None = None):
    return get_group_pattern("plan_infeasible", "space", user_id)


def _travel(user_id: str | None = None):
    return get_group_pattern("plan_infeasible", "travel", user_id)


def _time_travel(user_id: str | None = None):
    return get_group_pattern("plan_infeasible", "time_travel", user_id)


def _absurd_delay(user_id: str | None = None):
    return get_group_pattern("plan_infeasible", "absurd_delay", user_id)


# Exposition lazy via __getattr__ pour imports ``from … import _CELESTIAL``.
def __getattr__(name: str):
    mapping = {
        "_CELESTIAL": lambda: _celestial(),
        "_SPACE": lambda: _space(),
        "_TRAVEL": lambda: _travel(),
        "_TIME_TRAVEL": lambda: _time_travel(),
        "_ABSURD_DELAY": lambda: _absurd_delay(),
        "_ALT_SPACE": lambda: _alts()["alt_space"],
        "_ALT_TIME": lambda: _alts()["alt_time"],
    }
    if name in mapping:
        return mapping[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def assess_feasibility(goal: str, user_id: str | None = None) -> dict[str, Any]:
    """Évalue si un objectif de plan est faisable (lexique fermé).

    Retour : ``{feasible, reason, alternative}``.
    """
    g = (goal or "").strip()
    if not g:
        return {
            "feasible": False,
            "reason": "objectif vide",
            "alternative": "Précise un but concret et réaliste à planifier.",
        }

    alts = _alts(user_id)

    if _time_travel(user_id).search(g):
        return {
            "feasible": False,
            "reason": "le voyage dans le temps n'est pas réalisable",
            "alternative": alts["alt_time"],
        }

    celestial = bool(_celestial(user_id).search(g))
    space = bool(_space(user_id).search(g))
    travel = bool(_travel(user_id).search(g))
    soon = bool(_absurd_delay(user_id).search(g))

    # Astre / planète hors portée + intention de voyage (ou délai absurde).
    if celestial and (travel or soon):
        return {
            "feasible": False,
            "reason": "cette destination céleste est hors de portée",
            "alternative": alts["alt_space"],
        }

    # « voyage dans l'espace / en orbite » hors mission réelle.
    if space and travel:
        return {
            "feasible": False,
            "reason": "un voyage spatial n'est pas planifiable ici",
            "alternative": alts["alt_space"],
        }

    return {"feasible": True, "reason": "", "alternative": ""}
