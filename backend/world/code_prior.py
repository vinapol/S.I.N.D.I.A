"""Prior code — snippets prouvés + leçons loop_learn + faits code:*.

Le graphe Neo4j n'embarque plus l'AST (purge) : la connaissance code utile
vit dans snippet_store, facts source=code:*, et loop:code.
"""

from __future__ import annotations

import re
from typing import Any

from db import get_connection


def _tokens(text: str) -> set[str]:
    toks = {w.casefold() for w in re.split(r"\W+", text or "") if len(w) >= 3}
    return toks


def _project_brief(user_id: str) -> str:
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id)
        if not proj:
            return ""
        return (
            f"Projet actif : {proj.get('name')} "
            f"(stack={proj.get('stack') or '?'}, root={proj.get('root_path')})"
        )
    except Exception:
        return ""


def _snippet_lines(user_id: str, message: str, *, limit: int = 2) -> list[str]:
    try:
        from exploration.snippet_store import find_matching_snippets

        hits = find_matching_snippets(user_id, message, limit=limit, min_score=1)
    except Exception:
        return []
    lines: list[str] = []
    for h in hits or []:
        sujet = h.get("sujet") or h.get("id") or "?"
        lang = h.get("langage") or "python"
        code = (h.get("code") or "").strip()
        if not code:
            continue
        preview = code if len(code) <= 600 else code[:600] + "\n…"
        lines.append(f"Snippet « {sujet} » ({lang}) :\n```{lang}\n{preview}\n```")
    return lines


def _code_fact_lines(user_id: str, message: str, *, limit: int = 5) -> list[str]:
    """Faits mémoire issus de l'exploration code, filtrés sur la demande."""
    tokens = _tokens(message)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT content, source
            FROM facts
            WHERE user_id = %s
              AND (
                source LIKE 'code:%%'
                OR tags && ARRAY['code']::text[]
              )
              AND source NOT LIKE 'loop:%%'
            ORDER BY created_at DESC
            LIMIT 80
            """,
            (user_id,),
        ).fetchall()
    except Exception:
        return []
    finally:
        conn.close()

    scored: list[tuple[int, str]] = []
    for r in rows or []:
        content = str(r.get("content") or "").strip()
        if not content:
            continue
        low = content.casefold()
        score = sum(1 for t in tokens if t in low) if tokens else 0
        # garder un peu de contexte projet même sans match fort
        if score == 0 and tokens:
            continue
        src = str(r.get("source") or "")
        line = content if len(content) <= 220 else content[:220] + "…"
        if src.startswith("code:"):
            line = f"[{src.removeprefix('code:')}] {line}"
        scored.append((score, line))
    scored.sort(key=lambda x: -x[0])
    return [s[1] for s in scored[:limit]]


def _learn_block(user_id: str) -> str:
    """Leçons code seulement (évite le filet trop large de load_prior)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT content FROM facts
            WHERE user_id = %s
              AND (
                source = 'loop:code'
                OR (source LIKE 'loop:%%' AND tags && ARRAY['code']::text[])
              )
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (user_id,),
        ).fetchall()
        facts = [str(r.get("content") or "").strip() for r in (rows or []) if r.get("content")]
    except Exception:
        facts = []
    finally:
        conn.close()
    # Filtre résidu mail / triage collé par erreur
    facts = [
        f
        for f in facts
        if not re.search(r"(?i)\b(triage|inbox|archiv|pub\(s\)|mail)\b", f)
    ]
    if not facts:
        return ""
    lines = ["Leçons récentes (code) :"]
    for f in facts[:3]:
        lines.append(f"- {f}")
    return "\n".join(lines)


def build_code_prior(user_id: str, message: str) -> dict[str, Any]:
    """Agrège le prior code pour prompts / réponses."""
    proj = _project_brief(user_id)
    snippets = _snippet_lines(user_id, message, limit=2)
    facts = _code_fact_lines(user_id, message, limit=5)
    learn = _learn_block(user_id)
    weight_lines: list[str] = []
    weight_reasons: list[str] = []
    compose_lines: list[str] = []
    try:
        from world.code_learn import extract_important, score_from_weights
        from session.projects import get_active_project

        p = get_active_project(user_id) or {}
        items = extract_important(
            message=message,
            path=None,
            project_name=p.get("name"),
        )
        sw = score_from_weights(user_id, items)
        weight_lines = list(sw.get("lines") or [])
        weight_reasons = list(sw.get("reasons") or [])
    except Exception:
        pass
    try:
        from world.compose_graph import prior_compose_lines

        compose_lines = prior_compose_lines(user_id, message, limit=4)
    except Exception:
        pass
    return {
        "project": proj,
        "snippets": snippets,
        "facts": facts,
        "learn": learn,
        "weights": weight_lines,
        "weight_reasons": weight_reasons,
        "compose_rules": compose_lines,
        "ok": True,
    }


def prior_prompt_block(prior: dict[str, Any] | None, *, max_chars: int = 3500) -> str:
    """Bloc texte injectable dans un prompt LLM code."""
    if not prior:
        return ""
    parts: list[str] = []
    if prior.get("project"):
        parts.append(str(prior["project"]))
    if prior.get("learn"):
        parts.append(str(prior["learn"]))
        parts.append("Tiens compte de ces leçons (sans coller de journal brut).")
    if prior.get("weights"):
        parts.append("Poids graphe (outils / modules / patterns déjà renforcés) :")
        parts.extend(prior["weights"])
    if prior.get("compose_rules"):
        parts.append("Règles de composition (A ∪ B ⇒ C) :")
        parts.extend(prior["compose_rules"])
    if prior.get("facts"):
        parts.append("Souvenirs code liés :")
        for f in prior["facts"]:
            parts.append(f"- {f}")
    if prior.get("snippets"):
        parts.append("Briques prouvées proches :")
        parts.extend(prior["snippets"])
    text = "\n".join(parts).strip()
    if len(text) > max_chars:
        return text[: max_chars - 1] + "…"
    return text


def recall_code_lines(user_id: str, message: str, *, limit: int = 6) -> list[dict]:
    """Lignes pour recall/chitchat quand la question touche au code."""
    prior = build_code_prior(user_id, message)
    rows: list[dict] = []
    if prior.get("project"):
        rows.append({"content": prior["project"], "source": "projet", "provenance": "code"})
    for f in prior.get("facts") or []:
        rows.append({"content": f, "source": "code", "provenance": "code"})
    for s in prior.get("snippets") or []:
        # une ligne courte pour le chat
        first = s.split("\n", 1)[0]
        rows.append({"content": first, "source": "snippet", "provenance": "code"})
    if prior.get("learn"):
        rows.append(
            {
                "content": prior["learn"].split("\n")[0][:200],
                "source": "loop:code",
                "provenance": "code",
            }
        )
    return rows[:limit]
