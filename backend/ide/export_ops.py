"""Export d'un patch unified-diff du workspace (git diff) + drapeaux sensibles.

Le diff est produit *dans* le backend (sandbox). La copie hôte éventuelle
ne lit que des fichiers réguliers via ``O_NOFOLLOW``.
"""

from __future__ import annotations

import os
import re
import stat
import time
from pathlib import Path
from typing import Any

from ide.backend_base import ExecBackend
from ide.paths import PathError, resolve_in_workspace
from ide.types import error_result, make_result

# Préfixes / noms considérés sensibles dans un patch exporté.
_SENSITIVE_PREFIXES = (
    ".github/",
    "scripts/",
    ".git/hooks/",
    "hooks/",
)
_SENSITIVE_NAMES = frozenset(
    {
        "makefile",
        "gnumakefile",
        ".gitmodules",
        ".githooks",
    }
)
_DIFF_PATH_RE = re.compile(
    r"^(?:diff --git a/(.+?) b/(.+)|--- a/(.+)|\+\+\+ b/(.+))$",
    re.M,
)


def export_patch(
    backend: ExecBackend,
    slug: str,
    *,
    paths: list[str] | None = None,
    staged: bool = False,
    timeout_s: float | None = None,
    copy_to: str | None = None,
) -> dict[str, Any]:
    """Produit un unified diff via ``git diff`` dans le sandbox.

    Retourne ``patch``, ``sensitive`` (chemins signalés), et éventuellement
    ``exported_path`` si ``copy_to`` (relatif workspace) est fourni.
    """
    t0 = time.monotonic()
    try:
        argv = ["git", "diff", "--no-ext-diff", "--no-color"]
        if staged:
            argv.append("--cached")
        for p in paths or []:
            rel = str(p).strip()
            if not rel or rel.startswith("-"):
                continue
            argv.append(rel)

        result = backend.exec(slug, argv, cwd=".", timeout_s=timeout_s)
        if not isinstance(result, dict):
            return error_result("réponse backend invalide", duration_ms=_ms(t0))

        patch = str(result.get("stdout") or "")
        sensitive = flag_sensitive_paths(slug, patch)

        out = make_result(
            status="ok" if result.get("status") in ("ok", None) or result.get("exit_code") in (0, 1) else "error",
            exit_code=result.get("exit_code", 0),
            stdout=patch,
            stderr=str(result.get("stderr") or ""),
            duration_ms=_ms(t0),
            patch=patch,
            sensitive=sensitive,
            has_sensitive=bool(sensitive),
            files_changed=[],
        )
        if out["status"] == "error" and result.get("error"):
            out["error"] = result.get("error")

        if copy_to:
            copied = _copy_patch_host_safe(slug, patch, copy_to)
            if copied.get("error"):
                out["status"] = "error"
                out["error"] = copied["error"]
            else:
                out["exported_path"] = copied.get("path")
                out["files_changed"] = [str(copied.get("path") or copy_to)]

        return out
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def flag_sensitive_paths(slug: str, patch: str) -> list[dict[str, Any]]:
    """Repère chemins sensibles, symlinks et bits exécutables dans le diff / FS."""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()

    for m in _DIFF_PATH_RE.finditer(patch or ""):
        for g in m.groups():
            if not g:
                continue
            rel = g.strip()
            if rel in seen:
                continue
            seen.add(rel)
            reasons = _path_sensitivity(slug, rel)
            if reasons:
                found.append({"path": rel, "reasons": reasons})

    # Mode bits / new file mode dans le diff
    for m in re.finditer(
        r"^old mode (\d+)\nnew mode (\d+)\n(?:.*\n)?diff --git a/(.+?) b/",
        patch or "",
        re.M,
    ):
        old_m, new_m, rel = m.group(1), m.group(2), m.group(3)
        if _mode_executable(old_m) or _mode_executable(new_m):
            if rel not in seen:
                seen.add(rel)
                found.append({"path": rel, "reasons": ["exec_bit"]})
            else:
                for item in found:
                    if item["path"] == rel and "exec_bit" not in item["reasons"]:
                        item["reasons"].append("exec_bit")

    for m in re.finditer(r"^new file mode (\d+)\n.*\n\+\+\+ b/(.+)$", patch or "", re.M):
        mode, rel = m.group(1), m.group(2)
        if _mode_executable(mode):
            if rel not in seen:
                seen.add(rel)
                found.append({"path": rel, "reasons": ["exec_bit"]})

    return found


def _path_sensitivity(slug: str, rel: str) -> list[str]:
    reasons: list[str] = []
    norm = rel.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    lower = norm.lower()
    base = Path(norm).name.lower()

    for pref in _SENSITIVE_PREFIXES:
        if lower.startswith(pref) or f"/{pref}" in f"/{lower}":
            reasons.append(f"prefix:{pref.rstrip('/')}")
            break
    if base in _SENSITIVE_NAMES or lower == "makefile":
        reasons.append("makefile_or_hooks")

    # Symlink / exec bit sur le FS workspace (si présent)
    try:
        path = resolve_in_workspace(slug, norm, must_exist=True)
        if path.is_symlink():
            reasons.append("symlink")
        elif path.is_file():
            mode = path.stat().st_mode
            if mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
                reasons.append("exec_bit")
    except (PathError, OSError):
        pass
    return reasons


def _mode_executable(mode_octal: str) -> bool:
    try:
        mode = int(mode_octal, 8)
    except ValueError:
        return False
    return bool(mode & 0o111)


def _copy_patch_host_safe(slug: str, patch: str, rel: str) -> dict[str, Any]:
    """Écrit le patch sous le workspace en n'ouvrant que des fichiers réguliers O_NOFOLLOW."""
    try:
        target = resolve_in_workspace(slug, rel, must_exist=False)
        parent = target.parent
        if not parent.exists():
            parent.mkdir(parents=True, exist_ok=True)
        # Re-valide parent
        resolve_in_workspace(slug, str(Path(rel).parent) if Path(rel).parent != Path(".") else ".", must_exist=True)

        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(target), flags, 0o644)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return {"error": "cible n'est pas un fichier régulier"}
            os.write(fd, (patch or "").encode("utf-8"))
        finally:
            os.close(fd)
        return {"path": rel}
    except PathError as exc:
        return {"error": str(exc)}
    except OSError as exc:
        if getattr(exc, "errno", None) in (
            getattr(__import__("errno"), "ELOOP", 40),
        ):
            return {"error": "symlink refusé (O_NOFOLLOW)"}
        return {"error": str(exc)}


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
