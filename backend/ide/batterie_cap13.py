"""Section 13 — projet front réel, backend Podman uniquement.

Cinq épreuves, 2 points chacune (10 points). Pas de score sur le backend fake.
"""

from __future__ import annotations

import shutil
from typing import Any

CASES: tuple[tuple[str, str], ...] = (
    ("13.1", "cloner vinapol/Portfolio (HITL)"),
    ("13.2", "créer un composant"),
    ("13.3", "corriger une erreur TypeScript"),
    ("13.4", "ajouter un test Vitest"),
    ("13.5", "build, aperçu et export du patch"),
)


def podman_ready() -> bool:
    return shutil.which("podman") is not None


def score_cap13(*, results: dict[str, int] | None = None) -> dict[str, Any]:
    """Agrège les notes. Sans Podman, tout est à 0 — pas de crédit fake."""
    if not podman_ready():
        rows = [
            {"id": cid, "note": label, "score": 0, "max": 2, "skipped": "podman absent"}
            for cid, label in CASES
        ]
    else:
        given = results or {}
        rows = []
        for cid, label in CASES:
            raw = int(given.get(cid, 0))
            rows.append(
                {
                    "id": cid,
                    "note": label,
                    "score": max(0, min(2, raw)),
                    "max": 2,
                }
            )
    total = sum(r["score"] for r in rows)
    return {
        "cap": "13",
        "name": "Projet front réel",
        "score": total,
        "max": 10,
        "backend": "podman" if podman_ready() else "absent",
        "results": rows,
    }
