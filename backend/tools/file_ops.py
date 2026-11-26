"""Tools fichiers — lecture, création, listage sur le disque.

Périmètre : tout le disque accessible à l'utilisateur Linux qui lance le
backend (choix explicite). Garde-fous minimaux : /proc, /sys, /dev refusés
(pseudo-filesystems), taille de contenu bornée, refus d'écraser un dossier.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

_FORBIDDEN_ROOTS = ("/proc", "/sys", "/dev")

_LIST_LIMIT_MAX = 200


def _max_write_chars() -> int:
    return int(os.getenv("FILE_TOOL_MAX_CHARS", "200000"))


def _max_read_chars() -> int:
    return int(os.getenv("FILE_READ_MAX_CHARS", "9000"))


def _active_code_root(user_id: str | None) -> Path | None:
    if not user_id:
        return None
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id)
        if not proj or (proj.get("kind") or "code") != "code":
            return None
        root = proj.get("root_path")
        if not root:
            return None
        p = Path(root)
        return p if p.is_dir() else None
    except Exception:
        return None


def _resolve(path: str, user_id: str | None = None) -> Path:
    """Chemin absolu. Relatif → racine projet code actif, sinon cwd."""
    p = (path or "").strip()
    exp = Path(p).expanduser()
    if exp.is_absolute():
        return Path(os.path.normpath(str(exp)))
    root = _active_code_root(user_id)
    if root is not None:
        return Path(os.path.normpath(str(root / exp)))
    return Path(os.path.normpath(str(Path.cwd() / exp)))


def _guard(path: Path) -> str | None:
    s = str(path)
    if any(s == r or s.startswith(r + "/") for r in _FORBIDDEN_ROOTS):
        return f"chemin interdit : {path}"
    return None


def create_file(
    user_id: str,
    path: str,
    content: str,
    append: bool = False,
) -> dict[str, Any]:
    """Écrit `content` dans `path` (crée les dossiers parents).

    Chemins relatifs : sous le projet code actif si présent.
    """
    p = _resolve(path, user_id=user_id)
    err = _guard(p)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if p.is_dir():
        return {"ok": False, "error": "cible existante = dossier", "path": str(p)}
    content = str(content or "")
    if content:
        content = content.rstrip("\n") + "\n"
    truncated = False
    if len(content) > _max_write_chars():
        content = content[:_max_write_chars()]
        truncated = True
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with open(p, mode, encoding="utf-8") as f:
            f.write(content)
    except OSError as e:
        return {"ok": False, "error": f"écriture échouée : {e}", "path": str(p)}
    return {
        "ok": True,
        "user_id": user_id,
        "path": str(p),
        "bytes": p.stat().st_size if p.exists() else len(content),
        "append": bool(append),
        "truncated": truncated,
        "project_root": str(_active_code_root(user_id) or "") or None,
    }


def read_local_file(
    user_id: str,
    path: str,
    max_chars: int = 0,
) -> dict[str, Any]:
    """Fichier texte → { ok, path, name, chars, data: [{path, name, text}] }."""
    p = _resolve(path, user_id=user_id)
    err = _guard(p)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if not p.exists():
        return {"ok": False, "error": "fichier introuvable", "path": str(p)}
    if p.is_dir():
        return {"ok": False, "error": "cible = dossier (utilise list_files)", "path": str(p)}
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"ok": False, "error": f"lecture échouée : {e}", "path": str(p)}
    cap = max_chars or _max_read_chars()
    text = raw[:cap]
    if len(text) < 1:
        return {"ok": False, "error": "fichier vide", "path": str(p)}
    return {
        "ok": True,
        "user_id": user_id,
        "path": str(p),
        "chars": len(text),
        "data": [{"path": str(p), "name": p.name, "text": text}],
    }


def list_files(
    user_id: str,
    path: str = ".",
    limit: int = 50,
) -> dict[str, Any]:
    """Liste le contenu d'un dossier → data = [{name, path, kind, size, mtime}]."""
    p = _resolve(path, user_id=user_id)
    err = _guard(p)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if not p.exists():
        return {"ok": False, "error": "dossier introuvable", "path": str(p)}
    if not p.is_dir():
        return {"ok": False, "error": "cible = fichier (utilise read_local_file)", "path": str(p)}
    try:
        lim = max(1, min(int(limit or 50), _LIST_LIMIT_MAX))
        entries = []
        for child in p.iterdir():
            st = child.stat()
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "kind": "dir" if child.is_dir() else "file",
                    "size": st.st_size,
                    "mtime": time.strftime(
                        "%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)
                    ),
                }
            )
    except OSError as e:
        return {"ok": False, "error": f"listage échoué : {e}", "path": str(p)}
    entries.sort(key=lambda r: r["name"])
    entries = entries[:lim]
    return {
        "ok": True,
        "user_id": user_id,
        "path": str(p),
        "count": len(entries),
        "data": entries,
    }


_TREE_SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
    ".next",
    ".turbo",
    "target",
    ".idea",
    ".cursor",
}

_TREE_SKIP_EXT = {
    ".wav",
    ".mp3",
    ".ogg",
    ".flac",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".pyc",
    ".so",
    ".o",
    ".exe",
    ".bin",
    ".blend",
    ".blend1",
    ".fbx",
    ".glb",
    ".gltf",
    ".stl",
    ".obj",
    ".mtl",
    ".dae",
    ".3ds",
}


def list_project_tree(
    user_id: str,
    path: str | None = None,
    max_entries: int = 400,
    max_depth: int = 6,
) -> dict[str, Any]:
    """Arborescence relative pour l'éditeur Code (projet actif ou path)."""
    if path:
        root = _resolve(path, user_id=user_id)
    else:
        root = _active_code_root(user_id)
        if root is None:
            return {
                "ok": False,
                "error": "aucun projet code actif — définis un root_path",
                "data": [],
            }
    err = _guard(root)
    if err:
        return {"ok": False, "error": err, "path": str(root), "data": []}
    if not root.is_dir():
        return {"ok": False, "error": "racine invalide", "path": str(root), "data": []}

    cap = max(1, min(int(max_entries or 400), 2000))
    depth_cap = max(1, min(int(max_depth or 6), 12))
    entries: list[dict[str, Any]] = []

    def walk(cur: Path, depth: int, rel: str) -> None:
        if len(entries) >= cap or depth > depth_cap:
            return
        try:
            children = sorted(cur.iterdir(), key=lambda c: (not c.is_dir(), c.name.casefold()))
        except OSError:
            return
        for child in children:
            if len(entries) >= cap:
                return
            name = child.name
            if name in _TREE_SKIP or name.startswith(".git"):
                continue
            if child.is_file() and child.suffix.casefold() in _TREE_SKIP_EXT:
                continue
            child_rel = f"{rel}/{name}" if rel else name
            kind = "dir" if child.is_dir() else "file"
            entries.append(
                {
                    "name": name,
                    "path": str(child),
                    "rel": child_rel,
                    "kind": kind,
                    "depth": depth,
                }
            )
            if kind == "dir":
                walk(child, depth + 1, child_rel)

    walk(root, 0, "")
    return {
        "ok": True,
        "user_id": user_id,
        "root": str(root),
        "count": len(entries),
        "truncated": len(entries) >= cap,
        "data": entries,
    }
