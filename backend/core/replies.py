"""Normalisation des kwargs tools — dérivée de TOOL_SPECS (core/sets.py)."""

from __future__ import annotations

from typing import Any

from core.sets import TOOL_SPECS


def _clamp_int(value: Any, lo: int | None = None, hi: int | None = None) -> int | None:
    try:
        out = int(value)
    except (TypeError, ValueError):
        return None
    if lo is not None:
        out = max(lo, out)
    if hi is not None:
        out = min(hi, out)
    return out


def prepare_args(task: str, args: dict[str, Any]) -> dict[str, Any]:
    """Construit les kwargs du tool depuis TOOL_SPECS (une seule déclaration)."""
    spec = TOOL_SPECS.get(task)
    if spec is None:
        return dict(args)

    # Alias d'abord : l'appelant parle en noms « payload », le tool en noms finaux
    renamed = dict(args)
    for src, dst in (spec.get("alias") or {}).items():
        if src in renamed and dst not in renamed:
            renamed[dst] = renamed.pop(src)

    out: dict[str, Any] = {}
    for key in spec.get("req", ()):
        out[key] = renamed.get(key)
    for key in spec.get("opt", ()):
        out[key] = renamed.get(key) if key in renamed and renamed[key] is not None else None
    for key in spec.get("int", ()):
        lo, hi = _INT_BOUNDS.get((task, key), (None, None))
        out[key] = _clamp_int(renamed.get(key), lo, hi)
        if out[key] is None and (task, key) in _INT_DEFAULTS:
            out[key] = _INT_DEFAULTS[(task, key)]
    for key in spec.get("bool", ()):
        out[key] = bool(renamed.get(key))

    return _post_fix(task, out, renamed)


_INT_BOUNDS: dict[tuple[str, str], tuple[int | None, int | None]] = {
    ("agenda_list", "days"): (1, 30),
    ("agenda_create", "minutes"): (5, None),
    ("read_local_file", "max_chars"): (1, 50000),
    ("list_files", "limit"): (1, 200),
    ("drive_list", "max_results"): (None, None),
}

_INT_DEFAULTS: dict[tuple[str, str], int] = {
    ("agenda_list", "days"): 1,
    ("agenda_create", "minutes"): 60,
    ("list_files", "limit"): 50,
}


def _post_fix(task: str, out: dict[str, Any], renamed: dict[str, Any]) -> dict[str, Any]:
    """Ajustements fins que la spec seule ne peut pas exprimer."""
    if task == "assert_rule":
        out["exception"] = out.get("exception") or ""
    elif task == "quant_query":
        out["superset"] = out.get("superset") or ""
    elif task == "create_file":
        out["content"] = out.get("content") or ""
    elif task == "read_local_file":
        out["max_chars"] = out.get("max_chars") or None
    elif task == "mail_send":
        out["body"] = out.get("body") or ""
    elif task == "sheets_read":
        out["range_name"] = out.get("range_name") or "A1:Z100"
    elif task == "sheets_append":
        out["range_name"] = out.get("range_name") or "A1"
    elif task == "list_files":
        out.setdefault("path", ".")
    elif task == "mcp_call":
        arguments = renamed.get("arguments")
        out["arguments"] = arguments if isinstance(arguments, dict) else {}
    return out
