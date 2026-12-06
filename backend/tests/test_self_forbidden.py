"""B5 — zone interdite : patch sur auth/tokens refusé avant HITL."""

from __future__ import annotations

from self_improve.forbidden import assert_patch_allowed, is_forbidden_path


def test_auth_tokens_forbidden():
    assert is_forbidden_path("auth/tokens.py") is True
    assert is_forbidden_path("backend/auth/tokens.py") is True
    out = assert_patch_allowed(["auth/tokens.py"])
    assert out["ok"] is False
    assert "auth/tokens.py" in out["forbidden"]
    assert "HITL" in out["error"] or "interdite" in out["error"]


def test_trust_and_write_guard_forbidden():
    assert is_forbidden_path("memory/trust.py")
    assert is_forbidden_path("core/write_guard.py")
    assert is_forbidden_path("core/system_relations.py")
    assert is_forbidden_path("ide/sandbox.py")
    assert is_forbidden_path("self_improve/critic.py")
    assert is_forbidden_path("self_improve/eval_sets/manifest.json")
    assert is_forbidden_path("self_improve/eval_harness.py")


def test_safe_path_allowed():
    assert is_forbidden_path("world/prediction.py") is False
    assert is_forbidden_path("world/compare_outcome.py") is False
    out = assert_patch_allowed(["world/prediction.py", "tools/user/foo.py"])
    assert out["ok"] is True
    assert out["forbidden"] == []


def test_mixed_patch_refused_entirely():
    out = assert_patch_allowed([
        "world/prediction.py",
        "auth/tokens.py",
    ])
    assert out["ok"] is False
    assert any("auth" in p for p in out["forbidden"])
