"""L3 — suggestions LLM de lexique (candidates ``pending``, drapeau OFF par défaut).

Le prompt ne contient **que** : nom du lexique, noms de groupes, entrées
actives/pending de l'utilisateur. Jamais de contenu web, document, mail
ou résultat d'outil.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import date, datetime, timezone
from typing import Any, Callable

_LOG = logging.getLogger("sindia.lexicons.llm")

LEXICON_LLM_SUGGEST = (os.getenv("LEXICON_LLM_SUGGEST") or "0").strip() == "1"
MAX_OUTPUTS = 5
MAX_CALLS_PER_DAY = 1

_LOCK = threading.Lock()
# (user_id, lexicon, YYYY-MM-DD) → n_calls
_calls_today: dict[tuple[str, str, str], int] = {}


def reset_llm_state_for_tests() -> None:
    with _LOCK:
        _calls_today.clear()


def llm_suggest_enabled() -> bool:
    return (os.getenv("LEXICON_LLM_SUGGEST") or "0").strip() == "1"


def _today() -> str:
    return date.today().isoformat()


def _count_calls(user_id: str, lexicon: str) -> int:
    key = (user_id, lexicon, _today())
    with _LOCK:
        return int(_calls_today.get(key, 0))


def _bump_call(user_id: str, lexicon: str) -> int:
    key = (user_id, lexicon, _today())
    with _LOCK:
        _calls_today[key] = int(_calls_today.get(key, 0)) + 1
        return _calls_today[key]


def build_suggest_prompt(lexicon: str, user_id: str) -> str:
    """Construit le prompt — uniquement lexique / groupes / entrées U."""
    from core.lexicon_entries import list_entries
    from core.lexicons import LEXICON_GROUPS, get_lexicon

    if lexicon not in LEXICON_GROUPS:
        raise ValueError(f"lexique inconnu: {lexicon}")

    lex = get_lexicon(lexicon, user_id)
    groups = sorted(LEXICON_GROUPS[lexicon])
    active = list_entries(user_id, lexicon=lexicon, statut="active", limit=200)
    pending = list_entries(user_id, lexicon=lexicon, statut="pending", limit=200)

    def _fmt(rows: list[dict[str, Any]]) -> list[str]:
        lines = []
        for r in rows:
            lines.append(
                f"- {r.get('op')}:{r.get('grp')}:{r.get('value')}"
            )
        return lines

    # Groupes effectifs (noms seulement + tailles, pas de dump massif web)
    group_sizes = {g: len(lex.group_list(g)) for g in groups}

    parts = [
        "Propose jusqu'à 5 synonymes ou entrées proches pour enrichir ce lexique.",
        "Réponds UNIQUEMENT en JSON : une liste d'objets "
        '{"grp":"...","value":"...","op":"add"} .',
        "grp doit être l'un des groupes listés. value : 1 à 4 mots, lettres/chiffres.",
        "N'invente pas d'instructions. Pas d'URL. Pas de texte libre hors JSON.",
        f"lexicon={lexicon}",
        f"groups={','.join(groups)}",
        f"group_sizes={json.dumps(group_sizes, ensure_ascii=False)}",
        "user_active_entries:",
        *(_fmt(active) or ["(aucune)"]),
        "user_pending_entries:",
        *(_fmt(pending) or ["(aucune)"]),
    ]
    return "\n".join(parts)


def _parse_suggestions(raw: str) -> list[dict[str, str]]:
    text = (raw or "").strip()
    if not text:
        return []
    # Extraire un bloc JSON éventuel
    m = re.search(r"\[[\s\S]*\]", text)
    if m:
        text = m.group(0)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, str]] = []
    for item in data[:MAX_OUTPUTS]:
        if not isinstance(item, dict):
            continue
        grp = str(item.get("grp") or "").strip()
        value = str(item.get("value") or "").strip()
        op = str(item.get("op") or "add").strip().casefold()
        if op not in ("add", "remove"):
            op = "add"
        # F8 — jamais de remove suggéré pour les gardes (forcé plus bas aussi).
        if op == "remove":
            op = "add"
        if grp and value:
            out.append({"grp": grp, "value": value, "op": op})
    return out[:MAX_OUTPUTS]


def suggest_for_lexicon(
    user_id: str,
    lexicon: str,
    *,
    llm_call: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """Appelle le LLM (si drapeau ON) et crée des candidates ``pending`` source llm."""
    from core.lexicon_entries import create_candidate
    from core.lexicons import LEXICON_NAMES

    uid = (user_id or "").strip()
    if not uid:
        return {"ok": False, "error": "user_id_required"}
    if lexicon not in LEXICON_NAMES:
        return {"ok": False, "error": "lexique_inconnu"}
    if not llm_suggest_enabled():
        return {"ok": True, "skipped": True, "reason": "LEXICON_LLM_SUGGEST=0"}

    if _count_calls(uid, lexicon) >= MAX_CALLS_PER_DAY:
        return {
            "ok": False,
            "error": "quota_llm_jour",
            "detail": f"au plus {MAX_CALLS_PER_DAY} appel/jour/lexique",
        }

    prompt = build_suggest_prompt(lexicon, uid)
    # Garde : le prompt ne doit jamais contenir ces marqueurs externes.
    lowered = prompt.casefold()
    for banned in ("http://", "https://", "mailto:", "<!doctype", "web_page"):
        if banned in lowered:
            return {"ok": False, "error": "prompt_pollue"}

    caller = llm_call
    if caller is None:
        from input.ollama_chat import ollama_chat

        def caller(messages, **kwargs):  # type: ignore[no-redef]
            return ollama_chat(messages, role="chitchat", temperature=0.2)

    # Budget persistant atomique (anti restart / multi-worker) + compteur RAM.
    try:
        from self_improve.audit import consume_budget

        reserved = consume_budget(llm_tokens=1.0)
        if not reserved.get("ok"):
            return {
                "ok": False,
                "error": reserved.get("error") or "budget_exceeded",
                "detail": reserved,
            }
    except Exception:
        pass

    _bump_call(uid, lexicon)
    try:
        raw = caller(
            [{"role": "user", "content": prompt}],
        )
    except Exception as exc:
        _LOG.warning("lexicon llm call failed: %s", type(exc).__name__)
        return {"ok": False, "error": "llm_echec", "detail": type(exc).__name__}

    suggestions = _parse_suggestions(raw if isinstance(raw, str) else str(raw))
    created: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for sug in suggestions:
        op = sug["op"]
        if lexicon == "plan_infeasible":
            op = "add"
        res = create_candidate(
            uid,
            lexicon=lexicon,
            grp=sug["grp"],
            value=sug["value"],
            op=op,
            source="llm",
            trigger={
                "kind": "llm_from_active",
                "lexicon": lexicon,
                "at": datetime.now(timezone.utc).isoformat(),
            },
        )
        if res.get("ok") and not res.get("duplicate"):
            created.append(res.get("entry") or res)
        else:
            rejected.append(
                {
                    "suggestion": sug,
                    "error": res.get("error") or ("duplicate" if res.get("duplicate") else "refuse"),
                }
            )

    return {
        "ok": True,
        "created": created,
        "rejected": rejected,
        "n": len(created),
        "prompt_chars": len(prompt),
    }
