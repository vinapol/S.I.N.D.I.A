"""Diagnostics CLI (ruff, pyright, tsc, eslint, cargo check, go vet) via exec."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from ide.backend_base import ExecBackend
from ide.paths import PathError, read_regular_bytes, workspace_dir
from ide.types import error_result, make_result

# (outil, argv de lint, marqueurs workspace optionnels)
# tsc/eslint : bin local ou ``npx --no-install`` (jamais de téléchargement).
_LINTERS: list[tuple[str, list[str], list[str]]] = [
    ("ruff", ["ruff", "check", "--output-format", "concise", "."], ["pyproject.toml", "ruff.toml", ".ruff.toml"]),
    ("pyright", ["pyright", "--outputjson"], ["pyrightconfig.json", "pyproject.toml"]),
    ("tsc", ["tsc", "--noEmit", "--pretty", "false"], ["tsconfig.json"]),
    ("eslint", ["eslint", ".", "-f", "unix"], ["package.json", ".eslintrc.js", ".eslintrc.cjs", "eslint.config.js", "eslint.config.mjs"]),
    ("cargo", ["cargo", "check", "--message-format=short"], ["Cargo.toml"]),
    ("go", ["go", "vet", "./..."], ["go.mod"]),
]

_JS_LOCAL_OR_NPX = frozenset({"tsc", "eslint"})


_MSG_MAX = 240


def run_diagnostics(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Exécute les linters CLI présents et agrège les diagnostics."""
    t0 = time.monotonic()
    try:
        name = getattr(backend, "name", "") or ""
        if name not in {"podman", "bwrap", "fake"}:
            return error_result(
                "diagnostics IDE réservés au bac à sable (podman/bwrap)",
                duration_ms=_ms(t0),
                code="ide_sandbox_required",
            )
        ws = workspace_dir(slug)
        if not ws.is_dir():
            return error_result(f"workspace absent: {slug}", duration_ms=_ms(t0))

        diagnostics: list[dict[str, Any]] = []
        ran: list[str] = []
        skipped: list[str] = []

        for name, argv, markers in _LINTERS:
            if not _project_may_need(slug, ws, name, markers):
                skipped.append(name)
                continue
            if not _tool_available(backend, slug, name):
                skipped.append(name)
                continue
            ran.append(name)
            run_argv = _resolve_lint_argv(ws, name, list(argv))
            from ide import config as ide_config

            max_to = float(getattr(ide_config, "IDE_EXEC_TIMEOUT_S", 120.0) or 120.0)
            to = max_to if timeout_s is None else min(float(timeout_s), max_to)
            try:
                result = backend.exec(
                    slug, run_argv, cwd=".", timeout_s=to, network="none"
                )
            except TypeError:
                result = backend.exec(slug, run_argv, cwd=".", timeout_s=to)
            diagnostics.extend(
                _parse_output(
                    name,
                    stdout=str(result.get("stdout") or ""),
                    stderr=str(result.get("stderr") or ""),
                    exit_code=result.get("exit_code"),
                    ws=ws,
                )
            )

        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            diagnostics=diagnostics,
            ran=ran,
            skipped=skipped,
            count=len(diagnostics),
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _resolve_lint_argv(ws: Path, name: str, argv: list[str]) -> list[str]:
    """Préfère ``node_modules/.bin`` ; sinon ``npx --no-install`` (pas de download)."""
    if name not in _JS_LOCAL_OR_NPX or not argv:
        return argv
    tool = argv[0]
    local = ws / "node_modules" / ".bin" / tool
    if local.is_file() and not local.is_symlink():
        return [str(local), *argv[1:]]
    # Symlink local (cas npm normal) : autorisé s'il reste sous node_modules/.bin
    if local.is_file():
        try:
            local.resolve().relative_to((ws / "node_modules").resolve())
            return [str(local), *argv[1:]]
        except (OSError, ValueError):
            pass
    return ["npx", "--no-install", *argv]


def _project_may_need(slug: str, ws: Path, name: str, markers: list[str]) -> bool:
    """Heuristique : ne lance un linter que si le projet semble pertinent."""
    if name == "ruff":
        return any((ws / m).exists() for m in markers) or any(ws.glob("*.py")) or (ws / "tests").is_dir()
    if name == "pyright":
        return (ws / "pyrightconfig.json").is_file() or _pyproject_has(slug, "pyright")
    if name == "tsc":
        return (ws / "tsconfig.json").is_file()
    if name == "eslint":
        return any(
            (ws / m).exists()
            for m in (".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", "eslint.config.js", "eslint.config.mjs")
        ) or ((ws / "package.json").is_file() and _pkg_has_dep(slug, "eslint"))
    if name == "cargo":
        return (ws / "Cargo.toml").is_file()
    if name == "go":
        return (ws / "go.mod").is_file()
    return any((ws / m).exists() for m in markers)


