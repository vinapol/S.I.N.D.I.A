"""Détection et exécution de tests (pytest / npm / cargo / go) via backend.exec."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ide.backend_base import ExecBackend
from ide.paths import PathError, workspace_dir
from ide.types import error_result, make_result


def detect_test_runner(slug: str) -> dict[str, Any]:
    """Détecte le runner de tests à partir des fichiers du workspace.

    Priorité : pytest → npm test → cargo test → go test.
    """
    t0 = time.monotonic()
    try:
        ws = workspace_dir(slug)
        if not ws.is_dir():
            return error_result(f"workspace absent: {slug}", duration_ms=_ms(t0))

        runner = _detect(ws)
        if runner is None:
            return make_result(
                status="ok",
                duration_ms=_ms(t0),
                runner=None,
                argv=[],
                detected=False,
            )
        name, argv = runner
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            runner=name,
            argv=list(argv),
            detected=True,
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def run_tests(
    backend: ExecBackend,
    slug: str,
    *,
    extra_args: list[str] | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Lance le runner détecté via ``backend.exec``."""
    t0 = time.monotonic()
    try:
        detected = detect_test_runner(slug)
        if detected.get("status") != "ok":
            return detected
        if not detected.get("detected"):
            return error_result(
                "aucun runner de tests détecté",
                duration_ms=_ms(t0),
                runner=None,
            )
        argv = list(detected.get("argv") or [])
        if extra_args:
            argv.extend(str(a) for a in extra_args)
        result = backend.exec(slug, argv, cwd=".", timeout_s=timeout_s)
        if isinstance(result, dict):
            result = dict(result)
            result.setdefault("runner", detected.get("runner"))
            result.setdefault("argv", argv)
        return result
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _detect(ws: Path) -> tuple[str, list[str]] | None:
    if _has_pytest(ws):
        return "pytest", ["python3", "-m", "pytest", "-q"]
    if _has_npm_test(ws):
        return "npm", ["npm", "test", "--"]
    if (ws / "Cargo.toml").is_file():
        return "cargo", ["cargo", "test"]
    if (ws / "go.mod").is_file():
        return "go", ["go", "test", "./..."]
    return None


def _has_pytest(ws: Path) -> bool:
    if (ws / "pytest.ini").is_file():
        return True
    if (ws / "conftest.py").is_file():
        return True
    setup_cfg = ws / "setup.cfg"
    if setup_cfg.is_file():
        try:
            text = setup_cfg.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if "[tool:pytest]" in text or "[pytest]" in text:
            return True
    pyproject = ws / "pyproject.toml"
    if pyproject.is_file():
        try:
            text = pyproject.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if "[tool.pytest" in text:
            return True
    tests_dir = ws / "tests"
    if tests_dir.is_dir():
        try:
            for child in tests_dir.rglob("test_*.py"):
                if child.is_file():
                    return True
        except OSError:
            pass
    return False


def _has_npm_test(ws: Path) -> bool:
    pkg = ws / "package.json"
    if not pkg.is_file():
        return False
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    scripts = data.get("scripts") if isinstance(data, dict) else None
    if not isinstance(scripts, dict):
        return False
    return "test" in scripts


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
