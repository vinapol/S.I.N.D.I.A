"""Causalité d'assemblage — extraction + schéma (sans LLM)."""

from exploration.compose_causal import _extract_blocks, ensure_schema, is_active, status


def test_extract_blocks_basic():
    raw = (
        "Trie puis filtre une liste\n"
        "```python\n"
        "def compose(xs):\n    return xs\n"
        "```\n"
        "```python\n"
        "assert compose([1]) == [1]\n"
        "```\n"
    )
    hyp, glue, asserts = _extract_blocks(raw)
    assert "Trie" in hyp
    assert "def compose" in glue
    assert "assert" in asserts


def test_schema_and_status():
    ensure_schema()
    assert is_active() in (True, False)
    st = status(user_id="moise")
    assert st.get("ok") is True
    assert "recipes" in st
    assert "daily" in st
