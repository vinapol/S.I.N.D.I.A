"""Fenêtre toast always-on-top (GTK) — logo SINDIA au-dessus de toutes les apps.

Usage :
  python -m perception.toast_window --title "..." --body "..." [--timeout 8]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_ORB = Path(__file__).resolve().parent.parent / "data" / "notify" / "sindia-orb.png"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--title", default="S.I.N.D.I.A.")
    p.add_argument("--body", default="")
    p.add_argument("--timeout", type=float, default=8.0)
    p.add_argument("--icon", default=str(_ORB))
    args = p.parse_args(argv)

    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except Exception as e:
        print(f"gtk unavailable: {e}", file=sys.stderr)
        return 1

    icon_path = Path(args.icon)
    title = (args.title or "S.I.N.D.I.A.")[:120]
    body = (args.body or "")[:280]

    # TOPLEVEL sans décoration, sans focus → pas de contour « active hint » Cosmic.
    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    win.set_title("S.I.N.D.I.A.")
    win.set_decorated(False)
    win.set_deletable(False)
    win.set_keep_above(True)
    win.set_accept_focus(False)
    win.set_focus_on_map(False)
    win.set_can_focus(False)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)
    win.set_urgency_hint(False)
    win.set_modal(False)
    try:
        # NOTIFICATION / DND : souvent ignoré du « active window hint »
        win.set_type_hint(Gdk.WindowTypeHint.DND)
    except Exception:
        try:
            win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        except Exception:
            pass
    win.set_resizable(False)
    win.set_default_size(380, 110)
    win.set_gravity(Gdk.Gravity.SOUTH_EAST)

    # X11 : override-redirect = hors WM (pas de barre ni contour Pop)
    try:
        win.realize()
        gdk_win = win.get_window()
        if gdk_win is not None:
            gdk_win.set_override_redirect(True)
    except Exception:
        pass

    # Style sombre + bordure néon
    css = b"""
    window.sindia-toast {
      background-color: rgba(12, 13, 16, 0.94);
      border: 1px solid rgba(255, 1, 226, 0.45);
      border-radius: 16px;
    }
    .sindia-toast-title {
      color: #f5e9ff;
      font-weight: 700;
      font-size: 14px;
    }
    .sindia-toast-body {
      color: #b9a8c9;
      font-size: 12px;
    }
    """
    provider = Gtk.CssProvider()
    provider.load_from_data(css)
    screen = Gdk.Screen.get_default()
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    win.get_style_context().add_class("sindia-toast")

    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    box.set_margin_top(14)
    box.set_margin_bottom(14)
    box.set_margin_start(14)
    box.set_margin_end(16)
    win.add(box)

    if icon_path.is_file():
        try:
            pix = Gtk.IconTheme.get_default()  # noqa: F841 — keep import path warm
            from gi.repository import GdkPixbuf

            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(icon_path), 64, 64, True
            )
            img = Gtk.Image.new_from_pixbuf(pb)
            box.pack_start(img, False, False, 0)
        except Exception:
            pass

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    t = Gtk.Label(label=title)
    t.set_xalign(0)
    t.set_line_wrap(True)
    t.get_style_context().add_class("sindia-toast-title")
    b = Gtk.Label(label=body)
    b.set_xalign(0)
    b.set_line_wrap(True)
    b.set_max_width_chars(36)
    b.get_style_context().add_class("sindia-toast-body")
    texts.pack_start(t, False, False, 0)
    texts.pack_start(b, False, False, 0)
    box.pack_start(texts, True, True, 0)

    def place() -> None:
        win.realize()
        try:
            gdk_win = win.get_window()
            if gdk_win is not None:
                gdk_win.set_override_redirect(True)
        except Exception:
            pass
        display = win.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        geo = monitor.get_geometry() if monitor else None
        win.show_all()
        ww, wh = win.get_size()
        if geo:
            x = geo.x + geo.width - ww - 24
            y = geo.y + geo.height - wh - 72
            win.move(max(geo.x + 12, x), max(geo.y + 12, y))
        win.set_keep_above(True)
        win.set_accept_focus(False)
        GLib.timeout_add(80, lambda: (win.set_keep_above(True), win.set_accept_focus(False), False)[-1])

    def close_later() -> bool:
        win.destroy()
        Gtk.main_quit()
        return False

    win.connect("button-press-event", lambda *_: close_later())
    place()
    GLib.timeout_add(int(max(1.5, args.timeout) * 1000), close_later)
    Gtk.main()
    return 0


if __name__ == "__main__":
    # DISPLAY pour session graphique de l'utilisateur
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print("no display", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main())
