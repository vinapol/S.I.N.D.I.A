"""Tests outils fichiers : create_file, read_local_file, list_files."""

from __future__ import annotations

from pathlib import Path

from tools.file_ops import create_file, list_files, read_local_file


def test_guard_from_chitchat():
    from input.parse_guard import correct_intent

    i, _ = correct_intent("crée un fichier notes.md pour mes courses", "CHITCHAT", {})
    assert i == "CREATE_FILE"
    i, _ = correct_intent("lis le fichier ~/Documents/notes.md", "CHITCHAT", {})
    assert i == "READ_LOCAL_FILE"
    i, _ = correct_intent("liste les fichiers de mon dossier", "CHITCHAT", {})
    assert i == "LIST_FILES"


def _allow(monkeypatch, root: Path) -> None:
    monkeypatch.setenv("SINDIA_WORKSPACES", str(root))
    monkeypatch.delenv("SINDIA_FILE_ROOTS", raising=False)


def test_create_and_read(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: None)
    out = create_file("u", "notes/todo.md", "acheter du pain")
    assert out["ok"], out
    p = tmp_path / "notes" / "todo.md"
    assert p.exists() and "pain" in p.read_text()

    r = read_local_file("u", str(p))
    assert r["ok"] and r["chars"] > 0
    assert r["data"][0]["text"].startswith("acheter du pain")


def test_create_relative_under_active_project(tmp_path: Path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    _allow(monkeypatch, tmp_path / "other")
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: root)
    out = create_file("u", "src/hello.py", "print(1)")
    assert out["ok"], out
    assert Path(out["path"]) == root / "src" / "hello.py"
    assert (root / "src" / "hello.py").read_text().startswith("print")


def test_append(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: None)
    f = str(tmp_path / "journal.txt")
    assert create_file("u", f, "ligne 1")["ok"]
    out = create_file("u", f, "ligne 2", append=True)
    assert out["ok"] and out["append"] is True
    text = Path(f).read_text()
    assert "ligne 1" in text and "ligne 2" in text
    # sans append → réécrit
    assert create_file("u", f, "seul")["ok"]
    assert Path(f).read_text() == "seul\n"


def test_refuse_proc_sys_dev(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    for target in ("/proc/test", "/sys/test", "/dev/null"):
        out = create_file("u", target, "x")
        assert not out["ok"] and out["path"] == target
        out = read_local_file("u", target)
        assert not out["ok"]


def test_refuse_dir_and_missing(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    d = tmp_path / "dossier"
    d.mkdir()
    out = create_file("u", str(d), "x")
    assert not out["ok"] and "dossier" in out["error"]
    out = read_local_file("u", str(d))
    assert not out["ok"]
    out = read_local_file("u", str(tmp_path / "absent.txt"))
    assert not out["ok"] and "introuvable" in out["error"]


def test_write_cap(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    monkeypatch.setattr("tools.file_ops._active_code_root", lambda _uid: None)
    monkeypatch.setenv("FILE_TOOL_MAX_CHARS", "100")
    out = create_file("u", "cap.txt", "a" * 500)
    assert out["ok"] and out["truncated"] is True
    assert Path(tmp_path / "cap.txt").stat().st_size <= 101


def test_list_files(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _allow(monkeypatch, tmp_path)
    (tmp_path / "a.txt").write_text("a")
    sub = tmp_path / "sub"
    sub.mkdir()
    out = list_files("u", str(tmp_path))
    assert out["ok"] and out["count"] == 2
    names = {r["name"]: r for r in out["data"]}
    assert names["a.txt"]["kind"] == "file" and names["a.txt"]["size"] == 1
    assert names["sub"]["kind"] == "dir"
    out = list_files("u", str(tmp_path / "absent"))
    assert not out["ok"]
