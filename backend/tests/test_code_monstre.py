"""Tests banque code — projets, git tokens, compose session (sans LLM)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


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
