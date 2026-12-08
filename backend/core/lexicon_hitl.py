"""L3 — retours HITL → candidates lexiques ``pending`` (source ``hitl``).

Déclencheurs :
- refus d'un plan avec raison « irréaliste » ;
- contestation d'un refus de faisabilité (« si, c'est faisable ») → ``remove`` ;
- question « Est-ce que X <verbe> ? » non routée alors qu'une règle a ce verbe ;
- « métrique non reconnue » 3× pour le même mot.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from core.infer_symbols import sans_accents

_LOG = logging.getLogger("sindia.lexicons.hitl")

_LOCK = threading.Lock()
# Dernier refus de faisabilité par utilisateur (pour contestation).
_last_infeasible: dict[str, dict[str, Any]] = {}
# Compteurs « métrique non reconnue » : (user_id, word_norm) → count.
_metric_miss_counts: dict[tuple[str, str], int] = defaultdict(int)
# Conclusions de règles injectées (tests / fallback hors DB).
_test_rule_conclusions: dict[str, set[str]] = {}

_IRREALISTE_RE = re.compile(
    r"(?i)\birr[eé]aliste\b|\birrealiste\b|\bpas\s+r[eé]aliste\b"
)
_CONTEST_RE = re.compile(
    r"(?i)^\s*si\s*[,:]?\s*c['’]?est\s+faisable\b"
    r"|^\s*c['’]?est\s+(?:bien\s+)?faisable\b"
    r"|^\s*si\s*[,:]?\s*c['’]?est\s+possible\b"
)
_QUESTION_VERBE_RE = re.compile(
    r"(?i)^\s*est[- ]ce\s+que\s+(.+?)\s+(\S+?)\s*\?\s*$"
)
_STOP = frozenset(
    {
        "un",
        "une",
        "le",
        "la",
        "les",
        "des",
        "du",
        "de",
        "d",
        "et",
        "ou",
        "a",
        "à",
        "au",
        "aux",
        "en",
        "sur",
        "pour",
        "par",
        "avec",
        "sans",
        "dans",
        "plan",
        "planifie",
        "planifier",
        "prépare",
        "prepare",
        "faire",
        "je",
        "tu",
        "me",
        "te",
        "ce",
        "cet",
        "cette",
        "mon",
        "ma",
        "mes",
        "ton",
        "ta",
        "tes",
    }
)
# I12 — vocabulaire courant : ne pas proposer comme destination irréaliste.
_COMMON_VOCAB = frozenset(
    {
        "trier",
        "archiver",
        "ranger",
        "classer",
        "envoyer",
        "ouvrir",
        "fermer",
        "lire",
        "ecrire",
        "écrire",
        "copier",
        "coller",
        "chercher",
        "trouver",
        "creer",
        "créer",
        "supprimer",
        "modifier",
        "reunion",
        "réunion",
        "mail",
        "email",
        "fichier",
        "dossier",
        "projet",
        "tache",
        "tâche",
        "demain",
        "aujourd",
        "voyage",
        "aller",
        "venir",
        "partir",
        "arriver",
    }
)
# Alias naturels → métrique connue (grp = métrique cible).
_METRIC_HINTS: dict[str, str] = {
    "memoire": "ram_pct",
    "mémoire": "ram_pct",
    "memoire vive": "ram_pct",
    "mémoire vive": "ram_pct",
    "processeur": "cpu_pct",
    "charge cpu": "cpu_pct",
    "disque dur": "disk_pct",
    "stockage": "disk_pct",
    "latency": "latence_ms",
    "ping": "latence_ms",
    "charge systeme": "load5",
    "charge système": "load5",
}


def reset_hitl_state_for_tests() -> None:
    with _LOCK:
        _last_infeasible.clear()
        _metric_miss_counts.clear()
        _test_rule_conclusions.clear()


def set_rule_conclusions_for_tests(user_id: str, conclusions: set[str] | list[str]) -> None:
    uid = (user_id or "").strip()
    with _LOCK:
        _test_rule_conclusions[uid] = {str(c).casefold() for c in conclusions}


def is_irrealiste_reason(reason: str | None) -> bool:
    return bool(_IRREALISTE_RE.search(reason or ""))


def is_feasibility_contest(message: str | None) -> bool:
    return bool(_CONTEST_RE.match((message or "").strip()))


def remember_infeasible(
    user_id: str,
    goal: str,
    *,
    reason: str = "",
    matched: list[dict[str, str]] | None = None,
) -> None:
    uid = (user_id or "").strip()
    if not uid:
        return
    terms = matched if matched is not None else extract_blocking_terms(goal, uid)
    with _LOCK:
        _last_infeasible[uid] = {
            "goal": goal,
            "reason": reason,
            "matched": terms,
            "at": datetime.now(timezone.utc).isoformat(),
        }


def extract_blocking_terms(goal: str, user_id: str | None = None) -> list[dict[str, str]]:
    """Termes du lexique plan_infeasible présents dans le but (groupes bloquants)."""
    from core.lexicons import compile_alternation, get_lexicon

    g = (goal or "").strip()
    if not g:
        return []
    lex = get_lexicon("plan_infeasible", user_id)
    out: list[dict[str, str]] = []
    for grp in ("celestial", "space", "time_travel"):
        for val in sorted(lex.group_list(grp), key=len, reverse=True):
            pat = compile_alternation([val])
            if pat.search(g):
                out.append({"grp": grp, "value": val})
    return out


def _extract_goal_candidates(goal: str) -> list[str]:
    """Mots significatifs du but (refus HITL irréaliste).

    I12 — exclut le vocabulaire courant (trier, archiver, …) pour ne
    proposer que des termes hors usage quotidien (astres, etc.).
    """
    raw = sans_accents(goal or "").casefold()
    tokens = re.findall(r"[a-zà-öø-ÿ0-9][a-zà-öø-ÿ0-9'-]{1,38}", raw, flags=re.I)
    out: list[str] = []
    for t in tokens:
        t = t.strip("-'")
        if len(t) < 3:
            continue
        if t in _STOP or t in _COMMON_VOCAB:
            continue
        if t not in out:
            out.append(t)
    return out[:3]


def _create_hitl(
    user_id: str,
    *,
    lexicon: str,
    grp: str,
    value: str,
    op: str = "add",
    plan_id: str | None = None,
    message: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from core.lexicon_entries import create_candidate

    trigger: dict[str, Any] = {
        "kind": "hitl_decision",
        "message": (message or "")[:240],
    }
    if plan_id:
        trigger["plan_id"] = plan_id
    if extra:
        trigger.update(extra)
    return create_candidate(
        user_id,
        lexicon=lexicon,
        grp=grp,
        value=value,
        op=op,
        source="hitl",
        trigger=trigger,
    )


def on_plan_rejected_unrealistic(
    user_id: str,
    plan_id: str,
    goal: str,
    reason: str = "irréaliste",
) -> dict[str, Any]:
    """Refus popup avec raison irréaliste → candidate(s) ``add`` pending."""
    uid = (user_id or "").strip()
    if not uid or not is_irrealiste_reason(reason):
        return {"ok": False, "skipped": True, "reason": "not_irrealiste"}

    created: list[dict[str, Any]] = []
    for value in _extract_goal_candidates(goal):
        # Destinations / objets : groupe celestial par défaut.
        res = _create_hitl(
            uid,
            lexicon="plan_infeasible",
            grp="celestial",
            value=value,
            op="add",
            plan_id=plan_id,
            message=reason,
            extra={"goal": (goal or "")[:200], "hitl_kind": "plan_reject_irrealiste"},
        )
        if res.get("ok"):
            created.append(res.get("entry") or res)
        elif res.get("error") not in ("deja_present", "valeur_invalide"):
            _LOG.info("hitl plan reject skip %s: %s", value, res.get("error"))
    return {"ok": True, "created": created, "n": len(created)}


def on_feasibility_contest(user_id: str, message: str) -> dict[str, Any]:
    """« si, c'est faisable » → candidates ``remove`` pour les termes bloquants."""
    uid = (user_id or "").strip()
    if not uid or not is_feasibility_contest(message):
        return {"ok": False, "skipped": True}

    with _LOCK:
        last = dict(_last_infeasible.get(uid) or {})
    matched = list(last.get("matched") or [])
    if not matched and last.get("goal"):
        matched = extract_blocking_terms(str(last["goal"]), uid)
    if not matched:
        return {
            "ok": False,
            "error": "pas_de_refus_recent",
            "reply": "Aucun refus de faisabilité récent à contester.",
        }

    created: list[dict[str, Any]] = []
    for term in matched:
        grp = str(term.get("grp") or "celestial")
        value = str(term.get("value") or "")
        if not value:
            continue
        res = _create_hitl(
            uid,
            lexicon="plan_infeasible",
            grp=grp,
            value=value,
            op="remove",
            message=message,
            extra={
                "goal": str(last.get("goal") or "")[:200],
                "hitl_kind": "feasibility_contest",
            },
        )
        if res.get("ok"):
            created.append(res.get("entry") or res)

    if not created:
        return {
            "ok": False,
            "error": "aucune_candidate",
            "reply": "Impossible de créer une candidate de retrait.",
        }
    short = ", ".join(
        f"n° {c.get('short_id')} (« {c.get('value')} »)" for c in created if isinstance(c, dict)
    )
    return {
        "ok": True,
        "created": created,
        "reply": (
            f"Contestations enregistrées : retirer {short}. "
            "Valide la candidate pour l'appliquer."
        ),
    }


