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
            stdin=subprocess.DEVNULL,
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
    """Vérifie podman + run --network none + cgroup v2 (info).

    Ne tombe jamais en repli sur alpine : l'image configurée doit exister.
    """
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

    raw_img = (image or config.IDE_IMAGE or config.DEFAULT_IDE_IMAGE).strip()
    out["probed_image"] = raw_img
    if not config.is_qualified_ide_image(raw_img):
        out["image_ok"] = False
        out["image_missing"] = raw_img
        out["available"] = False
        out["detail"] = (
            f"IDE_IMAGE non qualifiée refusée: {raw_img!r} "
            f"(attendu {config.DEFAULT_IDE_IMAGE!r})"
        )
        return out
    img = raw_img
    ok_run, _stdout, detail = _run(
        [
            "podman",
            "run",
            "--pull=never",
            "--rm",
            "--network",
            "none",
            img,
            "true",
        ],
        timeout=60.0,
    )
    if ok_run:
        out["image_ok"] = True
        out["available"] = True
        if not out["cgroup_v2"]:
            out["detail"] = out["detail"] or "cgroup v2 non détecté (warn)"
        return out

    out["image_ok"] = False
    out["image_missing"] = img
    out["available"] = False
    missing_msg = f"image manquante ou inutilisable: {img}"
    if not out["detail"]:
        out["detail"] = detail or missing_msg
    else:
        out["detail"] = f"{out['detail']}; {detail or missing_msg}"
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
            "--new-session",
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
        # I23 — réservé au drapeau injecté par conftest, pas à l'env.
        from core.testing_flags import is_testing

        if is_testing():
            selected = "fake"
            reason = "IDE_BACKEND=fake (pytest)"
        else:
            selected = "disabled"
            reason = "IDE_BACKEND=fake refusé hors pytest"
    else:
        selected = "disabled"
        reason = f"IDE_BACKEND inconnu: {prefer}"

    hitl_scope_cfg = (getattr(config, "IDE_HITL_SCOPE", None) or "sensitive").strip().lower()
    if hitl_scope_cfg not in {"all", "sensitive"}:
        hitl_scope_cfg = "sensitive"
    # Fail-closed : sensitive → all si isolement non confirmé.
    isolation_ok = False
    if selected == "podman":
        isolation_ok = bool(
            podman.get("available") and podman.get("image_ok") and podman.get("cgroup_v2")
        )
    elif selected == "bwrap":
        isolation_ok = bool(bwrap.get("available"))
    hitl_scope_effective = (
        "all"
        if hitl_scope_cfg == "sensitive" and not isolation_ok
        else hitl_scope_cfg
    )

    return {
        "ide_enabled": bool(config.IDE_ENABLED),
        "prefer": prefer,
        "selected": selected,
        "reason": reason,
        "podman": podman,
        "bwrap": bwrap,
        "require_hitl": bool(config.IDE_REQUIRE_HITL),
        "hitl_scope": hitl_scope_cfg,
        "hitl_scope_effective": hitl_scope_effective,
        "isolation_confirmed": isolation_ok,
        "image": config.IDE_IMAGE,
        "root": str(config.SINDIA_IDE_ROOT),
    }
