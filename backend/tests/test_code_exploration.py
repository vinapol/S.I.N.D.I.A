"""Tests du moteur d'errance et d'exploration autonome de code (Niveau 1)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock
import pytest

from exploration.code_extractor import (
    extract_code_knowledge,
    extract_python_code,
    extract_typescript_code,
)
from exploration import engine


# ---------------------------------------------------------------- Extracteur Python

def test_extract_python_code_classes_and_imports():
    code = '''"""Module de test animalier."""

import math
from os import path

class Animal:
    """Être vivant doué de mouvement."""
    def respirer(self):
        pass

class Mammifere(Animal):
    """Animal vertébré qui allaite ses petits."""
    def allaiter(self):
        pass

def observer(sujet: Animal):
    """Observe un animal dans son habitat."""
    pass
'''
    res = extract_python_code(code, "zoo", "src/zoo.py")
    assert res["ok"] is True
    assert res["language"] == "python"

    cands = res["candidates"]
    # Vérification héritage
    subsets = [c for c in cands if c["kind"] == "subset"]
    assert any(c["gauche"] == "Mammifere" and c["droite"] == "Animal" for c in subsets)

    # Vérification méthodes et fonctions
    pairs = [c for c in cands if c["kind"] == "pair"]
    assert any(c["gauche"] == "Mammifere" and c["rel"] == "définit_méthode" and c["droite"] == "allaiter" for c in pairs)
    assert any(c["gauche"] == "zoo" and c["rel"] == "définit_fonction" and c["droite"] == "observer" for c in pairs)

    # Vérification imports
    assert any(c["gauche"] == "zoo" and c["rel"] == "importe" and c["droite"] == "math" for c in pairs)
    assert any(c["gauche"] == "zoo" and c["rel"] == "importe" and c["droite"] == "os" for c in pairs)

    # Faits docstrings
    facts = res["facts"]
    assert any("Module de test animalier." in f for f in facts)
    assert any("Être vivant doué de mouvement." in f for f in facts)
    assert any("La classe Mammifere hérite de Animal." in f for f in facts)


def test_extract_python_code_syntax_error():
    broken = "def invalide(:"
    res = extract_python_code(broken, "bad", "bad.py")
    assert res["ok"] is False
    assert "Erreur de syntaxe" in res["error"]


# ---------------------------------------------------------------- Extracteur TypeScript

def test_extract_typescript_code():
    code = '''import { useState } from 'react';
import axios from 'axios';

/** Représente une entité de base. */
export interface Entity {
  id: string;
}

/** Utilisateur authentifié. */
export class User extends Entity {
  name: string;
}
'''
    res = extract_typescript_code(code, "models", "src/models.ts")
    assert res["ok"] is True
    assert res["language"] == "typescript"

    subsets = [c for c in res["candidates"] if c["kind"] == "subset"]
    assert any(c["gauche"] == "User" and c["droite"] == "Entity" for c in subsets)

    pairs = [c for c in res["candidates"] if c["kind"] == "pair"]
    assert any(c["gauche"] == "models" and c["rel"] == "importe" and c["droite"] == "react" for c in pairs)
    assert any(c["gauche"] == "models" and c["rel"] == "importe" and c["droite"] == "axios" for c in pairs)

    assert any("Représente une entité de base." in f for f in res["facts"])


# ---------------------------------------------------------------- Découverte de fichiers

def test_discover_files(tmp_path, monkeypatch):
    root = tmp_path / "projet"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("class A: pass")
    (root / "src" / "b.ts").write_text("class B extends A {}")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "lib.js").write_text("// ignore")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("# ignore")

    # Pointer _BACKEND_DIR vers un sous-dossier de tmp_path
    monkeypatch.setattr(engine, "_BACKEND_DIR", root / "backend")

    files = engine.discover_files([str(root / "src")])
    assert any("a.py" in f for f in files)
    assert any("b.ts" in f for f in files)
    assert not any("node_modules" in f for f in files)
    assert not any(".git" in f for f in files)


# ---------------------------------------------------------------- Cycle d'étape & État

def test_engine_start_stop_reset(tmp_path, monkeypatch):
    state_file = tmp_path / "exploration_state.json"
    monkeypatch.setattr(engine, "_STATE_FILE", state_file)
    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)

    st = engine.start(targets=["src"], interval_s=45)
    assert st["active"] is True
    assert st["interval_s"] == 45

    st2 = engine.stop()
    assert st2["active"] is False

    st3 = engine.reset()
    assert st3["total_explored"] == 0
    assert st3["facts_total"] == 0


def test_engine_step(tmp_path, monkeypatch):
    state_file = tmp_path / "exploration_state.json"
    monkeypatch.setattr(engine, "_STATE_FILE", state_file)
    monkeypatch.setattr(engine, "_DATA_DIR", tmp_path)

    src_dir = tmp_path / "sindia" / "my_code"
    src_dir.mkdir(parents=True)
    f1 = src_dir / "geom.py"
    f1.write_text("""class Shape: pass\nclass Circle(Shape): pass\n""")

    monkeypatch.setattr(engine, "_BACKEND_DIR", tmp_path / "sindia" / "backend")
    monkeypatch.setattr(
        engine,
        "discover_files",
        lambda targets=None, **kwargs: ["my_code/geom.py"],
    )

    # Mock DB et create_memory
    created_facts = []
    inserted_cands = []

    def fake_create_memory(content, tags, user_id, source="user", confiance=1.0, **kw):
        created_facts.append({"content": content, "source": source})
        return {"ok": True, "data": {"id": "f1"}}

    class _FakeConn:
        def execute(self, q, p=()):
            if "INSERT INTO relation_candidates" in q:
                inserted_cands.append(p)
                return MagicMock(fetchone=lambda: {"id": "c1"})
            return MagicMock(fetchone=lambda: None)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    import exploration.engine as eng
    monkeypatch.setattr(eng, "create_memory", fake_create_memory)
    monkeypatch.setattr(eng, "get_connection", lambda: _FakeConn())

    # 1ère étape
    res = engine.step(user_id="moise")
    assert res["ok"] is True
    assert res["file"] == "my_code/geom.py"
    assert res["facts_added"] >= 1
    assert res["candidates_added"] >= 1

    # Vérification que Circle hérite de Shape a bien été inséré en candidate
    assert any(p[1] == "subset" and p[2] == "Circle" and p[4] == "Shape" for p in inserted_cands)

    # 2ème étape : tout a été exploré
    res2 = engine.step(user_id="moise")
    assert res2.get("completed") is True


# ---------------------------------------------------------------- Endpoints API

def test_api_exploration_routes(monkeypatch):
    from auth.tokens import issue_token
    from fastapi.testclient import TestClient
    from main import app
    import exploration.engine as eng

    monkeypatch.setattr(
        eng,
        "status",
        lambda: {"ok": True, "active": False, "total_discovered": 5, "total_explored": 2},
    )
    monkeypatch.setattr(
        eng,
        "start",
        lambda targets=None, interval_s=None, sujets=None, **kw: {
            "ok": True,
            "active": True,
        },
    )
    monkeypatch.setattr(
        eng,
        "stop",
        lambda: {"ok": True, "active": False},
    )
    monkeypatch.setattr(
        eng,
        "step",
        lambda user_id="moise": {"ok": True, "file": "test.py", "facts_added": 2},
    )

    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {issue_token('moise', ttl_s=3600)}"})
    assert client.get("/exploration").json()["total_discovered"] == 5
    assert client.post("/exploration/start", json={"interval_s": 20}).json()["active"] is True
    assert client.post("/exploration/stop").json()["active"] is False
    assert client.post("/exploration/step").json()["file"] == "test.py"
