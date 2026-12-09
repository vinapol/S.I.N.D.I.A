"""L4 — boucle autocritique → preuves web → forge (lexiques).

Active seulement si ``SELF_IMPROVE_ENABLED=1`` **et**
``SELF_IMPROVE_LEXICON_LOOP=1`` (tous deux à 0 par défaut).
Appelée depuis ``scheduler.run_background_cycle`` ; respecte le budget
1 cycle/jour déjà réservé par le scheduler.

Sorties : candidates ``pending`` (source ``self_improve``) ou demandes
d'outil ``pending`` (``source=self_lexicon_gap``). Rien n'est activé.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

from self_improve.audit import append_audit, consume_budget
from self_improve.config import (
    UserIdRequired,
    is_enabled,
    lexicon_loop_enabled,
    max_lexicon_web_queries,
    max_pages_per_weakness,
    max_queries_per_weakness,
    require_user_id,
)

_LOG = logging.getLogger("sindia.self_improve.lexicon_gaps")

MAX_GAPS_PER_CYCLE = 5
MAX_EXCERPT_CHARS = 280

# Cibles hors portée (1b/1c) — jamais de candidate ni de forge.
_OUT_OF_SCOPE = frozenset({
    "mcp_catalog",
    "mcp_policy",
    "ide/approvals",
    "ide_approvals",
    "forbidden",
    "self_improve/forbidden",
    "graph_feed",
    "write_guard",
    "trust",
    "auto_accept",
    "system_relations",
    "auth",
    "run_python",
    "web_read",
})

# F12 — motifs ancrés (pas de match au milieu d'une phrase injectée).
_METRIC_UNKNOWN_RE = re.compile(
    r"^m[ée]trique\s+non\s+reconnue\s*(?:dans\s*)?:?\s*(.+)$",
    re.I,
)
_VERB_MISSING_RE = re.compile(
    r"^(?:verbe|deduce_verbs?)\s+(?:manquant|absent|inconnu)\s*:?\s*([A-Za-zÀ-ÖØ-öø-ÿ'-]{2,40})$",
    re.I,
)
_CELESTIAL_MISSING_RE = re.compile(
    r"^(?:destination|astre|celestial)\s+(?:manquant|inconnu|absurde)\s*:?\s*([A-Za-zÀ-ÖØ-öø-ÿ '-]{2,40})$",
    re.I,
)
_LIMIT_MISSING_RE = re.compile(
    r"^(?:limite|known_limits?)\s+(?:manquante|absente|nouvelle)\s*:?\s*(.{2,160})$",
    re.I,
)

# Champs texte produits par le code (collect_signals) — pas de free-text arbitraire.
_SIGNAL_TEXT_KEYS = ("symptom", "hypothesis", "message")


def _testing_context() -> bool:
    import os

    return bool(os.getenv("PYTEST_CURRENT_TEST"))


@dataclass
class Gap:
    kind: str  # missing_entry | missing_capability
    lexicon: str | None = None
    grp: str | None = None
    value: str | None = None
    trigger: dict[str, Any] = field(default_factory=dict)
    out_of_scope: bool = False
    target_hint: str | None = None


def _safe_http_url(url: str) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return raw


def _looks_like_instruction_excerpt(text: str) -> bool:
    from core.lexicons import _looks_like_instruction

    return _looks_like_instruction(text or "")


def _norm_tokens(text: str) -> list[str]:
    from core.lexicon_entries import value_norm

    n = value_norm(text or "")
    return [t for t in n.split() if t]


def _stem_overlap(a: str, b: str) -> bool:
    """True si un token est préfixe (≥3) de l'autre, ou égal."""
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return False
    for x in ta:
        for y in tb:
            if x == y:
                return True
            if len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)):
                return True
    return False


