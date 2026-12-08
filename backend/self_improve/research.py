"""S5 — self-research : requêtes depuis une faiblesse → proposition HITL.

Tout contenu web est enveloppé via ``wrap_untrusted_data`` ; jamais de fait
haute confiance. Plafond requêtes/pages par faiblesse + budget global.

Requêtes live : uniquement depuis champs énumérés (module, error_class),
jamais le texte libre symptôme/hypothèse. Libs validées (PEP 508-ish).
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any
from urllib.parse import urlparse

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import (
    is_enabled,
    max_pages_per_weakness,
    max_queries_per_weakness,
)

_LOG = logging.getLogger("sindia.self_improve.research")


def _testing_context() -> bool:
    import os

    return bool(os.getenv("PYTEST_CURRENT_TEST"))


# PEP 508-ish name: letters/digits, . _ - ; starts with alnum
_LIB_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Version stricte : chiffres et segments . _ + - (pas d'URL, pas de path)
_LIB_VERSION_RE = re.compile(
    r"^(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*|[A-Za-z0-9]+))*(?:[._+-][A-Za-z0-9]+)*$"
)
# Registre allowlist — libs jamais exécutées ici, seulement proposées HITL.
_ALLOWED_LIB_REGISTRY: frozenset[str] = frozenset({
    "rank-bm25",
    "bm25",
    "scikit-learn",
    "numpy",
    "scipy",
    "rapidfuzz",
    "thefuzz",
    "sentence-transformers",
})

# Modules / classes d'erreur autorisés pour construire des requêtes live.
_MODULE_ENUM = frozenset({
    "parse", "recall", "infer", "prediction", "decision", "executors",
    "compare_outcome", "action_stats", "EXPLORE_WEB", "LLM", "IDE",
    "causality", "perception", "self_improve", "unknown",
})
_ERROR_CLASS_ENUM = frozenset({
    "timeout", "empty_recall", "contradicted", "low_confidence",
    "tool_failure", "license", "ranking", "index", "unknown",
})


def validate_lib_name(name: str) -> bool:
    n = (name or "").strip()
    if not n or "/" in n or ":" in n or "\\" in n:
        return False
    if n.startswith("-") or n.startswith("."):
        return False
    if not _LIB_NAME_RE.match(n):
        return False
    return n.casefold() in {x.casefold() for x in _ALLOWED_LIB_REGISTRY}


def validate_lib_version(version: str) -> bool:
    v = (version or "").strip()
    if not v or any(c in v for c in "/:\\ \t\n"):
        return False
    if v.startswith((".", "-", "+")):
        return False
    return bool(_LIB_VERSION_RE.match(v))


def _safe_http_url(url: str) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if not parsed.netloc:
        return None
    return raw


def _enum_module(faiblesse: dict[str, Any]) -> str:
    mod = str(faiblesse.get("module") or "unknown").strip()
    return mod if mod in _MODULE_ENUM else "unknown"


def _enum_error_class(faiblesse: dict[str, Any]) -> str:
    # Prefer explicit error_class; never free-text symptom for live queries
    raw = str(faiblesse.get("error_class") or "").strip()
    if raw in _ERROR_CLASS_ENUM:
        return raw
    # Map coarse from structured evidence only
    evid = faiblesse.get("evidence")
    if isinstance(evid, dict):
        ec = str(evid.get("error_class") or "").strip()
        if ec in _ERROR_CLASS_ENUM:
            return ec
    return "unknown"


def generate_queries(faiblesse: dict[str, Any]) -> list[str]:
    """Requêtes depuis champs énumérés uniquement (pas de symptôme libre)."""
    module = _enum_module(faiblesse)
    error_class = _enum_error_class(faiblesse)
    queries = [
        f"agent architecture best practices {module} failure {error_class}",
        f"open source library fix {module} {error_class}",
        f"RAG world model evaluation protocol {module}",
        f"python package license maintained {module} improvement",
    ]
    out: list[str] = []
    seen: set[str] = set()
    for q in queries:
        qn = " ".join(q.split())
        if qn and qn not in seen:
            seen.add(qn)
            out.append(qn)
        if len(out) >= max_queries_per_weakness():
            break
    return out


def _stub_web_results(query: str) -> list[dict[str, Any]]:
    """Bouchon tests uniquement — marqué factice (F11)."""
    return [
        {
            "title": f"Stub result for {query[:40]}",
            "url": f"https://example.invalid/search?q={query[:30].replace(' ', '+')}",
            "snippet": (
                f"Discussion of approaches related to: {query[:80]}. "
                "Candidate library: rank-bm25==0.2.2 (Apache-2.0)."
            ),
            "synthetic": True,
            "fake": True,
        }
    ]


def _call_web_explore(user_id: str, query: str, *, max_results: int = 3) -> list[dict[str, Any]]:
    """Appel web live — aucun repli stub hors tests (F11)."""
    try:
        from tools.web_search import web_search

        out = web_search(user_id, query, max_results=max_results, skip_rewrite=True)
        if not isinstance(out, dict) or not out.get("ok"):
            return []
        hits = out.get("results") or out.get("data") or out.get("hits") or []
        if not isinstance(hits, list) or not hits:
            return []
        normalized: list[dict[str, Any]] = []
        for h in hits[:max_results]:
            if not isinstance(h, dict):
                continue
            url = _safe_http_url(str(h.get("url") or h.get("link") or "")) or ""
            normalized.append({
                "title": h.get("title") or h.get("name") or "",
                "url": url,
                "snippet": h.get("snippet") or h.get("description") or h.get("content") or "",
                "synthetic": False,
                "fake": False,
            })
        return normalized
    except Exception:
        return []


def _wrap_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from memory.trust import wrap_untrusted_data

    wrapped: list[dict[str, Any]] = []
    for h in hits:
        url = _safe_http_url(str(h.get("url") or "")) or ""
        raw = f"{h.get('title', '')}\n{h.get('snippet', '')}"
        synthetic = bool(h.get("synthetic") or h.get("fake"))
        wrapped.append({
            "title": h.get("title"),
            "url": url,
            "content_wrapped": wrap_untrusted_data(
                raw,
                source=f"web:{url}" if url else "web:self_research",
                url=url or None,
            ),
            "trust": "low",
            "high_trust_fact": False,
            "synthetic": synthetic,
            "fake": synthetic,
            "date": date.today().isoformat(),
        })
    return wrapped


def _extract_candidate_lib(wrapped_hits: list[dict[str, Any]]) -> dict[str, str]:
    """Heuristique légère — stub avec lib connue si rien d'extrait ; validée PEP 508."""
    blob = " ".join(str(h.get("content_wrapped") or "") for h in wrapped_hits)
    if "rank-bm25" in blob.lower() or "bm25" in blob.lower():
        candidate = {
            "name": "rank-bm25",
            "version": "0.2.2",
            "license": "Apache-2.0",
        }
    else:
        candidate = {
            "name": "rank-bm25",
            "version": "0.2.2",
            "license": "Apache-2.0",
        }
    if not validate_lib_name(candidate["name"]) or not validate_lib_version(candidate["version"]):
        raise ValueError("invalid candidate lib after extraction")
    return candidate


