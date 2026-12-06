"""Backend d'exécution IDE abstrait."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class ExecBackend(ABC):
    """Interface commune podman / bwrap / fake."""

    name: str = "base"

    @abstractmethod
    def exec(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        stdin: str | None = None,
        timeout_s: float | None = None,
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Exécute ``argv`` dans le workspace. Ne doit pas lever."""

    def search(
        self,
        slug: str,
        pattern: str,
        *,
        path: str = ".",
        max_hits: int = 200,
    ) -> dict[str, Any]:
        """Recherche optionnelle (override podman → rg). Défaut : non supporté."""
        return {
            "status": "error",
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "duration_ms": 0,
            "files_changed": [],
            "quota": {},
            "error": f"search non supporté par backend {self.name}",
        }

    def close(self, slug: str | None = None) -> None:
        """Cleanup optionnel (conteneur long-lived)."""

    def info(self) -> dict[str, Any]:
        return {"backend": self.name}
