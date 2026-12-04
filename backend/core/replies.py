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
    ("read_page", "max_chars"): (500, 20000),
    ("read_pdf_invoice", "max_chars"): (1, 50000),
    ("ocr_pdf", "max_chars"): (1, 50000),
    ("pdf_adobe", "max_chars"): (1, 50000),
    ("github_rest", "max_results"): (1, 50),
    ("github_rest", "issue_number"): (1, None),
    ("list_files", "limit"): (1, 200),
    ("drive_list", "max_results"): (None, None),
    ("research_and_document", "max_sources"): (1, 10),
    ("research_and_document", "max_results"): (1, 10),
    ("research_and_document", "max_chars"): (500, 20000),
}

_INT_DEFAULTS: dict[tuple[str, str], int] = {
    ("agenda_list", "days"): 1,
    ("agenda_create", "minutes"): 60,
    ("list_files", "limit"): 50,
    ("list_day_opportunities", "limit"): 20,
    ("generate_invoice_pdf", "due_days"): 30,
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
    elif task == "read_pdf_invoice":
        out["max_chars"] = out.get("max_chars") or None
        if not out.get("path") and out.get("query"):
            # query souvent = chemin .pdf (schéma tool_request)
            q = str(out["query"]).strip()
            if q.lower().endswith(".pdf") or "/" in q or q.startswith("~"):
                out["path"] = q
    elif task in {"ocr_pdf", "pdf_adobe"}:
        out["max_chars"] = out.get("max_chars") or None
        if not out.get("path") and out.get("query"):
            q = str(out["query"]).strip()
            if q.lower().endswith(".pdf") or "/" in q or q.startswith("~"):
                out["path"] = q
    elif task in {"whisper_speech", "speech_text"}:
        if not out.get("path") and out.get("query"):
            q = str(out["query"]).strip()
            if "/" in q or q.startswith("~") or "." in q.split()[-1]:
                out["path"] = q
    elif task == "github_rest":
        out["action"] = out.get("action") or "list_issues"
        out["state"] = out.get("state") or "open"
        out["max_results"] = out.get("max_results") or 10
        if not out.get("repo") and out.get("query"):
            q = str(out["query"]).strip().split()[0]
            if "/" in q and not q.startswith("http"):
                out["repo"] = q
    elif task == "weather_free":
        if not out.get("city") and out.get("query"):
            out["city"] = out["query"]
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
    elif task == "create_structured_document":
        out["formats"] = out.get("formats") or "md"
        # Ne pas forcer False si l'appelant omet les bools : déjà bool()'és.
        if not out.get("xml") and not out.get("content"):
            # laisser le tool renvoyer l'erreur explicite
            pass
    elif task == "research_and_document":
        out["formats"] = out.get("formats") or "md"
        out["doc_type"] = out.get("doc_type") or "research-notes"
        if not out.get("query") and out.get("content"):
            out["query"] = out["content"]
        if not out.get("query") and out.get("text"):
            out["query"] = out["text"]
        # read_pages : bool | int | None — défaut True (= env READ_PAGES)
        if "read_pages" not in renamed or renamed.get("read_pages") is None:
            out["read_pages"] = True
        else:
            raw_rp = renamed["read_pages"]
            if isinstance(raw_rp, bool) or isinstance(raw_rp, int):
                out["read_pages"] = raw_rp
            else:
                s = str(raw_rp).strip().lower()
                if s.isdigit():
                    out["read_pages"] = int(s)
                elif s in {"0", "false", "no", "off", "non"}:
                    out["read_pages"] = False
                else:
                    out["read_pages"] = True
    return out
