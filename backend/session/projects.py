"""Registre multi-projets unifiés (kind=pro|code)."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_LOG = logging.getLogger("sindia.session.projects")


_SELECT_COLS = """
    id::text AS id, user_id, name, kind, description, root_path, stack, targets,
    test_cmd, lint_cmd, ignore_globs, active, remote_provider,
    remote_url, default_branch, clone_path, sensitive_data, created_at
"""

_SLUG_RE = re.compile(r"[^a-zA-Z0-9._\-]+")


_SCHEMA_READY = False


def _ensure(conn: Any) -> None:
    """DDL idempotent pour code_projects (ex-ensure_schema de code_challenges)."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS code_projects (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                root_path TEXT NOT NULL,
                stack TEXT NOT NULL DEFAULT 'fullstack'
                    CHECK (stack IN ('python', 'react', 'fullstack')),
                targets TEXT[] NOT NULL DEFAULT '{}',
                test_cmd TEXT,
                lint_cmd TEXT,
                ignore_globs TEXT[] NOT NULL DEFAULT '{}',
                active BOOLEAN NOT NULL DEFAULT FALSE,
                remote_provider TEXT
                    CHECK (remote_provider IS NULL OR remote_provider IN ('github', 'gitlab')),
                remote_url TEXT,
                default_branch TEXT NOT NULL DEFAULT 'main',
                clone_path TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_code_projects_user ON code_projects (user_id)"
        )
        conn.execute(
            "ALTER TABLE code_projects ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'code'"
        )
        conn.execute(
            "ALTER TABLE code_projects ADD COLUMN IF NOT EXISTS description TEXT"
        )
        conn.execute(
            "ALTER TABLE code_projects ALTER COLUMN root_path DROP NOT NULL"
        )
        conn.execute(
            "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS project_id UUID"
        )
        conn.execute(
            "ALTER TABLE code_projects "
            "ADD COLUMN IF NOT EXISTS sensitive_data BOOLEAN NOT NULL DEFAULT FALSE"
        )
        conn.commit()
        _SCHEMA_READY = True
    except Exception as exc:
        # I24 — ne plus avaler l'erreur DDL sans trace.
        _LOG.exception("DDL code_projects échoué : %s", type(exc).__name__)
        try:
            conn.rollback()
        except Exception:
            pass



def _slug(name: str) -> str:
    s = _SLUG_RE.sub("-", (name or "").strip()).strip("-._").casefold()
    return (s[:48] or "projet").strip("-") or "projet"


