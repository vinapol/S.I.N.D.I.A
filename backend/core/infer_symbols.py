"""Symboles canoniques pour paires et opérations d'ensembles."""

OPS = frozenset({"union", "intersection", "difference", "product"})

OP_GLYPH = {
    "union": "∪",
    "intersection": "∩",
    "difference": "∖",
    "product": "×",
}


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
