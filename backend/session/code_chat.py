"""Chat technique de l'éditeur Code — coder model, historique SQL, fenêtre courte."""

from __future__ import annotations

import os
import re
from typing import Any

from db import get_connection
from input.ollama_chat import ollama_chat
from input.ollama_runtime import ensure_mode

_WINDOW = int(os.getenv("CODE_CHAT_WINDOW", "6"))
_CTX_CHARS = int(os.getenv("CODE_CTX_CHARS", "7000"))
_SUMMARY_EVERY = int(os.getenv("CODE_CHAT_SUMMARY_EVERY", "10"))
_RELOAD_HITS = int(os.getenv("CODE_CHAT_RELOAD_HITS", "3"))
# 7b sur CPU dépasse souvent 120s (cold load + génération) → 300s par défaut
_CHAT_TIMEOUT = float(os.getenv("CODE_CHAT_TIMEOUT", "300"))


def _row(r: Any) -> dict:
    return dict(r) if not isinstance(r, dict) else r


def append_turn(
    user_id: str,
    session_id: str,
    role: str,
    content: str,
    path: str | None = None,
) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO code_chat_turns (user_id, session_id, role, content, path)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id::text AS id, role, content, path, created_at
            """,
            (user_id, session_id, role, content, path),
        ).fetchone()
        conn.commit()
        out = _row(row)
        if out.get("created_at") and hasattr(out["created_at"], "isoformat"):
            out["created_at"] = out["created_at"].isoformat()
        return {"ok": True, "turn": out}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_turns(user_id: str, session_id: str, limit: int = 200) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id::text AS id, role, content, path, created_at
            FROM code_chat_turns
            WHERE user_id = %s AND session_id = %s AND role <> 'summary'
            ORDER BY created_at ASC
            LIMIT %s
            """,
            (user_id, session_id, max(1, min(limit, 500))),
        ).fetchall()
        data = []
        for r in rows or []:
            d = _row(r)
            if d.get("created_at") and hasattr(d["created_at"], "isoformat"):
                d["created_at"] = d["created_at"].isoformat()
            data.append(d)
        return {"ok": True, "data": data, "count": len(data)}
    except Exception as e:
        return {"ok": False, "error": str(e), "data": []}
    finally:
        conn.close()


