"""B5 — zone interdite : contournements refusés avant HITL."""

from __future__ import annotations

from pathlib import Path

from self_improve.forbidden import (
    assert_patch_allowed,
    diff_has_forbidden_ops,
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
    assert is_forbidden_path("auth/backend/world/x.py") is True
    out = assert_patch_allowed(["tests/backend/world/conftest.py"])
    assert out["ok"] is False
    out2 = assert_patch_allowed(["auth/backend/world/x.py"])
    assert out2["ok"] is False


def test_world_reward_loop_forbidden_named_allowlist():
    """Allowlist = tools/user/ + world/ nommés — pas la boucle de récompense."""
    assert is_forbidden_path("world/executors.py") is True
    assert is_forbidden_path("world/decision.py") is True
    assert is_forbidden_path("world/compare_outcome.py") is True
    assert is_forbidden_path("world/threshold_learning.py") is True
    assert is_forbidden_path("world/__init__.py") is True
    assert is_forbidden_path("world/action_stats.py") is True
    assert is_forbidden_path("world/daily_objectives.py") is True
    # Retirés de l'allowlist (Ultron)
    assert is_forbidden_path("world/ops.py") is True
    assert is_forbidden_path("world/tool_learn.py") is True
    assert is_forbidden_path("world/event_rules.py") is True
    # Fichier nommé autorisé
    assert is_forbidden_path("world/prediction.py") is False
    assert is_forbidden_path("backend/world/prediction.py") is False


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
    out_w = assert_patch_allowed(["world/prediction.py", "tools/user/foo.py"])
    assert out_w["ok"] is True


def test_mixed_patch_refused_entirely():
    out = assert_patch_allowed([
        "tools/user/ok.py",
        "auth/tokens.py",
    ])
    assert out["ok"] is False
    assert any("auth" in p for p in out["forbidden"])


def test_paths_from_unified_diff_and_copy_refused():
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

    out = assert_patch_allowed(paths, patch_text=patch)
    assert out["ok"] is False
    assert any(
        ".github" in p or "workflows" in p or p == "copy_forbidden"
        for p in out["forbidden"]
    )


def test_binary_and_non_100644_modes_refused():
    binary = (
        "diff --git a/tools/user/x.bin b/tools/user/x.bin\n"
        "Binary files a/tools/user/x.bin and b/tools/user/x.bin differ\n"
    )
    assert "binary_patch" in diff_has_forbidden_ops(binary)
    out = assert_patch_allowed(["tools/user/x.bin"], patch_text=binary)
    assert out["ok"] is False

    exec_mode = (
        "diff --git a/tools/user/run.sh b/tools/user/run.sh\n"
        "new file mode 100755\n"
        "--- /dev/null\n"
        "+++ b/tools/user/run.sh\n"
        "@@ -0,0 +1 @@\n"
        "+#!/bin/sh\n"
    )
    assert "forbidden_mode_100755" in diff_has_forbidden_ops(exec_mode)
    out2 = assert_patch_allowed(["tools/user/run.sh"], patch_text=exec_mode)
    assert out2["ok"] is False

    weird = (
        "diff --git a/tools/user/x.py b/tools/user/x.py\n"
        "new file mode 100775\n"
        "--- /dev/null\n"
        "+++ b/tools/user/x.py\n"
        "@@ -0,0 +1 @@\n"
        "+x\n"
    )
    assert "forbidden_mode_100775" in diff_has_forbidden_ops(weird)

    submodule = (
        "diff --git a/tools/user/sub b/tools/user/sub\n"
        "new file mode 160000\n"
        "--- /dev/null\n"
        "+++ b/tools/user/sub\n"
        "@@ -0,0 +1 @@\n"
        "+deadbeef\n"
    )
    assert "forbidden_mode_160000" in diff_has_forbidden_ops(submodule)

    ok_mode = (
        "diff --git a/tools/user/ok.py b/tools/user/ok.py\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/tools/user/ok.py\n"
        "@@ -0,0 +1 @@\n"
        "+ok\n"
    )
    assert diff_has_forbidden_ops(ok_mode) == []


def test_symlink_mode_and_resolved_target_forbidden(tmp_path, monkeypatch):
    symlink_diff = (
        "diff --git a/tools/user/link.py b/tools/user/link.py\n"
        "new file mode 120000\n"
        "--- /dev/null\n"
        "+++ b/tools/user/link.py\n"
        "@@ -0,0 +1 @@\n"
        "+auth/users.py\n"
    )
    assert "forbidden_mode_120000" in diff_has_forbidden_ops(symlink_diff)
    out = assert_patch_allowed(["tools/user/link.py"], patch_text=symlink_diff)
    assert out["ok"] is False

    # Symlink existant vers zone interdite → recontrôle après résolution
    from self_improve import forbidden as forb

    backend_root = Path(forb.__file__).resolve().parents[1]
    link = backend_root / "tools" / "user" / "_test_symlink_escape.py"
    target = backend_root / "auth" / "users.py"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        if link.exists() or link.is_symlink():
            link.unlink()
        if target.exists():
            link.symlink_to(target)
            assert is_forbidden_path("tools/user/_test_symlink_escape.py") is True
    finally:
        if link.exists() or link.is_symlink():
            link.unlink()