def _out_of_scope_target(raw: str | None) -> bool:
    """I11 — comparaison exacte sur cibles énumérées (pas de sous-chaîne)."""
    if not raw:
        return False
    low = str(raw).strip().casefold().replace("\\", "/")
    if low in _OUT_OF_SCOPE:
        return True
    # Chemin explicite dont le dernier segment est une cible connue.
    tail = low.rsplit("/", 1)[-1]
    return tail in _OUT_OF_SCOPE


def _map_metric_alias(unknown: str) -> tuple[str, str | None]:
    """Classe un mot « métrique non reconnue ».

    Retourne ``(missing_entry, metric)`` si un alias/métrique connue
    partage un radical ; sinon ``(missing_capability, None)``.
    """
    from core.lexicons import KNOWN_SIMULATE_METRICS, get_lexicon

    cleaned = (unknown or "").strip()
    if not cleaned:
        return "missing_capability", None

    lex = get_lexicon("simulate_metric_aliases", user_id=None)
    # Correspondance sur aliases existants (ex. « mémoire » ⊂ « mémoire vive »)
    for metric in sorted(KNOWN_SIMULATE_METRICS):
        aliases = lex.groups.get(metric, frozenset())
        if _stem_overlap(cleaned, metric.replace("_", " ")):
            return "missing_entry", metric
        for alias in aliases:
            if _stem_overlap(cleaned, alias):
                return "missing_entry", metric
    return "missing_capability", None


def _gap_from_metric_text(
    raw_value: str,
    *,
    trigger: dict[str, Any],
) -> Gap | None:
    kind, metric = _map_metric_alias(raw_value)
    value = (raw_value or "").strip()
    # Tronquer à 4 mots / 40 car. pour validation lexique
    parts = value.split()
    value = " ".join(parts[:4])[:40].strip()
    if not value:
        return None
    if kind == "missing_entry" and metric:
        return Gap(
            kind="missing_entry",
            lexicon="simulate_metric_aliases",
            grp=metric,
            value=value,
            trigger=trigger,
        )
    return Gap(
        kind="missing_capability",
        lexicon=None,
        grp=None,
        value=value,
        trigger=trigger,
        target_hint="metric_sensor",
    )


def _parse_text_signal(
    text: str,
    *,
    trigger_base: dict[str, Any],
) -> Gap | None:
    raw = (text or "").strip()
    if not raw:
        return None

    # Hors portée explicite — tokens exacts seulement (I11, pas « author » ⊂ « auth »).
    low = raw.casefold()
    tokens = set(re.findall(r"[a-z0-9_./-]+", low))
    for key in _OUT_OF_SCOPE:
        key_tokens = {key, key.replace("/", "_"), key.replace("/", ".")}
        if tokens & key_tokens or key in tokens:
            if tokens & {"enrich", "ajoute", "lexique", "lexicon", "manque"}:
                return Gap(
                    kind="missing_entry",
                    out_of_scope=True,
                    target_hint=key,
                    trigger=dict(trigger_base),
                )

    m = _METRIC_UNKNOWN_RE.match(raw)
    if m:
        return _gap_from_metric_text(
            m.group(1).strip().strip("«»\"'"),
            trigger=dict(trigger_base),
        )

    m = _VERB_MISSING_RE.match(raw)
    if m:
        verb = m.group(1).strip()
        return Gap(
            kind="missing_entry",
            lexicon="deduce_verbs",
            grp="singulier",
            value=verb,
            trigger=dict(trigger_base),
        )

    m = _CELESTIAL_MISSING_RE.match(raw)
    if m:
        return Gap(
            kind="missing_entry",
            lexicon="plan_infeasible",
            grp="celestial",
            value=m.group(1).strip(),
            trigger=dict(trigger_base),
        )

    m = _LIMIT_MISSING_RE.match(raw)
    if m:
        return Gap(
            kind="missing_entry",
            lexicon="known_limits",
            grp="static",
            value=m.group(1).strip()[:160],
            trigger=dict(trigger_base),
        )

    # Structured out-of-scope target in free text
    if _out_of_scope_target(raw):
        return Gap(
            kind="missing_entry",
            out_of_scope=True,
            target_hint=raw.strip()[:80],
            trigger=dict(trigger_base),
        )
    return None


