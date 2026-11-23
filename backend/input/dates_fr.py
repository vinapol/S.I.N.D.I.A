"""Extraction déterministe de dates FR relatives (Phase 1 — faits datés).

`extract_date(msg)` cherche une expression temporelle dans le texte et
retourne (datetime ISO, expression consommée) ou (None, None). Tout est
calculé en heure locale, sans dépendance externe.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

MOIS = {
    "janvier": 1, "fevrier": 1, "février": 1,
    "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
    "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    "décembre": 12,
}

_JOURS = {
    "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
    "vendredi": 4, "samedi": 5, "dimanche": 6,
}

# Ordre de match : les plus longues expressions d'abord
_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(?i)\bavant[- ]hier\b"), "avant-hier"),
    (re.compile(r"(?i)\bhier\b"), "hier"),
    (re.compile(r"(?i)\bce\s+matin\b"), "ce matin"),
    (re.compile(r"(?i)\baujourd['’]hui\b"), "aujourd'hui"),
    (re.compile(r"(?i)\b maintenant\b"), "maintenant"),
    (re.compile(
        r"(?i)\b(\d{1,2})(?:er)?\s+(" + "|".join(MOIS) + r")(\s+\d{4})?\b"
    ), "date_fixe"),
    (re.compile(
        r"(?i)\b(" + "|".join(_JOURS) + r")\s+dernier\b"
    ), "jour_dernier"),
]


def _at_midnight(dt: datetime) -> datetime:
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _resolve(match: re.Match, kind: str, now: datetime) -> datetime | None:
    if kind == "avant-hier":
        return _at_midnight(now - timedelta(days=2))
    if kind == "hier":
        return _at_midnight(now - timedelta(days=1))
    if kind == "ce matin":
        return now.replace(hour=8, minute=0, second=0, microsecond=0)
    if kind == "aujourd'hui":
        return _at_midnight(now)
    if kind == "maintenant":
        return now
    if kind == "date_fixe":
        day = int(match.group(1))
        month = MOIS[match.group(2).lower()]
        year = int(match.group(3)) if match.group(3) else now.year
        try:
            return datetime(year, month, day)
        except ValueError:
            return None
    if kind == "jour_dernier":
        jour = _JOURS[match.group(1).lower()]
        delta = (now.weekday() - jour) % 7
        if delta == 0:
            delta = 7
        return _at_midnight(now - timedelta(days=delta))
    return None


def extract_date(msg: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    """(ISO date, expression) si le message porte une date FR, sinon (None, None).

    now None → temps propre (core.horloge.maintenant, substituable SINDIA_NOW).
    """
    if not msg:
        return None, None
    if now is None:
        from core.horloge import maintenant

        now = maintenant()
    for pattern, kind in _PATTERNS:
        m = pattern.search(msg)
        if m:
            resolved = _resolve(m, kind, now)
            if resolved is not None:
                return resolved.isoformat(), m.group(0).strip()
    return None, None


def strip_date_expr(msg: str, expr: str) -> str:
    """Retire l'expression temporelle (et sa préposition) du texte du fait."""
    if not expr:
        return msg
    nettoie = re.sub(
        r"(?i)\s*(?:le|la|au|en|vers|de)\s+" + re.escape(expr) + r"\b\s*",
        " ",
        msg,
    )
    if nettoie == msg:
        nettoie = re.sub(r"(?i)\s*" + re.escape(expr) + r"\b\s*", " ", msg)
    return nettoie.strip(" ,;.")
