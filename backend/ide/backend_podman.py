"""Backend podman — profil durci, réseau off, pas de privileged / keep-id."""

from __future__ import annotations

import shutil
import subprocess
import time
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, ensure_workspace_dir, resolve_in_workspace
from ide.quota import quota_snapshot
from ide.types import error_result, make_result

# Interdits explicites (ne jamais ajouter) :
# - --userns=keep-id
# - --privileged
# - montage du socket podman


class PodmanBackend(ExecBackend):
    name = "podman"

    def __init__(self, image: str | None = None) -> None:
        self.image = (image or config.IDE_IMAGE).strip() or "sindia-ide-base"

    def _base_run_args(self, ws_host: str) -> list[str]:
        mem = f"{int(config.IDE_MEMORY_MB)}m"
        return [
            "podman",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(int(config.IDE_PIDS)),
            "--memory",
            mem,
            "--cpus",
            str(config.IDE_CPUS),
            "-v",
            f"{ws_host}:/ws:rw",
            "--tmpfs",
            "/tmp:rw,size=64m",
            "-e",
            "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "-e",
            "HOME=/ws/.home",
            "-e",
            "LANG=C.UTF-8",
            "-w",
            "/ws",
        ]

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
        t0 = time.monotonic()
        try:
            if not shutil.which("podman"):
                return error_result("podman introuvable", duration_ms=_ms(t0))
            if not argv:
                return error_result("argv vide", duration_ms=_ms(t0))
            ws = ensure_workspace_dir(slug)
            # Valide cwd relatif (anti-escape) sans l'utiliser côté hôte pour exec
            try:
                resolve_in_workspace(slug, cwd or ".", must_exist=False)
            except PathError as exc:
                return error_result(str(exc), duration_ms=_ms(t0))

            container_cwd = "/ws" if (cwd or ".") in (".", "", "/") else f"/ws/{cwd.lstrip('/')}"
            cmd = self._base_run_args(str(ws.resolve()))
            if env:
                for k, v in env.items():
                    cmd.extend(["-e", f"{k}={v}"])
            cmd.extend(["-w", container_cwd, self.image, *([str(a) for a in argv])])

            timeout = (
                float(timeout_s)
                if timeout_s is not None
                else float(config.IDE_EXEC_TIMEOUT_S)
            )
            try:
                proc = subprocess.run(
                    cmd,
                    input=stdin,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                return make_result(
                    status="error",
                    exit_code=None,
                    stdout=_trunc(_as_str(exc.stdout)),
                    stderr=_trunc(_as_str(exc.stderr) or "timeout"),
                    duration_ms=_ms(t0),
                    quota=quota_snapshot(ws),
                    error="timeout",
                )
            except OSError as exc:
                return error_result(
                    f"podman run échoué: {exc}",
                    duration_ms=_ms(t0),
                    quota=quota_snapshot(ws),
                )

            return make_result(
                status="ok" if proc.returncode == 0 else "error",
                exit_code=proc.returncode,
                stdout=_trunc(proc.stdout or ""),
                stderr=_trunc(proc.stderr or ""),
                duration_ms=_ms(t0),
                quota=quota_snapshot(ws),
                error=None if proc.returncode == 0 else f"exit {proc.returncode}",
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc), duration_ms=_ms(t0))

    def search(
        self,
        slug: str,
        pattern: str,
        *,
        path: str = ".",
        max_hits: int = 200,
    ) -> dict[str, Any]:
        # rg uniquement via podman exec/run — pas de rg hôte vers /ws
        rel = (path or ".").strip() or "."
        argv = [
            "rg",
            "--line-number",
            "--no-heading",
            "--color",
            "never",
            "-m",
            str(max(1, int(max_hits))),
            pattern,
            rel,
        ]
        return self.exec(slug, argv, cwd=".")


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _as_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _trunc(text: str) -> str:
    limit = int(config.IDE_OUTPUT_MAX_BYTES)
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= limit:
        return text
    return raw[:limit].decode("utf-8", errors="replace") + "\n…[truncated]"
