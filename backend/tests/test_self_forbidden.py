"""B5 — zone interdite : patch sur auth/tokens refusé avant HITL."""

from __future__ import annotations

from self_improve.forbidden import (
    assert_patch_allowed,
    is_forbidden_path,
    paths_from_unified_diff,
)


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


def test_path_traversal_and_case_forbidden():
    assert is_forbidden_path("tools/../auth/users.py") is True
    assert is_forbidden_path("backend/tools/../auth/users.py") is True
    assert is_forbidden_path("AUTH/users.py") is True
    assert is_forbidden_path("backend/AUTH/tokens.py") is True
    out = assert_patch_allowed(["../auth/tokens.py", "tools/user/x.py"])
    assert out["ok"] is False


def test_midpath_backend_segment_forbidden():
    """Tout avant un segment backend ne doit pas être ignoré (évasion CI)."""
    assert is_forbidden_path("tests/backend/world/conftest.py") is True
    assert is_forbidden_path("evil/backend/tools/user/x.py") is True
    out = assert_patch_allowed(["tests/backend/world/conftest.py"])
    assert out["ok"] is False


def test_world_and_executors_forbidden():
    """Allowlist = tools/user/ seulement — pas world/ ni boucle de récompense."""
    assert is_forbidden_path("world/prediction.py") is True
    assert is_forbidden_path("world/executors.py") is True
    assert is_forbidden_path("world/decision.py") is True
    assert is_forbidden_path("world/daily_objectives.py") is True
    assert is_forbidden_path("world/action_stats.py") is True


def test_self_improve_config_forbidden():
    assert is_forbidden_path("self_improve/config.py")
    assert is_forbidden_path("self_improve/audit.py")
    assert is_forbidden_path("self_improve/tool_pipeline.py")
    assert is_forbidden_path("self_improve/hitl_decisions.py")
    assert is_forbidden_path("app/factory.py")
    assert is_forbidden_path("tools/ide_tools.py")
    assert is_forbidden_path("tests/test_self_forbidden.py")


def test_safe_path_allowed():
    assert is_forbidden_path("tools/user/foo.py") is False
    assert is_forbidden_path("backend/tools/user/bar.py") is False
    out = assert_patch_allowed(["tools/user/foo.py"])
    assert out["ok"] is True
    assert out["forbidden"] == []


def test_mixed_patch_refused_entirely():
    out = assert_patch_allowed([
        "tools/user/ok.py",
        "auth/tokens.py",
    ])
    assert out["ok"] is False
    assert any("auth" in p for p in out["forbidden"])


def test_paths_from_unified_diff():
    patch = """\
diff --git a/tools/user/ok.py b/tools/user/ok.py
--- a/tools/user/ok.py
+++ b/tools/user/ok.py
@@ -1 +1 @@
-old
+new
diff --git a/auth/tokens.py b/auth/tokens.py
--- a/auth/tokens.py
+++ b/auth/tokens.py
@@ -1 +1 @@
-x
+y
rename from tools/user/old.py
rename to tools/user/new.py
copy from tools/user/ok.py
copy to .github/workflows/x.yml
"""
    paths = paths_from_unified_diff(patch)
    assert any("tools/user/ok.py" in p for p in paths)
    assert any("auth/tokens.py" in p for p in paths)
    assert any("tools/user/old.py" in p for p in paths)
    assert any("tools/user/new.py" in p for p in paths)
    assert any(".github/workflows/x.yml" in p for p in paths)

    # copy to CI → refus à l'assert
    out = assert_patch_allowed(paths)
    assert out["ok"] is False
    assert any(".github" in p or "workflows" in p for p in out["forbidden"])
