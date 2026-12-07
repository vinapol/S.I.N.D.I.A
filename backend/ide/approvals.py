"""File HITL des opérations IDE sensibles.

Persistance : table ``ide_approvals`` (``CREATE TABLE IF NOT EXISTS``).
Si Postgres n'est pas joignable, la file reste en mémoire (tests hors-ligne).

Décision liée à ``args_hash`` + utilisateur du jeton, one-shot, TTL 15 min.
Ne réutilise pas ``self_improve/hitl_decisions.py``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ide import config

TTL_S = 15 * 60

_pending: dict[str, dict[str, Any]] = {}
_backend = "auto"
_schema_ready = False

# Ops toujours sensibles (mode ``sensitive``).
_SENSITIVE_OPS = frozenset(
    {
        "ide_install",
        "ide_export_patch",
        "ide_clone_repo",
        "ide_workspace_delete",
        "ide_image_build",
        "ide_image_pull",
        "install",
        "export_patch",
        "clone_repo",
        "workspace_delete",
    }
)

_ENSURE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS ide_approvals (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        op TEXT NOT NULL,
        slug TEXT NOT NULL DEFAULT '',
        args_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        args_hash TEXT NOT NULL,
        statut TEXT NOT NULL DEFAULT 'pending'
            CHECK (statut IN ('pending', 'accepted', 'rejected', 'expired')),
        summary TEXT NOT NULL DEFAULT '',
        badges JSONB NOT NULL DEFAULT '[]'::jsonb,
        result JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at TIMESTAMPTZ NOT NULL,
        decided_at TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ide_approvals_user_statut_idx
        ON ide_approvals (user_id, statut, created_at)
    """,
)

_COLS = (
    "id",
    "user_id",
    "op",
    "slug",
    "args_json",
    "args_hash",
    "statut",
    "summary",
    "badges",
    "result",
    "created_at",
    "expires_at",
    "decided_at",
)
_JSON_COLS = frozenset({"args_json", "badges", "result"})
_UPDATE_COLS = ("statut", "decided_at", "result", "summary", "badges")
_SELECT = ", ".join(_COLS)
_INSERT_SQL = (
    f"INSERT INTO ide_approvals ({_SELECT}) VALUES ("
    + ", ".join("%s::jsonb" if c in _JSON_COLS else "%s" for c in _COLS)
    + ") ON CONFLICT (id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _UPDATE_COLS)
)


def set_queue_backend(mode: str) -> None:
    """``memory`` force le repli. ``auto`` tente Postgres."""
    global _backend, _schema_ready
    if mode not in {"auto", "memory"}:
        raise ValueError("backend ∈ {auto, memory}")
    _backend = mode
    _schema_ready = False


def queue_backend() -> str:
    return _backend


def clear_approvals() -> None:
    """Tests : vide la file mémoire."""
    _pending.clear()


def forget_memory() -> None:
    """Simule un redémarrage : seule la table Postgres doit rester."""
    _pending.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _json_load(value: Any, fallback: Any) -> Any:
    if value is None:
        return fallback
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return fallback
    return value


def canonical_args(args: dict[str, Any] | None) -> dict[str, Any]:
    """Normalise les args pour un hash stable."""
    raw = args or {}
    return json.loads(json.dumps(raw, sort_keys=True, default=str))