def _read_ws_text(slug: str, rel: str) -> str | None:
    try:
        data, _ = read_regular_bytes(slug, rel, max_bytes=256_000)
        return data.decode("utf-8", errors="replace")
    except (PathError, OSError):
        return None


def _pyproject_has(slug: str, needle: str) -> bool:
    text = _read_ws_text(slug, "pyproject.toml")
    return bool(text and needle in text)


def _pkg_has_dep(slug: str, name: str) -> bool:
    import json

    text = _read_ws_text(slug, "package.json")
    if not text:
        return False
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return False
    for key in ("dependencies", "devDependencies"):
        deps = data.get(key) if isinstance(data, dict) else None
        if isinstance(deps, dict) and name in deps:
            return True
    return False


def _tool_available(backend: ExecBackend, slug: str, name: str) -> bool:
    """Vérifie la présence du binaire (ou de npx pour tsc/eslint)."""
    if name in ("tsc", "eslint"):
        which = backend.exec(slug, ["sh", "-c", "command -v npx"], cwd=".")
        return which.get("status") == "ok" and which.get("exit_code") == 0
    bin_name = {"cargo": "cargo", "go": "go", "ruff": "ruff", "pyright": "pyright"}.get(name, name)
    which = backend.exec(slug, ["sh", "-c", f"command -v {bin_name}"], cwd=".")
    return which.get("status") == "ok" and which.get("exit_code") == 0


_PATH_LINE = re.compile(
    r"^(?P<file>[^:\n]+):(?P<line>\d+)(?::(?P<col>\d+))?:\s*(?P<msg>.+)$"
)
# tsc --pretty false : src/App.tsx(12,5): error TS2322: …
_TSC_LINE = re.compile(
    r"^(?P<file>[^(\n]+)\((?P<line>\d+),(?P<col>\d+)\):\s*(?P<msg>.+)$"
)


def _relativize_path(raw: str, ws: Path | None) -> str:
    """Chemins relatifs au workspace ; jamais d'absolu hôte (F4)."""
    text = (raw or "").strip().replace("\\", "/")
    if not text:
        return ""
    if ws is not None:
        try:
            abs_ws = str(ws.resolve())
            if text.startswith(abs_ws + "/") or text == abs_ws:
                return text[len(abs_ws) + 1 :] if text != abs_ws else "."
        except OSError:
            pass
        # Préfixe conteneur /ws/
        if text.startswith("/ws/"):
            return text[4:]
        if text.startswith("ws/"):
            return text[3:]
    # Absolu hors workspace → basename seulement
    if text.startswith("/"):
        return Path(text).name
    return text.lstrip("./")


def _truncate_msg(msg: str) -> str:
    m = " ".join((msg or "").split())
    if len(m) <= _MSG_MAX:
        return m
    return m[: _MSG_MAX - 1] + "…"


def _parse_output(
    tool: str,
    *,
    stdout: str,
    stderr: str,
    exit_code: Any,
    ws: Path | None = None,
) -> list[dict[str, Any]]:
    """Parse grossier stdout/stderr en diagnostics structurés."""
    items: list[dict[str, Any]] = []
    blob = "\n".join(x for x in (stdout, stderr) if x).strip()
    if not blob:
        return items
    for line in blob.splitlines():
        line = line.strip()
        if not line:
            continue
        m = _TSC_LINE.match(line) or _PATH_LINE.match(line)
        if m:
            items.append(
                {
                    "tool": tool,
                    "file": _relativize_path(m.group("file"), ws),
                    "line": int(m.group("line")),
                    "column": int(m.group("col") or 0),
                    "message": _truncate_msg(m.group("msg")),
                    "severity": "warning" if exit_code == 0 else "error",
                    "untrusted": True,
                }
            )
        else:
            # Ligne libre — conserve comme message global si ça ressemble à une erreur
            low = line.lower()
            if any(k in low for k in ("error", "warning", "fail", "err:")):
                items.append(
                    {
                        "tool": tool,
                        "file": "",
                        "line": 0,
                        "column": 0,
                        "message": _truncate_msg(line),
                        "severity": "error" if "error" in low or "fail" in low else "warning",
                        "untrusted": True,
                    }
                )
    return items


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
