"""Présentation / export PPTX — helpers + formats=pptx (sans PowerPoint desktop)."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from documents.pptx_export import PPTX_MIME, _collect_slides, render_pptx_from_xml
from documents.structured import (
    DOC_TYPES,
    create_structured_document,
    list_structured_templates,
    render_document_xml,
    validate_document_xml,
)
from tools import registry

_TEMPLATES = Path(__file__).resolve().parents[1] / "documents" / "templates"

_PRESENTATION_XML = """<?xml version="1.0" encoding="UTF-8"?>
<document type="presentation" template="default">
  <meta>
    <title>Demo PPTX</title>
    <date>2026-11-30</date>
    <project>SINDIA</project>
  </meta>
  <section id="slides">
    <slide title="Contexte">
      <p>Intro</p>
      <item>Point A</item>
    </slide>
    <slide title="Suite">
      <item>Point B</item>
    </slide>
  </section>
</document>
"""


def test_presentation_in_catalog():
    assert "presentation" in DOC_TYPES
    out = list_structured_templates(user_id="test")
    assert out["ok"] is True
    assert "presentation" in out["catalog"]
    types = {e["type"] for e in out["examples"]}
    assert "presentation" in types


def test_validate_presentation_example():
    xml = (_TEMPLATES / "presentation.example.xml").read_text(encoding="utf-8")
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "presentation"


def test_reject_presentation_without_slides():
    xml = """
    <document type="presentation">
      <meta><title>Vide</title></meta>
      <section id="slides"><p>pas de slide</p></section>
    </document>
    """
    out = validate_document_xml(xml)
    assert out["ok"] is False
    assert "slide" in (out.get("error") or "").lower()


def test_collect_slides_from_xml():
    root = ET.fromstring(_PRESENTATION_XML.strip())
    slides = _collect_slides(root)
    assert len(slides) >= 2
    titles = [s["title"] for s in slides]
    assert "Contexte" in titles
    assert "Suite" in titles
    bullets_ctx = next(s["bullets"] for s in slides if s["title"] == "Contexte")
    assert any("Point A" in b for b in bullets_ctx)


def test_render_document_xml_pptx_monkeypatch(monkeypatch):
    monkeypatch.setattr(
        "documents.pptx_export.render_pptx",
        lambda root: b"PK-fake-pptx",
    )
    out = render_document_xml(_PRESENTATION_XML, fmt="pptx")
    assert out["ok"] is True
    assert out["format"] == "pptx"
    assert out["content"] == b"PK-fake-pptx"
    assert out["title"] == "Demo PPTX"


def test_create_structured_document_pptx(monkeypatch):
    saved = []

    monkeypatch.setattr(
        "documents.pptx_export.render_pptx",
        lambda root: b"PK-fake-pptx-bytes",
    )
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: (
            saved.append(kw)
            or {
                "ok": True,
                "data": {"id": f"id-{len(saved)}", "filename": kw["filename"]},
            }
        ),
    )
    out = create_structured_document(
        user_id="moise",
        xml=_PRESENTATION_XML,
        formats="pptx",
    )
    assert out["ok"] is True
    assert any(s["format"] == "pptx" for s in out["saved"])
    assert len(saved) == 1
    assert saved[0]["mime_type"] == PPTX_MIME
    assert saved[0]["data"] == b"PK-fake-pptx-bytes"
    assert saved[0]["filename"].endswith(".pptx")


def test_create_structured_document_pptx_import_error(monkeypatch):
    def boom(root):
        raise ImportError("python-pptx requis")

    monkeypatch.setattr("documents.pptx_export.render_pptx", boom)
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: {"ok": True, "data": {"id": "x", "filename": kw["filename"]}},
    )
    out = create_structured_document(
        user_id="moise",
        xml=_PRESENTATION_XML,
        formats="pptx",
    )
    # pas de fichier sauvé ; erreur explicite
    assert out.get("saved") == [] or not any(
        s.get("format") == "pptx" for s in (out.get("saved") or [])
    )
    assert any("pptx" in (e or "").lower() for e in (out.get("errors") or []))


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("pptx") is None,
    reason="python-pptx non installé — CI mock via monkeypatch ailleurs",
)
def test_render_pptx_real_bytes_if_lib_present():
    data = render_pptx_from_xml(_PRESENTATION_XML)
    assert isinstance(data, (bytes, bytearray))
    assert len(data) > 100
    # ZIP/OOXML signature
    assert data[:2] == b"PK"


def test_registry_still_has_structured():
    assert "create_structured_document" in registry.TOOL_FUNCS
