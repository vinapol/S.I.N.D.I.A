"""Alphabet syntaxique — extract tags bornés."""

from __future__ import annotations

from world import code_syntax as sx


SAMPLE = '''
def total(nums):
    s = 0
    for n in nums:
        s += n
    return s

print(total(range(3)))
'''


def test_extract_python_core_tags():
    tags = sx.extract_tags(SAMPLE, langage="python")
    assert "def_fn" in tags
    assert "for_loop" in tags
    assert "return" in tags
    assert "call" in tags
    assert "print" in tags or "range" in tags
    # pas de noms locaux
    assert "total" not in tags
    assert "nums" not in tags
    assert all(t in sx.SYNTAX_ALL for t in tags)


def test_extract_ts_heuristics():
    code = "async function load() { for (const x of xs) { await fetch(x); } }"
    tags = sx.extract_tags(code, langage="typescript")
    assert "async_def" in tags or "def_fn" in tags
    assert "for_loop" in tags
    assert "await" in tags


def test_dominant_pair():
    assert sx.dominant_pair(["def_fn", "for_loop", "call"]) == (
        "def_fn",
        "for_loop",
    )
    assert sx.dominant_pair(["def_fn"]) is None


def test_seed_syntax_alphabet(monkeypatch):
    calls: list[tuple] = []

    def fake_add(user_id, element, set_name, poids=None):
        calls.append((element, set_name))
        return {"ok": True}

    monkeypatch.setattr(sx, "add_instance", fake_add)
    out = sx.seed_syntax_alphabet("u", langages=("python",))
    assert out["ok"]
    assert out["symbols"] == len(sx.SYNTAX_ALL)
    assert any(s == "syntaxe" for _, s in calls)
    assert any(s == "syntaxe_python" for _, s in calls)
