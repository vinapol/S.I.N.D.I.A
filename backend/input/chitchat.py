"""Réponse conversationnelle (CHITCHAT) — LLM traducteur de données ancrées."""

from __future__ import annotations

import os
import re
from typing import Any

from input.ollama_chat import ollama_chat
from input.persona import CHITCHAT_PROMPT
from core.identity import DEFAULT_USER_ID

# Fenêtre courte dans le prompt — l'historique UI/SQL n'est pas tronqué ici.
_PROMPT_WINDOW = int(os.getenv("CHAT_PROMPT_WINDOW", "8"))

_TRANSLATOR_RULES = """
Rôle sortie : tu es un TRADUCTEUR, pas une source de vérité.
Tu reformules UNIQUEMENT les faits / résultats fournis ci-dessous.
Interdit d'inventer projets, liens, chiffres, compétences ou événements absents
des blocs « Faits du graphe » / « Faits ancrés » / briefing.
Si aucune donnée utile : dis-le en une phrase, sans inventer.
"""

# Small talk → ne pas forcer briefing / pivot pro.
_SOCIAL_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:salut|hey|coucou|bonjour|bonsoir|hello)\b|"
    r"ça\s*va|comment\s*(?:ça\s*)?va|comment\s*vas[- ]tu|"
    r"\b(?:soirée|café|papoter|discuter)\b|"
    r"rien\s+de\s+(?:précis|sérieux)|juste\s+(?:discut|parler|papoter)|"
    r"comme\s+si\s+on\s+(?:prenait|était)|"
    r"t['’]?as\s+passé|journée\s+chargée|"
    r"truc\s+léger|raconte[- ]moi|pas\s+de\s+projets|"
    r"comment\s+tu\s+te\s+sens"
    r")"
)

_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")


def _is_social(message: str) -> bool:
    return bool(_SOCIAL_RE.search(message or ""))


def _fact_id(f: dict[str, Any]) -> str | None:
    for k in ("id", "fact_id"):
        v = f.get(k)
        if v:
            return str(v)
    return None


def filter_grounded_memory_facts(
    user_id: str,
    memory_facts: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Garde graphe + faits SQL ayant un fact_graph_links."""
    if not memory_facts:
        return []
    graphish: list[dict[str, Any]] = []
    sqlish: list[dict[str, Any]] = []
    for f in memory_facts:
        src = (f.get("source") or "").casefold()
        content = (f.get("content") or "").strip()
        if not content:
            continue
        if src in {"graphe", "graph"} or "vérifié par le graphe" in content.casefold():
            graphish.append(f)
        else:
            sqlish.append(f)
    ids = [_fact_id(f) for f in sqlish]
    ids = [i for i in ids if i]
    linked: set[str] = set()
    if ids:
        try:
            from memory.fact_graph_links import fact_ids_with_links

            linked = fact_ids_with_links(user_id, ids)
        except Exception:
            linked = set()
    grounded_sql = []
    for f in sqlish:
        fid = _fact_id(f)
        if fid and fid in linked:
            grounded_sql.append(f)
        # Sans id : on n'injecte pas (pas vérifiable)
    return graphish + grounded_sql


def _build_messages(
    message: str,
    user_id: str,
    history: list[dict[str, Any]] | None,
    memory_facts: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    social = _is_social(message)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": CHITCHAT_PROMPT},
        {"role": "system", "content": _TRANSLATOR_RULES.strip()},
        {
            "role": "system",
            "content": f"Interlocuteur: user_id={user_id}",
        },
    ]

    grounded = filter_grounded_memory_facts(user_id, memory_facts)
    if grounded and not social:
        graph_lines: list[str] = []
        other_lines: list[str] = []
        for f in grounded[:12]:
            content = (f.get("content") or "").strip()
            if not content:
                continue
            score = f.get("score")
            extra = f" (score {score:.2f})" if isinstance(score, (int, float)) else ""
            line = f"- {content}{extra}"
            src = (f.get("source") or "").casefold()
            if src in {"graphe", "graph"} or "vérifié par le graphe" in content.casefold():
                graph_lines.append(line)
            else:
                other_lines.append(line)
        if graph_lines:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "Faits du graphe (source de vérité — traduire, ne pas inventer) :\n"
                        + "\n".join(graph_lines)
                    ),
                }
            )
        if other_lines:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "Faits mémoire ancrés au graphe (citer seulement si pertinent) :\n"
                        + "\n".join(other_lines)
                    ),
                }
            )

    if not social:
        try:
            from world.briefing import consume_pending_for_chat

            briefing = consume_pending_for_chat(user_id)
            if briefing:
                messages.append(
                    {
                        "role": "system",
                        "content": (
                            "Briefing système à mentionner naturellement en 1–2 phrases "
                            "(ne pas inventer d'autres actions) :\n"
                            + briefing
                        ),
                    }
                )
        except Exception:
            pass

    recent = [
        t
        for t in (history or [])
        if t.get("role") in {"user", "assistant"} and (t.get("content") or "").strip()
    ][-max(2, _PROMPT_WINDOW) :]
    for turn in recent:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    if (
        not messages
        or messages[-1].get("role") != "user"
        or messages[-1].get("content") != message
    ):
        messages.append({"role": "user", "content": message})

    return messages


def _verify_against_facts(reply: str, memory_facts: list[dict[str, Any]] | None) -> str:
    """Si un gros chiffre n'apparaît dans aucun fait fourni → adoucir."""
    blob = "\n".join(
        (f.get("content") or "") for f in (memory_facts or []) if isinstance(f, dict)
    )
    allowed = set(_NUMBER_RE.findall(blob))
    if not allowed:
        return reply
    for m in _NUMBER_RE.finditer(reply or ""):
        num = m.group(0)
        norm = num.replace(" ", "").replace(",", ".")
        if num in allowed or norm in allowed:
            continue
        try:
            iv = int(float(norm))
            if 1 <= iv <= 20:
                continue
            if str(iv) in allowed:
                continue
        except ValueError:
            pass
        # Chiffre inventé : on garde la reply mais on ne force pas un template ici
        # (pas de result tool) — tronquer n'est pas idéal ; signal soft via suffixe.
        return (reply or "").rstrip() + (
            "\n\n(NB : certains chiffres n'étaient pas dans les faits fournis — "
            "à vérifier sur le graphe.)"
        )
    return reply


def chitchat(
    message: str,
    user_id: str = DEFAULT_USER_ID,
    history: list[dict[str, Any]] | None = None,
    memory_facts: list[dict[str, Any]] | None = None,
) -> dict:
    grounded = filter_grounded_memory_facts(user_id, memory_facts)
    try:
        reply = ollama_chat(
            _build_messages(message, user_id, history, grounded),
            role="chitchat",
            temperature=0.4,
            think=False,
            timeout=90.0,
        ).strip()
        reply = _verify_against_facts(reply, grounded)
        return {"ok": True, "reply": reply, "grounded_facts": len(grounded)}
    except Exception as e:
        return {"ok": False, "reply": f"Chitchat échoué : {e}"}
