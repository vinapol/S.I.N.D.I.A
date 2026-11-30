"""Export DOCX / PDF — helpers + formats=docx,pdf (sans Word/Adobe desktop)."""

from __future__ import annotations

from xml.etree import ElementTree as ET

import pytest

from documents.docx_export import DOCX_MIME, render_docx_from_xml
from documents.pdf_export import PDF_MIME, render_pdf_from_xml
from documents.structured import create_structured_document, render_document_xml
from tools import registry

_SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<document type="note" template="default">
  <meta>
    <title>Demo Export</title>
    <date>2026-11-30</date>
    <project>SINDIA</project>
  </meta>
  <section id="body">
    <p>Intro courte.</p>
    <item>Point A</item>
    <item>Point B</item>
  </section>
</document>
"""


def test_render_document_xml_docx_monkeypatch(monkeypatch):
    monkeypatch.setattr(
        "documents.docx_export.render_docx",
        lambda root: b"PK-fake-docx",
    )
    out = render_document_xml(_SAMPLE_XML, fmt="docx")
    assert out["ok"] is True
    assert out["format"] == "docx"
    assert out["content"] == b"PK-fake-docx"
    assert out["title"] == "Demo Export"


def test_render_document_xml_pdf_monkeypatch(monkeypatch):
    monkeypatch.setattr(
        "documents.pdf_export.render_pdf",
        lambda root: b"%PDF-fake",
    )
    out = render_document_xml(_SAMPLE_XML, fmt="pdf")
    assert out["ok"] is True
    assert out["format"] == "pdf"
    assert out["content"] == b"%PDF-fake"
    assert out["title"] == "Demo Export"


def test_create_structured_document_docx(monkeypatch):
    saved = []

    monkeypatch.setattr(
        "documents.docx_export.render_docx",
        lambda root: b"PK-fake-docx-bytes",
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
        xml=_SAMPLE_XML,
        formats="docx",
    )
    assert out["ok"] is True
    assert any(s["format"] == "docx" for s in out["saved"])
    assert len(saved) == 1
    assert saved[0]["mime_type"] == DOCX_MIME
    assert saved[0]["data"] == b"PK-fake-docx-bytes"
    assert saved[0]["filename"].endswith(".docx")


def test_create_structured_document_pdf(monkeypatch):
    saved = []

    monkeypatch.setattr(
        "documents.pdf_export.render_pdf",
        lambda root: b"%PDF-1.4-fake",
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
        xml=_SAMPLE_XML,
        formats="pdf",
    )
    assert out["ok"] is True
    assert any(s["format"] == "pdf" for s in out["saved"])
    assert len(saved) == 1
    assert saved[0]["mime_type"] == PDF_MIME
    assert saved[0]["data"] == b"%PDF-1.4-fake"
    assert saved[0]["filename"].endswith(".pdf")


def test_create_structured_document_docx_import_error(monkeypatch):
    def boom(root):
        raise ImportError("python-docx requis")

    monkeypatch.setattr("documents.docx_export.render_docx", boom)
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: {"ok": True, "data": {"id": "x", "filename": kw["filename"]}},
    )
    out = create_structured_document(
        user_id="moise",
        xml=_SAMPLE_XML,
        formats="docx",
    )
    assert out.get("saved") == [] or not any(
        s.get("format") == "docx" for s in (out.get("saved") or [])
    )
    assert any("docx" in (e or "").lower() for e in (out.get("errors") or []))


def test_create_structured_document_pdf_import_error(monkeypatch):
    def boom(root):
        raise ImportError("reportlab requis")

    monkeypatch.setattr("documents.pdf_export.render_pdf", boom)
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: {"ok": True, "data": {"id": "x", "filename": kw["filename"]}},
    )
    out = create_structured_document(
        user_id="moise",
        xml=_SAMPLE_XML,
        formats="pdf",
    )
    assert out.get("saved") == [] or not any(
        s.get("format") == "pdf" for s in (out.get("saved") or [])
    )
    assert any("pdf" in (e or "").lower() or "reportlab" in (e or "").lower()
               for e in (out.get("errors") or []))


def test_create_structured_document_word_alias(monkeypatch):
    saved = []
    monkeypatch.setattr(
        "documents.docx_export.render_docx",
        lambda root: b"PK-word-alias",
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
        xml=_SAMPLE_XML,
        formats="word",
    )
    assert out["ok"] is True
    assert any(s["format"] == "docx" for s in out["saved"])


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("docx") is None,
    reason="python-docx non installé — CI mock via monkeypatch ailleurs",
)
def test_render_docx_real_bytes_if_lib_present():
    data = render_docx_from_xml(_SAMPLE_XML)
    assert isinstance(data, (bytes, bytearray))
    assert len(data) > 100
    assert data[:2] == b"PK"


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("reportlab") is None,
    reason="reportlab non installé — CI mock via monkeypatch ailleurs",
)
def test_render_pdf_real_bytes_if_lib_present():
    data = render_pdf_from_xml(_SAMPLE_XML)
    assert isinstance(data, (bytes, bytearray))
    assert len(data) > 100
    assert data[:4] == b"%PDF"


def test_registry_still_has_structured():
    assert "create_structured_document" in registry.TOOL_FUNCS


def test_sample_xml_parses():
    root = ET.fromstring(_SAMPLE_XML.strip())
    assert root.attrib.get("type") == "note"
