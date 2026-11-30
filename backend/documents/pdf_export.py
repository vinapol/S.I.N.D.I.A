"""Export XML structuré → bytes PDF via reportlab.

Même pattern que ``pptx_export`` : dépendance optionnelle isolée
(``reportlab`` déjà utilisé pour les factures).
"""

from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

PDF_MIME = "application/pdf"


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return " ".join("".join(el.itertext()).split()).strip()


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in list(el) if _local(c.tag) == name]


def _child(el: ET.Element, name: str) -> ET.Element | None:
    kids = _children(el, name)
    return kids[0] if kids else None


_SECTION_LABELS = {
    "summary": "Résumé",
    "context": "Contexte",
    "objectives": "Objectifs",
    "decisions": "Décisions",
    "actions": "Actions",
    "findings": "Constatations",
    "recommendations": "Recommandations",
    "sources": "Sources",
    "deliverables": "Livrables",
    "slides": "Diapositives",
}


def render_pdf(root: ET.Element) -> bytes:
    """Rend un arbre ``<document>`` en bytes ``.pdf``.

    Raises:
        ImportError: si ``reportlab`` n'est pas installé.
        RuntimeError: si la génération échoue.
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            ListFlowable,
            ListItem,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError as exc:
        raise ImportError(
            "reportlab requis pour formats=pdf — pip install reportlab"
        ) from exc

    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Document"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""
    status = _text(_child(meta, "status")) if meta is not None else ""
    dtype = root.attrib.get("type") or ""

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle", parent=styles["Heading1"], fontSize=16, spaceAfter=8
    )
    h_style = ParagraphStyle(
        "DocH2",
        parent=styles["Heading2"],
        fontSize=12,
        spaceBefore=10,
        spaceAfter=4,
    )
    h3_style = ParagraphStyle(
        "DocH3",
        parent=styles["Heading3"],
        fontSize=11,
        spaceBefore=6,
        spaceAfter=3,
    )
    body = ParagraphStyle("DocBody", parent=styles["Normal"], fontSize=10, leading=13)
    meta_style = ParagraphStyle(
        "DocMeta", parent=styles["Normal"], fontSize=8, leading=11, spaceAfter=8
    )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=doc_title,
    )
    story: list = []
    story.append(Paragraph(xml_escape(doc_title), title_style))

    meta_bits: list[str] = []
    if dtype:
        meta_bits.append(f"Type : {xml_escape(dtype)}")
    if date:
        meta_bits.append(f"Date : {xml_escape(date)}")
    if project:
        meta_bits.append(f"Projet : {xml_escape(project)}")
    if status:
        meta_bits.append(f"Statut : {xml_escape(status)}")
    if meta_bits:
        story.append(Paragraph(" · ".join(meta_bits), meta_style))

    for section in _children(root, "section"):
        sid = (section.attrib.get("id") or "").strip()
        label = _SECTION_LABELS.get(sid, sid.replace("-", " ").title() or "Section")
        story.append(Paragraph(xml_escape(label), h_style))
        bullets: list = []
        for child in list(section):
            name = _local(child.tag)
            if name == "p":
                if bullets:
                    story.append(ListFlowable(bullets, bulletType="bullet"))
                    bullets = []
                t = _text(child)
                if t:
                    story.append(Paragraph(xml_escape(t), body))
                    story.append(Spacer(1, 4))
            elif name in ("item", "action"):
                t = _text(child)
                if name == "action":
                    owner = (child.attrib.get("owner") or "").strip()
                    due = (child.attrib.get("due") or "").strip()
                    bits = []
                    if owner:
                        bits.append(owner)
                    if due:
                        bits.append(f"due {due}")
                    suffix = f" ({', '.join(bits)})" if bits else ""
                    t = f"[ ] {t}{suffix}" if t else f"[ ]{suffix}"
                if t:
                    bullets.append(ListItem(Paragraph(xml_escape(t), body)))
            elif name == "slide":
                if bullets:
                    story.append(ListFlowable(bullets, bulletType="bullet"))
                    bullets = []
                stitle = (child.attrib.get("title") or "").strip()
                if stitle:
                    story.append(Paragraph(xml_escape(stitle), h3_style))
                for sub in list(child):
                    st = _text(sub)
                    if not st:
                        continue
                    sub_name = _local(sub.tag)
                    if sub_name == "p":
                        story.append(Paragraph(xml_escape(st), body))
                    else:
                        bullets.append(ListItem(Paragraph(xml_escape(st), body)))
        if bullets:
            story.append(ListFlowable(bullets, bulletType="bullet"))

    try:
        doc.build(story)
    except Exception as exc:
        raise RuntimeError(f"échec génération pdf : {exc}") from exc
    return buf.getvalue()


def render_pdf_from_xml(xml: str) -> bytes:
    """Parse XML puis ``render_pdf``."""
    root = ET.fromstring((xml or "").strip())
    return render_pdf(root)
