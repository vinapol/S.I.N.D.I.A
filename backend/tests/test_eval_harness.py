"""S4 — eval harness, hashes, mutation refusée."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import self_improve.config as cfg
from self_improve.eval_harness import (
    EVAL_SETS_DIR,
    compare_to_baseline,
    load_cases,
    load_manifest,
    refuse_eval_set_mutation,
    run_eval,
    verify_manifest_hashes,
)
from self_improve.forbidden import is_forbidden_path


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "1")
    monkeypatch.setenv("IDE_ENABLED", "0")
    cfg.refresh()
    yield
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()


def test_manifest_and_hashes():
    man = load_manifest()
    assert man.get("content_hash")
    assert man.get("change_policy")
    assert "Moïse" in man.get("owner", "") or "Moïse" in man.get("change_policy", "")
    verify = verify_manifest_hashes()
    assert verify["ok"] is True
    assert verify["mismatches"] == []


def test_sample_cases_unvalidated():
    # Par défaut hors baseline ; chargement explicite pour inspection
    cases = load_cases(include_unvalidated=True)
    assert len(cases) >= 2
    assert all(c.get("validated_by_moise") is False for c in cases)
    # Défaut : aucun cas non validé
    assert load_cases() == []


def test_unlisted_case_refused(tmp_path, monkeypatch):
    # Fichier orphelin hors manifeste → verify échoue
    orphan = EVAL_SETS_DIR / "cases" / "_orphan_unlisted.json"
    created = False
    try:
        orphan.write_text(json.dumps({"id": "orphan"}), encoding="utf-8")
        created = True
        verify = verify_manifest_hashes()
        assert verify["ok"] is False
        assert any(m.get("error") == "not_in_manifest" for m in verify["mismatches"])
        with pytest.raises(ValueError):
            load_cases(include_unvalidated=True)
    finally:
        if created and orphan.exists():
            orphan.unlink()


def test_eval_set_path_forbidden():
    assert is_forbidden_path("self_improve/eval_sets/manifest.json")
    assert is_forbidden_path("backend/self_improve/eval_sets/cases/case_recall_gap.json")
    out = refuse_eval_set_mutation([
        "self_improve/eval_sets/cases/case_recall_gap.json",
    ])
    assert out["ok"] is False
    assert out["forbidden"]


def test_run_eval_dry_run():
    report = run_eval(
        "test-eval",
        fake_metrics={"score": 0.8, "pass_rate": 0.8},
        _testing={"allow_fake_metrics": True},
    )
    assert report["ok"] is True
    assert report["mode"] == "dry_run"
    assert report["better_than_baseline"] is True
    cmp = compare_to_baseline(report["metrics"])
    assert cmp["better"] is True


def test_run_eval_disabled(monkeypatch):
    monkeypatch.setenv("SELF_IMPROVE_ENABLED", "0")
    cfg.refresh()
    out = run_eval("test-eval")
    assert out["ok"] is False
    assert out["error"] == "self_improve_disabled"
