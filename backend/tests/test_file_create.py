"""Création réelle de fichiers depuis le chat."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from input.parse_guard import correct_intent
from session.file_create import (
    extract_path_and_hint,
    handle_create_file,
    resolve_write_path,
)


def test_guard_create_script_python():
    i, out = correct_intent(
        "crée un script python hello.py qui affiche bonjour",
        "CHITCHAT",
        {},
    )
    assert i == "CREATE_FILE"
    assert out.get("path") == "hello.py"


def test_fast_path_creer_moi_fichier_python():
    from input.parse_guard import fast_path

    msg = (
        "créer moi un fichier python avec un code pour compter "
        "le nombre d'occurence d'un mot dans une liste de mot."
    )
    fp = fast_path(msg)
    assert fp is not None
    assert fp[0] == "CREATE_FILE"


def test_guard_create_fichier_texte():
    i, _ = correct_intent(
        "peux-tu créer un fichier texte notes.txt avec la liste des courses",
        "CHITCHAT",
        {},
    )
    assert i == "CREATE_FILE"


def test_extract_path_and_hint():
    path, hint = extract_path_and_hint(
        "crée un fichier ~/tmp/demo.py avec une fonction add"
    )
    assert path and path.endswith("demo.py")
    assert "add" in hint.casefold() or "fonction" in hint.casefold()


def test_handle_create_file_writes_txt(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "session.file_create._active_root",
        lambda _uid: tmp_path,
    )
    uid = f"u-{uuid4().hex[:6]}"
    out = handle_create_file(
        uid,
        "crée un fichier notes.txt avec acheter du pain",
        path="notes.txt",
        content="acheter du pain",
    )
    assert out["ok"], out
    p = tmp_path / "notes.txt"
    assert p.exists()
    assert "pain" in p.read_text()
    assert "`" in out["reply"] and "notes.txt" in out["reply"]


def test_handle_create_file_python_fallback(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "session.file_create._active_root",
        lambda _uid: tmp_path,
    )
    monkeypatch.setattr(
        "session.file_create._llm_content",
        lambda *_a, **_k: 'print("hi")\n',
    )
    out = handle_create_file(
        "u",
        "crée un fichier python calc.py qui calcule 1+1",
        path="calc.py",
    )
    assert out["ok"], out
    assert (tmp_path / "calc.py").read_text().startswith("print")


def test_resolve_under_project(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "session.file_create._active_root",
        lambda _uid: tmp_path,
    )
    p = resolve_write_path("u", "src/app.py", "crée un fichier")
    assert p == (tmp_path / "src" / "app.py").resolve()
