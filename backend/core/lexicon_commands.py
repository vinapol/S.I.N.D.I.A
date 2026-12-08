"""Commandes chat lexiques (L2) — gabarits, sans LLM."""

from __future__ import annotations

import re
from typing import Any

from core.lexicons import LEXICON_NAMES, get_lexicon

# Préfixe document (chatSendHelpers.ts) — jamais d'intent lexique.
_DOC_PREFIX_RE = re.compile(r"(?i)^\s*à\s+propos\s+du\s+document\s+[«\"]")

# Marqueurs de flux non humains (outil / web / agent / veille).
_NON_HUMAN_RE = re.compile(
    r"(?i)(?:^|\n)\s*(?:"
    r"<tool\b|</tool>|<system\b|donnees_non_fiables|"
    r"\[outil\]|\[tool_result\]|\[web_result\]|\[agent\]|"
    r"résultat\s+de\s+l['']outil|sortie\s+outil|"
    r"source\s*:\s*web:|veille\s*:"
    r")"
)

_ADD_RE = re.compile(
    r"(?i)^\s*(?:ajoute|ajouter|ajoutez)\s+(.+?)\s+"
    r"(?:à|au|aux|dans)\s+(.+?)\s*$"
)
_REMOVE_RE = re.compile(
    r"(?i)^\s*(?:retire|retirer|enlève|enlever|supprime|supprimer)\s+(.+?)\s+"
    r"(?:de|des|du|d')\s+(.+?)\s*$"
)
_SHOW_LEX_RE = re.compile(
    r"(?i)^\s*(?:montre|afficher?|liste)\s+(?:le\s+)?lexique\s+(\S+)\s*$"
)
_SHOW_CAND_RE = re.compile(
    r"(?i)^\s*(?:montre|afficher?|liste)\s+(?:les\s+)?candidates?"
    r"(?:\s+(?:de|du|pour)\s+(\S+))?\s*$"
)
_UNDO_RE = re.compile(
    r"(?i)^\s*annule\s+le\s+dernier\s+ajout(?:\s+de\s+lexique)?\s*$"
)
_ROLLBACK_RE = re.compile(
    r"(?i)^\s*(?:reviens|revenir)\s+[àa]\s+la\s+version\s+(\d+)\s+"
    r"(?:du\s+)?lexique\s+(\S+)\s*$"
)
_DECIDE_RE = re.compile(
    r"(?i)^\s*(valide|rejette|refuse|accepte)\s+la\s+candidate\s+(\d+)\s*$"
)

# Cible FR → (lexicon, groupe par défaut)
_TARGET_MAP: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"(?i)destinations?\s+impossibles?(?:\s*/\s*celestial)?"),
        "plan_infeasible",
        "celestial",
    ),
    (re.compile(r"(?i)plan_infeasible(?:\s*/\s*(\w+))?"), "plan_infeasible", "celestial"),
    (re.compile(r"(?i)c[eé]lestes?"), "plan_infeasible", "celestial"),
    (re.compile(r"(?i)\bespace\b"), "plan_infeasible", "space"),
    (re.compile(r"(?i)voyage(?:s)?(?:\s+dans\s+le\s+temps)?"), "plan_infeasible", "travel"),
    (re.compile(r"(?i)verbes?(?:\s+de\s+d[eé]duction)?|deduce_verbs"), "deduce_verbs", "singulier"),
    (re.compile(r"(?i)limites?(?:\s+connues)?|known_limits"), "known_limits", "static"),
    (
        re.compile(r"(?i)alias(?:\s+de\s+m[eé]triques?)?|simulate_metric_aliases|m[eé]triques?"),
        "simulate_metric_aliases",
        "ram_pct",
    ),
]


def is_document_context(message: str) -> bool:
    return bool(_DOC_PREFIX_RE.search(message or ""))


def is_non_human_flow(message: str) -> bool:
    return bool(_NON_HUMAN_RE.search(message or ""))


def lexicon_commands_allowed(message: str) -> bool:
    """True seulement pour un message brut humain sans contexte document."""
    if is_document_context(message):
        return False
    if is_non_human_flow(message):
        return False
    return True


