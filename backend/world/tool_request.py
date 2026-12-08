"""Demandes d'outils HITL — Sindia formalise, Cursor fournit.

Stockage PG + file d'attente unique ``tool_requests/PENDING.md`` (à relire
périodiquement pour implémenter). Specs individuelles aussi sous pending/.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from db import get_connection
from core.relations_store import add_tool_trigger, bump_tool_trigger, norm_symbol
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_SINDIA_ROOT = _BACKEND.parent
_REQUESTS_ROOT = _SINDIA_ROOT / "tool_requests"
_PENDING_DIR = _REQUESTS_ROOT / "pending"
_FULFILLED_DIR = _REQUESTS_ROOT / "fulfilled"
_REJECTED_DIR = _REQUESTS_ROOT / "rejected"
_INBOX_MD = _REQUESTS_ROOT / "PENDING.md"

_SCHEMA_READY = False

_SLUG_RE = re.compile(r"[^a-z0-9_]+")
_FAIL_COUNTS: dict[str, int] = {}


def _ensure_dirs() -> None:
    _PENDING_DIR.mkdir(parents=True, exist_ok=True)
    _FULFILLED_DIR.mkdir(parents=True, exist_ok=True)
    _REJECTED_DIR.mkdir(parents=True, exist_ok=True)


def ensure_schema(conn: Any | None = None) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tool_requests (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id TEXT NOT NULL,
                name_slug TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT '',
                args_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
                why TEXT NOT NULL DEFAULT '',
                priority INT NOT NULL DEFAULT 5,
                source TEXT NOT NULL DEFAULT 'manual',
                context JSONB NOT NULL DEFAULT '{}'::jsonb,
                statut TEXT NOT NULL DEFAULT 'pending',
                md_path TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                decided_at TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS tool_requests_user_statut_idx
                ON tool_requests (user_id, statut, created_at DESC)
            """
        )
        conn.commit()
        _SCHEMA_READY = True
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        _SCHEMA_READY = True
    finally:
        if own:
            conn.close()


def slugify(name: str) -> str:
    parts = [
        norm_symbol(p)
        for p in re.split(r"[^\w]+", name or "", flags=re.UNICODE)
        if p
    ]
    s = "_".join(p for p in parts if p)
    s = _SLUG_RE.sub("_", s).strip("_")
    if not s:
        s = "new_tool"
    if not s[0].isalpha():
        s = f"tool_{s}"
    return s[:64]


def _row_to_dict(r: Any) -> dict[str, Any]:
    if not isinstance(r, dict):
        return {}
    out = dict(r)
    out["id"] = str(out.get("id") or "")
    for k in ("args_schema", "context"):
        v = out.get(k)
        if isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except Exception:
                out[k] = {}
    for k in ("created_at", "decided_at"):
        if out.get(k) is not None and hasattr(out[k], "isoformat"):
            out[k] = out[k].isoformat()
    return out


# Clés contextuelles autorisées dans PENDING.md (pas d'evidence / secrets).
_ALLOWED_CTX_KEYS = frozenset(
    {"source", "gap_kind", "lexicon", "grp", "value", "trigger_kind"}
)


def _sanitize_context(context: dict[str, Any] | None) -> dict[str, Any]:
    """Retire preuves web, dumps bruts et champs hors allowlist."""
    out: dict[str, Any] = {}
    for key, val in (context or {}).items():
        if key not in _ALLOWED_CTX_KEYS:
            continue
        if isinstance(val, str):
            cleaned = val.strip()[:200]
            if cleaned:
                out[key] = cleaned
        elif isinstance(val, (int, float, bool)):
            out[key] = val
    return out


