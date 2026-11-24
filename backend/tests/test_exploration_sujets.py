"""Filtre d'errance par sujets désignés."""

from __future__ import annotations

from exploration import engine as eng
from input.parse_guard import fast_path


def test_norm_sujets_dedup():
    assert eng._norm_sujets([" Structures ", "structures", "texte"]) == [
        "structures",
        "texte",
    ]


def test_file_matches_path(tmp_path, monkeypatch):
    f = tmp_path / "perception_engine.py"
    f.write_text("print('hello')\n", encoding="utf-8")
    assert eng._file_matches_sujets("perception_engine.py", f, ["perception"])
    assert not eng._file_matches_sujets("other.py", f, ["perception"])


def test_file_matches_contenu(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("def compter_occurrences(lst):\n    pass\n", encoding="utf-8")
    assert eng._file_matches_sujets("x.py", f, ["compter_occurrences"])


def test_challenges_for_sujets():
    all_c = [
        {"id": "1", "sujet": "texte", "description": "palindrome"},
        {"id": "2", "sujet": "structures", "description": "dict"},
    ]
    got = eng._challenges_for_sujets(all_c, ["texte"])
    assert [c["id"] for c in got] == ["1"]


def test_fast_path_explore_sujet():
    i, p = fast_path("explore le sujet structures")
    assert i == "EXPLORE_SUJETS"
    assert "structures" in (p.get("sujets") or [])


def test_fast_path_errance_multi():
    i, p = fast_path("errance sur texte et algorithmique")
    assert i == "EXPLORE_SUJETS"
    assert set(p.get("sujets") or []) >= {"texte", "algorithmique"}
