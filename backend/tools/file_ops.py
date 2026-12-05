"""Tools fichiers — lecture, création, listage.

Périmètre : racines allowlistées seulement (projet code actif,
``SINDIA_WORKSPACES`` ou ``SINDIA_DATA_DIR/workspaces``, et
``SINDIA_FILE_ROOTS``). ``Path.resolve`` puis contrôle d'inclusion ;
un lien qui sort de la racine est refusé. Les secrets (``.env*``,
``auth_secret``, ``*token*``, ``~/.ssh``, ``~/.config``) sont refusés
même à l'intérieur d'une racine. ``backend/data`` hors workspaces aussi.
"""

from __future__ import annotations

import errno
import os
import stat
import time
from pathlib import Path
from typing import Any

_BACKEND = Path(__file__).resolve().parent.parent
_LIST_LIMIT_MAX = 200

_SECRET_DIR_NAMES = {".ssh", ".config", ".gnupg", ".aws", ".kube", ".docker"}
_SECRET_FILENAMES = {
    "auth_secret",
    "auth_secret.txt",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "authorized_keys",
    "known_hosts",
}
_SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
_BROAD_ROOTS = {
    Path("/"),
    Path("/home"),
    Path("/Users"),
    Path("/tmp"),
    Path("/var"),
    Path("/var/tmp"),
    Path("/dev"),
    Path("/etc"),
    Path("/usr"),
    Path("/root"),
    Path("/proc"),
    Path("/sys"),
}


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


def _resolved(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError:
        return Path(os.path.normpath(str(path)))


def _too_broad(path: Path) -> bool:
    resolved = _resolved(path)
    if resolved in _BROAD_ROOTS:
        return True
    try:
        home = Path.home().resolve(strict=False)
    except OSError:
        return True
    if resolved == home:
        return True
    broad_home = {
        home / "Documents",
        home / "Desktop",
        home / "Téléchargements",
        home / "Downloads",
    }
    return resolved in broad_home


def _workspace_root() -> Path:
    raw = (os.getenv("SINDIA_WORKSPACES") or "").strip()
    if raw:
        return Path(raw).expanduser()
    data = (os.getenv("SINDIA_DATA_DIR") or "").strip()
    if data:
        return Path(data).expanduser() / "workspaces"
    return _BACKEND / "data" / "workspaces"


def _extra_roots() -> list[Path]:
    raw = os.getenv("SINDIA_FILE_ROOTS") or ""
    roots: list[Path] = []
    for part in raw.split(os.pathsep):
        part = part.strip()
        if part:
            roots.append(Path(part).expanduser())
    return roots


def _allowed_roots(user_id: str | None) -> list[Path]:
    roots: list[Path] = []
    active = _active_code_root(user_id)
    if active is not None and not _too_broad(active):
        roots.append(active)
    workspace = _workspace_root()
    if not _too_broad(workspace):
        roots.append(workspace)
    for extra in _extra_roots():
        if not _too_broad(extra):
            roots.append(extra)
    return roots


def _resolve(path: str, user_id: str | None = None) -> Path:
    """Chemin absolu. Relatif → projet code actif, sinon workspace."""
    exp = Path((path or "").strip()).expanduser()
    if exp.is_absolute():
        return Path(os.path.normpath(str(exp)))
    base = _active_code_root(user_id)
    if base is None or _too_broad(base):
        base = _workspace_root()
    return Path(os.path.normpath(str(base / exp)))


def _contains(root: Path, path: Path) -> bool:
    root_r = _resolved(root)
    path_r = _resolved(path)
    return path_r == root_r or path_r.is_relative_to(root_r)


def _sensitive_reason(path: Path) -> str | None:
    for part in path.parts:
        if part in _SECRET_DIR_NAMES or part.startswith(".env"):
            return f"chemin sensible refusé : {part}"
    name = path.name
    lower = name.casefold()
    if lower in {"mcp_servers.json", "mcp_catalog.json"}:
        return "configuration MCP refusée"
    if lower in _SECRET_FILENAMES or "token" in lower:
        return "fichier sensible refusé"
    if path.suffix.casefold() in _SECRET_SUFFIXES:
        return "fichier sensible refusé"
    return None


def _under_protected_data(path: Path) -> bool:
    """``backend/data`` sauf le workspace : secrets, jetons, état interne."""
    data = _resolved(_BACKEND / "data")
    resolved = _resolved(path)
    if resolved != data and not resolved.is_relative_to(data):
        return False
    workspace = _resolved(_workspace_root())
    if resolved == workspace or resolved.is_relative_to(workspace):
        return False
    return True


def _guard(
    path: Path,
    user_id: str | None = None,
    roots: list[Path] | None = None,
) -> str | None:
    if roots is None:
        roots = _allowed_roots(user_id)
    for candidate in (path, _resolved(path)):
        reason = _sensitive_reason(candidate)
        if reason:
            return reason
        if _under_protected_data(candidate):
            return "chemin protégé (données internes)"
    if not any(_contains(root, path) for root in roots):
        return f"chemin hors périmètre autorisé : {path}"
    return None


def _open_checked(
    path: Path,
    flags: int,
    user_id: str | None,
    roots: list[Path] | None = None,
) -> tuple[str | None, int | None]:
    err = _guard(path, user_id, roots)
    if err:
        return err, None
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW, 0o644)
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return "fichier introuvable", None
        if exc.errno == errno.ELOOP:
            return "lien symbolique refusé", None
        return f"accès refusé : {exc}", None
    try:
        real = Path(os.path.realpath(f"/proc/self/fd/{fd}"))
        st = os.fstat(fd)
    except OSError as exc:
        os.close(fd)
        return f"accès refusé : {exc}", None
    if stat.S_ISDIR(st.st_mode):
        os.close(fd)
        return "cible = dossier", None
    real_err = _guard(real, user_id, roots)
    if real_err:
        os.close(fd)
        return real_err, None
    return None, fd


