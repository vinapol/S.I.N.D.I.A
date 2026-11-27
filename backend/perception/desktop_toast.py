"""Notifications bureau natives (Cosmic / notify-send) + toast GTK optionnel.

Sur Pop!_OS Cosmic, la voie fiable = notification système (centre de notifs),
pas une fenêtre GTK bricolée. Le toast GTK reste dispo via DESKTOP_TOAST_GTK=1.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

_ORB = Path(__file__).resolve().parent.parent / "data" / "notify" / "sindia-avatar.png"
_ORB_FALLBACK = Path(__file__).resolve().parent.parent / "data" / "notify" / "sindia-orb.png"
_BACKEND = Path(__file__).resolve().parent.parent
_DESKTOP_ID = "sindia"

ENABLED = os.getenv("DESKTOP_TOAST", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
# GTK overlay : off par défaut (contour Cosmic / Wayland fragile)
GTK_TOAST = os.getenv("DESKTOP_TOAST_GTK", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)


def _env_for_gui() -> dict[str, str]:
    env = dict(os.environ)
    for key in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
    ):
        if key in os.environ:
            env[key] = os.environ[key]
    env["PYTHONPATH"] = str(_BACKEND) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return env


def _icon_path() -> str:
    # Avatar produit puis orb legacy / icône thème
    home_avatar = Path.home() / ".local/share/icons/hicolor/256x256/apps/sindia-avatar.png"
    if home_avatar.is_file():
        return str(home_avatar)
    if _ORB.is_file():
        return str(_ORB)
    home_icon = Path.home() / ".local/share/icons/hicolor/256x256/apps/sindia-orb.png"
    if home_icon.is_file():
        return str(home_icon)
    if _ORB_FALLBACK.is_file():
        return str(_ORB_FALLBACK)
    return "dialog-information"


def _notify_send(title: str, body: str) -> None:
    """Notification native Cosmic / freedesktop — au-dessus des apps."""
    bin_ = shutil.which("notify-send")
    if not bin_:
        return
    icon = _icon_path()
    cmd = [
        bin_,
        "-u",
        "critical",
        "-t",
        "12000",
        "-a",
        "S.I.N.D.I.A.",
        "-i",
        icon,
        # Associe l’app au .desktop (meilleure pastille / branding Cosmic)
        "-h",
        f"string:desktop-entry:{_DESKTOP_ID}",
        "-h",
        f"string:image-path:{icon}",
        "-h",
        "string:category:im.received",
        title[:120] or "S.I.N.D.I.A.",
        (body or "")[:280] or "Nouvelle alerte",
    ]
    subprocess.Popen(
        cmd,
        env=_env_for_gui(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _toast_window(title: str, body: str) -> None:
    """Fenêtre GTK keep_above — optionnelle (souvent moins propre sous Cosmic)."""
    py = shutil.which("python3") or sys.executable
    cmd = [
        py,
        "-m",
        "perception.toast_window",
        "--title",
        title[:120] or "S.I.N.D.I.A.",
        "--body",
        (body or "")[:280],
        "--timeout",
        "8",
        "--icon",
        _icon_path(),
    ]
    subprocess.Popen(
        cmd,
        cwd=str(_BACKEND),
        env=_env_for_gui(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def show_desktop_alert(
    *,
    title: str,
    body: str = "",
    channel: str | None = None,
) -> None:
    """Fire-and-forget : notif système native (+ GTK si activé)."""
    if not ENABLED:
        return
    chan = (channel or "").strip()
    head = title or "S.I.N.D.I.A."
    if chan and not head.lower().startswith(chan.lower()):
        head = f"{chan} · {head}"

    def _run() -> None:
        try:
            _notify_send(head, body)
        except Exception:
            pass
        if GTK_TOAST:
            try:
                _toast_window(head, body)
            except Exception:
                pass

    threading.Thread(target=_run, name="sindia-desktop-toast", daemon=True).start()