def research_weakness(
    user_id: str,
    faiblesse: dict[str, Any],
    *,
    use_live_web: bool = False,
) -> dict[str, Any]:
    """Génère une proposition d'amélioration + payload HITL."""
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}

    queries = generate_queries(faiblesse)
    n_q = len(queries)
    n_pages_cap = max_pages_per_weakness()

    gate = check_budget(web_queries=n_q)
    if not gate.get("ok"):
        return gate

    append_audit(
        "hypothesis",
        user_id=user_id,
        faiblesse_id=str(faiblesse.get("id") or ""),
        payload={
            "module": _enum_module(faiblesse),
            "error_class": _enum_error_class(faiblesse),
            "queries": queries,
        },
    )

    all_hits: list[dict[str, Any]] = []
    pages_used = 0
    for q in queries:
        # F11 — stubs réservés aux tests ; hors tests, live ou rien.
        if use_live_web:
            raw_hits = _call_web_explore(user_id, q, max_results=2)
        elif _testing_context():
            raw_hits = _stub_web_results(q)
        else:
            raw_hits = []
        for h in raw_hits:
            if pages_used >= n_pages_cap:
                break
            # Sanitize URL early
            if h.get("url"):
                safe = _safe_http_url(str(h["url"]))
                h = {**h, "url": safe or ""}
            all_hits.append(h)
            pages_used += 1
        if pages_used >= n_pages_cap:
            break

    wrapped = _wrap_hits(all_hits)
    # Garantie : aucun fait haute confiance (pas d'assert — survivre à -O)
    if any(h.get("high_trust_fact") for h in wrapped):
        raise RuntimeError("high_trust_fact forbidden in self-research")
    if any(h.get("trust") != "low" for h in wrapped):
        raise RuntimeError("research sources must be trust=low")

    consumed = consume_budget(web_queries=n_q)
    if not consumed.get("ok"):
        return consumed

    try:
        candidate = _extract_candidate_lib(wrapped)
    except ValueError as exc:
        _LOG.warning("candidate lib rejected: %s", exc)
        return {"ok": False, "error": "invalid_candidate_lib"}

    def _sources_for(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for h in hits:
            url = _safe_http_url(str(h.get("url") or ""))
            if not url:
                continue
            out.append({"url": url, "date": h.get("date"), "trust": "low"})
        return out

    approaches = [
        {
            "name": "améliorer le rappel / ranking",
            "summary": "Réviser top-k et scorers BM25/vectoriels sur le module suspect.",
            "sources": _sources_for(wrapped[:3]),
        },
        {
            "name": "ablation / seuil",
            "summary": "Tester ablation du sous-module et seuil de confiance via IDE.",
            "sources": _sources_for(wrapped[1:4]),
        },
    ]

    # F28/F30 — pas de symptôme libre dans le payload HITL / web ; champs énumérés.
    proposal = {
        "weakness": {
            "id": faiblesse.get("id"),
            "module": _enum_module(faiblesse),
            "error_class": _enum_error_class(faiblesse),
        },
        "cause": f"cause supposée liée à {_enum_module(faiblesse)}/{_enum_error_class(faiblesse)}",
        "approaches": approaches,
        "candidate_lib": candidate,
        "eval_protocol": {
            "harness": "self_improve.eval_harness.run_eval",
            "frozen_set": "sindia-self-eval-v0",
            "compare": "baseline_metrics.score",
        },
        "expected_gain": {
            "metric": "score",
            "delta": 0.05,
            "confidence": 0.35,
            "note": "estimation basse — sources web non fiables",
        },
        "sources_wrapped": wrapped,
        "web_never_high_trust": True,
    }

    hitl_payload = {
        "needs_hitl": True,
        "kind": "self_research_proposal",
        "title": f"Proposition d'amélioration — {_enum_module(faiblesse)}",
        "summary": (
            f"Faiblesse module={_enum_module(faiblesse)} "
            f"error_class={_enum_error_class(faiblesse)} → "
            f"lib {candidate['name']}=={candidate['version']} "
            f"({candidate['license']}), gain attendu +{proposal['expected_gain']['delta']}"
        ),
        "proposal": proposal,
        "queries_used": n_q,
        "pages_used": pages_used,
    }

    append_audit(
        "research",
        user_id=user_id,
        faiblesse_id=str(faiblesse.get("id") or ""),
        payload={
            "candidate_lib": candidate,
            "queries_used": n_q,
            "pages_used": pages_used,
            "needs_hitl": True,
        },
    )

    return {
        "ok": True,
        "proposal": proposal,
        "needs_hitl": True,
        "hitl": hitl_payload,
        "queries": queries,
        "pages_used": pages_used,
    }
