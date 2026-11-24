"""Extracteur déterministe de connaissances de code (Niveau 1).

Extrait sans hallucination :
- Relations structurelles (héritage ⊆, imports, appartenances de méthodes).
- Faits documentaires sourcés (docstrings, signatures, rôles de modules).
Supporte Python (AST complet), TypeScript/JavaScript (regex syntaxiques)
et Markdown/docs (phrases déclaratives).
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

from memory.external_sources import split_sentences

_EXTENDS_RE = re.compile(r"(?:class|interface)\s+([A-Za-z0-9_$]+)\s+extends\s+([A-Za-z0-9_$.]+)", re.MULTILINE)
_TS_IMPORT_RE = re.compile(r"import\s+(?:.+?\s+from\s+)?['\"]([^'\"]+)['\"]", re.MULTILINE)
_JSDOC_RE = re.compile(r"/\*\*([\s\S]*?)\*/")


def _clean_docstring(doc: str | None) -> list[str]:
    """Nettoie un docstring et en extrait les phrases utiles."""
    if not doc:
        return []
    # Remplacer les retours lignes internes par des espaces
    lines = [line.strip().lstrip("*•- \t") for line in doc.strip().splitlines()]
    clean = " ".join([line for line in lines if line])
    return split_sentences(clean)


def extract_python_code(content: str, module_name: str, rel_path: str) -> dict:
    candidates: list[dict] = []
    facts: list[str] = []

    try:
        tree = ast.parse(content)
    except SyntaxError as e:
        return {
            "ok": False,
            "error": f"Erreur de syntaxe Python: {e}",
            "file_path": rel_path,
            "candidates": [],
            "facts": [],
        }

    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        for phrase in _clean_docstring(mod_doc):
            facts.append(f"[{module_name}] {phrase}")

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            cls_name = node.name
            # Héritage -> relation subset
            for base in node.bases:
                base_name = None
                if isinstance(base, ast.Name):
                    base_name = base.id
                elif isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
                    base_name = f"{base.value.id}.{base.attr}"
                if base_name and base_name not in ("object",):
                    candidates.append({
                        "kind": "subset",
                        "gauche": cls_name,
                        "rel": "",
                        "droite": base_name,
                    })
                    facts.append(f"La classe {cls_name} hérite de {base_name}.")

            # Docstring de classe
            cls_doc = ast.get_docstring(node)
            if cls_doc:
                for phrase in _clean_docstring(cls_doc):
                    facts.append(f"[{cls_name}] {phrase}")

            # Méthodes
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_name = item.name
                    if not m_name.startswith("__") or m_name == "__init__":
                        candidates.append({
                            "kind": "pair",
                            "gauche": cls_name,
                            "rel": "définit_méthode",
                            "droite": m_name,
                        })

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_name = node.name
            if not fn_name.startswith("_"):
                candidates.append({
                    "kind": "pair",
                    "gauche": module_name,
                    "rel": "définit_fonction",
                    "droite": fn_name,
                })
                fn_doc = ast.get_docstring(node)
                if fn_doc:
                    for phrase in _clean_docstring(fn_doc):
                        facts.append(f"[{fn_name}] {phrase}")

        elif isinstance(node, ast.Import):
            for n in node.names:
                pkg = n.name.split(".")[0]
                if pkg and pkg != module_name:
                    candidates.append({
                        "kind": "pair",
                        "gauche": module_name,
                        "rel": "importe",
                        "droite": pkg,
                    })

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                pkg = node.module.split(".")[0]
                if pkg and pkg != module_name:
                    candidates.append({
                        "kind": "pair",
                        "gauche": module_name,
                        "rel": "importe",
                        "droite": pkg,
                    })

    # Dédoublonnage des candidates
    uniques_cands = []
    seen = set()
    for c in candidates:
        key = (c["kind"], c["gauche"].lower(), c["rel"].lower(), c["droite"].lower())
        if key not in seen:
            seen.add(key)
            uniques_cands.append(c)

    return {
        "ok": True,
        "language": "python",
        "file_path": rel_path,
        "module_name": module_name,
        "candidates": uniques_cands,
        "facts": facts,
        "tags": ["code", "python", module_name],
    }


def extract_typescript_code(content: str, module_name: str, rel_path: str) -> dict:
    candidates: list[dict] = []
    facts: list[str] = []

    # Héritage de classes et interfaces (extends)
    for m in _EXTENDS_RE.finditer(content):
        child = m.group(1).strip()
        parent = m.group(2).strip()
        if child and parent:
            candidates.append({
                "kind": "subset",
                "gauche": child,
                "rel": "",
                "droite": parent,
            })
            facts.append(f"{child} étend {parent}.")

    # Imports
    for m in _TS_IMPORT_RE.finditer(content):
        src = m.group(1).strip()
        pkg = src.split("/")[-1].replace(".js", "").replace(".ts", "")
        if pkg and not src.startswith("."):
            pkg = src.split("/")[0]  # npm package name
        if pkg and pkg != module_name:
            candidates.append({
                "kind": "pair",
                "gauche": module_name,
                "rel": "importe",
                "droite": pkg,
            })

    # Commentaires JSDoc
    for m in _JSDOC_RE.finditer(content):
        doc = m.group(1)
        for phrase in _clean_docstring(doc):
            facts.append(f"[{module_name}] {phrase}")

    uniques_cands = []
    seen = set()
    for c in candidates:
        key = (c["kind"], c["gauche"].lower(), c["rel"].lower(), c["droite"].lower())
        if key not in seen:
            seen.add(key)
            uniques_cands.append(c)

    return {
        "ok": True,
        "language": "typescript",
        "file_path": rel_path,
        "module_name": module_name,
        "candidates": uniques_cands,
        "facts": facts,
        "tags": ["code", "typescript", module_name],
    }


def extract_markdown_doc(content: str, module_name: str, rel_path: str) -> dict:
    phrases = split_sentences(content)
    facts = [p for p in phrases if len(p) > 15 and not p.startswith("#")]
    return {
        "ok": True,
        "language": "markdown",
        "file_path": rel_path,
        "module_name": module_name,
        "candidates": [],  # Les relations seront extraites lors de create_memory via signature
        "facts": facts,
        "tags": ["doc", "markdown", module_name],
    }


def extract_code_knowledge(file_path: str, content: str | None = None) -> dict:
    """Point d'entrée universel d'extraction de connaissances sur un fichier."""
    p = Path(file_path)
    module_name = p.stem
    rel_path = str(file_path)

    if content is None:
        try:
            content = p.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            return {"ok": False, "error": f"Lecture impossible: {e}", "file_path": rel_path}

    suffix = p.suffix.lower()
    if suffix in (".py",):
        return extract_python_code(content, module_name, rel_path)
    elif suffix in (".ts", ".tsx", ".js", ".jsx"):
        return extract_typescript_code(content, module_name, rel_path)
    elif suffix in (".md", ".txt", ".rst"):
        return extract_markdown_doc(content, module_name, rel_path)

    return {
        "ok": False,
        "error": f"Format non pris en charge ({suffix})",
        "file_path": rel_path,
    }
