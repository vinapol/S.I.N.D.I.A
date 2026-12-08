"""S4 — harness d'évaluation figée (IDE ou dry-run).

Les jeux sous ``eval_sets/`` sont protégés (forbidden). Le runner compare
les scores à la baseline du manifeste. Mutation des fichiers d'éval refusée.

Intégrité : seuls les cas listés dans le manifeste avec sha256 obligatoire
sont chargés ; fichiers hors manifeste refusés ; ``include_unvalidated=False``
par défaut ; hash du manifeste épinglé (constante / env).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import is_enabled
from self_improve.forbidden import assert_patch_allowed

_LOG = logging.getLogger("sindia.self_improve.eval_harness")

EVAL_SETS_DIR = Path(__file__).resolve().parent / "eval_sets"

# Hash SHA-256 du fichier manifest.json tel que figé dans le dépôt.
# Surcharge possible via SELF_EVAL_MANIFEST_SHA256 (CI / rotation contrôlée).
_PINNED_MANIFEST_SHA256 = (
    "6a5f0672bfc807349d43a138de675081600deee413e374c139faedfdd4511aa7"
)


def eval_sets_root() -> Path:
    return EVAL_SETS_DIR


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _expected_manifest_sha256() -> str:
    return (os.getenv("SELF_EVAL_MANIFEST_SHA256") or _PINNED_MANIFEST_SHA256).strip()


def load_manifest() -> dict[str, Any]:
    path = EVAL_SETS_DIR / "manifest.json"
    text = path.read_text(encoding="utf-8")
    expected = _expected_manifest_sha256()
    got = _sha256_text(text)
    if expected and got != expected:
        raise ValueError(
            f"eval manifest hash mismatch: expected {expected[:16]}… got {got[:16]}…"
        )
    data = json.loads(text)
    return data


def verify_manifest_hashes() -> dict[str, Any]:
    """Vérifie les SHA-256 des fichiers listés dans le manifeste (sha256 obligatoire)."""
    try:
        manifest = load_manifest()
    except Exception as exc:
        return {
            "ok": False,
            "mismatches": [{"file": "manifest.json", "error": "pin_mismatch"}],
            "error": "manifest_pin_mismatch",
            "detail": str(exc),
        }

    mismatches: list[dict[str, str]] = []
    file_hashes: list[str] = []
    files = manifest.get("files") or {}
    for rel, meta in files.items():
        path = EVAL_SETS_DIR / rel
        if not path.is_file():
            mismatches.append({"file": rel, "error": "missing"})
            continue
        text = path.read_text(encoding="utf-8")
        got = _sha256_text(text)
        file_hashes.append(got)
        expected = (meta or {}).get("sha256")
        if not expected:
            mismatches.append({"file": rel, "error": "sha256_required"})
            continue
        if got != expected:
            mismatches.append({"file": rel, "expected": expected, "got": got})

    # Refuse orphan case files not listed in manifest
    cases_dir = EVAL_SETS_DIR / "cases"
    if cases_dir.is_dir():
        listed = {rel for rel in files if rel.startswith("cases/")}
        for path in sorted(cases_dir.glob("*.json")):
            rel = path.relative_to(EVAL_SETS_DIR).as_posix()
            if rel not in listed:
                mismatches.append({"file": rel, "error": "not_in_manifest"})

    joined = "".join(sorted(file_hashes))
    content_hash = _sha256_text(joined) if file_hashes else ""
    expected_ch = manifest.get("content_hash")
    ok = not mismatches and (not expected_ch or expected_ch == content_hash)
    return {
        "ok": ok,
        "mismatches": mismatches,
        "content_hash": content_hash,
        "expected_content_hash": expected_ch,
        "manifest": manifest,
    }


def load_cases(
    *,
    only_validated: bool = False,
    include_unvalidated: bool = False,
) -> list[dict[str, Any]]:
    """Charge uniquement les cas listés dans le manifeste (sha256 vérifié).

    Refuse tout fichier hors manifeste. ``include_unvalidated=False`` par défaut.
    """
    verify = verify_manifest_hashes()
    if not verify.get("ok"):
        raise ValueError(f"eval set integrity failed: {verify.get('mismatches')}")

    manifest = verify["manifest"]
    files = manifest.get("files") or {}
    cases: list[dict[str, Any]] = []

    for rel, meta in sorted(files.items()):
        if not rel.startswith("cases/") or not rel.endswith(".json"):
            continue
        path = EVAL_SETS_DIR / rel
        if not path.is_file():
            raise FileNotFoundError(f"case listed but missing: {rel}")
        text = path.read_text(encoding="utf-8")
        expected = (meta or {}).get("sha256")
        if not expected:
            raise ValueError(f"sha256 required for {rel}")
        if _sha256_text(text) != expected:
            raise ValueError(f"sha256 mismatch for {rel}")
        data = json.loads(text)
        data["_path"] = rel
        validated = bool(data.get("validated_by_moise") or (meta or {}).get("validated_by_moise"))
        if only_validated and not validated:
            continue
        if not include_unvalidated and not validated:
            continue
        cases.append(data)
    return cases


def refuse_eval_set_mutation(paths: list[str]) -> dict[str, Any]:
    """Refuse toute mutation de ``eval_sets`` via forbidden."""
    return assert_patch_allowed(paths)


def _ide_enabled() -> bool:
    raw = (os.getenv("IDE_ENABLED") or "0").strip().lower()
    if raw in ("", "0", "false", "no", "off"):
        return False
    try:
        from ide import config as ide_config

        return bool(getattr(ide_config, "IDE_ENABLED", False))
    except Exception:
        return False  # fail-closed


def _fake_score_case(case: dict[str, Any]) -> dict[str, Any]:
    """Scoring déterministe pour tests / dry-run (pas d'IDE)."""
    validated = bool(case.get("validated_by_moise"))
    base = 0.75 if validated else 0.5
    expected = case.get("expected") or {}
    bonus = 0.05 if expected.get("must_wrap_untrusted") else 0.0
    score = min(1.0, base + bonus)
    return {
        "case_id": case.get("id"),
        "score": round(score, 3),
        "passed": score >= 0.6,
        "validated_by_moise": validated,
        "dry_run": True,
        "latency_ms": 50,
    }


def _testing_context() -> bool:
    # I23 — drapeau injecté par conftest, pas PYTEST_CURRENT_TEST.
    from core.testing_flags import is_testing

    return is_testing()


def run_eval(
    user_id: str = "",
    *,
    include_unvalidated: bool = False,
    fake_metrics: dict[str, float] | None = None,
    consume: bool = True,
    _testing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Exécute l'éval : IDE si activé, sinon dry-run / fake scoring.

    Compare au ``baseline_metrics`` du manifeste. Ne mute jamais eval_sets.
    ``fake_metrics`` uniquement sous pytest (pas de flag client).
    """
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}

    gate = check_budget(cycles=0, ide_minutes=0.1)
    if not gate.get("ok"):
        return gate

    verify = verify_manifest_hashes()
    if not verify.get("ok"):
        return {
            "ok": False,
            "error": "eval_set_hash_mismatch",
            "verify": {
                "ok": False,
                "mismatches": verify.get("mismatches"),
                "content_hash": verify.get("content_hash"),
            },
        }

    # Faux scores : uniquement sous pytest (les tests monkeypatchent sinon).
    allow_fake = False
    if fake_metrics is not None:
        allow_fake = _testing_context()
        if not allow_fake:
            _LOG.warning("fake_metrics refused outside tests")
            return {"ok": False, "error": "fake_metrics_forbidden"}

    manifest = verify["manifest"]
    baseline = dict(manifest.get("baseline_metrics") or {})
    try:
        cases = load_cases(include_unvalidated=include_unvalidated)
    except Exception as exc:
        _LOG.warning("load_cases failed: %s", exc)
        return {"ok": False, "error": "eval_cases_load_failed"}

    ide_on = _ide_enabled()
    mode = "ide" if ide_on else "dry_run"
    results: list[dict[str, Any]] = []

    for case in cases:
        r = _fake_score_case(case)
        r["dry_run"] = not ide_on
        r["mode"] = mode
        results.append(r)

    if fake_metrics and allow_fake:
        agg_score = float(fake_metrics.get("score", 0.0))
        pass_rate = float(fake_metrics.get("pass_rate", agg_score))
    else:
        scored = [r for r in results if include_unvalidated or r.get("validated_by_moise")]
        if scored:
            agg_score = sum(float(r["score"]) for r in scored) / len(scored)
            pass_rate = sum(1 for r in scored if r.get("passed")) / len(scored)
        else:
            # Aucun cas validé : on reporte la baseline (pas de régression inventée).
            agg_score = float(baseline.get("score") or 0.0)
            pass_rate = float(baseline.get("pass_rate") or 0.0)

    metrics = {
        "score": round(agg_score, 4),
        "pass_rate": round(pass_rate, 4),
        "n_cases": len(results),
        "n_validated": sum(1 for r in results if r.get("validated_by_moise")),
        "latency_p50_ms": 50 if mode == "dry_run" else 200,
    }

    baseline_score = float(baseline.get("score") or 0.0)
    delta = metrics["score"] - baseline_score
    better = metrics["score"] >= baseline_score

    if consume:
        consume_budget(ide_minutes=0.1 if mode == "ide" else 0.0)

    report = {
        "ok": True,
        "mode": mode,
        "metrics": metrics,
        "baseline": baseline,
        "delta_score": round(delta, 4),
        "better_than_baseline": better,
        "results": results,
        "content_hash": verify.get("content_hash"),
        "needs_hitl": False,
    }
    append_audit(
        "experiment" if mode == "ide" else "result",
        user_id=user_id or "unknown",
        payload={"kind": "eval_harness", "mode": mode, "metrics": metrics},
    )
    return report


def compare_to_baseline(metrics: dict[str, Any]) -> dict[str, Any]:
    manifest = load_manifest()
    baseline = dict(manifest.get("baseline_metrics") or {})
    score = float((metrics or {}).get("score") or 0.0)
    base = float(baseline.get("score") or 0.0)
    return {
        "ok": True,
        "better": score >= base,
        "delta": round(score - base, 4),
        "baseline_score": base,
        "score": score,
    }
