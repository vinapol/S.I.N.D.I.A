"""Probe backends — fail-closed si aucun backend utilisable."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

from ide import config


def _run(cmd: list[str], *, timeout: float = 15.0) -> tuple[bool, str, str]:
    """Retourne ``(ok, stdout, stderr_or_detail)``."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        ok = proc.returncode == 0
        return ok, (proc.stdout or ""), (proc.stderr or "").strip()[:500]
    except FileNotFoundError:
        return False, "", "binaire introuvable"
    except subprocess.TimeoutExpired:
        return False, "", "timeout"
    except OSError as exc:
        return False, "", str(exc)


def probe_podman(*, image: str | None = None) -> dict[str, Any]:
    """Vérifie podman + run --network none + cgroup v2 (info)."""
    out: dict[str, Any] = {
        "backend": "podman",
        "available": False,
        "cgroup_v2": False,
        "image_ok": False,
        "detail": "",
    }
    if not shutil.which("podman"):
        out["detail"] = "podman absent du PATH"
        return out

    ok_info, info_out, info_err = _run(
        ["podman", "info", "--format", "json"], timeout=20.0
    )
    if ok_info:
        data: dict[str, Any] = {}
        try:
            data = json.loads(info_out or "{}")
        except json.JSONDecodeError:
            data = {}
        host = data.get("host") or {}
        cgroup = str(
            host.get("cgroupVersion") or host.get("cgroupController") or ""
        )
        out["cgroup_v2"] = "v2" in cgroup.lower() or cgroup.strip() == "2"
    else:
        out["detail"] = info_err or "podman info échoué"

    img = (image or config.IDE_IMAGE or "alpine").strip()
    candidates = [img]
    if img != "alpine":
        candidates.append("alpine")
    image_ok = False
    last_detail = ""
    for candidate in candidates:
        ok_run, _stdout, detail = _run(
            [
                "podman",
                "run",
                "--rm",
                "--network",
                "none",
                candidate,
                "true",
            ],
            timeout=60.0,
        )
        last_detail = detail
        if ok_run:
            image_ok = True
            out["probed_image"] = candidate
            break
    out["image_ok"] = image_ok
    out["available"] = bool(image_ok)
    if not image_ok and not out["detail"]:
        out["detail"] = last_detail or "podman run probe échoué"
    elif image_ok and not out["cgroup_v2"]:
        out["detail"] = out["detail"] or "cgroup v2 non détecté (warn)"
    return out


def probe_bwrap() -> dict[str, Any]:
    out: dict[str, Any] = {
        "backend": "bwrap",
        "available": False,
        "detail": "",
    }
    if not shutil.which("bwrap"):
        out["detail"] = "bwrap absent du PATH"
        return out
    ok, _stdout, detail = _run(
        [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--",
            "/bin/true",
        ],
        timeout=10.0,
    )
    out["available"] = ok
    out["detail"] = detail if not ok else "ok"
    return out


def probe_all() -> dict[str, Any]:
    """Statut structuré ; ``selected`` = disabled si aucun backend ne passe."""
    prefer = (config.IDE_BACKEND or "none").strip().lower()
    podman = probe_podman()
    bwrap = probe_bwrap()
    selected = "disabled"
    reason = "aucun backend utilisable"

    if prefer == "none":
        selected = "disabled"
        reason = "IDE_BACKEND=none"
    elif prefer == "podman":
        if podman.get("available"):
            selected = "podman"
            reason = "IDE_BACKEND=podman"
        else:
            selected = "disabled"
            reason = podman.get("detail") or "podman indisponible"
    elif prefer == "bwrap":
        if bwrap.get("available"):
            selected = "bwrap"
            reason = "IDE_BACKEND=bwrap"
        else:
            selected = "disabled"
            reason = bwrap.get("detail") or "bwrap indisponible"
    elif prefer == "auto":
        if podman.get("available"):
            selected = "podman"
            reason = "auto→podman"
        elif bwrap.get("available"):
            selected = "bwrap"
            reason = "auto→bwrap"
        else:
            selected = "disabled"
            reason = "auto: aucun backend"
    elif prefer == "fake":
        # Réservé pytest uniquement — refuse en production
        import os

        if os.getenv("PYTEST_CURRENT_TEST"):
            selected = "fake"
            reason = "IDE_BACKEND=fake (pytest)"
        else:
            selected = "disabled"
            reason = "IDE_BACKEND=fake refusé hors pytest"
    else:
        selected = "disabled"
        reason = f"IDE_BACKEND inconnu: {prefer}"

    return {
        "ide_enabled": bool(config.IDE_ENABLED),
        "prefer": prefer,
        "selected": selected,
        "reason": reason,
        "podman": podman,
        "bwrap": bwrap,
        "require_hitl": bool(config.IDE_REQUIRE_HITL),
        "image": config.IDE_IMAGE,
        "root": str(config.SINDIA_IDE_ROOT),
    }
