"""Détection et exécution de tests (pytest / npm / cargo / go) via backend.exec."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ide.backend_base import ExecBackend
from ide.paths import PathError, read_regular_bytes, workspace_dir
from ide.types import error_result, make_result


def detect_test_runner(slug: str) -> dict[str, Any]:
    """Détecte le runner de tests à partir des fichiers du workspace.

    Priorité : pytest → vitest → npm test → cargo test → go test.
    """
    t0 = time.monotonic()
    try:
        ws = workspace_dir(slug)
        if not ws.is_dir():
            return error_result(f"workspace absent: {slug}", duration_ms=_ms(t0))

        runner = _detect(slug, ws)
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
        bname = getattr(backend, "name", "") or ""
        if bname not in {"podman", "bwrap", "fake"}:
            return error_result(
                "tests IDE réservés au bac à sable (podman/bwrap)",
                duration_ms=_ms(t0),
                code="ide_sandbox_required",
            )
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
        from ide import config as ide_config

        max_to = float(getattr(ide_config, "IDE_EXEC_TIMEOUT_S", 120.0) or 120.0)
        to = max_to if timeout_s is None else min(float(timeout_s), max_to)
        try:
            result = backend.exec(
                slug, argv, cwd=".", timeout_s=to, network="none"
            )
        except TypeError:
            result = backend.exec(slug, argv, cwd=".", timeout_s=to)
        if isinstance(result, dict):
            result = dict(result)
            result.setdefault("runner", detected.get("runner"))
            result.setdefault("argv", argv)
        return result
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _detect(slug: str, ws: Path) -> tuple[str, list[str]] | None:
    if _has_pytest(slug, ws):
        return "pytest", ["python3", "-m", "pytest", "-q"]
    if _has_vitest(slug, ws):
        local = ws / "node_modules" / ".bin" / "vitest"
        if local.is_file():
            return "vitest", [str(local), "run"]
        return "vitest", ["npx", "--no-install", "vitest", "run"]
    if _has_npm_test(slug, ws):
        return "npm", ["npm", "test", "--"]
    if (ws / "Cargo.toml").is_file():
        return "cargo", ["cargo", "test"]
    if (ws / "go.mod").is_file():
        return "go", ["go", "test", "./..."]
    return None


def _read_ws_text(slug: str, rel: str) -> str | None:
    try:
        data, _ = read_regular_bytes(slug, rel, max_bytes=256_000)
        return data.decode("utf-8", errors="replace")
    except (PathError, OSError):
        return None


def _has_pytest(slug: str, ws: Path) -> bool:
    if (ws / "pytest.ini").is_file():
        return True
    if (ws / "conftest.py").is_file():
        return True
    if (ws / "setup.cfg").is_file():
        text = _read_ws_text(slug, "setup.cfg") or ""
        if "[tool:pytest]" in text or "[pytest]" in text:
            return True
    if (ws / "pyproject.toml").is_file():
        text = _read_ws_text(slug, "pyproject.toml") or ""
        if "[tool.pytest" in text:
            return True
    tests_dir = ws / "tests"
    if tests_dir.is_dir():
        try:
            for child in tests_dir.rglob("test_*.py"):
                if child.is_file() and not child.is_symlink():
                    return True
        except OSError:
            pass
    return False


def _pkg_json(slug: str, ws: Path) -> dict | None:
    if not (ws / "package.json").is_file():
        return None
    text = _read_ws_text(slug, "package.json")
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _has_vitest(slug: str, ws: Path) -> bool:
    data = _pkg_json(slug, ws)
    if not data:
        return False
    for key in ("dependencies", "devDependencies"):
        deps = data.get(key)
        if isinstance(deps, dict) and "vitest" in deps:
            return True
    scripts = data.get("scripts")
    if isinstance(scripts, dict) and "vitest" in str(scripts.get("test") or ""):
        return True
    return (ws / "vitest.config.ts").is_file() or (ws / "vitest.config.js").is_file()


def _has_npm_test(slug: str, ws: Path) -> bool:
    if not (ws / "package.json").is_file():
        return False
    text = _read_ws_text(slug, "package.json")
    if not text:
        return False
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return False
    scripts = data.get("scripts") if isinstance(data, dict) else None
    if not isinstance(scripts, dict):
        return False
    return "test" in scripts


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
