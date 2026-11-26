"""Prior code — agrégation leçons / faits / snippets."""

from __future__ import annotations

from world import code_prior as cp


def test_prior_prompt_block_assembles(monkeypatch):
    monkeypatch.setattr(cp, "_project_brief", lambda _u: "Projet actif : demo")
    monkeypatch.setattr(cp, "_snippet_lines", lambda *_a, **_k: ["Snippet « x »"])
    monkeypatch.setattr(
        cp, "_code_fact_lines", lambda *_a, **_k: ["[tools/x.py] def foo"]
    )
    monkeypatch.setattr(cp, "_learn_block", lambda _u: "Leçons : toujours tester")
    prior = cp.build_code_prior("u", "ajoute une fonction foo")
    block = cp.prior_prompt_block(prior)
    assert "Projet actif" in block
    assert "foo" in block
    assert "Snippet" in block
    assert "Leçons" in block


def test_code_facts_filter_by_tokens(monkeypatch):
    class _FakeConn:
        def execute(self, *_a, **_k):
            class R:
                def fetchall(self_inner):
                    return [
                        {
                            "content": "def parse_mail(): ...",
                            "source": "code:backend/mail.py",
                        },
                        {
                            "content": " unrelated hardware sensor ",
                            "source": "code:backend/sensors.py",
                        },
                    ]

            return R()

        def close(self):
            pass

    monkeypatch.setattr(cp, "get_connection", lambda: _FakeConn())
    lines = cp._code_fact_lines("u", "parse mail gmail", limit=5)
    assert len(lines) == 1
    assert "mail" in lines[0].casefold()


def test_recall_code_lines(monkeypatch):
    monkeypatch.setattr(
        cp,
        "build_code_prior",
        lambda *_a, **_k: {
            "project": "Projet actif : sindia",
            "snippets": ["Snippet « count »"],
            "facts": ["[x.py] def count"],
            "learn": "Leçons récentes (code) :\n- ok",
            "ok": True,
        },
    )
    rows = cp.recall_code_lines("u", "fonction count")
    assert rows
    assert any("sindia" in r["content"] for r in rows)
