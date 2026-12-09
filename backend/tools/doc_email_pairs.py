"""Extraction déterministe startup → email depuis un tableur markdown / texte."""

from __future__ import annotations

import re
from typing import Any

_EMAIL_RE = re.compile(r"(?i)\b([a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,})\b")
_BAD_EMAIL_HINT = re.compile(
    r"(?i)pas\s+d['’]?e?\s*mail|aucun\s+mail|n/?a\b|non\s+publi|introuvable|—"
)
_ENTREPRISE_HEADERS = (
    "entreprise",
    "startup",
    "startups",
    "société",
    "societe",
    "company",
    "nom",
)
_EMAIL_HEADERS = (
    "email public",
    "email",
    "e-mail",
    "mail",
    "adresse mail",
    "adresse e-mail",
    "courriel",
)


def extract_startup_email_pairs(text: str) -> list[dict[str, str]]:
    """Retourne des pairs {left_el, rel_name, right_el} (a_pour_email)."""
    raw = (text or "").strip()
    if not raw:
        return []
    pairs = _from_markdown_table(raw)
    if pairs:
        return _dedupe(pairs)
    return _dedupe(_from_line_proximity(raw))


def _dedupe(pairs: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for p in pairs:
        key = (p["left_el"].casefold(), p["right_el"].casefold())
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _split_row(line: str) -> list[str]:
    s = line.strip()
    if not s.startswith("|"):
        return []
    cells = [c.strip() for c in s.strip("|").split("|")]
    return cells


def _is_sep_row(cells: list[str]) -> bool:
    if not cells:
        return False
    return all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c)


def _header_index(headers: list[str], names: tuple[str, ...]) -> int | None:
    lows = [h.casefold().strip() for h in headers]
    for name in names:
        for i, h in enumerate(lows):
            if h == name or name in h:
                return i
    return None


def _from_markdown_table(text: str) -> list[dict[str, str]]:
    lines = [ln for ln in text.splitlines() if ln.strip().startswith("|")]
    if len(lines) < 2:
        return []
    header = _split_row(lines[0])
    if not header:
        return []
    ent_i = _header_index(header, _ENTREPRISE_HEADERS)
    mail_i = _header_index(header, _EMAIL_HEADERS)
    if ent_i is None or mail_i is None:
        return []
    start = 1
    if _is_sep_row(_split_row(lines[1])):
        start = 2
    out: list[dict[str, str]] = []
    for ln in lines[start:]:
        cells = _split_row(ln)
        if not cells or _is_sep_row(cells):
            continue
        if max(ent_i, mail_i) >= len(cells):
            continue
        company = (cells[ent_i] or "").strip()
        mail_cell = (cells[mail_i] or "").strip()
        if not company or _BAD_EMAIL_HINT.search(mail_cell):
            continue
        m = _EMAIL_RE.search(mail_cell)
        if not m:
            continue
        out.append(
            {
                "left_el": company,
                "rel_name": "a_pour_email",
                "right_el": m.group(1).lower(),
            }
        )
    return out


def _from_line_proximity(text: str) -> list[dict[str, str]]:
    """Fallback : même ligne / voisinage court contenant un email."""
    out: list[dict[str, str]] = []
    for ln in text.splitlines():
        if "@" not in ln or _BAD_EMAIL_HINT.search(ln):
            continue
        mails = _EMAIL_RE.findall(ln)
        if not mails:
            continue
        # retire l'email pour isoler un nom plausible
        cleaned = _EMAIL_RE.sub(" ", ln)
        cleaned = re.sub(r"[|`\[\]*()]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—:\t")
        # prend un token titre-like avant le mail
        tokens = [t for t in cleaned.split(" ") if len(t) > 1]
        company = ""
        for t in tokens:
            if re.search(r"[A-Za-zÀ-ÿ]", t) and not t.isdigit():
                company = t.strip(".,;:")
                break
        if not company:
            continue
        out.append(
            {
                "left_el": company,
                "rel_name": "a_pour_email",
                "right_el": mails[0].lower(),
            }
        )
    return out


def pairs_as_extracted(pairs: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "subsets": [],
        "instances": [],
        "pairs": pairs,
        "decls": [],
    }
