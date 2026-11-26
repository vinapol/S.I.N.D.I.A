"""Apprentissage code — poids sur element ∈ {outil, module, projet, pattern}.

Miroir de mail_learn : extraire les symboles saillants d'une tâche code,
renforcer au succès (apply / tests OK), baisser à l'échec (tests KO / discard).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from core.relations_store import bump_instance, get_instance_poids, norm_symbol

# Désactivé : un petit LLM code à la demande remplace l'apprentissage graphe/challenges.
CODE_LEARN_ACTIVE = os.getenv("CODE_LEARN_ACTIVE", "0").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
    "",
)

CODE_SETS = frozenset({"outil", "module", "projet", "pattern"})

DELTA_SUCCESS = 0.15
DELTA_ERROR = -0.25
DELTA_CORRECTION = 0.15  # bump sur le bon ensemble après échec→retry OK
MAX_SYMBOLS = 10

_EXT_TOOL = {
    "py": "python",
    "pyi": "python",
    "ts": "typescript",
    "tsx": "typescript",
    "js": "javascript",
    "jsx": "javascript",
    "rs": "rust",
    "go": "go",
    "java": "java",
    "cpp": "cpp",
    "c": "c",
    "css": "css",
    "html": "html",
    "sql": "sql",
    "sh": "shell",
    "md": "markdown",
}

_STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "this",
        "that",
        "def",
        "class",
        "return",
        "import",
        "from",
        "const",
        "let",
        "var",
        "function",
        "async",
        "await",
        "true",
        "false",
        "null",
        "none",
        "self",
        "cls",
        "args",
        "kwargs",
        "type",
        "str",
        "int",
        "list",
        "dict",
        "any",
        "void",
        "export",
        "default",
        "src",
        "app",
        "lib",
        "test",
        "tests",
        "file",
        "path",
        "code",
        "patch",
        "edit",
        "ajoute",
        "ajoutee",
        "modifie",
        "creer",
        "crée",
        "fichier",
        "fonction",
        "please",
        "todo",
        # FR faibles
        "pour",
        "avec",
        "dans",
        "une",
        "des",
        "les",
        "sur",
        "par",
        "pas",
        "oui",
        "non",
        "fait",
        "faire",
        "apres",
        "avant",
        "aussi",
        "encore",
        "donc",
        "mais",
        "comme",
        "quand",
        "sans",
        "tout",
        "tous",
        "etre",
        "avoir",
        "handler",  # trop générique seul
    }
)

_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


def is_noise_symbol(sym: str) -> bool:
    s = norm_symbol(sym or "")
    if not s or len(s) < 2:
        return True
    if s in _STOP or s in CODE_SETS:
        return True
    if s.isdigit():
        return True
    return False


def _tool_from_path(path: str | None) -> str:
    if not path or "." not in path:
        return ""
    ext = path.rsplit(".", 1)[-1].casefold()
    return _EXT_TOOL.get(ext, "")


def _module_from_path(path: str | None) -> str:
    if not path:
        return ""
    stem = Path(path).stem
    return norm_symbol(stem) if stem else ""


def extract_important(
    *,
    message: str = "",
    path: str | None = None,
    project_name: str | None = None,
    limit: int = MAX_SYMBOLS,
) -> list[dict[str, str]]:
    """Symboles saillants avec ensemble cible.

    Retourne ``[{symbol, set_name}, ...]`` (domaine > outil > module > patterns).
    """
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def push(sym: str, ens: str) -> None:
        s = norm_symbol(sym or "")
        ens_n = norm_symbol(ens or "")
        if not s or ens_n not in CODE_SETS or is_noise_symbol(s):
            return
        key = (s, ens_n)
        if key in seen:
            return
        seen.add(key)
        out.append({"symbol": s, "set_name": ens_n})

    if project_name:
        push(project_name, "projet")
    tool = _tool_from_path(path)
    if tool:
        push(tool, "outil")
    mod = _module_from_path(path)
    if mod:
        push(mod, "module")

    for m in _WORD_RE.finditer(message or ""):
        if len(out) >= limit:
            break
        tok = m.group(0)
        # CamelCase / snake → pattern
        push(tok, "pattern")

    return out[:limit]


def symbols_only(items: list[dict[str, str]]) -> list[str]:
    return [i["symbol"] for i in items]


def score_from_weights(
    user_id: str, items: list[dict[str, str]]
) -> dict[str, Any]:
    """Somme des poids connus → lignes prior + score confiance stack."""
    total = 0.0
    reasons: list[str] = []
    details: list[dict[str, Any]] = []
    by_set: dict[str, float] = {s: 0.0 for s in CODE_SETS}

    for it in items:
        sym, ens = it.get("symbol") or "", it.get("set_name") or ""
        if not sym or ens not in CODE_SETS:
            continue
        p = get_instance_poids(user_id, sym, ens)
        if p is None:
            continue
        total += float(p)
        by_set[ens] = by_set.get(ens, 0.0) + float(p)
        details.append({"element": sym, "set_name": ens, "poids": p})
        reasons.append(f"poids: {sym}∈{ens} ×{p:.2f}")

    return {
        "total": round(total, 3),
        "by_set": by_set,
        "reasons": reasons[:10],
        "details": details,
        "lines": [f"- {r}" for r in reasons[:6]],
    }


def learn_from_success(
    user_id: str,
    items: list[dict[str, str]],
) -> dict[str, Any]:
    bumps = []
    errors = []
    for it in items:
        sym, ens = it.get("symbol") or "", it.get("set_name") or ""
        if ens not in CODE_SETS or is_noise_symbol(sym):
            continue
        r = bump_instance(user_id, sym, ens, DELTA_SUCCESS)
        if r.get("ok"):
            bumps.append(r)
        else:
            errors.append(r.get("error") or "bump failed")
    return {"ok": bool(bumps) or not items, "bumps": bumps, "errors": errors[:5]}


def learn_from_failure(
    user_id: str,
    items: list[dict[str, str]],
) -> dict[str, Any]:
    """Échec tests / discard : baisse les poids des symboles proposés."""
    bumps = []
    for it in items:
        sym, ens = it.get("symbol") or "", it.get("set_name") or ""
        if ens not in CODE_SETS or is_noise_symbol(sym):
            continue
        r = bump_instance(user_id, sym, ens, DELTA_ERROR)
        if r.get("ok"):
            bumps.append(r)
    return {"ok": True, "bumps": bumps}


def learn_from_context(
    user_id: str,
    *,
    ok: bool,
    message: str = "",
    path: str | None = None,
    project_name: str | None = None,
) -> dict[str, Any]:
    """Point d'entrée unique depuis les hooks session."""
    if not CODE_LEARN_ACTIVE:
        return {"ok": True, "skipped": True, "reason": "CODE_LEARN_ACTIVE=0"}
    items = extract_important(
        message=message, path=path, project_name=project_name
    )
    if ok:
        return {**learn_from_success(user_id, items), "items": items}
    return {**learn_from_failure(user_id, items), "items": items}
