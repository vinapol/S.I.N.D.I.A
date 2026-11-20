"""Garde-fous déterministes post-LLM (cas ambigus fréquents)."""

from __future__ import annotations

import re

_REMEMBER_RE = re.compile(
    r"(?i)^\s*(note\s+que|note\s*:|enregistre\s+que|retiens\s+que|"
    r"souviens[- ]toi\s+que|mémorise\s+que)\b"
)
_RECALL_RE = re.compile(
    r"(?i)\b(tu te souviens|rappelle[- ]moi|quel(?:le)?\s+(?:est\s+)?mon\b|"
    r"c['’]était\s+quoi)\b"
)
_INSTANCE_RE = re.compile(
    r"(?i)^\s*(.+?)\s+est\s+(?:un|une|des)\s+(.+?)\s*\??\s*$"
)
_SUBSET_RE = re.compile(
    r"(?i)^\s*les\s+(.+?)\s+sont\s+(?:des|de\s+la|du)\s+(.+?)\s*\.?\s*$"
)
_DEDUCE_RE = re.compile(
    r"(?i)^\s*est[- ]ce\s+que\s+(.+?)\s+est\s+(?:un|une|des)?\s*(.+?)\s*\??\s*$"
)
_SEARCH_RE = re.compile(
    r"(?i)^\s*(?:cherche|recherche|google|search)\s+(?:sur\s+(?:le\s+)?web\s+)?"
    r"(?:moi\s+)?(.+)$"
)
_FILL_RE = re.compile(
    r"(?i)\b(remplis?\s+les\s+relations|extrais?\s+les\s+(?:ensembles|relations)|"
    r"mets?\s+[àa]\s+jour\s+le\s+graphe|alimente\s+le\s+graphe)\b"
)


def singularize(s: str) -> str:
    t = (s or "").strip()
    if len(t) > 3 and t.endswith("s") and not t.endswith(("us", "is", "ss", "ois")):
        return t[:-1]
    return t


def correct_intent(message: str, intent: str, payload: dict) -> tuple[str, dict]:
    out = dict(payload)
    msg = message or ""

    if _REMEMBER_RE.search(msg) and intent in {"RECALL", "CHITCHAT"}:
        intent = "REMEMBER"
        if not out.get("content"):
            parts = _REMEMBER_RE.split(msg.strip(), maxsplit=1)
            out["content"] = (parts[-1] if parts else msg).strip() or msg
            out["query"] = None
    elif _RECALL_RE.search(msg) and intent == "REMEMBER":
        intent = "RECALL"
        if not out.get("query"):
            out["query"] = msg
            out["content"] = None

    if _FILL_RE.search(msg) and intent in {"SEARCH_WEB", "CHITCHAT", "REMEMBER"}:
        intent = "FILL_RELATIONS"
        if not out.get("content") and not out.get("query"):
            out["content"] = msg
    elif _SEARCH_RE.match(msg) and intent in {"CHITCHAT", "RECALL"}:
        intent = "SEARCH_WEB"
        m = _SEARCH_RE.match(msg)
        if m and not out.get("query"):
            out["query"] = m.group(1).strip()

    out = _force_set_symbols(msg, intent, out)
    return intent, out


def _force_set_symbols(msg: str, intent: str, out: dict) -> dict:
    if intent == "ASSERT_INSTANCE":
        m = _INSTANCE_RE.match(msg)
        if m:
            out["element"] = singularize(m.group(1))
            out["set_name"] = singularize(m.group(2))
    elif intent == "ASSERT_SUBSET":
        m = _SUBSET_RE.match(msg)
        if m:
            out["child"] = singularize(m.group(1))
            out["parent"] = singularize(m.group(2))
    elif intent == "DEDUCE":
        m = _DEDUCE_RE.match(msg)
        if m:
            out["element"] = singularize(m.group(1))
            out["set_name"] = singularize(m.group(2))
    return out