def _user_rule_conclusions(user_id: str) -> set[str]:
    """Conclusions des règles logiques de U (mémoire ou graphe)."""
    conclusions: set[str] = set()
    with _LOCK:
        injected = set(_test_rule_conclusions.get(user_id) or ())
    conclusions |= injected
    try:
        from core.relations_graph import get_full_graph

        g = get_full_graph(user_id)
        rules = g.get("rules") or []
        if isinstance(rules, set):
            iterable = rules
        elif isinstance(rules, dict):
            iterable = rules.values() if not rules else rules
        else:
            iterable = rules
        for rule in iterable:
            if isinstance(rule, (list, tuple)) and len(rule) >= 2:
                conclusions.add(str(rule[1]).casefold())
            elif isinstance(rule, dict) and rule.get("conclusion"):
                conclusions.add(str(rule["conclusion"]).casefold())
    except Exception as exc:
        _LOG.debug("rules load failed: %s", type(exc).__name__)
    return conclusions


def on_unrouted_verb_question(user_id: str, message: str) -> dict[str, Any]:
    """Question verbe non routée + règle avec ce verbe en conclusion → candidate."""
    from core.lexicons import get_group_set
    from input.parse_guard import _sing_verbe

    uid = (user_id or "").strip()
    m = _QUESTION_VERBE_RE.match((message or "").strip())
    if not uid or not m:
        return {"ok": False, "skipped": True}

    verbe_raw = (m.group(2) or "").strip()
    set_name = _sing_verbe(verbe_raw)
    if not set_name or len(set_name) < 2:
        return {"ok": False, "skipped": True}

    known = get_group_set("deduce_verbs", "singulier", uid)
    if set_name in known:
        return {"ok": False, "skipped": True, "reason": "already_routed"}

    conclusions = _user_rule_conclusions(uid)
    if set_name.casefold() not in conclusions and _sing_verbe(set_name) not in {
        c.casefold() for c in conclusions
    }:
        return {"ok": False, "skipped": True, "reason": "no_rule"}

    res = _create_hitl(
        uid,
        lexicon="deduce_verbs",
        grp="singulier",
        value=set_name,
        op="add",
        message=message,
        extra={"hitl_kind": "unrouted_verb", "verbe": set_name},
    )
    if res.get("ok") and res.get("entry"):
        sid = res["entry"]["short_id"]
        res["reply"] = (
            f"Candidate n° {sid} créée (HITL) : ajouter « {set_name} » "
            f"aux verbes de déduction. Pour l'activer : « valide la candidate {sid} »."
        )
    return res