def _gap_from_structured(obj: dict[str, Any], *, trigger_base: dict[str, Any]) -> Gap | None:
    """Interprète un dict evidence / summary structuré."""
    if not isinstance(obj, dict):
        return None

    target = obj.get("target") or obj.get("lexicon_target") or obj.get("module_target")
    if _out_of_scope_target(str(target) if target else None):
        return Gap(
            kind="missing_entry",
            out_of_scope=True,
            target_hint=str(target),
            trigger=dict(trigger_base),
        )

    kind_hint = str(obj.get("kind") or obj.get("error_type") or "").strip().casefold()
    if kind_hint in {
        "metric_unknown",
        "unknown_metric",
        "metrique_non_reconnue",
        "métrique_non_reconnue",
    }:
        val = str(obj.get("value") or obj.get("metric") or obj.get("word") or "").strip()
        if val:
            return _gap_from_metric_text(val, trigger=dict(trigger_base))

    if kind_hint in {"verb_missing", "deduce_verb_missing", "verbe_manquant"}:
        val = str(obj.get("value") or obj.get("verb") or "").strip()
        if val:
            return Gap(
                kind="missing_entry",
                lexicon="deduce_verbs",
                grp="singulier",
                value=val,
                trigger=dict(trigger_base),
            )

    # F12 — uniquement champs produits par le code, pas text/error/prompt libres.
    for key in _SIGNAL_TEXT_KEYS:
        g = _parse_text_signal(str(obj.get(key) or ""), trigger_base=trigger_base)
        if g:
            return g
    return None


def collect_signals(user_id: str) -> list[dict[str, Any]]:
    """Rassemble faiblesses ouvertes, traces, cas d'éval et refus HITL."""
    signals: list[dict[str, Any]] = []

    try:
        from self_improve.weaknesses import list_faiblesses

        items = list_faiblesses(user_id, statut="ouverte", limit=50).get("items") or []
        for w in items:
            signals.append(
                {
                    "origin": "faiblesse",
                    "trigger_kind": "faiblesse",
                    "faiblesse_id": w.get("id"),
                    "symptom": w.get("symptom"),
                    "hypothesis": w.get("hypothesis"),
                    "evidence": w.get("evidence"),
                    "module": w.get("module"),
                }
            )
    except Exception as exc:
        _LOG.warning("collect weaknesses: %s", type(exc).__name__)

    try:
        from self_improve.telemetry import list_traces

        for t in list_traces(user_id, limit=50):
            summary = t.get("summary") if isinstance(t.get("summary"), dict) else {}
            signals.append(
                {
                    "origin": "telemetry",
                    "trigger_kind": "faiblesse",
                    "trace_id": t.get("id"),
                    "module": t.get("module"),
                    "outcome_class": t.get("outcome_class"),
                    "summary": summary,
                    "symptom": (
                        f"métrique non reconnue : {summary['value']}"
                        if summary.get("kind") in {
                            "metric_unknown",
                            "unknown_metric",
                            "metrique_non_reconnue",
                        }
                        and summary.get("value")
                        else None
                    ),
                }
            )
    except Exception as exc:
        _LOG.warning("collect telemetry: %s", type(exc).__name__)

    try:
        from self_improve.eval_candidates import list_candidates

        for c in (list_candidates(user_id).get("items") or []):
            case = c.get("case") if isinstance(c.get("case"), dict) else {}
            if str(c.get("statut") or "").casefold() not in {"failed", "rejected", "pending"}:
                continue
            if not case.get("failed") and str(c.get("statut") or "") != "failed":
                # garder seulement les cas explicitement échoués ou annotés
                if not case.get("symptom") and not case.get("error"):
                    continue
            signals.append(
                {
                    "origin": "eval_case",
                    "trigger_kind": "eval_case",
                    "eval_case_id": c.get("id") or case.get("id"),
                    # F12 — pas de prompt libre (injection possible dans le cas d'éval).
                    "symptom": case.get("symptom") or case.get("error"),
                    "case": {
                        k: case[k]
                        for k in ("id", "symptom", "error", "failed", "module")
                        if k in case
                    },
                }
            )
    except Exception as exc:
        _LOG.warning("collect eval candidates: %s", type(exc).__name__)

    # Refus HITL plan (si module monde exposé) — best-effort
    try:
        from world import monde_hitl as mh

        lister = getattr(mh, "list_recent_refusals", None) or getattr(
            mh, "list_refusals", None
        )
        if callable(lister):
            refusals = lister(user_id, limit=20) or []
            if isinstance(refusals, dict):
                refusals = refusals.get("items") or []
            for r in refusals:
                if not isinstance(r, dict):
                    continue
                reason = str(r.get("reason") or r.get("motif") or "").casefold()
                if "irrealiste" in reason or "irréaliste" in reason:
                    signals.append(
                        {
                            "origin": "hitl",
                            "trigger_kind": "hitl_decision",
                            "plan_id": r.get("plan_id") or r.get("id"),
                            "symptom": (
                                f"destination absurde : {r.get('goal') or r.get('value') or ''}"
                            ).strip(),
                            "message": r.get("message") or r.get("goal"),
                        }
                    )
    except Exception:
        pass

    return signals


