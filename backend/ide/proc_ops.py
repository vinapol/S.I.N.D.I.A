"""Processus longs (start/stop/list/logs) — podman/fake uniquement ; bwrap désactivé."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, resolve_in_workspace, workspace_dir
from ide.types import error_result, make_result

# slug → {proc_id → _Proc}
_PROCS: dict[str, dict[str, "_Proc"]] = {}
_LOCK = threading.RLock()
_REAPER_STARTED = False
_REAPER_LOCK = threading.Lock()
_REAPER_INTERVAL_S = 2.0
_ORPHANS_CLEANED = False


@dataclass
class _Proc:
    proc_id: str
    slug: str
    argv: list[str]
    cwd: str
    started_at: float
    last_activity: float
    popen: subprocess.Popen[bytes] | None
    log: deque[bytes] = field(default_factory=deque)
    log_bytes: int = 0
    exit_code: int | None = None
    stopped: bool = False
    stop_reason: str | None = None
    container_name: str | None = None
    _reader: threading.Thread | None = field(default=None, repr=False)


def reset_procs_for_tests() -> None:
    """Arrête et vide le registre (tests)."""
    with _LOCK:
        for by_id in list(_PROCS.values()):
            for proc in list(by_id.values()):
                _force_kill(proc)
        _PROCS.clear()


def start_proc(
    backend: ExecBackend,
    slug: str,
    argv: list[str],
    *,
    cwd: str = ".",
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        disabled = _check_backend(backend)
        if disabled:
            return disabled

        if not argv:
            return error_result("argv vide", duration_ms=_ms(t0))

        _ensure_reaper()
        _sweep(slug)

        with _LOCK:
            by_id = _PROCS.setdefault(slug, {})
            running = sum(1 for p in by_id.values() if _is_alive(p))
            if running >= int(config.IDE_PROC_MAX):
                return error_result(
                    f"limite processus atteinte (IDE_PROC_MAX={config.IDE_PROC_MAX})",
                    duration_ms=_ms(t0),
                    max_procs=int(config.IDE_PROC_MAX),
                )

            work = resolve_in_workspace(slug, cwd or ".", must_exist=True)
            if not work.is_dir():
                return error_result("cwd n'est pas un répertoire", duration_ms=_ms(t0))

            run_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(workspace_dir(slug) / ".home"),
                "LANG": "C.UTF-8",
                "PYTHONUNBUFFERED": "1",
            }
            if env:
                run_env.update({str(k): str(v) for k, v in env.items()})

            proc_id = uuid.uuid4().hex[:12]
            from ide.backend_podman import container_name_for

            container_name = container_name_for(slug, proc_id)
            if getattr(backend, "name", "") == "podman":
                popen = _spawn_podman(
                    backend,
                    slug,
                    argv,
                    cwd=cwd or ".",
                    env=run_env,
                    container_name=container_name,
                )
            else:
                # fake : exécution locale dans le workspace (simulation sandbox)
                popen = subprocess.Popen(
                    [str(a) for a in argv],
                    cwd=str(work),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    env=run_env,
                    stdin=subprocess.DEVNULL,
                    bufsize=0,  # unbuffered — logs temps réel
                    start_new_session=True,
                )

            now = time.monotonic()
            entry = _Proc(
                proc_id=proc_id,
                slug=slug,
                argv=[str(a) for a in argv],
                cwd=cwd or ".",
                started_at=now,
                last_activity=now,
                popen=popen,
                log=deque(),
                log_bytes=0,
                container_name=container_name if getattr(backend, "name", "") == "podman" else None,
            )
            entry._reader = threading.Thread(
                target=_read_logs,
                args=(entry,),
                name=f"ide-proc-{proc_id}",
                daemon=True,
            )
            entry._reader.start()
            by_id[proc_id] = entry

        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            proc_id=proc_id,
            argv=list(argv),
            pid=getattr(popen, "pid", None),
            container_name=entry.container_name,
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def stop_proc(backend: ExecBackend, slug: str, proc_id: str) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        disabled = _check_backend(backend)
        if disabled:
            return disabled

        with _LOCK:
            entry = (_PROCS.get(slug) or {}).get(proc_id)
            if entry is None:
                return error_result(f"processus inconnu: {proc_id}", duration_ms=_ms(t0))
            _terminate(entry, reason="stopped")
            code = entry.exit_code
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            proc_id=proc_id,
            exit_code=code,
            stopped=True,
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def list_procs(backend: ExecBackend, slug: str) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        disabled = _check_backend(backend)
        if disabled:
            return disabled

        _sweep(slug)
        with _LOCK:
            by_id = _PROCS.get(slug) or {}
            items = [_public(p) for p in by_id.values()]
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            processes=items,
            count=len(items),
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def proc_logs(
    backend: ExecBackend,
    slug: str,
    proc_id: str,
    *,
    max_bytes: int | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        disabled = _check_backend(backend)
        if disabled:
            return disabled

        _sweep(slug)
        with _LOCK:
            entry = (_PROCS.get(slug) or {}).get(proc_id)
            if entry is None:
                return error_result(f"processus inconnu: {proc_id}", duration_ms=_ms(t0))
            raw = b"".join(entry.log)
            limit = int(max_bytes) if max_bytes is not None else int(config.IDE_PROC_LOG_BYTES)
            truncated = len(raw) > limit
            chunk = raw[-limit:] if truncated else raw
            text = chunk.decode("utf-8", errors="replace")
            info = _public(entry)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            proc_id=proc_id,
            stdout=text,
            truncated=truncated,
            process=info,
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _check_backend(backend: ExecBackend) -> dict[str, Any] | None:
    name = getattr(backend, "name", "") or ""
    if name == "bwrap":
        return error_result(
            "processus longs désactivés sur backend bwrap",
            disabled=True,
            backend=name,
        )
    if name not in ("podman", "fake"):
        return error_result(
            f"processus longs non supportés par backend {name!r}",
            disabled=True,
            backend=name,
        )
    return None


def _spawn_podman(
    backend: ExecBackend,
    slug: str,
    argv: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    container_name: str | None = None,
) -> subprocess.Popen[bytes]:
    """Démarre un conteneur podman long-lived (streaming stdout).

    ``--rm`` + ``--name sindia-ide-<slug>-<uuid>`` ; arrêt via ``podman rm -f``.
    """
    from ide.backend_podman import PodmanBackend, container_name_for
    from ide.paths import ensure_workspace_dir

    ws = ensure_workspace_dir(slug)
    try:
        image = config.resolve_ide_image(
            getattr(backend, "image", None) or config.IDE_IMAGE
        )
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    name = container_name or container_name_for(slug)
    if isinstance(backend, PodmanBackend):
        base = backend._base_run_args(str(ws), name=name)  # noqa: SLF001
    else:
        base = [
            "podman",
            "run",
            "--pull=never",
            "--name",
            name,
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "-v",
            f"{ws}:/ws:rw",
            "-w",
            "/ws",
            "-e",
            "HOME=/ws/.home",
        ]
    # --init pour un PID 1 correct (après --name/--rm si besoin)
    if "--init" not in base:
        if "run" in base:
            idx = base.index("run") + 1
            base[idx:idx] = ["--init"]
        else:
            base.append("--init")

    # cwd relatif → -w /ws/<cwd>
    workdir = "/ws" if cwd in (".", "", None) else f"/ws/{cwd.lstrip('./')}"
    if "-w" in base:
        idx = base.index("-w")
        if idx + 1 < len(base):
            base[idx + 1] = workdir
    else:
        base.extend(["-w", workdir])

    for k, v in env.items():
        if k in ("PATH", "HOME", "LANG"):
            continue
        base.extend(["-e", f"{k}={v}"])

    cmd = [*base, image, *[str(a) for a in argv]]
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        bufsize=0,
        start_new_session=True,
    )


def _read_logs(entry: _Proc) -> None:
    popen = entry.popen
    if popen is None or popen.stdout is None:
        return
    cap = int(config.IDE_PROC_LOG_BYTES)
    fd = popen.stdout.fileno()
    try:
        while True:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            with _LOCK:
                entry.last_activity = time.monotonic()
                entry.log.append(chunk)
                entry.log_bytes += len(chunk)
                while entry.log_bytes > cap and entry.log:
                    dropped = entry.log.popleft()
                    entry.log_bytes -= len(dropped)
    except Exception:  # noqa: BLE001
        pass
    finally:
        with _LOCK:
            if popen.poll() is not None:
                entry.exit_code = popen.returncode
                if not entry.stopped:
                    entry.stop_reason = entry.stop_reason or "exited"


def _is_alive(entry: _Proc) -> bool:
    if entry.stopped:
        return False
    if entry.popen is None:
        return False
    return entry.popen.poll() is None


def _terminate(entry: _Proc, *, reason: str) -> None:
    entry.stopped = True
    entry.stop_reason = reason
    # Conteneur nommé : rm -f (couvre stop + retrait, y compris --rm)
    if entry.container_name:
        from ide.backend_podman import podman_rm_force

        podman_rm_force(entry.container_name)
    popen = entry.popen
    if popen is None:
        return
    if popen.poll() is not None:
        entry.exit_code = popen.returncode
        return
    try:
        popen.send_signal(signal.SIGTERM)
    except OSError:
        pass
    try:
        popen.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        _force_kill(entry)
    if popen.poll() is not None:
        entry.exit_code = popen.returncode


def _force_kill(entry: _Proc) -> None:
    if entry.container_name:
        from ide.backend_podman import podman_rm_force

        podman_rm_force(entry.container_name)
    popen = entry.popen
    if popen is None:
        return
    try:
        popen.kill()
    except OSError:
        pass
    try:
        popen.wait(timeout=1.0)
    except (subprocess.TimeoutExpired, OSError):
        pass
    if popen.poll() is not None:
        entry.exit_code = popen.returncode
    entry.stopped = True


def _sweep(slug: str) -> None:
    """Applique max lifetime + idle timeout ; retire les morts anciens."""
    now = time.monotonic()
    max_s = float(config.IDE_PROC_MAX_S)
    idle_s = float(config.IDE_PROC_IDLE_S)
    with _LOCK:
        by_id = _PROCS.get(slug) or {}
        for entry in list(by_id.values()):
            if not _is_alive(entry):
                continue
            age = now - entry.started_at
            idle = now - entry.last_activity
            if age >= max_s:
                _terminate(entry, reason="max_lifetime")
            elif idle >= idle_s:
                _terminate(entry, reason="idle_timeout")


def cleanup_orphan_ide_containers() -> list[str]:
    """Au démarrage : ``podman ps -a --filter name=^sindia-ide-`` puis ``rm -f``."""
    removed: list[str] = []
    try:
        proc = subprocess.run(
            [
                "podman",
                "ps",
                "-a",
                "--filter",
                "name=^sindia-ide-",
                "--format",
                "{{.Names}}",
            ],
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return removed
    if proc.returncode != 0:
        return removed
    from ide.backend_podman import podman_rm_force

    for line in (proc.stdout or "").splitlines():
        name = line.strip()
        if not name or not name.startswith("sindia-ide-"):
            continue
        podman_rm_force(name)
        removed.append(name)
    return removed


def _ensure_reaper() -> None:
    """Thread de fond : TTL / inactivité sans dépendre de list/logs."""
    global _REAPER_STARTED, _ORPHANS_CLEANED
    with _REAPER_LOCK:
        if not _ORPHANS_CLEANED:
            try:
                cleanup_orphan_ide_containers()
            except Exception:  # noqa: BLE001
                pass
            _ORPHANS_CLEANED = True
        if _REAPER_STARTED:
            return
        thread = threading.Thread(
            target=_reaper_loop,
            name="ide-proc-reaper",
            daemon=True,
        )
        thread.start()
        _REAPER_STARTED = True


def _reaper_loop() -> None:
    while True:
        time.sleep(_REAPER_INTERVAL_S)
        try:
            with _LOCK:
                slugs = list(_PROCS.keys())
            for slug in slugs:
                _sweep(slug)
        except Exception:  # noqa: BLE001
            continue


def _public(entry: _Proc) -> dict[str, Any]:
    alive = _is_alive(entry)
    return {
        "proc_id": entry.proc_id,
        "argv": list(entry.argv),
        "cwd": entry.cwd,
        "alive": alive,
        "exit_code": entry.exit_code,
        "stop_reason": entry.stop_reason,
        "started_at": entry.started_at,
        "last_activity": entry.last_activity,
        "log_bytes": entry.log_bytes,
        "pid": getattr(entry.popen, "pid", None) if entry.popen else None,
        "container_name": entry.container_name,
    }


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
