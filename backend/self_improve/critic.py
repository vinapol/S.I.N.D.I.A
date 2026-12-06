"""Critique a posteriori — contrôles déterministes d'abord, LLM optionnel."""

from __future__ import annotations

from typing import Any

from self_improve.config import critic_llm_enabled, is_enabled


def _as_pair_set(raw: Any) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for item in raw or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            out.add((str(item[0]), str(item[1])))
    return out


def _check_inconsistencies(graph: dict | None) -> list[dict[str, Any]]:
    if not graph:
        return []
    findings: list[dict[str, Any]] = []
    pre = graph.get("inconsistencies")
    if isinstance(pre, list) and pre:
        for item in pre:
            findings.append({
                "kind": "inconsistency",
                "detail": item,
                "confidence": 0.9,
                "source": "deterministic",
            })
        return findings
    try:
        from core.inconsistencies import detect_inconsistencies
    except Exception:
        return findings

    subsets = _as_pair_set(graph.get("subsets"))
    neg_sub = _as_pair_set(graph.get("neg_sub"))
    neg_inst = _as_pair_set(graph.get("neg_inst"))
    # negatives = {(kind, a, b), ...}
    for item in graph.get("negatives") or []:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        kind, a, b = str(item[0]), str(item[1]), str(item[2])
        if kind in ("subset", "neg_subset"):
            neg_sub.add((a, b))
        elif kind in ("instance", "neg_instance", "membership"):
            neg_inst.add((a, b))
    pre_filter = _as_pair_set(
        graph.get("pre_filter_instances") or graph.get("instances")
    )
    try:
        items = detect_inconsistencies(subsets, neg_sub, neg_inst, pre_filter)
    except Exception:
        items = []
    for item in items or []:
        findings.append({
            "kind": "inconsistency",
            "detail": item,
            "confidence": 0.9,
            "source": "deterministic",
        })
    return findings


def _check_cited_sources(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Vérifie la présence de sources citées quand le contenu prétend en avoir."""
    findings: list[dict[str, Any]] = []
    data = payload or {}
    claims_sources = bool(data.get("claims_sources") or data.get("needs_sources"))
    sources = data.get("sources") or data.get("citations") or []
    text = str(data.get("answer_meta") or data.get("summary") or "")
    mentions_source = any(
        token in text.casefold()
        for token in ("selon", "source", "d'après", "http://", "https://")
    )
    if (claims_sources or mentions_source) and not sources:
        findings.append({
            "kind": "missing_sources",
            "detail": "affirmation sourcée sans citation structurée",
            "confidence": 0.8,
            "source": "deterministic",
        })
    if sources and not isinstance(sources, (list, tuple)):
        findings.append({
            "kind": "malformed_sources",
            "detail": "sources non listées",
            "confidence": 0.7,
            "source": "deterministic",
        })
    return findings


def _optional_llm_judgment(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Jugement LLM Ollama uniquement si flag + dispo — confiance basse."""
    if not critic_llm_enabled():
        return []
    try:
        import os
        import urllib.request

        base = (
            os.getenv("LLM_BASE_URL")
            or os.getenv("EMBEDDING_BASE_URL")
            or "http://127.0.0.1:11434/v1"
        )
        host = base.rstrip("/").replace("/v1", "")
        urllib.request.urlopen(host + "/api/tags", timeout=0.4)
    except Exception:
        return [{
            "kind": "llm_unavailable",
            "detail": "SELF_IMPROVE_CRITIC_LLM=1 mais Ollama injoignable",
            "confidence": 0.2,
            "source": "llm",
        }]

    return [{
        "kind": "llm_judgment_stub",
        "detail": "jugement LLM local possible (non exécuté en chemin critique)",
        "confidence": 0.25,
        "source": "llm",
        "low_confidence": True,
    }]


def critique(
    payload: dict[str, Any] | None = None,
    *,
    graph: dict | None = None,
) -> dict[str, Any]:
    """Évaluation a posteriori hors chemin de réponse.

    Ordre : déterministe (inconsistances, sources) puis LLM optionnel.
    """
    if not is_enabled():
        return {"ok": True, "findings": [], "why": "self_improve_disabled"}

    findings: list[dict[str, Any]] = []
    findings.extend(_check_inconsistencies(graph))
    findings.extend(_check_cited_sources(payload))
    findings.extend(_optional_llm_judgment(payload))
    return {
        "ok": True,
        "findings": findings,
        "n": len(findings),
        "deterministic_first": True,
        "llm_enabled": critic_llm_enabled(),
    }