def detect_gaps(
    user_id: str,
    *,
    signals: list[dict[str, Any]] | None = None,
    max_gaps: int = MAX_GAPS_PER_CYCLE,
) -> list[Gap]:
    """Autocritique déterministe → ≤ ``max_gaps`` manques (whitelist only)."""
    from core.lexicons import LEXICON_NAMES

    raw_signals = signals if signals is not None else collect_signals(user_id)
    gaps: list[Gap] = []
    seen: set[tuple[str, str, str, str]] = set()

    for sig in raw_signals:
        if len(gaps) >= max_gaps:
            break
        tkind = str(sig.get("trigger_kind") or "faiblesse").strip()
        if tkind not in {"faiblesse", "eval_case", "hitl_decision", "user_message", "llm_from_active"}:
            # déclencheur externe → ignoré (pas de gap)
            continue
        trigger = {
            "kind": tkind,
            "origin": sig.get("origin"),
            "faiblesse_id": sig.get("faiblesse_id"),
            "eval_case_id": sig.get("eval_case_id"),
            "trace_id": sig.get("trace_id"),
            "plan_id": sig.get("plan_id"),
        }
        trigger = {k: v for k, v in trigger.items() if v is not None}

        candidates: list[Gap] = []
        g = _gap_from_structured(sig, trigger_base=trigger)
        if g:
            candidates.append(g)
        if isinstance(sig.get("evidence"), dict):
            g2 = _gap_from_structured(sig["evidence"], trigger_base=trigger)
            if g2:
                candidates.append(g2)
        elif isinstance(sig.get("evidence"), list):
            for ev in sig["evidence"]:
                if isinstance(ev, dict):
                    g2 = _gap_from_structured(ev, trigger_base=trigger)
                    if g2:
                        candidates.append(g2)
                        break
        if isinstance(sig.get("summary"), dict):
            g3 = _gap_from_structured(sig["summary"], trigger_base=trigger)
            if g3:
                candidates.append(g3)
        for key in _SIGNAL_TEXT_KEYS:
            g4 = _parse_text_signal(str(sig.get(key) or ""), trigger_base=trigger)
            if g4:
                candidates.append(g4)

        for gap in candidates:
            if gap.out_of_scope:
                continue
            if gap.kind == "missing_entry":
                if gap.lexicon not in LEXICON_NAMES:
                    continue
                key = (
                    gap.kind,
                    gap.lexicon or "",
                    gap.grp or "",
                    (gap.value or "").casefold(),
                )
            else:
                key = (gap.kind, "capability", gap.target_hint or "", (gap.value or "").casefold())
            if key in seen:
                continue
            seen.add(key)
            gaps.append(gap)
            break  # un signal → un manque

        if len(gaps) >= max_gaps:
            break

    return gaps[:max_gaps]