def _render_md(data: dict[str, Any]) -> str:
    args = data.get("args_schema") or {}
    ctx = _sanitize_context(data.get("context") if isinstance(data.get("context"), dict) else {})
    return (
        f"# Tool request — `{data.get('name_slug')}`\n\n"
        f"- **id**: `{data.get('id')}`\n"
        f"- **priority**: {data.get('priority', 5)}\n"
        f"- **source**: `{data.get('source')}`\n"
        f"- **statut**: `{data.get('statut')}`\n\n"
        f"## Intent\n\n{data.get('intent') or ''}\n\n"
        f"## Why\n\n{data.get('why') or ''}\n\n"
        f"## Args schema\n\n```json\n"
        f"{json.dumps(args, ensure_ascii=False, indent=2)}\n```\n\n"
        f"## Context\n\n```json\n"
        f"{json.dumps(ctx, ensure_ascii=False, indent=2)}\n```\n\n"
        f"## Cursor checklist\n\n"
        f"1. Implémenter la fonction dans `backend/tools/`\n"
        f"2. L'ajouter à `TOOL_FUNCS` + `TOOL_META` dans `tools/registry.py`\n"
        f"3. Appeler `POST /assist/tools/requests/{data.get('id')}/fulfill` "
        f"avec `tool_name` + `conditions`\n"
        f"4. La file globale se met à jour dans `tool_requests/PENDING.md`\n"
    )


def _export_md(data: dict[str, Any]) -> str:
    _ensure_dirs()
    rid = data.get("id") or "unknown"
    slug = data.get("name_slug") or "tool"
    path = _PENDING_DIR / f"{rid}_{slug}.md"
    path.write_text(_render_md(data), encoding="utf-8")
    return str(path.relative_to(_SINDIA_ROOT))


def _inbox_header(n: int) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        "# Tool requests — file d'attente\n\n"
        f"> Regénéré automatiquement ({now}). "
        f"**{n}** demande(s) `pending` / `approved`.\n\n"
        "Ouvre ce fichier de temps en temps, implémente, puis "
        "`POST /assist/tools/requests/{id}/fulfill`.\n\n"
        "---\n\n"
    )


def rebuild_inbox(
    *,
    user_id: str | None = None,
    rows: list[dict[str, Any]] | None = None,
) -> str:
    """Réécrit ``tool_requests/PENDING.md`` avec toutes les specs en file.

    Source : ``rows`` si fourni, sinon PG (pending+approved), sinon fichiers
    ``pending/*.md`` (fallback hors DB).
    """
    _ensure_dirs()
    items: list[dict[str, Any]] = []
    if rows is not None:
        items = [dict(r) for r in rows if r]
    else:
        try:
            ensure_schema()
            conn = get_connection()
            try:
                if user_id:
                    fetched = conn.execute(
                        """
                        SELECT id::text AS id, user_id, name_slug, intent,
                               args_schema, why, priority, source, context,
                               statut, md_path, created_at, decided_at
                        FROM tool_requests
                        WHERE user_id = %s
                          AND statut IN ('pending', 'approved')
                        ORDER BY priority DESC, created_at ASC
                        """,
                        (user_id,),
                    ).fetchall()
                else:
                    fetched = conn.execute(
                        """
                        SELECT id::text AS id, user_id, name_slug, intent,
                               args_schema, why, priority, source, context,
                               statut, md_path, created_at, decided_at
                        FROM tool_requests
                        WHERE statut IN ('pending', 'approved')
                        ORDER BY priority DESC, created_at ASC
                        """
                    ).fetchall()
                items = [_row_to_dict(r) for r in fetched or []]
            finally:
                conn.close()
        except Exception:
            items = []

    if not items and _PENDING_DIR.exists():
        # Fallback disque : coller le contenu des .md individuels
        parts_disk: list[str] = []
        for p in sorted(_PENDING_DIR.glob("*.md")):
            try:
                parts_disk.append(p.read_text(encoding="utf-8").strip())
            except Exception:
                continue
        body = _inbox_header(len(parts_disk))
        if parts_disk:
            body += "\n\n---\n\n".join(parts_disk) + "\n"
        else:
            body += "_Aucune demande en file._\n"
        _INBOX_MD.write_text(body, encoding="utf-8")
        return str(_INBOX_MD.relative_to(_SINDIA_ROOT))

    items.sort(
        key=lambda d: (-int(d.get("priority") or 5), str(d.get("created_at") or ""))
    )
    toc = []
    sections = []
    for i, d in enumerate(items, 1):
        slug = d.get("name_slug") or "tool"
        rid = d.get("id") or "?"
        toc.append(
            f"{i}. [`{slug}`](#{slug}) — prio {d.get('priority', 5)} — `{rid}`"
        )
        sections.append(_render_md(d).strip())

    body = _inbox_header(len(items))
    if toc:
        body += "## Index\n\n" + "\n".join(toc) + "\n\n---\n\n"
        body += "\n\n---\n\n".join(sections) + "\n"
    else:
        body += "_Aucune demande en file._\n"

    _INBOX_MD.write_text(body, encoding="utf-8")
    return str(_INBOX_MD.relative_to(_SINDIA_ROOT))


