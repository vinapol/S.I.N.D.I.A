"""Tests Niveau 2 — Errance active de code (déterministes, sans LLM, sans DB).

Couvre :
- code_runner : succès, échec, timeout, modules bloqués
- code_generator : extraction de bloc Python de la réponse LLM (mock)
- snippet_store : save + list (mock DB)
- code_challenges : liste, pending, stats
- engine.step_challenge : cycle complet mocké (sans LLM, sans DB)
- engine.challenges_status : agrégation
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# code_runner tests
# ---------------------------------------------------------------------------

class TestCodeRunner:
    def test_simple_success(self):
        from exploration.code_runner import run_snippet
        code = "def add(a, b): return a + b"
        assertions = "assert add(1, 2) == 3\nassert add(0, 0) == 0"
        res = run_snippet(code, assertions)
        assert res["ok"] is True
        assert res["verdict"] == "passed"
        assert res["duration_ms"] >= 0

    def test_assertion_failure(self):
        from exploration.code_runner import run_snippet
        code = "def add(a, b): return a - b"   # Volontairement faux
        assertions = "assert add(1, 2) == 3"
        res = run_snippet(code, assertions)
        assert res["ok"] is False
        assert res["verdict"] == "failed"
        assert res["stderr"] != "" or res["stdout"] != ""

    def test_syntax_error(self):
        from exploration.code_runner import run_snippet
        code = "def broken(:"  # Syntaxe invalide
        assertions = "assert True"
        res = run_snippet(code, assertions)
        assert res["ok"] is False
        assert res["verdict"] == "failed"

    def test_timeout(self):
        from exploration.code_runner import run_snippet
        code = "while True: pass"
        assertions = "assert True"
        res = run_snippet(code, assertions, timeout_s=1.0)
        assert res["ok"] is False
        # verdict peut être 'failed' (TimeoutExpired → stderr)
        assert res["verdict"] == "failed"
        assert "délai" in res["stderr"].lower() or res["duration_ms"] >= 900

    def test_blocked_module(self):
        from exploration.code_runner import run_snippet
        code = "import os\nresult = os.listdir('.')"
        assertions = "assert True"
        res = run_snippet(code, assertions)
        assert res["ok"] is False
        assert res["verdict"] == "blocked"
        assert "os" in res["forbidden_modules"]

    def test_allowed_module_re(self):
        from exploration.code_runner import run_snippet
        code = "import re\ndef trouver(texte): return re.findall(r'\\d+', texte)"
        assertions = "assert trouver('abc 42 def 7') == ['42', '7']"
        res = run_snippet(code, assertions)
        assert res["ok"] is True
        assert res["verdict"] == "passed"


# ---------------------------------------------------------------------------
# code_generator tests (mock LLM)
# ---------------------------------------------------------------------------

class TestCodeGenerator:
    def test_extract_python_block(self):
        """Teste que _extract_code_from_response reconnaît un bloc ```python."""
        from exploration.code_generator import _extract_code_from_response
        response = "Voici la solution :\n```python\ndef add(a, b):\n    return a + b\n```\nBon courage !"
        code = _extract_code_from_response(response)
        assert code is not None
        assert "def add" in code

    def test_extract_unnamed_block(self):
        from exploration.code_generator import _extract_code_from_response
        response = "```\ndef foo(): return 42\n```"
        code = _extract_code_from_response(response)
        assert code is not None
        assert "def foo" in code

    def test_extract_no_block_returns_none(self):
        from exploration.code_generator import _extract_code_from_response
        code = _extract_code_from_response("Je ne sais pas répondre.")
        assert code is None

    def test_fallback_raw_def(self):
        from exploration.code_generator import _extract_code_from_response
        # Réponse sans délimiteurs mais qui commence par def
        raw = "def add(a, b):\n    return a + b"
        code = _extract_code_from_response(raw)
        assert code is not None

    def test_generate_code_llm_unavailable(self):
        """Quand le LLM est absent, generate_code retourne ok=False proprement."""
        from exploration.code_generator import generate_code
        # On force une URL invalide
        with patch("exploration.code_generator._LLM_BASE_URL", "http://127.0.0.1:1"):
            res = generate_code("Écris add(a,b)", "assert add(1,2)==3")
        assert res["ok"] is False
        assert res["code"] is None
        assert res["error"] is not None


# ---------------------------------------------------------------------------
# code_challenges tests
# ---------------------------------------------------------------------------

class TestCodeChallenges:
    def test_get_all_returns_list(self):
        from exploration.code_challenges import get_all_challenges
        challenges = get_all_challenges()
        assert isinstance(challenges, list)
        assert len(challenges) >= 5

    def test_all_have_required_fields(self):
        from exploration.code_challenges import get_all_challenges
        for c in get_all_challenges():
            assert "id" in c
            assert "sujet" in c
            assert "description" in c
            assert "assertions" in c
            assert c["statut"] in ("pending", "passed", "failed", "skipped")

    def test_get_pending_returns_pending_only(self):
        from exploration.code_challenges import get_pending_challenges
        pending = get_pending_challenges()
        assert all(c["statut"] == "pending" for c in pending)
        assert len(pending) > 0

    def test_deepcopy_isolation(self):
        """Modifier un challenge retourné ne doit pas modifier le suivant appel."""
        from exploration.code_challenges import get_all_challenges
        c1 = get_all_challenges()
        c1[0]["statut"] = "passed"
        c2 = get_all_challenges()
        assert c2[0]["statut"] == "pending"


# ---------------------------------------------------------------------------
# snippet_store tests (mock DB)
# ---------------------------------------------------------------------------

class TestSnippetStore:
    def _make_mock_conn(self, rows=None):
        """Fabrique une fausse connexion DB."""
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = ("fake-uuid-123",)
        mock_cursor.fetchall.return_value = rows or []
        mock_conn = MagicMock()
        mock_conn.execute.return_value = mock_cursor
        return mock_conn

    def test_save_snippet_passed(self):
        from exploration import snippet_store
        mock_conn = self._make_mock_conn()
        # Import tardif dans snippet_store → patch le module source db
        import db as db_mod
        import memory.create_memory as cm_mod
        with patch.object(db_mod, "get_connection", return_value=mock_conn):
            with patch.object(cm_mod, "create_memory", return_value={"ok": True}):
                res = snippet_store.save_snippet(
                    user_id="moise",
                    sujet="algorithmique",
                    description="Trier une liste",
                    code="def trier(lst): return sorted(lst)",
                    verdict="passed",
                )
        assert res["ok"] is True
        assert res["id"] == "fake-uuid-123"

    def test_save_snippet_failed_no_rag(self):
        """Un snippet échoué ne doit pas appeler create_memory."""
        from exploration import snippet_store
        mock_conn = self._make_mock_conn()
        import db as db_mod
        import memory.create_memory as cm_mod
        with patch.object(db_mod, "get_connection", return_value=mock_conn):
            with patch.object(cm_mod, "create_memory") as mock_rag:
                res = snippet_store.save_snippet(
                    user_id="moise",
                    sujet="test",
                    description="Foo",
                    code="def foo(): pass",
                    verdict="failed",
                    erreur="AssertionError",
                )
        mock_rag.assert_not_called()
        assert res["ok"] is True

    def test_save_snippet_invalid_verdict(self):
        from exploration.snippet_store import save_snippet
        res = save_snippet(
            user_id="moise", sujet="test", description="X",
            code="pass", verdict="invalid_verdict",
        )
        assert res["ok"] is False
        assert "verdict invalide" in res["error"]

    def test_list_snippets_calls_db(self):
        from exploration import snippet_store
        from datetime import datetime, timezone
        fake_rows = [
            ("uuid-1", "python", "algorithmique", "Trier", "def trier(l): return sorted(l)",
             "passed", None, 1, "exploration:level2", datetime.now(timezone.utc)),
        ]
        mock_conn = self._make_mock_conn(rows=fake_rows)
        import db as db_mod
        with patch.object(db_mod, "get_connection", return_value=mock_conn):
            res = snippet_store.list_snippets(user_id="moise")
        assert res["ok"] is True
        assert len(res["snippets"]) == 1
        assert res["snippets"][0]["verdict"] == "passed"


# ---------------------------------------------------------------------------
# engine.step_challenge tests (cycle complet mocké)
# ---------------------------------------------------------------------------

class TestStepChallenge:
    def test_level2_disabled_by_default(self):
        """Sans LEVEL2_ENABLED=1, step_challenge doit retourner skipped."""
        import os
        from exploration import engine
        env = {k: v for k, v in os.environ.items() if k != "LEVEL2_ENABLED"}
        env["LEVEL2_ENABLED"] = "0"
        with patch.dict(os.environ, env, clear=True):
            res = engine.step_challenge(user_id="moise")
        assert res["ok"] is False
        assert res.get("skipped") is True
        assert "LEVEL2_ENABLED" in res["reason"]

    def test_step_challenge_full_success(self):
        """Cycle complet mocké : LLM répond, runner passe, snippet persisté."""
        import os
        from exploration import engine

        fake_gen = {
            "ok": True,
            "code": "def trier(lst): return sorted(lst)",
            "raw_response": "```python\ndef trier(lst): return sorted(lst)\n```",
            "model": "qwen2.5-coder:7b",
            "error": None,
        }
        fake_run = {
            "ok": True,
            "verdict": "passed",
            "stdout": "",
            "stderr": "",
            "duration_ms": 12.0,
            "forbidden_modules": [],
        }
        fake_save = {"ok": True, "id": "saved-uuid", "error": None}
        fake_stats = {"ok": True, "passed": 0, "failed": 0, "skipped": 0}

        import exploration.code_generator as cg_mod
        import exploration.code_runner as cr_mod
        import exploration.snippet_store as ss_mod
        with patch.dict(os.environ, {"LEVEL2_ENABLED": "1"}, clear=False):
            with patch.object(engine, "_done_challenges", return_value={}):
                with patch.object(engine, "_save_state"):
                    with patch.object(cg_mod, "generate_code", return_value=fake_gen):
                        with patch.object(cr_mod, "run_snippet", return_value=fake_run):
                            with patch.object(ss_mod, "save_snippet", return_value=fake_save):
                                with patch.object(ss_mod, "get_challenge_stats", return_value=fake_stats):
                                    res = engine.step_challenge(user_id="moise")

        assert res["ok"] is True
        assert res["verdict"] == "passed"
        assert res["snippet_id"] == "saved-uuid"
        assert res["tentatives"] == 1

    def test_step_challenge_retry_then_pass(self):
        """LLM échoue au premier essai, réussit au second."""
        import os
        from exploration import engine

        call_count = {"n": 0}

        def fake_gen(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return {"ok": True, "code": "def trier(lst): return lst",
                        "raw_response": "", "model": "mock", "error": None}
            return {"ok": True, "code": "def trier(lst): return sorted(lst)",
                    "raw_response": "", "model": "mock", "error": None}

        run_count = {"n": 0}
        def fake_run(code, assertions, **kwargs):
            run_count["n"] += 1
            if run_count["n"] == 1:
                return {"ok": False, "verdict": "failed", "stdout": "",
                        "stderr": "AssertionError", "duration_ms": 5.0, "forbidden_modules": []}
            return {"ok": True, "verdict": "passed", "stdout": "",
                    "stderr": "", "duration_ms": 8.0, "forbidden_modules": []}

        fake_save = {"ok": True, "id": "uuid-retry", "error": None}
        fake_stats = {"ok": True, "passed": 0, "failed": 0, "skipped": 0}

        import exploration.code_generator as cg_mod
        import exploration.code_runner as cr_mod
        import exploration.snippet_store as ss_mod
        with patch.dict(os.environ, {"LEVEL2_ENABLED": "1"}, clear=False):
            with patch.object(engine, "_done_challenges", return_value={}):
                with patch.object(engine, "_save_state"):
                    with patch.object(cg_mod, "generate_code", side_effect=fake_gen):
                        with patch.object(cr_mod, "run_snippet", side_effect=fake_run):
                            with patch.object(ss_mod, "save_snippet", return_value=fake_save):
                                with patch.object(ss_mod, "get_challenge_stats", return_value=fake_stats):
                                    res = engine.step_challenge(user_id="moise")

        assert res["ok"] is True
        assert res["verdict"] == "passed"
        assert res["tentatives"] == 2

    def test_step_challenge_max_retries_skipped(self):
        """Après N échecs consécutifs, verdict = 'skipped'."""
        import os
        from exploration import engine

        fake_gen = {"ok": True, "code": "def trier(lst): return 42",
                    "raw_response": "", "model": "mock", "error": None}
        fake_run = {"ok": False, "verdict": "failed", "stdout": "",
                    "stderr": "AssertionError: [1,2,3] != 42",
                    "duration_ms": 5.0, "forbidden_modules": []}
        fake_save = {"ok": True, "id": "uuid-skip", "error": None}
        fake_stats = {"ok": True, "passed": 0, "failed": 0, "skipped": 0}

        import exploration.code_generator as cg_mod
        import exploration.code_runner as cr_mod
        import exploration.snippet_store as ss_mod
        with patch.dict(os.environ, {"LEVEL2_ENABLED": "1", "CODE_CHALLENGES_RETRIES": "3"}, clear=False):
            with patch.object(engine, "_done_challenges", return_value={}):
                with patch.object(engine, "_save_state"):
                    with patch.object(cg_mod, "generate_code", return_value=fake_gen):
                        with patch.object(cr_mod, "run_snippet", return_value=fake_run):
                            with patch.object(ss_mod, "save_snippet", return_value=fake_save) as mock_save:
                                with patch.object(ss_mod, "get_challenge_stats", return_value=fake_stats):
                                    res = engine.step_challenge(user_id="moise")

        # Après 3 tentatives toutes ratées → skipped
        assert res["tentatives"] == 3
        # save_snippet appelé avec verdict='skipped'
        call_kwargs = mock_save.call_args[1]
        assert call_kwargs["verdict"] == "skipped"

    def test_challenges_status_level2_disabled(self):
        import os
        from exploration import engine
        fake_stats = {"ok": True, "passed": 2, "failed": 1, "skipped": 0}
        import exploration.snippet_store as ss_mod
        with patch.dict(os.environ, {"LEVEL2_ENABLED": "0"}, clear=False):
            with patch.object(ss_mod, "get_challenge_stats", return_value=fake_stats):
                res = engine.challenges_status(user_id="moise")
        assert res["ok"] is True
        assert res["level2_enabled"] is False
        assert res["snippets"]["passed"] == 2