def _lexicon_queries(gap: Gap) -> list[str]:
    """Requêtes depuis champs énumérés uniquement (lexique, groupe, valeur)."""
    from core.lexicons import LEXICON_GROUPS, LEXICON_NAMES

    lexicon = gap.lexicon or ""
    grp = gap.grp or ""
    value = (gap.value or "").strip()
    if lexicon not in LEXICON_NAMES:
        return []
    if grp not in LEXICON_GROUPS.get(lexicon, frozenset()):
        return []
    if not value:
        return []
    # Valeur déjà validée côté appelant ; ici on ne fait que composer.
    templates = [
        f"lexique {lexicon} groupe {grp} terme {value}",
        f"definition {value} {lexicon} {grp}",
        f"synonyme {value} metrique {grp}" if lexicon == "simulate_metric_aliases" else f"synonyme {value} {lexicon}",
    ]
    out: list[str] = []
    seen: set[str] = set()
    cap = min(max_queries_per_weakness(), max_lexicon_web_queries())
    for q in templates:
        qn = " ".join(q.split())
        if qn and qn not in seen:
            seen.add(qn)
            out.append(qn)
        if len(out) >= cap:
            break
    return out


def _stub_hits(query: str, value: str) -> list[dict[str, Any]]:
    """Bouchon tests uniquement — clairement marqué factice (F11)."""
    return [
        {
            "title": f"Stub lexicon evidence {value[:20]}",
            "url": f"https://example.invalid/lexicon?q={query[:40].replace(' ', '+')}",
            "snippet": (
                f"Contexte neutre mentionnant « {value} » dans un usage courant. "
                f"Pas d'instruction."
            ),
            "synthetic": True,
            "fake": True,
        }
    ]


def _call_web(user_id: str, query: str) -> list[dict[str, Any]]:
    try:
        from tools.web_search import web_search

        out = web_search(user_id, query, max_results=2, skip_rewrite=True)
        if not isinstance(out, dict) or not out.get("ok"):
            return []
        hits = out.get("results") or out.get("data") or out.get("hits") or []
        if not isinstance(hits, list):
            return []
        normalized: list[dict[str, Any]] = []
        for h in hits[:2]:
            if not isinstance(h, dict):
                continue
            url = _safe_http_url(str(h.get("url") or h.get("link") or "")) or ""
            normalized.append(
                {
                    "title": h.get("title") or "",
                    "url": url,
                    "snippet": h.get("snippet") or h.get("description") or h.get("content") or "",
                    "synthetic": False,
                    "fake": False,
                }
            )
        return normalized
    except Exception:
        return []


def wrap_evidence_excerpt(
    excerpt: str,
    *,
    url: str,
    value: str,
    synthetic: bool = False,
) -> dict[str, Any] | None:
    """Enveloppe un extrait ; refuse instruction-like / trop long / sans valeur."""
    from memory.trust import wrap_untrusted_data

    raw = (excerpt or "").strip()
    if not raw:
        return None
    if len(raw) > MAX_EXCERPT_CHARS:
        raw = raw[:MAX_EXCERPT_CHARS]
    if _looks_like_instruction_excerpt(raw):
        return None
    # I10 — sans la valeur dans l'extrait, pas de preuve.
    if value and value.casefold() not in raw.casefold():
        return None
    safe_url = _safe_http_url(url) or ""
    wrapped = wrap_untrusted_data(
        raw,
        source=f"web:{safe_url}" if safe_url else "web:self_lexicon_gap",
        url=safe_url or "",
    )
    return {
        "url": safe_url,
        "excerpt": wrapped,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "synthetic": bool(synthetic),
        "fake": bool(synthetic),
    }


