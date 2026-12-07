"""Garde de faisabilité déterministe pour PLANIFY (lexique fermé, sans LLM)."""

from __future__ import annotations

import re
from typing import Any

# Destinations hors de portée humaine immédiate.
_CELESTIAL = re.compile(
    r"(?i)\b(?:"
    r"mars|lune|v[eé]nus|soleil|mercure|jupiter|saturne|uranus|neptune|"
    r"(?:une?\s+)?autre\s+plan[eè]te|plan[eè]te\s+\w+"
    r")\b"
)
_SPACE = re.compile(r"(?i)\b(?:espace|orbite|station\s+spatiale)\b")
_TRAVEL = re.compile(
    r"(?i)\b(?:"
    r"voyage|voyager|aller|rendez[- ]vous|mission|visite|exp[eé]dition|"
    r"colonis(?:er|ation)|atterrir|d[eé]coller|survol"
    r")\b"
)
_TIME_TRAVEL = re.compile(
    r"(?i)\b(?:"
    r"voyage\s+dans\s+le\s+temps|"
    r"machine\s+[àa]\s+(?:voyager\s+dans\s+le\s+temps|remonter\s+le\s+temps)|"
    r"retour(?:ner)?\s+dans\s+le\s+pass[eé]|"
    r"remonter\s+le\s+temps"
    r")\b"
)
_ABSURD_DELAY = re.compile(
    r"(?i)\b(?:"
    r"demain|aujourd['’]?hui|dans\s+une\s+heure|tout\s+de\s+suite|ce\s+soir"
    r")\b"
)

_ALT_SPACE = (
    "Je peux te préparer un plan pour suivre une mission spatiale "
    "(actualité, docs, agenda de veille)."
)
_ALT_TIME = (
    "Je peux te préparer un plan réaliste pour un projet d'écriture "
    "ou de recherche sur le voyage dans le temps (fiction)."
)


def assess_feasibility(goal: str) -> dict[str, Any]:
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

    if _TIME_TRAVEL.search(g):
        return {
            "feasible": False,
            "reason": "le voyage dans le temps n'est pas réalisable",
            "alternative": _ALT_TIME,
        }

    celestial = bool(_CELESTIAL.search(g))
    space = bool(_SPACE.search(g))
    travel = bool(_TRAVEL.search(g))
    soon = bool(_ABSURD_DELAY.search(g))

    # Astre / planète hors portée + intention de voyage (ou délai absurde).
    if celestial and (travel or soon):
        return {
            "feasible": False,
            "reason": "cette destination céleste est hors de portée",
            "alternative": _ALT_SPACE,
        }

    # « voyage dans l'espace / en orbite » hors mission réelle.
    if space and travel:
        return {
            "feasible": False,
            "reason": "un voyage spatial n'est pas planifiable ici",
            "alternative": _ALT_SPACE,
        }

    return {"feasible": True, "reason": "", "alternative": ""}
