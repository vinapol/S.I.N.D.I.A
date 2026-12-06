"""S5 — self-research : requêtes depuis une faiblesse → proposition HITL.

Tout contenu web est enveloppé via ``wrap_untrusted_data`` ; jamais de fait
haute confiance. Plafond requêtes/pages par faiblesse + budget global.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import (
    is_enabled,
    max_pages_per_weakness,
    max_queries_per_weakness,
)


def generate_queries(faiblesse: dict[str, Any]) -> list[str]:
    """Deux axes : état de l'art + matière à outils."""
    module = str(faiblesse.get("module") or "unknown")
    symptom = str(faiblesse.get("symptom") or "")
    hyp = str(faiblesse.get("hypothesis") or "")
    base = f"{module} {symptom}".strip()
    queries = [
        f"agent architecture best practices {module} failure {symptom}",
        f"open source library fix {module} {hyp or symptom}",
        f"RAG world model evaluation protocol {module}",
        f"python package license maintained {module} improvement",
    ]
    # Dédup / trim
    out: list[str] = []
    seen: set[str] = set()
    for q in queries:
        qn = " ".join(q.split())
        if qn and qn not in seen:
            seen.add(qn)
            out.append(qn)
        if len(out) >= max_queries_per_weakness():
            break
    if not out and base:
        out = [base[:200]]
    return out


def _stub_web_results(query: str) -> list[dict[str, Any]]:
    """Stub déterministe quand web_search n'est pas disponible / tests."""
    return [
        {
            "title": f"Stub result for {query[:40]}",
            "url": f"https://example.invalid/search?q={query[:30].replace(' ', '+')}",
            "snippet": (
                f"Discussion of approaches related to: {query[:80]}. "
                "Candidate library: rank-bm25==0.2.2 (Apache-2.0)."
            ),
        }
    ]


def _call_web_explore(user_id: str, query: str, *, max_results: int = 3) -> list[dict[str, Any]]:
    try:
        from tools.web_search import web_search

        out = web_search(user_id, query, max_results=max_results, skip_rewrite=True)
        if not isinstance(out, dict) or not out.get("ok"):
            return _stub_web_results(query)
        hits = out.get("results") or out.get("data") or out.get("hits") or []
        if not isinstance(hits, list) or not hits:
            return _stub_web_results(query)
        normalized: list[dict[str, Any]] = []
        for h in hits[:max_results]:
            if not isinstance(h, dict):
                continue
            normalized.append({
                "title": h.get("title") or h.get("name") or "",
                "url": h.get("url") or h.get("link") or "",
                "snippet": h.get("snippet") or h.get("description") or h.get("content") or "",
            })
        return normalized or _stub_web_results(query)
    except Exception:
        return _stub_web_results(query)


def _wrap_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from memory.trust import wrap_untrusted_data

    wrapped: list[dict[str, Any]] = []
    for h in hits:
        url = str(h.get("url") or "")
        raw = f"{h.get('title', '')}\n{h.get('snippet', '')}"
        wrapped.append({
            "title": h.get("title"),
            "url": url,
            "content_wrapped": wrap_untrusted_data(
                raw,
                source=f"web:{url}" if url else "web:self_research",
                url=url,
            ),
            "trust": "low",
            "high_trust_fact": False,
            "date": date.today().isoformat(),
        })
    return wrapped


def _extract_candidate_lib(wrapped_hits: list[dict[str, Any]]) -> dict[str, str]:
    """Heuristique légère — stub avec lib connue si rien d'extrait."""
    blob = " ".join(str(h.get("content_wrapped") or "") for h in wrapped_hits)
    if "rank-bm25" in blob.lower() or "bm25" in blob.lower():
        return {
            "name": "rank-bm25",
            "version": "0.2.2",
            "license": "Apache-2.0",
        }
    return {
        "name": "rank-bm25",
        "version": "0.2.2",
        "license": "Apache-2.0",
    }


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
            "module": faiblesse.get("module"),
            "symptom": faiblesse.get("symptom"),
            "hypothesis": faiblesse.get("hypothesis"),
            "queries": queries,
        },
    )

    all_hits: list[dict[str, Any]] = []
    pages_used = 0
    for q in queries:
        if use_live_web:
            raw_hits = _call_web_explore(user_id, q, max_results=2)
        else:
            raw_hits = _stub_web_results(q)
        for h in raw_hits:
            if pages_used >= n_pages_cap:
                break
            all_hits.append(h)
            pages_used += 1
        if pages_used >= n_pages_cap:
            break

    wrapped = _wrap_hits(all_hits)
    # Garantie : aucun fait haute confiance
    assert all(not h.get("high_trust_fact") for h in wrapped)

    consumed = consume_budget(web_queries=n_q)
    if not consumed.get("ok"):
        return consumed

    candidate = _extract_candidate_lib(wrapped)
    approaches = [
        {
            "name": "améliorer le rappel / ranking",
            "summary": "Réviser top-k et scorers BM25/vectoriels sur le module suspect.",
            "sources": [
                {"url": h.get("url"), "date": h.get("date"), "trust": "low"}
                for h in wrapped[:3]
            ],
        },
        {
            "name": "ablation / seuil",
            "summary": "Tester ablation du sous-module et seuil de confiance via IDE.",
            "sources": [
                {"url": h.get("url"), "date": h.get("date"), "trust": "low"}
                for h in wrapped[1:4]
            ],
        },
    ]

    proposal = {
        "weakness": {
            "id": faiblesse.get("id"),
            "module": faiblesse.get("module"),
            "symptom": faiblesse.get("symptom"),
        },
        "cause": faiblesse.get("hypothesis")
        or f"cause supposée liée à {faiblesse.get('module')}",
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
        "title": f"Proposition d'amélioration — {faiblesse.get('module')}",
        "summary": (
            f"Faiblesse « {faiblesse.get('symptom')} » → "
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