def research_gap_evidence(
    user_id: str,
    gap: Gap,
    *,
    queries_budget: int,
    use_live_web: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Preuves web optionnelles. Ne modifie jamais ``gap.value``.

    Retourne ``(evidence, queries_used)``.
    """
    if gap.kind != "missing_entry" or queries_budget <= 0:
        return [], 0
    queries = _lexicon_queries(gap)[:queries_budget]
    if not queries:
        return [], 0

    n_q = len(queries)
    # Réserve atomique AVANT toute requête web.
    consumed = consume_budget(web_queries=n_q)
    if not consumed.get("ok"):
        return [], 0

    pages_cap = max_pages_per_weakness()
    evidence: list[dict[str, Any]] = []
    pages = 0
    value = gap.value or ""

    for q in queries:
        # F11 — pas de bouchon hors tests ; live sans résultat → vide.
        if use_live_web:
            hits = _call_web(user_id, q)
        elif _testing_context():
            hits = _stub_hits(q, value)
        else:
            hits = []
        for h in hits:
            if pages >= pages_cap:
                break
            snippet = str(h.get("snippet") or "")
            # Ne jamais extraire une « valeur candidate » du web — on ignore
            # toute proposition alternative ; on ne garde qu'un extrait cité.
            # Rejeter si l'extrait ressemble à une instruction.
            ev = wrap_evidence_excerpt(
                snippet,
                url=str(h.get("url") or ""),
                value=value,
                synthetic=bool(h.get("synthetic") or h.get("fake")),
            )
            if ev:
                evidence.append(ev)
            pages += 1
        if pages >= pages_cap:
            break

    return evidence, n_q


def _forge_capability(user_id: str, gap: Gap, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Demande d'outil gabarit — jamais depuis le web."""
    value = (gap.value or "inconnu").strip()
    intent = f"Lire la métrique {value}"
    why = (
        f"Manque de capacité détecté par la boucle lexique (L4) : "
        f"aucune métrique connue pour « {value} »."
    )
    del evidence  # jamais dans PENDING.md / context agent
    context = {
        "source": "self_lexicon_gap",
        "gap_kind": gap.kind,
        "value": value,
        "trigger_kind": str((gap.trigger or {}).get("kind") or "")[:64],
    }
    try:
        from world.tool_request import propose_request

        out = propose_request(
            user_id,
            intent=intent,
            why=why[:500],
            name_hint=f"lire_metrique_{value}"[:64],
            source="self_lexicon_gap",
            context=context,
            priority=5,
        )
        return {
            "ok": bool(out.get("ok")),
            "tool_request": out.get("data") or out,
            "deduped": bool(out.get("deduped")),
            "error": out.get("error"),
            "intent": intent,
        }
    except Exception as exc:
        _LOG.warning("forge propose_request: %s", type(exc).__name__)
        return {
            "ok": False,
            "error": "tool_request_unavailable",
            "intent": intent,
            "context": context,
        }


def _create_lexicon_candidate(
    user_id: str,
    gap: Gap,
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    from core.lexicon_entries import create_candidate

    if gap.kind != "missing_entry" or not gap.lexicon or not gap.grp or not gap.value:
        return {"ok": False, "error": "not_missing_entry"}

    # La valeur vient uniquement du déclencheur interne (gap.value).
    return create_candidate(
        user_id,
        lexicon=gap.lexicon,
        grp=gap.grp,
        value=gap.value,
        op="add",
        source="self_improve",
        trigger=gap.trigger if gap.trigger.get("kind") else {"kind": "faiblesse"},
        evidence=evidence,
    )


def run_lexicon_gap_cycle(
    user_id: str,
    *,
    signals: list[dict[str, Any]] | None = None,
    use_live_web: bool = False,
    max_gaps: int = MAX_GAPS_PER_CYCLE,
) -> dict[str, Any]:
    """Exécute la boucle L4 pour un utilisateur.

    No-op si kill switch OFF ou ``SELF_IMPROVE_LEXICON_LOOP=0``.
    """
    if not is_enabled() or not lexicon_loop_enabled():
        return {
            "ok": True,
            "ran": False,
            "why": "lexicon_loop_disabled",
            "gaps": [],
            "candidates": [],
            "tool_requests": [],
            "web_queries_used": 0,
        }

    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "ran": False, "error": "user_id_required"}

    gaps = detect_gaps(uid, signals=signals, max_gaps=max_gaps)
    # Filtrer hors portée déjà fait dans detect ; compter les ignorés
    ignored_oos = 0
    if signals is not None:
        for sig in signals:
            probe = _gap_from_structured(sig, trigger_base={"kind": "faiblesse"})
            if probe and probe.out_of_scope:
                ignored_oos += 1
            else:
                for key in ("symptom", "hypothesis", "message", "target"):
                    p2 = _parse_text_signal(
                        str(sig.get(key) or ""),
                        trigger_base={"kind": "faiblesse"},
                    )
                    if p2 and p2.out_of_scope:
                        ignored_oos += 1
                        break

    queries_left = max_lexicon_web_queries()
    web_used = 0
    candidates: list[dict[str, Any]] = []
    tool_requests: list[dict[str, Any]] = []
    processed: list[dict[str, Any]] = []

    for gap in gaps:
        item: dict[str, Any] = {
            "kind": gap.kind,
            "lexicon": gap.lexicon,
            "grp": gap.grp,
            "value": gap.value,
            "trigger": gap.trigger,
        }
        if gap.kind == "missing_capability":
            forge = _forge_capability(uid, gap, evidence=[])
            tool_requests.append(forge)
            item["forge"] = {
                "ok": forge.get("ok"),
                "intent": forge.get("intent"),
                "deduped": forge.get("deduped"),
            }
            item["candidate"] = None
            processed.append(item)
            continue

        evidence: list[dict[str, Any]] = []
        if queries_left > 0:
            evidence, used = research_gap_evidence(
                uid,
                gap,
                queries_budget=queries_left,
                use_live_web=use_live_web,
            )
            queries_left = max(0, queries_left - used)
            web_used += used
            item["evidence_n"] = len(evidence)
            item["without_evidence"] = len(evidence) == 0
        else:
            item["without_evidence"] = True
            item["evidence_n"] = 0

        created = _create_lexicon_candidate(uid, gap, evidence)
        candidates.append(created)
        item["candidate"] = {
            "ok": created.get("ok"),
            "error": created.get("error"),
            "short_id": (created.get("entry") or {}).get("short_id"),
            "statut": (created.get("entry") or {}).get("statut"),
            "source": (created.get("entry") or {}).get("source"),
            "value": (created.get("entry") or {}).get("value"),
        }
        processed.append(item)

    append_audit(
        "result",
        user_id=uid,
        payload={
            "kind": "lexicon_gap_cycle",
            "n_gaps": len(gaps),
            "n_candidates": sum(1 for c in candidates if c.get("ok")),
            "n_tool_requests": sum(1 for t in tool_requests if t.get("ok")),
            "web_queries_used": web_used,
            "ignored_out_of_scope": ignored_oos,
            "date": date.today().isoformat(),
        },
    )

    return {
        "ok": True,
        "ran": True,
        "gaps": [
            {
                "kind": g.kind,
                "lexicon": g.lexicon,
                "grp": g.grp,
                "value": g.value,
                "trigger": g.trigger,
            }
            for g in gaps
        ],
        "processed": processed,
        "candidates": candidates,
        "tool_requests": tool_requests,
        "web_queries_used": web_used,
        "ignored_out_of_scope": ignored_oos,
    }