def compute_args_hash(op: str, slug: str, args: dict[str, Any] | None) -> str:
    payload = {
        "op": str(op or ""),
        "slug": str(slug or ""),
        "args": canonical_args(args),
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _has_exposed_port(args: dict[str, Any]) -> bool:
    """True si proc_start demande une exposition de port hôte."""
    for key in ("publish", "ports", "host_port", "expose", "port"):
        val = args.get(key)
        if val in (None, "", [], {}, False, 0):
            continue
        return True
    argv = args.get("argv") or []
    if isinstance(argv, list):
        joined = " ".join(str(a) for a in argv)
        if " -p " in f" {joined} " or "--publish" in joined:
            return True
    return False


def _requests_new_image(args: dict[str, Any]) -> bool:
    """True si l'opération demande une image différente de ``IDE_IMAGE``."""
    image = str(args.get("image") or args.get("ide_image") or "").strip()
    if not image:
        return False
    current = (config.IDE_IMAGE or "").strip()
    return bool(image) and image != current


def isolation_confirmed() -> bool:
    """Sonde : ``--network none``, cgroups v2, encadrement actif.

    Fail-closed : si la sonde ne confirme pas, retourne False (→ scope ``all``).
    """
    try:
        from ide import probe

        data = probe.probe_all()
    except Exception:
        return False
    selected = str(data.get("selected") or "")
    if selected == "podman":
        pod = data.get("podman") or {}
        return bool(
            pod.get("available")
            and pod.get("image_ok")
            and pod.get("cgroup_v2")
        )
    if selected == "bwrap":
        bw = data.get("bwrap") or {}
        # bwrap probe utilise --unshare-all (réseau isolé).
        return bool(bw.get("available"))
    # fake / disabled / inconnu : pas d'isolement confirmé
    return False


def effective_hitl_scope() -> str:
    """``all`` ou ``sensitive`` après fail-closed de la sonde."""
    raw = (getattr(config, "IDE_HITL_SCOPE", None) or "sensitive").strip().lower()
    if raw not in {"all", "sensitive"}:
        raw = "sensitive"
    if raw == "sensitive" and not isolation_confirmed():
        return "all"
    return raw


def needs_hitl(op: str, args: dict[str, Any] | None = None) -> bool:
    """Decide si l'opération doit passer par le popup."""
    if not config.IDE_REQUIRE_HITL:
        return False
    op_norm = (op or "").strip()
    args = args or {}
    scope = effective_hitl_scope()
    if scope == "all":
        return True
    if op_norm in _SENSITIVE_OPS:
        return True
    if op_norm in {"ide_proc_start", "proc_start"} and _has_exposed_port(args):
        return True
    if _requests_new_image(args):
        return True
    return False


def compute_badges(op: str, args: dict[str, Any] | None) -> list[dict[str, str]]:
    """Badges d'alerte pour le popup (``path`` + ``reason``)."""
    args = args or {}
    badges: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(path: str, reason: str) -> None:
        key = (path, reason)
        if key in seen:
            return
        seen.add(key)
        badges.append({"path": path, "reason": reason})

    paths: list[str] = []
    for key in ("path", "paths", "files", "copy_to"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            paths.append(val.strip())
        elif isinstance(val, list):
            paths.extend(str(p).strip() for p in val if str(p).strip())

    # Patch / diff textuel
    for key in ("diff", "unified_diff", "patch", "content"):
        text = args.get(key)
        if not isinstance(text, str) or not text:
            continue
        try:
            from ide.export_ops import flag_sensitive_paths

            slug = str(args.get("slug") or "")
            for item in flag_sensitive_paths(slug, text):
                rel = str(item.get("path") or "")
                for reason in item.get("reasons") or []:
                    add(rel, str(reason))
        except Exception:
            pass

    for rel in paths:
        norm = rel.replace("\\", "/").lstrip("./")
        lower = norm.lower()
        base = lower.rsplit("/", 1)[-1]
        if lower.startswith(".github/") or "/.github/" in f"/{lower}":
            add(norm, "github_workflows")
        if base in {"makefile", "gnumakefile"} or lower == "makefile":
            add(norm, "makefile")
        if lower.startswith("scripts/") or "/scripts/" in f"/{lower}":
            add(norm, "scripts")
        if "hooks/" in lower or lower.startswith(".git/hooks/"):
            add(norm, "hooks")
        if args.get("symlink") or args.get("is_symlink"):
            add(norm, "symlink")
        if args.get("executable") or args.get("exec_bit"):
            add(norm, "exec_bit")

    if op in {"ide_export_patch", "export_patch"}:
        for p in paths or ["(patch)"]:
            if not any(b["path"] == p for b in badges):
                pass  # badges already from paths / diff
    return badges


def _summary(op: str, slug: str, args: dict[str, Any]) -> str:
    lines = [f"Opération : {op}", f"Workspace : {slug or '(aucun)'}"]
    if args.get("path"):
        lines.append(f"Fichier : {args['path']}")
    if args.get("paths"):
        lines.append(f"Chemins : {', '.join(str(p) for p in args['paths'])}")
    if args.get("argv"):
        lines.append(f"argv : {' '.join(str(a) for a in args['argv'])}")
    if args.get("packages"):
        pkgs = args["packages"]
        if isinstance(pkgs, list):
            lines.append(f"Paquets : {', '.join(str(p) for p in pkgs)}")
    if args.get("manager"):
        lines.append(f"Manager : {args['manager']}")
    if args.get("url"):
        lines.append(f"URL : {args['url']}")
    if args.get("op"):
        lines.append(f"Sous-op : {args['op']}")
    return "\n".join(lines)


def _row_to_entry(row: dict) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "user_id": row["user_id"],
        "op": row["op"],
        "slug": row.get("slug") or "",
        "args_json": _json_load(row.get("args_json"), {}),
        "args_hash": row["args_hash"],
        "statut": row["statut"],
        "summary": row.get("summary") or "",
        "badges": _json_load(row.get("badges"), []),
        "result": _json_load(row.get("result"), None),
        "created_at": _iso(row.get("created_at")) or "",
        "expires_at": _iso(row.get("expires_at")) or "",
        "decided_at": _iso(row.get("decided_at")),
    }


def _ensure_schema(conn) -> None:
    global _schema_ready
    if _schema_ready:
        return
    for stmt in _ENSURE_SQL:
        conn.execute(stmt)
    conn.commit()
    _schema_ready = True


def _pg_conn():
    from db import get_connection

    conn = get_connection()
    _ensure_schema(conn)
    return conn


def _remember(entry: dict[str, Any]) -> None:
    _pending[entry["id"]] = entry


def _row_values(entry: dict[str, Any]) -> tuple:
    values: list[Any] = []
    for col in _COLS:
        value = entry.get(col)
        if col in _JSON_COLS:
            if value is None and col == "result":
                values.append(None)
                continue
            if value is None:
                value = [] if col == "badges" else {}
            values.append(json.dumps(value, ensure_ascii=False, default=str))
        else:
            values.append(value)
    return tuple(values)


def _persist(entry: dict[str, Any]) -> str:
    if _backend == "memory":
        _remember(entry)
        return "memory"
    try:
        conn = _pg_conn()
    except Exception:
        _remember(entry)
        return "memory"
    try:
        conn.execute(_INSERT_SQL, _row_values(entry))
        conn.commit()
        _pending.pop(entry["id"], None)
        return "postgres"
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        _remember(entry)
        return "memory"
    finally:
        conn.close()


def _fetch(approval_id: str) -> dict[str, Any] | None:
    if _backend != "memory":
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                row = conn.execute(
                    f"SELECT {_SELECT} FROM ide_approvals WHERE id = %s",
                    (approval_id,),
                ).fetchone()
                if row:
                    return _row_to_entry(dict(row))
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    return _pending.get(approval_id)


def _list_rows(user_id: str, statut: str) -> list[dict[str, Any]]:
    if _backend != "memory":
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    f"SELECT {_SELECT} FROM ide_approvals "
                    "WHERE user_id = %s AND statut = %s ORDER BY created_at",
                    (user_id, statut),
                ).fetchall()
                return [_row_to_entry(dict(r)) for r in rows or []]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    rows = [
        e
        for e in _pending.values()
        if e.get("user_id") == user_id and e.get("statut") == statut
    ]
    rows.sort(key=lambda e: e.get("created_at") or "")
    return rows


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "user_id": entry["user_id"],
        "op": entry["op"],
        "slug": entry.get("slug") or "",
        "args": entry.get("args_json") or {},
        "args_hash": entry["args_hash"],
        "statut": entry["statut"],
        "summary": entry.get("summary") or "",
        "badges": entry.get("badges") or [],
        "result": entry.get("result"),
        "created_at": entry.get("created_at") or "",
        "expires_at": entry.get("expires_at") or "",
        "decided_at": entry.get("decided_at"),
    }


