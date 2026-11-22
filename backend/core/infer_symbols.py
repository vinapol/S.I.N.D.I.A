"""Symboles canoniques pour paires et opérations d'ensembles."""

import unicodedata

OPS = frozenset({"union", "intersection", "difference", "product"})

OP_GLYPH = {
    "union": "∪",
    "intersection": "∩",
    "difference": "∖",
    "product": "×",
}


def sans_accents(s: str) -> str:
    """NFD + suppression des diacritiques : équidé → equide, Éqidés → Eqides.

    Un symbole canonique ne porte jamais d'accent : sans ça, « équide »
    et « equide » seraient deux ensembles distincts du graphe.
    """
    return "".join(
        c
        for c in unicodedata.normalize("NFD", s or "")
        if not unicodedata.combining(c)
    )


def pair_symbol(a: str, b: str) -> str:
    """Encode (a, b) comme élément d'un produit / relation."""
    return f"({a},{b})"


def parse_pair(symbol: str) -> tuple[str, str] | None:
    s = symbol.strip()
    if not (s.startswith("(") and s.endswith(")") and "," in s):
        return None
    inner = s[1:-1]
    i = inner.find(",")
    if i < 0:
        return None
    left, right = inner[:i].strip(), inner[i + 1 :].strip()
    if not left or not right:
        return None
    return left, right