def propose_request(
    user_id: str,
    *,
    intent: str,
    why: str,
    name_hint: str | None = None,
    args_schema: dict[str, Any] | None = None,
    source: str = "manual",
    context: dict[str, Any] | None = None,
    priority: int = 5,
) -> dict[str, Any]:
    """Crée une demande pending (dédup par slug) + export markdown."""
    ensure_schema()
    intent_s = (intent or "").strip()
    why_s = (why or "").strip()
    if len(intent_s) < 3:
        return {"ok": False, "error": "intent trop court"}
    if name_hint:
        slug = slugify(name_hint)
    else:
        words = [
            w
            for w in re.split(r"\W+", intent_s.casefold())
            if len(w) > 2
            and w
            not in {
                "pour",
                "outil",
                "tool",
                "besoin",
                "crée",
                "creer",
                "créer",
                "manque",
                "nouveau",
                "nouvel",
            }
        ]
        slug = slugify("_".join(words[:4]) if words else "new_tool")

    prio = max(1, min(10, int(priority)))
    schema = args_schema or {
        "type": "object",
        "properties": {"user_id": {"type": "string"}, "query": {"type": "string"}},
        "required": ["user_id"],
    }
    ctx = _sanitize_context(context if isinstance(context, dict) else {})

    conn = get_connection()
    try:
        existing = conn.execute(
            """
            SELECT id::text AS id, name_slug, intent, why, statut, md_path, priority
            FROM tool_requests
            WHERE user_id = %s AND name_slug = %s
              AND statut IN ('pending', 'approved')
            LIMIT 1
            """,
            (user_id, slug),
        ).fetchone()
        if existing:
            d = _row_to_dict(existing)
            return {
                "ok": True,
                "deduped": True,
                "data": d,
                "reply": (
                    f"Demande déjà en file : `{d.get('name_slug')}` "
                    f"(Suivi → Outils). Intent : {d.get('intent')}"
                ),
            }

        row = conn.execute(
            """
            INSERT INTO tool_requests (
                user_id, name_slug, intent, args_schema, why,
                priority, source, context, statut
            ) VALUES (
                %s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb, 'pending'
            )
            RETURNING id::text AS id, user_id, name_slug, intent, args_schema,
                      why, priority, source, context, statut, created_at, md_path
            """,
            (
                user_id,
                slug,
                intent_s,
                json.dumps(schema, ensure_ascii=False),
                why_s,
                prio,
                source,
                json.dumps(ctx, ensure_ascii=False),
            ),
        ).fetchone()
        data = _row_to_dict(row)
        md_rel = _export_md(data)
        conn.execute(
            "UPDATE tool_requests SET md_path = %s WHERE id = %s::uuid",
            (md_rel, data["id"]),
        )
        conn.commit()
        data["md_path"] = md_rel
        try:
            inbox = rebuild_inbox(user_id=user_id)
        except Exception:
            inbox = str(_INBOX_MD.relative_to(_SINDIA_ROOT))
        return {
            "ok": True,
            "deduped": False,
            "data": data,
            "inbox": inbox,
            "reply": (
                f"Demande d'outil créée : `{slug}` — {intent_s[:120]}. "
                f"File : `{inbox}` (aussi `{md_rel}`)."
            ),
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_requests(
    user_id: str = DEFAULT_USER_ID,
    *,
    statut: str = "pending",
    limit: int = 30,
) -> dict[str, Any]:
    ensure_schema()
    if statut not in ("pending", "approved", "fulfilled", "rejected", "all"):
        return {"ok": False, "error": "statut invalide", "data": []}
    conn = get_connection()
    try:
        if statut == "all":
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, name_slug, intent, args_schema,
                       why, priority, source, context, statut, md_path,
                       created_at, decided_at
                FROM tool_requests
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (user_id, max(1, min(limit, 100))),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, name_slug, intent, args_schema,
                       why, priority, source, context, statut, md_path,
                       created_at, decided_at
                FROM tool_requests
                WHERE user_id = %s AND statut = %s
                ORDER BY priority DESC, created_at DESC
                LIMIT %s
                """,
                (user_id, statut, max(1, min(limit, 100))),
            ).fetchall()
        data = [_row_to_dict(r) for r in rows or []]
        return {"ok": True, "data": data, "count": len(data)}
    except Exception as e:
        return {"ok": False, "error": str(e), "data": []}
    finally:
        conn.close()


def get_request(user_id: str, request_id: str) -> dict[str, Any]:
    ensure_schema()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id::text AS id, user_id, name_slug, intent, args_schema,
                   why, priority, source, context, statut, md_path,
                   created_at, decided_at
            FROM tool_requests
            WHERE user_id = %s AND id = %s::uuid
            """,
            (user_id, request_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "introuvable"}
        return {"ok": True, "data": _row_to_dict(row)}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def read_spec_markdown(user_id: str, request_id: str) -> dict[str, Any]:
    res = get_request(user_id, request_id)
    if not res.get("ok"):
        return res
    data = res["data"]
    md_path = data.get("md_path")
    if md_path:
        full = _SINDIA_ROOT / md_path
        if full.exists():
            return {
                "ok": True,
                "markdown": full.read_text(encoding="utf-8"),
                "md_path": md_path,
                "data": data,
            }
    return {"ok": True, "markdown": _render_md(data), "md_path": md_path, "data": data}


def decide(
    user_id: str, request_id: str, *, accept: bool
) -> dict[str, Any]:
    ensure_schema()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id::text AS id, statut, md_path, name_slug
            FROM tool_requests
            WHERE user_id = %s AND id = %s::uuid
            """,
            (user_id, request_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "introuvable"}
        if row["statut"] not in ("pending", "approved"):
            return {"ok": False, "error": f"déjà tranché ({row['statut']})"}
        new_st = "approved" if accept else "rejected"
        conn.execute(
            """
            UPDATE tool_requests
            SET statut = %s, decided_at = CURRENT_TIMESTAMP
            WHERE id = %s::uuid
            """,
            (new_st, request_id),
        )
        conn.commit()
        md_path = row.get("md_path")
        if md_path and not accept:
            src = _SINDIA_ROOT / md_path
            if src.exists() and src.parent.resolve() == _PENDING_DIR.resolve():
                _ensure_dirs()
                dest = _REJECTED_DIR / src.name
                shutil.move(str(src), str(dest))
                rel = str(dest.relative_to(_SINDIA_ROOT))
                conn2 = get_connection()
                try:
                    conn2.execute(
                        "UPDATE tool_requests SET md_path = %s WHERE id = %s::uuid",
                        (rel, request_id),
                    )
                    conn2.commit()
                finally:
                    conn2.close()
        try:
            rebuild_inbox(user_id=user_id)
        except Exception:
            pass
        return {
            "ok": True,
            "id": request_id,
            "statut": new_st,
            "inbox": str(_INBOX_MD.relative_to(_SINDIA_ROOT)),
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def fulfill(
    user_id: str,
    request_id: str,
    *,
    tool_name: str,
    conditions: list[str] | None = None,
) -> dict[str, Any]:
    """Marque fulfilled, déplace md, seed triggers condition → tool."""
    ensure_schema()
    tool = (tool_name or "").strip()
    if not tool:
        return {"ok": False, "error": "tool_name requis"}
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id::text AS id, statut, md_path, name_slug, intent
            FROM tool_requests
            WHERE user_id = %s AND id = %s::uuid
            """,
            (user_id, request_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "introuvable"}
        if row["statut"] == "fulfilled":
            return {"ok": True, "statut": "fulfilled", "already": True}
        if row["statut"] == "rejected":
            return {"ok": False, "error": "demande rejetée"}

        md_path = row.get("md_path")
        new_md = md_path
        if md_path:
            src = _SINDIA_ROOT / md_path
            if src.exists() and src.parent.resolve() == _PENDING_DIR.resolve():
                _ensure_dirs()
                dest = _FULFILLED_DIR / src.name
                shutil.move(str(src), str(dest))
                new_md = str(dest.relative_to(_SINDIA_ROOT))

        conn.execute(
            """
            UPDATE tool_requests
            SET statut = 'fulfilled',
                decided_at = COALESCE(decided_at, CURRENT_TIMESTAMP),
                md_path = %s,
                context = coalesce(context, '{}'::jsonb)
                    || %s::jsonb
            WHERE id = %s::uuid
            """,
            (
                new_md,
                json.dumps({"fulfilled_tool": tool}, ensure_ascii=False),
                request_id,
            ),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    try:
        rebuild_inbox(user_id=user_id)
    except Exception:
        pass

    conds = list(conditions or [])
    if not conds:
        # dérive de name_slug / intent
        slug = row.get("name_slug") or tool
        conds = [norm_symbol(p) for p in slug.split("_") if len(p) > 2][:3]
        if not conds:
            conds = [norm_symbol(tool)]

    seeded = []
    for c in conds:
        if not c:
            continue
        add_tool_trigger(user_id, c, tool)
        seeded.append(bump_tool_trigger(user_id, c, tool, 0.15))

    return {
        "ok": True,
        "id": request_id,
        "statut": "fulfilled",
        "tool_name": tool,
        "conditions": conds,
        "triggers": seeded,
        "md_path": new_md,
        "inbox": str(_INBOX_MD.relative_to(_SINDIA_ROOT)),
    }


def is_tool_request_utterance(message: str) -> bool:
    m = (message or "").casefold()
    keys = (
        "besoin d'un outil",
        "besoin dun outil",
        "j'ai besoin d'un outil",
        "jai besoin d'un outil",
        "crée un outil",
        "cree un outil",
        "créer un outil",
        "creer un outil",
        "il me manque un outil",
        "il me manque un tool",
        "manque un tool",
        "manque un outil",
        "nouveau tool",
        "nouvel outil",
        "tool request",
        "demande d'outil",
        "demande doutil",
    )
    return any(k in m for k in keys)


def handle_utterance(user_id: str, message: str) -> dict[str, Any]:
    """Extrait intent depuis le message et propose une request."""
    raw = (message or "").strip()
    # après « pour » / « qui » / « : »
    intent = raw
    for sep in ("outil pour", "outil qui", "tool pour", "tool qui", ":", "—", "-"):
        if sep in raw.casefold():
            idx = raw.casefold().find(sep)
            intent = raw[idx + len(sep) :].strip() or raw
            break
    return propose_request(
        user_id,
        intent=intent[:240] or raw[:240],
        why=f"Demande explicite : {raw[:300]}",
        source="explicit",
        context={"message": raw[:500]},
        priority=7,
    )


def note_code_failure(
    user_id: str,
    *,
    message: str = "",
    path: str | None = None,
    error: str = "",
    kind: str = "discard",
) -> dict[str, Any] | None:
    """Après ≥2 échecs même path/message → propose_request."""
    key = f"{user_id}|{path or ''}|{(message or '')[:80]}"
    _FAIL_COUNTS[key] = int(_FAIL_COUNTS.get(key) or 0) + 1
    if _FAIL_COUNTS[key] < 2:
        return None
    intent = (
        f"outil pour fiabiliser {(path or 'code').split('/')[-1]} — "
        f"{(message or kind)[:100]}"
    )
    return propose_request(
        user_id,
        intent=intent,
        why=(
            f"Échecs code répétés ({kind}, n={_FAIL_COUNTS[key]}). "
            f"stderr: {(error or '')[:400]}"
        ),
        name_hint=f"fix_{(path or 'code').split('/')[-1]}",
        source="code_failure",
        context={"path": path, "message": message[:300], "error": error[:500]},
        priority=6,
    )


def note_missing_tool(
    user_id: str,
    tool_name: str,
    *,
    message: str = "",
) -> dict[str, Any] | None:
    name = (tool_name or "").strip()
    if not name:
        return None
    return propose_request(
        user_id,
        intent=f"Implémenter l'outil `{name}` manquant au registre",
        why=f"Dispatch a cité `{name}` absent de TOOL_FUNCS. msg: {message[:200]}",
        name_hint=name,
        source="missing_tool",
        context={"tool_name": name, "message": message[:400]},
        priority=8,
    )
