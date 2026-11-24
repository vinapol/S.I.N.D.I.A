"""Tests banque code monstrueuse — runners JS, curriculum packs, projects (sans LLM)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


class TestJsRunner:
    def test_sum_ts(self):
        from exploration.code_runner import run_challenge

        r = run_challenge(
            "typescript",
            "function sum(a, b) { return a + b; }",
            "assert(sum(1, 2) === 3);",
        )
        assert r["verdict"] == "passed"

    def test_blocked_fs(self):
        from exploration.code_runner import run_challenge

        r = run_challenge(
            "typescript",
            "const fs = require('fs');\nfunction x(){return 1}",
            "assert(x()===1);",
        )
        assert r["verdict"] == "blocked"


class TestCurriculumPacks:
    def test_packs_exist(self):
        root = Path(__file__).resolve().parents[1] / "exploration" / "curriculum"
        assert (root / "python_pack.json").exists()
        assert (root / "react_pack.json").exists()

    def test_load_pack_count(self):
        from exploration.code_challenges import _load_pack_dicts

        items = _load_pack_dicts()
        assert len(items) >= 100
        langs = {i["langage"] for i in items}
        assert "python" in langs
        assert "typescript" in langs


class TestProjectsSafePath:
    def test_safe_under_root(self):
        from session.code_edit import _safe_under_root

        root = Path("/tmp")
        assert _safe_under_root(root, "foo.py") is not None
        assert _safe_under_root(root, "../etc/passwd") is None


class TestGitTokenStatus:
    def test_status_without_tokens(self, tmp_path):
        from session import git_remote

        with patch.object(git_remote, "_SECRETS", tmp_path / "git_tokens.json"):
            st = git_remote.token_status()
        assert st["ok"] is True
        assert st["github"] is False


class TestCompose:
    def test_is_compose_utterance(self):
        from session.code_compose import is_compose_utterance

        assert is_compose_utterance("assemble un module avec tes snippets")
        assert not is_compose_utterance("bonjour")

    def test_heuristic_plan(self):
        from session.code_compose import _heuristic_plan

        steps = _heuristic_plan("trie une liste et group by")
        assert len(steps) >= 1
        assert any("tri" in s["query"] or "group" in s["query"] for s in steps)