def _parse_expires(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        dt = raw
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt
    text = str(raw).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _is_expired(entry: dict[str, Any], *, now: datetime | None = None) -> bool:
    exp = _parse_expires(entry.get("expires_at"))
    if exp is None:
        return True
    return (now or _now()) > exp


def enqueue(
    user_id: str,
    op: str,
    slug: str = "",
    args: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Met l'opération en file et retourne l'entrée publique."""
    uid = (user_id or "").strip() or "default"
    op_norm = (op or "").strip()
    slug_norm = (slug or "").strip()
    args_canon = canonical_args(args)
    aid = uuid.uuid4().hex
    now = _now()
    entry = {
        "id": aid,
        "user_id": uid,
        "op": op_norm,
        "slug": slug_norm,
        "args_json": args_canon,
        "args_hash": compute_args_hash(op_norm, slug_norm, args_canon),
        "statut": "pending",
        "summary": _summary(op_norm, slug_norm, args_canon),
        "badges": compute_badges(op_norm, {**args_canon, "slug": slug_norm}),
        "result": None,
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=TTL_S)).isoformat(),
        "decided_at": None,
    }
    store = _persist(entry)
    out = _public(entry)
    out["store"] = store
    out["ok"] = True
    out["queued"] = True
    return out


def list_approvals(user_id: str, *, statut: str = "pending") -> dict[str, Any]:
    uid = (user_id or "").strip() or "default"
    now = _now()
    rows: list[dict[str, Any]] = []
    for entry in _list_rows(uid, statut):
        if statut == "pending" and _is_expired(entry, now=now):
            entry["statut"] = "expired"
            entry["decided_at"] = now.isoformat()
            _persist(entry)
            continue
        rows.append(_public(entry))
    return {"ok": True, "user_id": uid, "data": rows, "count": len(rows)}


def _execute_op(user_id: str, op: str, slug: str, args: dict[str, Any]) -> dict[str, Any]:
    """Exécute une seule fois via IdeService (canal humain uniquement)."""
    from ide.service import get_ide_service
    from memory.trust import wrap_untrusted_data

    svc = get_ide_service()
    if not svc.enabled:
        return {"ok": False, "status": "error", "error": "IDE désactivé (IDE_ENABLED=0)"}

    a = dict(args or {})
    result: dict[str, Any]

    if op in {"ide_workspace_delete", "workspace_delete"}:
        result = svc.delete_workspace(slug, confirm=True, user_id=user_id)
    elif op in {"ide_fs_write"}:
        result = svc.write_file(
            slug,
            str(a.get("path") or ""),
            str(a.get("content") or ""),
            user_id=user_id,
        )
    elif op in {"ide_fs_patch"}:
        patch = str(a.get("unified_diff") or a.get("diff") or "")
        result = svc.apply_patch(slug, patch, user_id=user_id)
    elif op in {"ide_exec"}:
        result = svc.exec(
            slug,
            list(a.get("argv") or []),
            cwd=str(a.get("cwd") or "."),
            stdin=a.get("stdin"),
            timeout_s=a.get("timeout_s"),
            user_id=user_id,
        )
    elif op in {"ide_test"}:
        result = svc.run_tests(
            slug,
            extra_args=a.get("extra_args"),
            timeout_s=a.get("timeout_s"),
            user_id=user_id,
        )
    elif op in {"ide_git"}:
        result = svc.git(
            slug,
            str(a.get("op") or "status"),
            args=a.get("args"),
            message=a.get("message"),
            timeout_s=a.get("timeout_s"),
            user_id=user_id,
        )
    elif op in {"ide_proc_start", "proc_start"}:
        result = svc.proc_start(
            slug,
            list(a.get("argv") or []),
            cwd=str(a.get("cwd") or "."),
            env=a.get("env"),
            user_id=user_id,
        )
    elif op in {"ide_export_patch", "export_patch"}:
        result = svc.export_patch(
            slug,
            paths=a.get("paths"),
            staged=bool(a.get("staged") or False),
            timeout_s=a.get("timeout_s"),
            copy_to=a.get("copy_to"),
            user_id=user_id,
        )
    elif op in {"ide_clone_repo", "clone_repo"}:
        result = svc.clone_repo(
            slug,
            url=a.get("url"),
            bundle=a.get("bundle"),
            commit=a.get("commit"),
            approved=True,
            timeout_s=a.get("timeout_s"),
            user_id=user_id,
        )
    elif op in {"ide_install", "install"}:
        result = _execute_install(svc, user_id, slug, a)
    else:
        return {
            "ok": False,
            "status": "error",
            "error": f"opération non exécutable via approvals: {op}",
        }

    # Encadre les sorties texte non fiables.
    out = dict(result or {})
    for key in ("stdout", "stderr", "content", "patch", "logs", "text", "output", "error"):
        val = out.get(key)
        if isinstance(val, str) and val and "donnees_non_fiables" not in val:
            out[key] = wrap_untrusted_data(val, source="ide")
    out["ok"] = out.get("status") in ("ok", None) or out.get("ok") is True
    return out


def _execute_install(svc, user_id: str, slug: str, args: dict[str, Any]) -> dict[str, Any]:
    """Install : propose → approve (canal humain) → execute one-shot."""
    manager = str(args.get("manager") or "pip")
    packages = list(args.get("packages") or [])
    timeout_s = args.get("timeout_s")
    proposed = svc.install(
        slug, manager, packages, timeout_s=timeout_s, user_id=user_id
    )
    if proposed.get("status") != "needs_hitl":
        return proposed
    proposal_id = str(proposed.get("proposal_id") or "")
    if not proposal_id:
        return proposed
    approved = svc.approve_install(proposal_id, user_id=user_id)
    if approved.get("status") != "ok":
        return approved
    token = approved.get("approval_token")
    return svc.install_execute(
        slug,
        token,
        proposal_id=proposal_id,
        timeout_s=timeout_s,
        user_id=user_id,
    )


def decide_approval(
    user_id: str,
    approval_id: str,
    *,
    accept: bool,
) -> dict[str, Any]:
    """Accepte (exécute) ou refuse une demande. One-shot + hash + TTL."""
    uid = (user_id or "").strip() or "default"
    entry = _fetch(approval_id)
    if not entry or entry.get("user_id") != uid:
        return {"ok": False, "error": "approbation introuvable", "http_status": 404}
    if entry.get("statut") != "pending":
        return {
            "ok": False,
            "error": f"déjà tranchée ({entry.get('statut')})",
            "statut": entry.get("statut"),
            "approval": _public(entry),
        }
    if _is_expired(entry):
        entry["statut"] = "expired"
        entry["decided_at"] = _now().isoformat()
        _persist(entry)
        return {
            "ok": False,
            "error": "approbation expirée",
            "statut": "expired",
            "approval": _public(entry),
        }

    if not accept:
        entry["statut"] = "rejected"
        entry["decided_at"] = _now().isoformat()
        _persist(entry)
        return {"ok": True, "statut": "rejected", "approval": _public(entry)}

    # Relire args stockés + vérifier hash (refus si altéré).
    op = str(entry.get("op") or "")
    slug = str(entry.get("slug") or "")
    args = entry.get("args_json") or {}
    if not isinstance(args, dict):
        args = {}
    expected = str(entry.get("args_hash") or "")
    actual = compute_args_hash(op, slug, args)
    if not expected or actual != expected:
        return {
            "ok": False,
            "error": "args_hash mismatch (approbation altérée)",
            "statut": "pending",
            "approval_id": approval_id,
        }

    result = _execute_op(uid, op, slug, args)
    entry["result"] = result
    entry["statut"] = "accepted"
    entry["decided_at"] = _now().isoformat()
    _persist(entry)
    return {
        "ok": True,
        "statut": "accepted",
        "approval": _public(entry),
        "result": result,
    }