def get_summary(user_id: str, session_id: str) -> str:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT summary FROM code_chat_summaries
            WHERE user_id = %s AND session_id = %s
            """,
            (user_id, session_id),
        ).fetchone()
        return str((_row(row) if row else {}).get("summary") or "").strip()
    except Exception:
        return ""
    finally:
        conn.close()


def save_summary(user_id: str, session_id: str, summary: str, turns_covered: int) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO code_chat_summaries (user_id, session_id, summary, turns_covered, updated_at)
            VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (user_id, session_id) DO UPDATE SET
              summary = EXCLUDED.summary,
              turns_covered = EXCLUDED.turns_covered,
              updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, session_id, summary, turns_covered),
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def reload_code_context(user_id: str, session_id: str, query: str) -> list[dict]:
    """Recharge 2–4 tours anciens pertinents (mots-clés), hors fenêtre récente."""
    tokens = {t.casefold() for t in re.split(r"\W+", query or "") if len(t) >= 3}
    if not tokens:
        return []
    hist = list_turns(user_id, session_id, limit=200).get("data") or []
    if len(hist) <= _WINDOW:
        return []
    older = hist[: -_WINDOW]
    scored: list[tuple[int, dict]] = []
    for t in older:
        if t.get("role") not in {"user", "assistant"}:
            continue
        blob = (t.get("content") or "").casefold()
        score = sum(1 for tok in tokens if tok in blob)
        if score:
            scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    return [t for _, t in scored[:_RELOAD_HITS]]


def _file_excerpt(path: str | None, content: str | None, selection: str | None) -> str:
    if selection and selection.strip():
        sel = selection.strip()
        if len(sel) > _CTX_CHARS:
            sel = sel[:_CTX_CHARS] + "\n…"
        return f"Sélection dans `{path or '?'}` :\n```\n{sel}\n```"
    raw = (content or "").strip()
    if not raw:
        return ""
    if len(raw) > _CTX_CHARS:
        half = _CTX_CHARS // 2
        raw = raw[:half] + "\n…\n" + raw[-half:]
    return f"Fichier ouvert `{path or '?'}` :\n```\n{raw}\n```"


def _maybe_roll_summary(user_id: str, session_id: str) -> None:
    turns = list_turns(user_id, session_id, limit=500).get("data") or []
    n = len(turns)
    if n < _SUMMARY_EVERY or n % _SUMMARY_EVERY != 0:
        return
    # Résumé des tours hors fenêtre
    older = turns[: -_WINDOW]
    if not older:
        return
    blob = "\n".join(
        f"{t.get('role')}: {(t.get('content') or '')[:400]}" for t in older[-20:]
    )
    prev = get_summary(user_id, session_id)
    prompt = (
        "Résume en français, 8–12 lignes max, les points techniques utiles "
        "(fichiers, décisions, patches) pour un chat code ultérieur.\n"
        f"Résumé précédent:\n{prev or '(aucun)'}\n\nÉchanges:\n{blob}"
    )
    try:
        ensure_mode("code")
        summary = ollama_chat(
            [{"role": "user", "content": prompt}],
            role="code",
            temperature=0.2,
            timeout=90.0,
            skip_mode_switch=True,
        )
        save_summary(user_id, session_id, summary, n)
    except Exception:
        pass


_FILE_BLOCK_RE = re.compile(
    r"(?im)^FILE:\s*([^\s\n]+)\s*\n```(?:[\w.+-]*)?\n([\s\S]*?)```"
)
_CREATE_FILE_RE = re.compile(
    r"(?i)\b(cr[eé]e[rs]?|cr[eé]er|ajoute[rs]?|nouve(?:au|lle)|write|g[eé]n[eè]re[rs]?)\b"
    r".{0,40}\b(fichier|file|route)\b"
    r"|main\.py|app\.py|index\.(ts|tsx|js)|routes?\.(py|ts)"
)
_README_ROUTES_RE = re.compile(
    r"(?is)(readme|document).{0,100}(route|endpoint|api)|"
    r"(route|endpoint|api).{0,100}(readme|document)|"
    r"mets?\s+[àa]\s+jour\s+le\s+readme|"
    r"note\s+les?\s+routes?"
)
_FLASK_ROUTE_RE = re.compile(
    r"""@app\.route\(\s*['\"]([^'\"]+)['\"](?:\s*,\s*methods\s*=\s*\[([^\]]+)\])?""",
    re.I,
)
_FASTAPI_ROUTE_RE = re.compile(
    r"""@app\.(get|post|put|patch|delete|options|head)\(\s*['\"]([^'\"]+)['\"]""",
    re.I,
)


def _extract_file_writes(reply: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in _FILE_BLOCK_RE.finditer(reply or ""):
        rel = (m.group(1) or "").strip().strip("`\"'")
        body = m.group(2) or ""
        if rel and body.strip():
            out.append((rel, body if body.endswith("\n") else body + "\n"))
    return out


def _strip_code_from_reply(reply: str, *, wrote: bool) -> str:
    """Retire les blocs FILE:/``` du texte affiché quand le fichier est déjà écrit."""
    text = reply or ""
    text = _FILE_BLOCK_RE.sub("", text)
    if wrote:
        text = re.sub(r"```(?:[\w.+-]*)?\n[\s\S]*?```", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def _guess_target_from_message(message: str) -> str | None:
    m = re.search(
        r"(?i)\b([\w./\-]+\.(?:py|ts|tsx|js|jsx|md|json|css|html|sql|toml|yml|yaml))\b",
        message or "",
    )
    return m.group(1) if m else None


def _apply_writes(user_id: str, writes: list[tuple[str, str]]) -> list[dict[str, Any]]:
    from tools.file_ops import create_file

    results: list[dict[str, Any]] = []
    for rel, body in writes:
        res = create_file(user_id=user_id, path=rel, content=body, append=False)
        results.append(
            {
                "path": rel,
                "abs": res.get("path"),
                "ok": bool(res.get("ok")),
                "error": res.get("error"),
            }
        )
    return results


def _read_project_file(user_id: str, rel: str) -> str | None:
    from tools.file_ops import read_local_file

    res = read_local_file(user_id, rel, max_chars=200_000)
    if not res.get("ok"):
        return None
    data = res.get("data") or []
    if data and isinstance(data[0], dict):
        return str(data[0].get("text") or "")
    return str(res.get("text") or "") or None


def extract_http_routes(source: str) -> list[dict[str, str]]:
    """Routes Flask/FastAPI depuis le source (déterministe)."""
    routes: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for m in _FLASK_ROUTE_RE.finditer(source or ""):
        path = m.group(1)
        methods_raw = (m.group(2) or "GET").replace("'", "").replace('"', "")
        methods = ",".join(x.strip().upper() for x in methods_raw.split(",") if x.strip())
        key = (methods or "GET", path)
        if key in seen:
            continue
        seen.add(key)
        routes.append({"methods": methods or "GET", "path": path})
    for m in _FASTAPI_ROUTE_RE.finditer(source or ""):
        methods = m.group(1).upper()
        path = m.group(2)
        key = (methods, path)
        if key in seen:
            continue
        seen.add(key)
        routes.append({"methods": methods, "path": path})
    return routes


def _build_readme_with_routes(existing: str, routes: list[dict[str, str]]) -> str:
    head = (existing or "").strip()
    # Retire une ancienne section Routes si présente
    head = re.sub(
        r"(?is)\n##\s*Routes?\b.*?(?=\n##\s|\Z)",
        "",
        head,
    ).rstrip()
    lines = [
        "",
        "## Routes",
        "",
        "| Méthode | Chemin |",
        "|---------|--------|",
    ]
    for r in routes:
        lines.append(f"| `{r['methods']}` | `{r['path']}` |")
    section = "\n".join(lines) + "\n"
    if not head:
        head = "# Projet\n"
    return head + "\n" + section


def _try_readme_routes_fast(
    *,
    user_id: str,
    message: str,
    path: str | None,
    file_content: str | None,
) -> dict[str, Any] | None:
    """Sans LLM : documente les routes de main.py dans le README."""
    if not _README_ROUTES_RE.search(message or ""):
        return None
    source = ""
    # Priorité : contenu ouvert si c'est main/app
    open_name = (path or "").rsplit("/", 1)[-1].lower()
    if file_content and open_name in {"main.py", "app.py"}:
        source = file_content
    if not source:
        for cand in ("main.py", "app.py"):
            source = _read_project_file(user_id, cand) or ""
            if source:
                break
    if not source:
        return None
    routes = extract_http_routes(source)
    if not routes:
        return None
    existing = _read_project_file(user_id, "README.md") or ""
    body = _build_readme_with_routes(existing, routes)
    written = _apply_writes(user_id, [("README.md", body)])
    names = ", ".join(f"`{r['methods']} {r['path']}`" for r in routes)
    reply = (
        f"README mis à jour avec {len(routes)} route(s) : {names}.\n\n"
        "✓ Fichier(s) écrit(s) : README.md"
    )
    return {
        "ok": True,
        "reply": reply,
        "mode": "code",
        "model": "déterministe",
        "fast_path": "readme_routes",
        "window": _WINDOW,
        "reloaded": 0,
        "has_summary": False,
        "written": written,
    }


def _friendly_timeout_error(exc: Exception) -> str:
    msg = str(exc) or type(exc).__name__
    low = msg.casefold()
    if "timed out" in low or "timeout" in low:
        return (
            f"Délai dépassé ({int(_CHAT_TIMEOUT)}s) : le modèle coder "
            f"({os.getenv('LLM_MODEL_CODE') or os.getenv('CODER_MODEL') or 'coder'}) "
            "est trop lent (souvent CPU / cold load). "
            "Réessaie, ou allège la demande (fichier ciblé, plus court)."
        )
    return msg


def code_chat(
    *,
    user_id: str,
    session_id: str,
    message: str,
    path: str | None = None,
    file_content: str | None = None,
    selection: str | None = None,
) -> dict[str, Any]:
    message = (message or "").strip()
    if not message:
        return {"ok": False, "error": "message vide"}

    append_turn(user_id, session_id, "user", message, path=path)

    # Fast-path README + routes : évite un timeout LLM inutile
    fast = _try_readme_routes_fast(
        user_id=user_id,
        message=message,
        path=path,
        file_content=file_content,
    )
    if fast:
        append_turn(user_id, session_id, "assistant", fast.get("reply") or "", path=path)
        return fast

    ensure_mode("code", warm=False)

    summary = get_summary(user_id, session_id)
    hist = list_turns(user_id, session_id, limit=200).get("data") or []
    window = [t for t in hist if t.get("role") in {"user", "assistant"}][-_WINDOW:]
    reloaded = reload_code_context(user_id, session_id, message)
    excerpt = _file_excerpt(path, file_content, selection)
    wants_file = bool(_CREATE_FILE_RE.search(message))
    guess = _guess_target_from_message(message)

    system_parts = [
        "Tu es l'assistant code de S.I.N.D.I.A. Réponds en français.",
        "Si on te demande de créer/modifier un fichier, tu DOIS écrire le fichier "
        "via ce format exact (un bloc par fichier), sans omettre le marqueur FILE:",
        "FILE: chemin/relatif.ext\n```lang\n…contenu complet…\n```",
        "Le chemin est relatif à la racine du projet code actif.",
        "IMPORTANT : après le(s) bloc(s) FILE, réponds UNIQUEMENT par un court message "
        "(1–2 phrases). N'affiche PAS le code dans le texte du chat, ne le répète pas, "
        "pas de tutoriel. Le fichier s'ouvre dans l'éditeur.",
        "Ne propose pas seulement du code dans le chat : utilise FILE: pour l'écrire.",
        "Reste concis : réponses courtes, pas de pavés.",
    ]
    if wants_file and guess:
        system_parts.append(f"Fichier cible probable : {guess}")
    if summary:
        system_parts.append(f"Résumé de session (passé hors fenêtre):\n{summary}")
    if reloaded:
        bits = "\n".join(
            f"- {t.get('role')}: {(t.get('content') or '')[:350]}" for t in reloaded
        )
        system_parts.append(f"Tours rechargés (pertinents):\n{bits}")
    if excerpt:
        system_parts.append(excerpt)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "\n\n".join(system_parts)}
    ]
    for t in window:
        messages.append(
            {"role": t["role"], "content": t.get("content") or ""}
        )

    try:
        reply = ollama_chat(
            messages,
            role="code",
            temperature=0.2,
            timeout=_CHAT_TIMEOUT,
            skip_mode_switch=True,
        )
    except Exception as e:
        return {"ok": False, "error": _friendly_timeout_error(e), "mode": "code"}

    writes = _extract_file_writes(reply)
    # Filet : demande de création + une seule fence → écrire sur le chemin deviné
    if not writes and wants_file and guess:
        m = re.search(r"```(?:[\w.+-]*)?\n([\s\S]*?)```", reply or "")
        if m and m.group(1).strip():
            writes = [(guess, m.group(1) if m.group(1).endswith("\n") else m.group(1) + "\n")]

    written = _apply_writes(user_id, writes) if writes else []
    ok_paths = [w["path"] for w in written if w.get("ok")] if written else []
    bad = [w for w in written if not w.get("ok")] if written else []

    if written:
        reply = _strip_code_from_reply(reply or "", wrote=bool(ok_paths))
        if ok_paths and not reply.strip():
            names = ", ".join(ok_paths)
            reply = f"C’est fait — {names} est prêt dans l’éditeur."
        note_parts: list[str] = []
        if ok_paths:
            note_parts.append("✓ Fichier(s) écrit(s) : " + ", ".join(ok_paths))
        if bad:
            note_parts.append(
                "✗ Échec : "
                + ", ".join(f"{w['path']} ({w.get('error')})" for w in bad)
            )
        if note_parts:
            reply = (reply.strip() + "\n\n" + "\n".join(note_parts)).strip()

    append_turn(user_id, session_id, "assistant", reply, path=path)
    _maybe_roll_summary(user_id, session_id)

    return {
        "ok": True,
        "reply": reply,
        "mode": "code",
        "model": os.getenv("LLM_MODEL_CODE") or os.getenv("CODER_MODEL"),
        "window": _WINDOW,
        "reloaded": len(reloaded),
        "has_summary": bool(summary),
        "written": written,
    }
