"""S6 — self-interventions : ablations / variantes UNIQUEMENT dans l'IDE.

Jamais sur le système live. Pattern : predict → act (IDE) → observe → compare.
Met à jour la force d'une candidate causale selon l'effet mesuré (stub OK).
"""

from __future__ import annotations

import os
from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import is_enabled
from self_improve.eval_harness import run_eval


def _testing_context() -> bool:
    return bool(os.getenv("PYTEST_CURRENT_TEST"))

INTERVENTION_KINDS = (
    "module_off",
    "top_k_change",
    "threshold_change",
    "prompt_variant",
)

# Registry in-memory des forces causales (stub — HITL plus tard).
_causal_strength: dict[str, float] = {}


def clear_causal_strength() -> None:
    _causal_strength.clear()


def get_causal_strength(candidate_id: str) -> float:
    return float(_causal_strength.get(candidate_id, 0.4))


def _ide_enabled() -> bool:
    raw = (os.getenv("IDE_ENABLED") or "0").strip().lower()
    if raw in ("", "0", "false", "no", "off"):
        return False
    try:
        from ide import config as ide_config

        return bool(getattr(ide_config, "IDE_ENABLED", False))
    except Exception:
        # Fail-closed : erreur d'import ≠ IDE actif (F26).
        return False


def propose_intervention(
    *,
    kind: str,
    target_module: str,
    params: dict[str, Any] | None = None,
    candidate_id: str | None = None,
    prediction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construit une proposition d'intervention (pas d'exécution)."""
    if kind not in INTERVENTION_KINDS:
        return {"ok": False, "error": f"kind invalide: {kind}"}
    pred = dict(prediction or {})
    if "expected_delta" not in pred:
        pred["expected_delta"] = -0.05 if kind == "module_off" else 0.03
    if "metric" not in pred:
        pred["metric"] = "score"
    return {
        "ok": True,
        "intervention": {
            "kind": kind,
            "target_module": target_module,
            "params": dict(params or {}),
            "candidate_id": candidate_id or f"{target_module}:{kind}",
            "prediction": pred,
            "live_forbidden": True,
            "requires_ide": True,
            "frozen_eval": True,
        },
    }


def run_intervention(
    user_id: str,
    intervention: dict[str, Any],
    *,
    allow_live: bool = False,
    fake_metrics: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Exécute predict → act (IDE) → observe → compare.

    ``allow_live=True`` est **toujours refusé** (garde-fou tests inclus).
    Sans IDE : dry-run avec métriques fake, jamais de mutation live.
    """
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}

    if allow_live:
        return {
            "ok": False,
            "error": "intervention_not_on_live",
            "message": "les interventions ne tournent jamais sur le système en marche",
        }

    # Refus explicite si on tenterait un chemin "live"
    if intervention.get("run_on_live"):
        return {"ok": False, "error": "intervention_not_on_live"}

    gate = check_budget(ide_minutes=1.0, cycles=0)
    # IDE minutes seulement si IDE réellement utilisé
    ide_on = _ide_enabled()
    if ide_on:
        gate = check_budget(ide_minutes=1.0)
        if not gate.get("ok"):
            return gate

    prediction = dict(intervention.get("prediction") or {})
    expected_delta = float(prediction.get("expected_delta") or 0.0)

    append_audit(
        "hypothesis",
        user_id=user_id,
        payload={
            "kind": "intervention",
            "intervention": {
                "kind": intervention.get("kind"),
                "target_module": intervention.get("target_module"),
                "params": intervention.get("params"),
            },
            "prediction": prediction,
        },
    )

    # Act — uniquement clone IDE + frozen eval.
    # Faux scores : uniquement sous pytest via ``fake_metrics`` (M12).
    if fake_metrics is not None and not _testing_context():
        return {"ok": False, "error": "fake_metrics_forbidden"}

    if not ide_on:
        if not _testing_context():
            return {
                "ok": False,
                "error": "ide_required_for_intervention",
                "hint": "IDE_ENABLED=1 ; pas de score synthétique hors tests",
            }
        if not fake_metrics:
            return {"ok": False, "error": "fake_metrics_required_in_tests"}
        baseline_score = 0.72
        observed_score = float(fake_metrics.get("score", baseline_score))
        eval_report = {
            "ok": True,
            "mode": "dry_run",
            "metrics": {"score": observed_score},
            "baseline": {"score": baseline_score},
            "live": False,
        }
    else:
        reserved = consume_budget(ide_minutes=1.0)
        if not reserved.get("ok"):
            return reserved
        eval_report = run_eval(
            user_id,
            fake_metrics=fake_metrics if _testing_context() else None,
            consume=False,
        )
        if not eval_report.get("ok"):
            return eval_report
        observed_score = float((eval_report.get("metrics") or {}).get("score") or 0.0)
        baseline_score = float((eval_report.get("baseline") or {}).get("score") or 0.72)

    observed_delta = observed_score - baseline_score
    # Compare prediction vs observation
    sign_match = (expected_delta >= 0 and observed_delta >= 0) or (
        expected_delta < 0 and observed_delta < 0
    )
    effect_strength = abs(observed_delta)
    candidate_id = str(intervention.get("candidate_id") or "unknown")

    # Update causal candidate strength
    prev = get_causal_strength(candidate_id)
    if sign_match and effect_strength >= 0.01:
        new_strength = min(1.0, prev + 0.1 + effect_strength)
        reinforced = True
    else:
        new_strength = max(0.0, prev - 0.08)
        reinforced = False
    _causal_strength[candidate_id] = round(new_strength, 4)

    result = {
        "ok": True,
        "live": False,
        "mode": "ide" if ide_on else "dry_run",
        "prediction": prediction,
        "observation": {
            "score": round(observed_score, 4),
            "delta": round(observed_delta, 4),
            "baseline_score": baseline_score,
        },
        "compare": {
            "sign_match": sign_match,
            "effect_strength": round(effect_strength, 4),
            "reinforced": reinforced,
        },
        "causal_candidate": {
            "id": candidate_id,
            "strength_before": prev,
            "strength_after": _causal_strength[candidate_id],
        },
        "eval": eval_report,
        "needs_hitl": True,
    }

    append_audit(
        "result",
        user_id=user_id,
        payload={
            "kind": "intervention_result",
            "compare": result["compare"],
            "causal_candidate": result["causal_candidate"],
        },
    )
    return result
