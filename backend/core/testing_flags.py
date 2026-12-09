"""Drapeaux réservés aux tests — injectés par la config pytest (I23).

Ne jamais se fier à ``PYTEST_CURRENT_TEST`` / variables d'environnement
contrôlables hors process de test.
"""

from __future__ import annotations

_TESTING: bool = False


def set_testing(enabled: bool = True) -> None:
    """Appelé depuis ``conftest.pytest_configure`` uniquement."""
    global _TESTING
    _TESTING = bool(enabled)


def is_testing() -> bool:
    return bool(_TESTING)