def _guess_metric_grp(word: str) -> str | None:
    key = sans_accents(word or "").strip().casefold()
    key = re.sub(r"\s+", " ", key)
    if key in _METRIC_HINTS:
        return _METRIC_HINTS[key]
    # Mot unique dans les hints
    for alias, grp in _METRIC_HINTS.items():
        if key == sans_accents(alias).casefold():
            return grp
    return None


def on_metric_unrecognized(user_id: str, text: str) -> dict[str, Any]:
    """Incrémente le compteur ; à 3× le même mot → candidate alias."""
    uid = (user_id or "").strip()
    raw = (text or "").strip()
    if not uid or not raw:
        return {"ok": False, "skipped": True}

    # Extraire un mot candidat (hors mots vides / chiffres).
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'-]{1,38}", raw)
    word = ""
    for t in tokens:
        tl = t.casefold()
        if tl in _STOP or tl in {"si", "et", "le", "la", "simule", "hypothèse", "hypothese"}:
            continue
        if len(tl) < 3:
            continue
        word = t
        break
    if not word:
        return {"ok": False, "skipped": True, "reason": "no_word"}

    from core.lexicon_entries import value_norm

    vnorm = value_norm(word)
    with _LOCK:
        _metric_miss_counts[(uid, vnorm)] += 1
        count = _metric_miss_counts[(uid, vnorm)]

    if count < 3:
        return {"ok": True, "count": count, "word": word, "pending_candidate": False}

    grp = _guess_metric_grp(word)
    if not grp:
        return {
            "ok": True,
            "count": count,
            "word": word,
            "pending_candidate": False,
            "reason": "no_metric_hint",
        }

    res = _create_hitl(
        uid,
        lexicon="simulate_metric_aliases",
        grp=grp,
        value=word,
        op="add",
        message=raw[:200],
        extra={"hitl_kind": "metric_miss", "count": count, "metric": grp},
    )
    res["count"] = count
    res["word"] = word
    if res.get("ok"):
        res["pending_candidate"] = True
    return res


def note_infeasible_from_propose(user_id: str, goal: str, feas: dict[str, Any]) -> None:
    """À appeler quand ``propose_plan`` refuse pour irréalisme."""
    remember_infeasible(
        user_id,
        goal,
        reason=str(feas.get("reason") or ""),
        matched=extract_blocking_terms(goal, user_id),
    )
