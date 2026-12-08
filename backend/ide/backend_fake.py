"""Backend fake in-process — FS tmp + enregistrement des appels (unit tests)."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, ensure_workspace_dir, resolve_in_workspace
from ide.quota import quota_snapshot
from ide.types import error_result, make_result


class FakeBackend(ExecBackend):
    """Simule un sandbox dans un répertoire hôte (souvent un tmp_path de pytest)."""

    name = "fake"

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else Path(config.SINDIA_IDE_ROOT)
        self.calls: list[dict[str, Any]] = []
        self.root.mkdir(parents=True, exist_ok=True)

    def _ws(self, slug: str) -> Path:
        # Aligne sur SINDIA_IDE_ROOT courant (tests monkeypatchent config)
        prev = config.SINDIA_IDE_ROOT
        try:
            config.SINDIA_IDE_ROOT = self.root  # type: ignore[assignment]
            return ensure_workspace_dir(slug)
        finally:
            config.SINDIA_IDE_ROOT = prev  # type: ignore[assignment]

    def exec(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        stdin: str | None = None,
        timeout_s: float | None = None,
        env: dict[str, str] | None = None,
        network: str = "none",
        **_extra: Any,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        self.calls.append(
            {
                "op": "exec",
                "slug": slug,
                "argv": list(argv),
                "cwd": cwd,
                "stdin": stdin,
                "network": network or "none",
            }
        )
        try:
            if not argv:
                return error_result("argv vide", duration_ms=0)
            ws = self._ws(slug)
            prev = config.SINDIA_IDE_ROOT
            try:
                config.SINDIA_IDE_ROOT = self.root  # type: ignore[assignment]
                work = resolve_in_workspace(slug, cwd or ".", must_exist=True)
            except PathError as exc:
                return error_result(str(exc), duration_ms=_ms(t0))
            finally:
                config.SINDIA_IDE_ROOT = prev  # type: ignore[assignment]

            if not work.is_dir():
                return error_result("cwd n'est pas un répertoire", duration_ms=_ms(t0))

            timeout = (
                float(timeout_s)
                if timeout_s is not None
                else float(config.IDE_EXEC_TIMEOUT_S)
            )
            run_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(ws / ".home"),
                "LANG": "C.UTF-8",
            }
            if env:
                run_env.update({str(k): str(v) for k, v in env.items()})

            try:
                proc = subprocess.run(
                    [str(a) for a in argv],
                    cwd=str(work),
                    input=stdin,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    env=run_env,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                out = _trunc((exc.stdout or "") if isinstance(exc.stdout, str) else "")
                err = _trunc((exc.stderr or "") if isinstance(exc.stderr, str) else "timeout")
                return make_result(
                    status="error",
                    exit_code=None,
                    stdout=out,
                    stderr=err or "timeout",
                    duration_ms=_ms(t0),
                    quota=quota_snapshot(ws),
                    error="timeout",
                )
            except OSError as exc:
                return error_result(
                    f"exec échoué: {exc}",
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
        except Exception as exc:  # noqa: BLE001 — API publique ne lève pas
            return error_result(str(exc), duration_ms=_ms(t0))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _trunc(text: str) -> str:
    limit = int(config.IDE_OUTPUT_MAX_BYTES)
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= limit:
        return text
    return raw[:limit].decode("utf-8", errors="replace") + "\n…[truncated]"