def _projects_home() -> Path:
    raw = (os.getenv("SINDIA_CODE_PROJECTS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return (Path.home() / "Documents" / "sindia-projects").resolve()


def _starter_for_stack(stack: str, name: str, description: str | None) -> tuple[str, str]:
    """(filename, content) du document initial du projet code."""
    desc = (description or "").strip() or "Document de démarrage du projet."
    title = name.strip() or "Projet"
    if stack == "python":
        return (
            "main.py",
            f'"""{title}\n\n{desc}\n"""\n\n\ndef main() -> None:\n    print("hello {title}")\n\n\nif __name__ == "__main__":\n    main()\n',
        )
    if stack == "react":
        return (
            "App.tsx",
            f"/** {title}\n * {desc}\n */\nexport default function App() {{\n  return <main>{title}</main>;\n}}\n",
        )
    return (
        "README.md",
        f"# {title}\n\n{desc}\n\nProjet code S.I.N.D.I.A. — édite ce document ou ajoute des fichiers ici.\n",
    )


def _is_too_broad_root(path: Path) -> bool:
    """Refuse HOME / Documents / Desktop comme racine projet (trop de bruit)."""
    try:
        home = Path.home().resolve()
        p = path.resolve()
    except OSError:
        return True
    if p == home:
        return True
    broad = {
        home / "Documents",
        home / "Desktop",
        home / "Téléchargements",
        home / "Downloads",
        Path("/home"),
        Path("/"),
    }
    return p in broad


def _resolve_code_root(name: str, root_path: str | None) -> Path:
    """Racine dédiée : jamais HOME/Documents à nu."""
    slug = _slug(name)
    home_projects = _projects_home() / slug
    raw = (root_path or "").strip()
    if not raw:
        root = home_projects
    else:
        # « Documents » seul → pas ~/Documents, mais sindia-projects/slug
        if raw.casefold() in {"documents", "document", "~/documents", "~/Documents"}:
            root = home_projects
        else:
            cand = Path(raw).expanduser()
            if not cand.is_absolute():
                # relatif ambigu (ex. Documents) → sandbox projet
                root = home_projects
            else:
                try:
                    root = cand.resolve()
                except (OSError, ValueError):
                    root = home_projects
                else:
                    from tools.file_ops import project_root_allowed

                    if _is_too_broad_root(root) or not project_root_allowed(root):
                        root = home_projects
                if root != home_projects and root.name != slug and (
                    root == Path.home() / "Documents" / "sindia-projects"
                    or root == _projects_home()
                ):
                    root = root / slug
    root.mkdir(parents=True, exist_ok=True)
    return root


def _bootstrap_code_workspace(
    *,
    user_id: str,
    name: str,
    description: str | None,
    stack: str,
    root_path: str | None,
) -> tuple[str, str, dict[str, Any] | None]:
    """Crée le dossier projet + document initial (+ entrée Documents).

    Returns (root, starter_relpath, document_payload_or_None).
    """
    root = _resolve_code_root(name, root_path)

    fname, body = _starter_for_stack(stack, name, description)
    starter = root / fname
    if not starter.exists():
        starter.write_text(body, encoding="utf-8")

    doc_meta: dict[str, Any] | None = None
    try:
        from memory.documents import save_document

        res = save_document(
            user_id=user_id,
            filename=fname,
            data=body.encode("utf-8"),
            mime_type="text/markdown" if fname.endswith(".md") else "text/plain",
            title=f"{name} — {fname}",
        )
        if res.get("ok"):
            doc_meta = res.get("data")
    except Exception:
        doc_meta = None

    return str(root), fname, doc_meta


def _row(r: Any) -> dict[str, Any]:
    if not isinstance(r, dict):
        return {}
    targets = r.get("targets") or []
    ignore = r.get("ignore_globs") or []
    return {
        "id": str(r["id"]),
        "user_id": r["user_id"],
        "name": r["name"],
        "kind": r.get("kind") or "code",
        "description": r.get("description"),
        "root_path": r.get("root_path"),
        "stack": r.get("stack") or "fullstack",
        "targets": list(targets) if not isinstance(targets, list) else targets,
        "test_cmd": r.get("test_cmd"),
        "lint_cmd": r.get("lint_cmd"),
        "ignore_globs": list(ignore) if not isinstance(ignore, list) else ignore,
        "active": bool(r.get("active")),
        "remote_provider": r.get("remote_provider"),
        "remote_url": r.get("remote_url"),
        "default_branch": r.get("default_branch") or "main",
        "clone_path": r.get("clone_path"),
        "sensitive_data": bool(r.get("sensitive_data")),
        "created_at": r["created_at"].isoformat()
        if r.get("created_at") and hasattr(r["created_at"], "isoformat")
        else r.get("created_at"),
    }


def project_forces_local_llm(
    user_id: str = DEFAULT_USER_ID,
    *,
    project_id: str | None = None,
) -> bool:
    """True → forcer Ollama (projet sensible **ou** lecture projets impossible).

    Fail-closed : si ``list_projects`` échoue (Postgres coupé, migration
    absente), on force le local — ``get_active_project`` ne suffit pas car
    il transforme une panne en liste vide / ``None``.

    ``project_id`` : projet de la conversation (prioritaire sur le flag
    ``active`` global).
    """
    out = list_projects(user_id)
    if not out.get("ok"):
        _LOG.warning(
            "project_forces_local_llm: list_projects KO (%s) — fail-closed local",
            (out.get("error") or "unknown")[:120],
        )
        return True
    projects = list(out.get("projects") or [])
    pid = (project_id or "").strip()
    if pid:
        for p in projects:
            if str(p.get("id") or "") == pid:
                return bool(p.get("sensitive_data"))
        _LOG.warning(
            "project_forces_local_llm: project_id=%s introuvable — fail-closed local",
            pid[:36],
        )
        return True
    for p in projects:
        if p.get("active"):
            return bool(p.get("sensitive_data"))
    return False


def context_for_chat(user_id: str = DEFAULT_USER_ID, project_id: str | None = None) -> str:
    """Bloc texte injecté dans le chat si session liée à un projet."""
    proj = None
    if project_id:
        for p in (list_projects(user_id).get("projects") or []):
            if p.get("id") == project_id:
                proj = p
                break
    else:
        proj = get_active_project(user_id)
    if not proj:
        return ""
    kind = proj.get("kind") or "code"
    bits = [
        f"Projet actif : {proj.get('name')} (kind={kind})",
    ]
    if proj.get("description"):
        bits.append(f"Description : {proj['description']}")
    if kind == "code" and proj.get("root_path"):
        bits.append(f"Racine code : {proj['root_path']} (stack={proj.get('stack')})")
    bits.append(f"Tag mémoire : project:{proj['id']}")
    return "\n".join(bits)


def list_projects(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    from db import get_connection

    conn = None
    try:
        conn = get_connection()
        _ensure(conn)
        rows = conn.execute(
            f"""
            SELECT {_SELECT_COLS}
            FROM code_projects
            WHERE user_id = %s
            ORDER BY active DESC, name ASC
            """,
            (user_id,),
        ).fetchall()
        return {"ok": True, "projects": [_row(r) for r in rows]}
    except Exception as exc:
        return {"ok": False, "projects": [], "error": str(exc)}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def get_project(user_id: str, project_id: str) -> dict[str, Any] | None:
    from db import get_connection

    conn = None
    try:
        conn = get_connection()
        _ensure(conn)
        row = conn.execute(
            f"""
            SELECT {_SELECT_COLS}
            FROM code_projects
            WHERE user_id = %s AND id::text = %s
            """,
            (user_id, project_id),
        ).fetchone()
        return _row(row) if row else None
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def get_active_project(user_id: str = DEFAULT_USER_ID) -> dict[str, Any] | None:
    out = list_projects(user_id)
    for p in out.get("projects") or []:
        if p.get("active"):
            return p
    return None


def create_project(
    *,
    user_id: str,
    name: str,
    kind: str = "code",
    description: str | None = None,
    root_path: str | None = None,
    stack: str = "fullstack",
    targets: list[str] | None = None,
    test_cmd: str | None = None,
    lint_cmd: str | None = None,
    ignore_globs: list[str] | None = None,
    remote_provider: str | None = None,
    remote_url: str | None = None,
    default_branch: str = "main",
    clone_path: str | None = None,
    activate: bool = False,
    sensitive_data: bool | None = None,
) -> dict[str, Any]:
    kind = (kind or "code").strip().casefold()
    if kind not in ("pro", "code"):
        return {"ok": False, "error": "kind invalide (pro|code)"}
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "nom requis"}
    # Opt-in : défaut False (Mistral/distant OK sauf si l'utilisateur active le flag)
    sensitive_data = bool(sensitive_data) if sensitive_data is not None else False

    root: str | None = None
    starter_rel: str | None = None
    document: dict[str, Any] | None = None
    if kind == "code":
        if stack not in ("python", "react", "fullstack"):
            return {"ok": False, "error": "stack invalide"}
        # Racine optionnelle : sinon dossier dédié + document de démarrage
        try:
            root, starter_rel, document = _bootstrap_code_workspace(
                user_id=user_id,
                name=name,
                description=description,
                stack=stack,
                root_path=root_path,
            )
        except OSError as exc:
            return {"ok": False, "error": f"création workspace impossible : {exc}"}
    else:
        # pro : jamais de chemin requis
        root = None
        stack = "fullstack"

    if remote_provider and remote_provider not in ("github", "gitlab"):
        return {"ok": False, "error": "remote_provider invalide"}

    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        if activate:
            conn.execute(
                "UPDATE code_projects SET active = FALSE WHERE user_id = %s",
                (user_id,),
            )
        row = conn.execute(
            f"""
            INSERT INTO code_projects
                (user_id, name, kind, description, root_path, stack, targets,
                 test_cmd, lint_cmd, ignore_globs, active, remote_provider,
                 remote_url, default_branch, clone_path, sensitive_data)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_SELECT_COLS}
            """,
            (
                user_id,
                name,
                kind,
                (description or "").strip() or None,
                root,
                stack,
                targets or [],
                test_cmd,
                lint_cmd,
                ignore_globs or [],
                activate,
                remote_provider,
                remote_url,
                default_branch or "main",
                clone_path,
                sensitive_data,
            ),
        ).fetchone()
        conn.commit()
        out: dict[str, Any] = {"ok": True, "project": _row(row)}
        if starter_rel:
            out["starter"] = starter_rel
        if document:
            out["document"] = document
        return out
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def activate_project(user_id: str, project_id: str) -> dict[str, Any]:
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        conn.execute(
            "UPDATE code_projects SET active = FALSE WHERE user_id = %s",
            (user_id,),
        )
        row = conn.execute(
            f"""
            UPDATE code_projects
            SET active = TRUE, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id::text = %s
            RETURNING {_SELECT_COLS}
            """,
            (user_id, project_id),
        ).fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "projet introuvable"}
        conn.commit()
        return {"ok": True, "project": _row(row)}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def clear_active_project(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Désélectionne tout projet → scope historique de base."""
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        conn.execute(
            "UPDATE code_projects SET active = FALSE WHERE user_id = %s",
            (user_id,),
        )
        conn.commit()
        return {"ok": True, "project": None}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def update_project(user_id: str, project_id: str, **fields: Any) -> dict[str, Any]:
    allowed = {
        "name",
        "kind",
        "description",
        "root_path",
        "stack",
        "targets",
        "test_cmd",
        "lint_cmd",
        "ignore_globs",
        "remote_provider",
        "remote_url",
        "default_branch",
        "clone_path",
        "sensitive_data",
    }
    sets = []
    params: list[Any] = []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if v is None and k != "sensitive_data":
            continue
        if k == "root_path":
            try:
                cand = Path(str(v)).expanduser().resolve()
            except (OSError, ValueError):
                return {"ok": False, "error": "root_path invalide"}
            from tools.file_ops import project_root_allowed

            if not project_root_allowed(cand):
                return {"ok": False, "error": "root_path hors zone autorisée"}
            v = str(cand)
        if k == "kind" and v not in ("pro", "code"):
            return {"ok": False, "error": "kind invalide"}
        if k == "sensitive_data":
            v = bool(v)
        sets.append(f"{k} = %s")
        params.append(v)
    if not sets:
        return {"ok": False, "error": "aucun champ à mettre à jour"}
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        params.extend([user_id, project_id])
        row = conn.execute(
            f"""
            UPDATE code_projects SET {', '.join(sets)}, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id::text = %s
            RETURNING {_SELECT_COLS}
            """,
            params,
        ).fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "projet introuvable"}
        conn.commit()
        return {"ok": True, "project": _row(row)}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def delete_project(user_id: str, project_id: str) -> dict[str, Any]:
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        # détacher les conversations (passent en historique de base)
        conn.execute(
            """
            UPDATE conversations SET project_id = NULL
            WHERE user_id = %s AND project_id::text = %s
            """,
            (user_id, project_id),
        )
        row = conn.execute(
            "DELETE FROM code_projects WHERE user_id = %s AND id::text = %s RETURNING id",
            (user_id, project_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "projet introuvable"}
        return {"ok": True}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def default_sindia_project(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Enregistre le repo SINDIA s'il n'existe pas encore."""
    backend = Path(__file__).resolve().parent.parent
    root = backend.parent  # sindia/
    existing = list_projects(user_id)
    for p in existing.get("projects") or []:
        rp = p.get("root_path")
        if rp and Path(rp).resolve() == root.resolve():
            return {"ok": True, "project": p, "created": False}
    return create_project(
        user_id=user_id,
        name="SINDIA",
        kind="code",
        root_path=str(root),
        stack="fullstack",
        targets=["backend", "frontend/src"],
        test_cmd="cd backend && ../.venv/bin/python -m pytest -q",
        activate=not any(p.get("active") for p in (existing.get("projects") or [])),
    )


def exploration_targets_for_user(
    user_id: str = DEFAULT_USER_ID,
) -> tuple[str | None, list[str], Path | None]:
    """Retourne (project_id, targets relatifs, root Path) pour N1."""
    proj = get_active_project(user_id)
    if not proj:
        return None, ["backend", "frontend/src"], None
    if (proj.get("kind") or "code") == "pro" or not proj.get("root_path"):
        return proj["id"], [], None
    root = Path(proj["root_path"])
    targets = proj.get("targets") or []
    if not targets:
        for cand in ("backend", "frontend/src", "src", "app"):
            if (root / cand).exists():
                targets.append(cand)
        if not targets:
            targets = ["."]
    return proj["id"], targets, root
