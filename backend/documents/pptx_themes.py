"""Palettes + layouts PPTX (partagés export / PDF miroir)."""

from __future__ import annotations

from typing import TypedDict


class Palette(TypedDict):
    name: str
    bg: tuple[int, int, int]
    bg_alt: tuple[int, int, int]
    accent: tuple[int, int, int]
    title: tuple[int, int, int]
    body: tuple[int, int, int]
    muted: tuple[int, int, int]


PALETTES: dict[str, Palette] = {
    "charcoal": {
        "name": "charcoal",
        "bg": (18, 22, 28),
        "bg_alt": (28, 34, 42),
        "accent": (232, 140, 48),
        "title": (248, 250, 252),
        "body": (210, 216, 224),
        "muted": (140, 150, 162),
    },
    "ocean": {
        "name": "ocean",
        "bg": (12, 28, 42),
        "bg_alt": (18, 40, 58),
        "accent": (56, 189, 180),
        "title": (240, 248, 252),
        "body": (196, 214, 226),
        "muted": (120, 148, 168),
    },
    "paper": {
        "name": "paper",
        "bg": (246, 242, 234),
        "bg_alt": (236, 230, 218),
        "accent": (180, 72, 48),
        "title": (28, 26, 24),
        "body": (48, 44, 40),
        "muted": (110, 100, 90),
    },
    "forest": {
        "name": "forest",
        "bg": (16, 28, 22),
        "bg_alt": (24, 40, 32),
        "accent": (212, 168, 72),
        "title": (244, 248, 242),
        "body": (200, 214, 204),
        "muted": (130, 148, 136),
    },
}

DEFAULT_THEME = "charcoal"
LAYOUTS = frozenset({"title", "bullets", "two-column", "quote"})


def resolve_theme(name: str | None) -> Palette:
    key = (name or "").strip().lower().replace("_", "-")
    aliases = {
        "default": "charcoal",
        "ambre": "charcoal",
        "amber": "charcoal",
        "teal": "ocean",
        "blue": "ocean",
        "clair": "paper",
        "light": "paper",
        "creme": "paper",
        "cream": "paper",
        "vert": "forest",
        "green": "forest",
    }
    key = aliases.get(key, key)
    return PALETTES.get(key, PALETTES[DEFAULT_THEME])


def resolve_layout(name: str | None, *, bullets: list[str] | None = None) -> str:
    key = (name or "").strip().lower().replace("_", "-")
    if key in {"2col", "two", "columns", "cols"}:
        key = "two-column"
    if key in LAYOUTS:
        return key
    # Heuristique : citation courte unique
    if bullets and len(bullets) == 1 and len(bullets[0]) <= 160:
        return "quote"
    if bullets and len(bullets) >= 6:
        return "two-column"
    return "bullets"
