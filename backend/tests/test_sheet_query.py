"""sheet_query — filtre déterministe xlsx/csv → .md."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import sheet_query as sq


@pytest.fixture
def xlsx_fixture(tmp_path: Path) -> Path:
    openpyxl = pytest.importorskip("openpyxl")
    path = tmp_path / "prospects.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prospects"
    ws.append(["Priorité", "Type", "Entreprise", "Email"])
    ws.append(["Top", "startup", "Alpha", "a@ex.com"])
    ws.append(["B", "startup", "Beta", "b@ex.com"])
    ws.append(["Top", "startup", "Gamma", "g@ex.com"])
    ws.append(["C", "esn", "Delta", "d@ex.com"])
    wb.save(path)
    return path


@pytest.fixture
def empty_xlsx(tmp_path: Path) -> Path:
    openpyxl = pytest.importorskip("openpyxl")
    path = tmp_path / "vide.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Priorité", "Entreprise"])
    wb.save(path)
    return path


def test_sheet_query_filtre_exact(xlsx_fixture: Path, tmp_path: Path, monkeypatch):
    out = tmp_path / "export"
    out.mkdir()
    monkeypatch.setattr(sq, "_active_export_dir", lambda _uid: out)
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))

    res = sq.sheet_query(
        "moise",
        fichier=str(xlsx_fixture),
        filtre={"colonne": "Priorité", "valeur": "Top"},
        colonnes=["Entreprise", "Email"],
        export_name="startups_top.md",
    )
    assert res["ok"] is True
    assert res["n"] == 2
    md = Path(res["path"]).read_text(encoding="utf-8")
    assert "Alpha" in md
    assert "Gamma" in md
    assert "Beta" not in md
    assert "Delta" not in md
    assert "a@ex.com" in md


def test_sheet_query_colonne_absente(xlsx_fixture: Path, tmp_path: Path, monkeypatch):
    out = tmp_path / "export"
    out.mkdir()
    monkeypatch.setattr(sq, "_active_export_dir", lambda _uid: out)
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))

    res = sq.sheet_query(
        "moise",
        fichier=str(xlsx_fixture),
        filtre={"colonne": "Inconnue", "valeur": "Top"},
    )
    assert res["ok"] is False
    assert res.get("ask_user") is True
    assert "Priorité" in (res.get("headers") or [])


def test_sheet_query_fichier_vide(empty_xlsx: Path, tmp_path: Path, monkeypatch):
    out = tmp_path / "export"
    out.mkdir()
    monkeypatch.setattr(sq, "_active_export_dir", lambda _uid: out)
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))

    res = sq.sheet_query(
        "moise",
        fichier=str(empty_xlsx),
        filtre={"colonne": "Priorité", "valeur": "Top"},
    )
    assert res["ok"] is True
    assert res["n"] == 0
    md = Path(res["path"]).read_text(encoding="utf-8")
    assert "Aucune ligne" in md


def test_propose_filter_heuristic(xlsx_fixture: Path, monkeypatch):
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))
    res = sq.propose_sheet_filter(
        "moise",
        fichier=str(xlsx_fixture),
        demande="extrait les startup top priorité",
    )
    assert res["ok"] is True
    assert res["filtre"]["colonne"] == "Priorité"
    assert str(res["filtre"]["valeur"]).casefold() == "top"


def test_propose_filter_prioritaire_sans_top(xlsx_fixture: Path, monkeypatch):
    """« prioritaire » sans mot Top → valeur haute déduite des cellules."""
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))
    res = sq.propose_sheet_filter(
        "moise",
        fichier=str(xlsx_fixture),
        demande="extrait les startup prioritaire puis note dans un .md",
    )
    assert res["ok"] is True
    assert res["filtre"]["colonne"] == "Priorité"
    assert str(res["filtre"]["valeur"]).casefold() == "top"


def test_resume_pending_column_name(xlsx_fixture: Path, tmp_path: Path, monkeypatch):
    out = tmp_path / "export"
    out.mkdir()
    monkeypatch.setattr(sq, "_active_export_dir", lambda _uid: out)
    monkeypatch.setattr(sq, "_resolve_path", lambda _uid, f, **_k: Path(f))

    sq.set_pending_sheet(
        "sess-1",
        {
            "user_id": "moise",
            "fichier": str(xlsx_fixture),
            "headers": ["Priorité", "Type", "Entreprise", "Email"],
            "demande": "extrait les startup prioritaire",
        },
    )
    res = sq.resume_sheet_filter_answer("moise", "sess-1", "Priorité")
    assert res is not None
    assert res["ok"] is True
    assert res["n"] == 2
    assert sq.peek_pending_sheet("sess-1") is None
