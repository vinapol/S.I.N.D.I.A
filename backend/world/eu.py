"""Espérance d'utilité — E[U] = P(succès)·U − P(échec)·C.

Décision déterministe (pas de LLM) : chaque coup porte {p, u, cost, eu}.
"""

from __future__ import annotations

from typing import Any


def clamp01(x: float) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, v))


def expected_utility(
    *,
    p: float,
    utility: float,
    cost: float = 0.0,
    p_fail: float | None = None,
) -> dict[str, float]:
    """Calcule E[U].

    Parameters
    ----------
    p : Probabilité de succès (0..1)
    utility : Gain si succès (même unité que cost, ex. € proxy)
    cost : Perte / coût d'opportunité si échec
    p_fail : défaut 1−p
    """
    ps = clamp01(p)
    pf = clamp01(1.0 - ps if p_fail is None else p_fail)
    try:
        u = float(utility)
    except (TypeError, ValueError):
        u = 0.0
    try:
        c = float(cost)
    except (TypeError, ValueError):
        c = 0.0
    eu = ps * u - pf * c
    return {
        "p": round(ps, 4),
        "utility": round(u, 4),
        "p_fail": round(pf, 4),
        "cost": round(c, 4),
        "eu": round(eu, 4),
    }


def attach_eu(move: dict[str, Any], detail: dict[str, float]) -> dict[str, Any]:
    """Enrichit un coup avec le détail E[U] (score = eu normalisé optionnel)."""
    out = dict(move)
    out["eu_detail"] = detail
    out["eu"] = float(detail.get("eu") or 0.0)
    # score ∈ [0,1] approx pour le seuil DecideNext
    if "score" not in out or out.get("score") is None:
        # sigmoïde douce sur eu/TJM-scale
        eu = float(detail.get("eu") or 0.0)
        out["score"] = round(clamp01(0.5 + eu / 400.0), 4)
    return out
