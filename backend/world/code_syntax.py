"""Alphabet syntaxique borné — tags de constructions, pas d'AST utilisateur.

Seed : symbole ∈ syntaxe / syntaxe_python / syntaxe_typescript.
Extract : kinds présents dans un bloc de code (catalogue uniquement).
"""

from __future__ import annotations

import ast
import re
from typing import Any

from core.relations_store import add_instance, norm_symbol

# --- Catalogue figé ---------------------------------------------------------

SYNTAX_CORE = frozenset(
    {
        "def_fn",
        "async_def",
        "class_def",
        "assign",
        "ann_assign",
        "for_loop",
        "while_loop",
        "if_branch",
        "try_except",
        "with_ctx",
        "list_comp",
        "dict_comp",
        "lambda",
        "call",
        "return",
        "import",
        "await",
        "yield",
        "raise",
        "pass_stmt",
        "break_stmt",
        "continue_stmt",
    }
)

SYNTAX_BUILTINS = frozenset(
    {
        "print",
        "len",
        "range",
        "enumerate",
        "map",
        "filter",
        "open",
        "sorted",
        "sum",
        "min",
        "max",
        "zip",
        "isinstance",
        "hasattr",
        "getattr",
        "setattr",
    }
)

SYNTAX_ALL = SYNTAX_CORE | SYNTAX_BUILTINS

_TS_HEURISTICS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\basync\s+function\b"), "async_def"),
    (re.compile(r"\bfunction\b"), "def_fn"),
    (re.compile(r"\bclass\b"), "class_def"),
    (re.compile(r"\bfor\s*\("), "for_loop"),
    (re.compile(r"\bwhile\s*\("), "while_loop"),
    (re.compile(r"\bif\s*\("), "if_branch"),
    (re.compile(r"\btry\s*\{"), "try_except"),
    (re.compile(r"\bawait\b"), "await"),
    (re.compile(r"\breturn\b"), "return"),
    (re.compile(r"\bimport\b"), "import"),
    (re.compile(r"=>"), "lambda"),
    (re.compile(r"\bconsole\.log\b"), "print"),
]

_AST_MAP: dict[type, str] = {
    ast.FunctionDef: "def_fn",
    ast.AsyncFunctionDef: "async_def",
    ast.ClassDef: "class_def",
    ast.Assign: "assign",
    ast.AnnAssign: "ann_assign",
    ast.AugAssign: "assign",
    ast.For: "for_loop",
    ast.AsyncFor: "for_loop",
    ast.While: "while_loop",
    ast.If: "if_branch",
    ast.Try: "try_except",
    ast.With: "with_ctx",
    ast.AsyncWith: "with_ctx",
    ast.ListComp: "list_comp",
    ast.DictComp: "dict_comp",
    ast.SetComp: "list_comp",
    ast.GeneratorExp: "list_comp",
    ast.Lambda: "lambda",
    ast.Call: "call",
    ast.Return: "return",
    ast.Import: "import",
    ast.ImportFrom: "import",
    ast.Await: "await",
    ast.Yield: "yield",
    ast.YieldFrom: "yield",
    ast.Raise: "raise",
    ast.Pass: "pass_stmt",
    ast.Break: "break_stmt",
    ast.Continue: "continue_stmt",
}


def extract_tags(code: str, *, langage: str = "python", limit: int = 16) -> list[str]:
    """Tags du catalogue présents dans ``code`` (ordre stable, dédupliqués)."""
    lang = (langage or "python").casefold()
    if lang in ("ts", "tsx", "javascript", "js", "react", "typescript"):
        return _extract_ts(code, limit=limit)
    return _extract_python(code, limit=limit)


def _extract_python(code: str, *, limit: int) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def push(tag: str) -> None:
        t = norm_symbol(tag)
        if t not in SYNTAX_ALL or t in seen:
            return
        seen.add(t)
        found.append(t)

    try:
        tree = ast.parse(code or "")
    except SyntaxError:
        # fallback lexical minimal
        low = (code or "").casefold()
        for tok in (
            "def ",
            "async def",
            "class ",
            "for ",
            "while ",
            "if ",
            "try:",
            "with ",
            "return ",
            "import ",
            "await ",
            "lambda ",
            "yield ",
        ):
            if tok.strip().rstrip(":") in low or tok in low:
                mapping = {
                    "def ": "def_fn",
                    "async def": "async_def",
                    "class ": "class_def",
                    "for ": "for_loop",
                    "while ": "while_loop",
                    "if ": "if_branch",
                    "try:": "try_except",
                    "with ": "with_ctx",
                    "return ": "return",
                    "import ": "import",
                    "await ": "await",
                    "lambda ": "lambda",
                    "yield ": "yield",
                }
                push(mapping.get(tok, tok.strip()))
        for b in SYNTAX_BUILTINS:
            if re.search(rf"\b{re.escape(b)}\s*\(", code or ""):
                push(b)
        return found[:limit]

    for node in ast.walk(tree):
        tag = _AST_MAP.get(type(node))
        if tag:
            push(tag)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in SYNTAX_BUILTINS:
                push(node.func.id)
        if len(found) >= limit:
            break
    return found[:limit]


def _extract_ts(code: str, *, limit: int) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    src = code or ""

    def push(tag: str) -> None:
        t = norm_symbol(tag)
        if t not in SYNTAX_ALL or t in seen:
            return
        seen.add(t)
        found.append(t)

    for pat, tag in _TS_HEURISTICS:
        if pat.search(src):
            push(tag)
    for b in SYNTAX_BUILTINS:
        if re.search(rf"\b{re.escape(b)}\s*\(", src):
            push(b)
    # call générique
    if re.search(r"\w+\s*\(", src):
        push("call")
    return found[:limit]


def seed_syntax_alphabet(user_id: str, *, langages: tuple[str, ...] = ("python",)) -> dict[str, Any]:
    """Insère chaque symbole du catalogue ∈ syntaxe (+ syntaxe_<lang>)."""
    created = 0
    errors: list[str] = []
    for sym in sorted(SYNTAX_ALL):
        r = add_instance(user_id, sym, "syntaxe")
        if r.get("ok"):
            created += 1
        elif r.get("error"):
            errors.append(str(r["error"]))
        for lang in langages:
            ens = f"syntaxe_{norm_symbol(lang)}"
            add_instance(user_id, sym, ens)
    return {
        "ok": True,
        "symbols": len(SYNTAX_ALL),
        "touched": created,
        "errors": errors[:5],
    }


def dominant_pair(tags: list[str]) -> tuple[str, str] | None:
    """Deux premiers tags distincts pour former A ∪ B."""
    uniq = [t for t in tags if t in SYNTAX_ALL]
    if len(uniq) < 2:
        return None
    return uniq[0], uniq[1]