def _resolve_target(raw: str) -> tuple[str, str] | None:
    text = (raw or "").strip().strip("«»\"'")
    if not text:
        return None
    # Forme lexique/groupe
    if "/" in text:
        left, right = text.split("/", 1)
        left, right = left.strip(), right.strip()
        if left in LEXICON_NAMES:
            return left, right
    for pat, lexicon, default_grp in _TARGET_MAP:
        m = pat.fullmatch(text) or pat.search(text)
        if m:
            grp = default_grp
            if m.lastindex and m.group(m.lastindex):
                grp = m.group(m.lastindex)
            return lexicon, grp
    # Nom de lexique seul
    key = text.casefold().replace("-", "_")
    if key in LEXICON_NAMES:
        # premier groupe
        from core.lexicons import LEXICON_GROUPS

        grps = sorted(LEXICON_GROUPS[key])
        return key, grps[0] if grps else "static"
    return None


def parse_lexicon_intent(message: str) -> tuple[str, dict] | None:
    """Retourne (LEXICON_EDIT|LEXICON_DECIDE, payload) ou None."""
    msg = (message or "").strip()
    if not msg or not lexicon_commands_allowed(msg):
        return None

    m = _DECIDE_RE.match(msg)
    if m:
        action = m.group(1).casefold()
        accept = action in {"valide", "accepte"}
        return "LEXICON_DECIDE", {
            "action": "accept" if accept else "reject",
            "short_id": int(m.group(2)),
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _UNDO_RE.match(msg)
    if m:
        return "LEXICON_EDIT", {
            "action": "undo_last",
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _ROLLBACK_RE.match(msg)
    if m:
        return "LEXICON_EDIT", {
            "action": "rollback",
            "to_version": int(m.group(1)),
            "lexicon": m.group(2).strip(),
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _SHOW_CAND_RE.match(msg)
    if m:
        return "LEXICON_EDIT", {
            "action": "list_candidates",
            "lexicon": (m.group(1) or "").strip() or None,
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _SHOW_LEX_RE.match(msg)
    if m:
        return "LEXICON_EDIT", {
            "action": "show_lexicon",
            "lexicon": m.group(1).strip(),
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _ADD_RE.match(msg)
    if m:
        value = m.group(1).strip().strip("«»\"'")
        target = _resolve_target(m.group(2))
        if not target:
            return None
        lexicon, grp = target
        return "LEXICON_EDIT", {
            "action": "add",
            "lexicon": lexicon,
            "grp": grp,
            "value": value,
            "text": msg,
            "content": msg,
            "query": None,
        }

    m = _REMOVE_RE.match(msg)
    if m:
        value = m.group(1).strip().strip("«»\"'")
        target = _resolve_target(m.group(2))
        if not target:
            return None
        lexicon, grp = target
        return "LEXICON_EDIT", {
            "action": "remove",
            "lexicon": lexicon,
            "grp": grp,
            "value": value,
            "text": msg,
            "content": msg,
            "query": None,
        }

    return None


def handle_lexicon_intent(user_id: str, intent: str, payload: dict) -> dict[str, Any]:
    """Exécute LEXICON_EDIT / LEXICON_DECIDE — réponses gabarit."""
    from core.lexicon_entries import (
        create_candidate,
        decide,
        list_entries,
        rollback,
        undo_last,
    )

    uid = (user_id or "").strip()
    if not uid:
        return {
            "ok": False,
            "reply": "Session requise pour les commandes de lexique.",
            "deterministic": True,
        }

    action = str(payload.get("action") or "")

    if intent == "LEXICON_DECIDE":
        sid = payload.get("short_id")
        accept = action == "accept"
        out = decide(uid, str(sid), accept=accept)
        return {
            "ok": bool(out.get("ok")),
            "reply": out.get("reply") or out.get("error") or "décision enregistrée",
            "lexicon_entry": out.get("entry"),
            "witness_report": out.get("witness_report"),
            "deterministic": True,
            **({} if out.get("ok") else {"error": out.get("error")}),
        }

    if action == "add":
        out = create_candidate(
            uid,
            lexicon=str(payload.get("lexicon")),
            grp=str(payload.get("grp")),
            value=str(payload.get("value")),
            op="add",
            source="user_chat",
            trigger={
                "kind": "user_message",
                "message": str(payload.get("text") or "")[:500],
            },
        )
        return {
            "ok": bool(out.get("ok")),
            "reply": out.get("reply") or out.get("error") or "candidate créée",
            "lexicon_entry": out.get("entry"),
            "deterministic": True,
            **({} if out.get("ok") else {"error": out.get("error")}),
        }

    if action == "remove":
        out = create_candidate(
            uid,
            lexicon=str(payload.get("lexicon")),
            grp=str(payload.get("grp")),
            value=str(payload.get("value")),
            op="remove",
            source="user_chat",
            trigger={
                "kind": "user_message",
                "message": str(payload.get("text") or "")[:500],
            },
        )
        return {
            "ok": bool(out.get("ok")),
            "reply": out.get("reply") or out.get("error") or "candidate créée",
            "lexicon_entry": out.get("entry"),
            "deterministic": True,
            **({} if out.get("ok") else {"error": out.get("error")}),
        }

    if action == "list_candidates":
        lexicon = payload.get("lexicon")
        rows = list_entries(
            uid,
            lexicon=str(lexicon) if lexicon else None,
            statut="pending",
            limit=50,
        )
        if not rows:
            return {
                "ok": True,
                "reply": "Aucune candidate en attente.",
                "candidates": [],
                "deterministic": True,
            }
        lines = ["Candidates en attente :"]
        for e in rows:
            lines.append(
                f"• n° {e['short_id']} — {e['op']} « {e['value']} » "
                f"→ {e['lexicon']}/{e['grp']} (source={e['source']})"
            )
        return {
            "ok": True,
            "reply": "\n".join(lines),
            "candidates": rows,
            "deterministic": True,
        }

    if action == "show_lexicon":
        name = str(payload.get("lexicon") or "").strip()
        # alias
        aliases = {
            "destinations": "plan_infeasible",
            "impossibles": "plan_infeasible",
            "verbes": "deduce_verbs",
            "limites": "known_limits",
            "alias": "simulate_metric_aliases",
            "metriques": "simulate_metric_aliases",
        }
        name = aliases.get(name.casefold(), name)
        if name not in LEXICON_NAMES:
            return {
                "ok": False,
                "reply": f"Lexique inconnu : {name}.",
                "deterministic": True,
                "error": "lexique_inconnu",
            }
        lex = get_lexicon(name, uid)
        lines = [
            f"Lexique {name} (base v{lex.base_version}, user v{lex.user_version}) :"
        ]
        for grp in sorted(lex.groups.keys()):
            vals = lex.group_list(grp)
            preview = ", ".join(vals[:12])
            more = f" … (+{len(vals) - 12})" if len(vals) > 12 else ""
            lines.append(f"• {grp} ({len(vals)}) : {preview}{more}")
        return {
            "ok": True,
            "reply": "\n".join(lines),
            "lexicon": name,
            "user_version": lex.user_version,
            "deterministic": True,
        }

    if action == "undo_last":
        out = undo_last(uid)
        return {
            "ok": bool(out.get("ok")),
            "reply": out.get("reply") or out.get("error") or "annulé",
            "lexicon_entry": out.get("entry"),
            "deterministic": True,
            **({} if out.get("ok") else {"error": out.get("error")}),
        }

    if action == "rollback":
        out = rollback(
            uid,
            str(payload.get("lexicon") or ""),
            int(payload.get("to_version") or 0),
        )
        return {
            "ok": bool(out.get("ok")),
            "reply": out.get("reply") or out.get("error") or "rollback",
            "retired": out.get("retired"),
            "deterministic": True,
            **({} if out.get("ok") else {"error": out.get("error")}),
        }

    return {
        "ok": False,
        "reply": "Commande de lexique non reconnue.",
        "deterministic": True,
        "error": "action_inconnue",
    }
