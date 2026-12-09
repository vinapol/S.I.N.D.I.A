"""Section 13 — projet front réel, backend Podman uniquement.

Cinq épreuves, 2 points chacune (10 points). Pas de score sur le backend fake.
F1 — notes calculées côté serveur ; jamais de barème client.
"""

from __future__ import annotations

import logging
import os
import shutil
from typing import Any, Callable

_LOG = logging.getLogger("sindia.ide.batterie_cap13")

CASES: tuple[tuple[str, str], ...] = (
    ("13.1", "cloner vinapol/Portfolio (HITL)"),
    ("13.2", "créer un composant"),
    ("13.3", "corriger une erreur TypeScript"),
    ("13.4", "ajouter un test Vitest"),
    ("13.5", "build, aperçu et export du patch"),
)


def podman_ready() -> bool:
    return shutil.which("podman") is not None


def _testing_context() -> bool:
    return bool(os.getenv("PYTEST_CURRENT_TEST"))


def _coerce_score(raw: Any) -> int:
    """Refuse les non-numériques (F1) — plante autrement via int()."""
    try:
        return max(0, min(2, int(raw)))
    except (TypeError, ValueError):
        return 0


def score_cap13(
    *,
    results: dict[str, Any] | None = None,
    runner: Callable[[], dict[str, int]] | None = None,
) -> dict[str, Any]:
    """Agrège les notes depuis exécutions serveur.

    ``results`` client est **ignoré** hors tests. Passer ``runner`` pour
    calculer réellement (clone/diagnostics/tests/build).
    """
    if not podman_ready():
        rows = [
            {
                "id": cid,
                "note": label,
                "score": 0,
                "max": 2,
                "skipped": "podman absent",
            }
            for cid, label in CASES
        ]
        return {
            "cap": "13",
            "name": "Projet front réel",
            "score": 0,
            "max": 10,
            "backend": "absent",
            "results": rows,
        }

    given: dict[str, int] = {}
    if runner is not None:
        try:
            out = runner() or {}
            if isinstance(out, dict):
                given = {str(k): _coerce_score(v) for k, v in out.items()}
        except Exception as exc:
            _LOG.warning("cap13 runner failed: %s", type(exc).__name__)
            given = {}
    elif results is not None and _testing_context():
        # Tests uniquement — injection contrôlée.
        given = {str(k): _coerce_score(v) for k, v in (results or {}).items()}
    elif results is not None:
        _LOG.warning("cap13: résultats client ignorés hors tests")
        given = {}

    rows = []
    for cid, label in CASES:
        rows.append(
            {
                "id": cid,
                "note": label,
                "score": given.get(cid, 0),
                "max": 2,
            }
        )
    total = sum(int(r["score"]) for r in rows)
    return {
        "cap": "13",
        "name": "Projet front réel",
        "score": total,
        "max": 10,
        "backend": "podman",
        "results": rows,
    }
