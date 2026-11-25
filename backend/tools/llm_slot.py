"""Verrou global : une seule charge LLM lourde à la fois (machine limitée).

Usage :
    with try_acquire("mail_triage") as ok:
        if not ok:
            return {"ok": False, "error": "LLM occupé", "busy": True}
        ...
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

_BACKEND = Path(__file__).resolve().parent.parent
_LOCK_PATH = Path(
    os.getenv("LLM_SLOT_LOCK", str(_BACKEND / "data" / "llm_slot.lock"))
)
_HOLDER_PATH = Path(
    os.getenv("LLM_SLOT_HOLDER", str(_BACKEND / "data" / "llm_slot.holder"))
)
_STALE_S = float(os.getenv("LLM_SLOT_STALE_S", "900"))  # 15 min


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_busy() -> bool:
    """True si un autre job tient le slot (et le process vit encore)."""
    if not _HOLDER_PATH.is_file():
        return False
    try:
        raw = _HOLDER_PATH.read_text(encoding="utf-8").strip().split("\n")
        pid = int(raw[0]) if raw else 0
        started = float(raw[2]) if len(raw) > 2 else 0.0
    except Exception:
        return False
    if started and (time.time() - started) > _STALE_S:
        return False
    return _pid_alive(pid)


def holder_info() -> dict:
    if not _HOLDER_PATH.is_file():
        return {"busy": False}
    try:
        raw = _HOLDER_PATH.read_text(encoding="utf-8").strip().split("\n")
        pid = int(raw[0]) if raw else 0
        job = raw[1] if len(raw) > 1 else "?"
        started = float(raw[2]) if len(raw) > 2 else 0.0
        alive = _pid_alive(pid)
        stale = bool(started and (time.time() - started) > _STALE_S)
        return {
            "busy": alive and not stale,
            "pid": pid,
            "job": job,
            "started": started or None,
            "stale": stale,
        }
    except Exception:
        return {"busy": False}


@contextmanager
def try_acquire(job: str, *, block: bool = False, timeout_s: float = 0.0) -> Iterator[bool]:
    """Acquiert le slot LLM. Yield True si acquis, False sinon (jamais bloquant par défaut)."""
    _LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(_LOCK_PATH), os.O_CREAT | os.O_RDWR, 0o644)
    acquired = False
    deadline = time.time() + max(0.0, timeout_s) if block else time.time()
    try:
        while True:
            try:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                info = holder_info()
                if not info.get("busy"):
                    # holder mort / stale → forcer
                    try:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        acquired = True
                        break
                    except BlockingIOError:
                        pass
                if not block or time.time() >= deadline:
                    yield False
                    return
                time.sleep(0.2)
            except Exception:
                yield False
                return

        _HOLDER_PATH.write_text(
            f"{os.getpid()}\n{job}\n{time.time():.3f}\n",
            encoding="utf-8",
        )
        yield True
    finally:
        if acquired:
            try:
                if _HOLDER_PATH.is_file():
                    _HOLDER_PATH.unlink()
            except OSError:
                pass
            try:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
        try:
            os.close(fd)
        except OSError:
            pass
