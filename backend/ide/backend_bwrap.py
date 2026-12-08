"""Backend bubblewrap — fallback hôte Python/Node, capacités réduites.

Limitations documentées (v1) :
- Pas d'install paquet, pas de processus longs (timeout court).
- Isolation partielle (namespaces) ; moins forte que podman.
- Exécution host binaries visibles via bind /usr /bin (read-only).
- Limites : cgroup v2 (memory/pids) si délégué + RLIMIT_AS/NPROC/CPU
  (NPROC conserve un filet anti fork-bomb si cgroup non délégué).
"""

from __future__ import annotations

import os
import resource
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, ensure_workspace_dir, resolve_in_workspace
from ide.quota import quota_snapshot
from ide.types import error_result, make_result


def _try_enter_cgroup() -> None:
    """Best-effort cgroup v2 (F16) — mémoire + pids pour ce process tree.

    Prefère un sous-cgroup délégué si writable. ``RLIMIT_NPROC`` reste appliqué
    en filet (anti fork-bomb) même quand la délégation cgroup échoue.
    """
    mem_bytes = max(256, int(config.IDE_MEMORY_MB)) * 1024 * 1024
    pids = max(16, int(config.IDE_PIDS))
    base = Path("/sys/fs/cgroup")
    if not base.is_dir():
        return
    # cgroup v2 unifié
    controllers = base / "cgroup.controllers"
    if not controllers.is_file():
        return
    try:
        cg = base / "sindia-ide" / f"bwrap-{os.getpid()}"
        cg.mkdir(parents=True, exist_ok=True)
        (cg / "memory.max").write_text(str(mem_bytes), encoding="utf-8")
        (cg / "pids.max").write_text(str(pids), encoding="utf-8")
        (cg / "cgroup.procs").write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        # Pas de délégation cgroup → ignorer (Podman reste la cible cgroup réelle).
        return


def _preexec_limits() -> None:
    """Limites process : cgroup v2 si possible + AS/NPROC/CPU (filet fork-bomb)."""
    _try_enter_cgroup()
    # Marge pour Node (F16) : plancher 512 MiB même si IDE_MEMORY_MB bas.
    mem_bytes = max(512, int(config.IDE_MEMORY_MB)) * 1024 * 1024
    nproc = max(16, int(config.IDE_PIDS))
    cpu_s = max(1, int(float(config.IDE_EXEC_TIMEOUT_S)))
    try:
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    except (ValueError, OSError):
        pass
    try:
        # Filet anti fork-bomb : cgroup pids.max peut être indisponible (no délégation).
        resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))
    except (ValueError, OSError):
        pass
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
    except (ValueError, OSError):
        pass


class BwrapBackend(ExecBackend):
    name = "bwrap"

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
            if not shutil.which("bwrap"):
                return error_result("bwrap introuvable", duration_ms=_ms(t0))
            if not argv:
                return error_result("argv vide", duration_ms=_ms(t0))
            if stdin is not None:
                return error_result(
                    "stdin non supporté sous bwrap (stdin fermé)",
                    duration_ms=_ms(t0),
                )
            ws = ensure_workspace_dir(slug)
            try:
                work = resolve_in_workspace(slug, cwd or ".", must_exist=True)
            except PathError as exc:
                return error_result(str(exc), duration_ms=_ms(t0))
            if not work.is_dir():
                return error_result("cwd n'est pas un répertoire", duration_ms=_ms(t0))

            # Profil réduit : unshare-all, die-with-parent, new-session, binds RO hors /ws
            cmd = [
                "bwrap",
                "--unshare-all",
                "--die-with-parent",
                "--new-session",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--size",
                str(64 * 1024 * 1024),
                "--tmpfs",
                "/tmp",
                "--ro-bind",
                "/usr",
                "/usr",
                "--ro-bind",
                "/bin",
                "/bin",
                "--ro-bind",
                "/lib",
                "/lib",
            ]
            if os.path.isdir("/lib64"):
                cmd.extend(["--ro-bind", "/lib64", "/lib64"])
            if os.path.isdir("/sbin"):
                cmd.extend(["--ro-bind", "/sbin", "/sbin"])
            cmd.extend(
                [
                    "--bind",
                    str(ws.resolve()),
                    "/ws",
                    "--chdir",
                    "/ws" if work.resolve() == ws.resolve() else f"/ws/{work.relative_to(ws.resolve())}",
                    "--setenv",
                    "PATH",
                    "/usr/local/bin:/usr/bin:/bin",
                    "--setenv",
                    "HOME",
                    "/ws/.home",
                    "--setenv",
                    "LANG",
                    "C.UTF-8",
                ]
            )
            if env:
                for k, v in env.items():
                    cmd.extend(["--setenv", str(k), str(v)])
            cmd.extend(["--", *[str(a) for a in argv]])

            requested = (
                float(timeout_s)
                if timeout_s is not None
                else float(config.IDE_EXEC_TIMEOUT_S)
            )
            timeout = min(max(1.0, requested), float(config.IDE_EXEC_TIMEOUT_S))
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                    stdin=subprocess.DEVNULL,
                    preexec_fn=_preexec_limits,
                    start_new_session=True,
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
                    f"bwrap échoué: {exc}",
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