def create_file(
    user_id: str,
    path: str,
    content: str,
    append: bool = False,
) -> dict[str, Any]:
    """Écrit `content` dans `path` (crée les dossiers parents).

    Chemins relatifs : sous le projet code actif, sinon sous le workspace.
    """
    roots = _allowed_roots(user_id)
    p = _resolve(path, user_id=user_id)
    err = _guard(p, user_id, roots)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if p.is_dir():
        return {"ok": False, "error": "cible existante = dossier", "path": str(p)}
    parent_err = _guard(p.parent, user_id, roots)
    if parent_err:
        return {"ok": False, "error": parent_err, "path": str(p)}
    content = str(content or "")
    if content:
        content = content.rstrip("\n") + "\n"
    truncated = False
    if len(content) > _max_write_chars():
        content = content[:_max_write_chars()]
        truncated = True
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": f"écriture échouée : {e}", "path": str(p)}
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
    err, fd = _open_checked(p, flags, user_id, roots)
    if err or fd is None:
        return {"ok": False, "error": err or "écriture refusée", "path": str(p)}
    try:
        with os.fdopen(fd, "a" if append else "w", encoding="utf-8") as f:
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
    roots = _allowed_roots(user_id)
    p = _resolve(path, user_id=user_id)
    err = _guard(p, user_id, roots)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if p.is_symlink():
        return {"ok": False, "error": "lien symbolique refusé", "path": str(p)}
    if not p.exists():
        return {"ok": False, "error": "fichier introuvable", "path": str(p)}
    if p.is_dir():
        return {"ok": False, "error": "cible = dossier (utilise list_files)", "path": str(p)}
    err, fd = _open_checked(p, os.O_RDONLY, user_id, roots)
    if err or fd is None:
        return {"ok": False, "error": err or "lecture refusée", "path": str(p)}
    try:
        with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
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
    roots = _allowed_roots(user_id)
    p = _resolve(path, user_id=user_id)
    err = _guard(p, user_id, roots)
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
            if child.is_symlink() or _guard(child, user_id, roots):
                continue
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
    roots = _allowed_roots(user_id)
    err = _guard(root, user_id, roots)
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
            if child.is_symlink() or _guard(child, user_id, roots):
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
