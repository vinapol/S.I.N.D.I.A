"""Comparaisons numériques pour les préconditions (égalité, seuil, intervalle).

Le monde Python et un fragment clingo évaluent les mêmes opérateurs :
``eq`` ``ne`` ``gt`` ``ge`` ``lt`` ``le`` ``range`` (bornes inclusives).
"""

from __future__ import annotations

OPS = ("eq", "ne", "gt", "ge", "lt", "le", "range")

_ALIASES = {
    "=": "eq",
    "==": "eq",
    "eq": "eq",
    "!=": "ne",
    "<>": "ne",
    "ne": "ne",
    ">": "gt",
    "gt": "gt",
    ">=": "ge",
    "ge": "ge",
    "<": "lt",
    "lt": "lt",
    "<=": "le",
    "le": "le",
    "range": "range",
    "entre": "range",
}


def canon_op(op: str | None) -> str:
    key = (op or "eq").strip().lower()
    if key not in _ALIASES:
        raise ValueError(f"comparaison inconnue : {op}")
    return _ALIASES[key]


def parse_number(value: str | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".").rstrip("%")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def holds_number(
    observed: str | float | int | None,
    op: str,
    value: str | float | int | None,
    high: str | float | int | None = None,
) -> bool:
    """Vrai si la valeur observée satisfait l'opérateur."""
    kind = canon_op(op)
    got = parse_number(observed)
    if got is None:
        return False
    if kind == "range":
        lo, hi = parse_number(value), parse_number(high)
        if lo is None or hi is None:
            return False
        if lo > hi:
            lo, hi = hi, lo
        return lo <= got <= hi
    thr = parse_number(value)
    if thr is None:
        return False
    if kind == "eq":
        return got == thr
    if kind == "ne":
        return got != thr
    if kind == "gt":
        return got > thr
    if kind == "ge":
        return got >= thr
    if kind == "lt":
        return got < thr
    if kind == "le":
        return got <= thr
    return False


def _milli(value: float) -> int:
    return int(round(value * 1000))


def holds_number_clingo(
    observed: str | float | int | None,
    op: str,
    value: str | float | int | None,
    high: str | float | int | None = None,
) -> bool:
    """Même comparaison, tranchée par clingo (entiers en millièmes)."""
    from clingo import Control

    kind = canon_op(op)
    got = parse_number(observed)
    if got is None:
        return False
    obs = _milli(got)
    if kind == "range":
        lo, hi = parse_number(value), parse_number(high)
        if lo is None or hi is None:
            return False
        if lo > hi:
            lo, hi = hi, lo
        body = f"V >= {_milli(lo)}, V <= {_milli(hi)}"
    else:
        thr = parse_number(value)
        if thr is None:
            return False
        rel = {
            "eq": "==",
            "ne": "!=",
            "gt": ">",
            "ge": ">=",
            "lt": "<",
            "le": "<=",
        }[kind]
        body = f"V {rel} {_milli(thr)}"
    program = f"val({obs}).\nok :- val(V), {body}.\n#show ok/0.\n"
    ctl = Control(["--models=1"])
    ctl.add("base", [], program)
    ctl.ground([("base", [])])
    found = {"ok": False}

    def on_model(model) -> None:
        for sym in model.symbols(shown=True):
            if sym.name == "ok":
                found["ok"] = True

    ctl.solve(on_model=on_model)
    return found["ok"]
