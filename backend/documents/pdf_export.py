"""Export XML structuré → bytes PDF stylé (miroir présentation / notes).

Utilise reportlab + palettes ``pptx_themes`` pour un rendu cohérent.
"""

from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

from documents.pptx_themes import resolve_theme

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


def _theme_name(root: ET.Element) -> str:
    meta = _child(root, "meta")
    if meta is not None:
        t = _text(_child(meta, "theme"))
        if t:
            return t
    return (root.attrib.get("theme") or "").strip() or "charcoal"


def _hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _item_md_link(el: ET.Element) -> str:
    """Texte item + lien markdown si url présente."""
    t = _text(el)
    url = (el.attrib.get("url") or "").strip()
    title = (el.attrib.get("title") or "").strip()
    if url and title:
        return f'<a href="{xml_escape(url, {"\"": "&quot;"})}" color="blue">{xml_escape(title)}</a> — {xml_escape(url)}'
    if url and t:
        # t peut déjà contenir « Title — url »
        if url in t:
            label = t.replace(f" — {url}", "").replace(url, "").strip(" —") or t
            return (
                f'<a href="{xml_escape(url, {"\"": "&quot;"})}" color="blue">'
                f"{xml_escape(label)}</a>"
                f" — <font size='8' color='#668'>{xml_escape(url)}</font>"
            )
        return (
            f"{xml_escape(t)} — "
            f'<a href="{xml_escape(url, {"\"": "&quot;"})}" color="blue">'
            f"{xml_escape(url)}</a>"
        )
    return xml_escape(t)


def render_pdf(root: ET.Element) -> bytes:
    """Rend un arbre ``<document>`` en bytes ``.pdf`` stylé."""
    try:
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            HRFlowable,
            KeepTogether,
            ListFlowable,
            ListItem,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:
        raise ImportError(
            "reportlab requis pour formats=pdf — pip install reportlab"
        ) from exc

    pal = resolve_theme(_theme_name(root))
    accent = HexColor(_hex(pal["accent"]))
    # PDF papier : fond clair pour lisibilité print ; accent conserve la palette
    ink = HexColor("#1a1d22")
    muted = HexColor("#5c6570")

    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Document"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""
    status = _text(_child(meta, "status")) if meta is not None else ""
    dtype = root.attrib.get("type") or ""

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=20,
        textColor=ink,
        spaceAfter=6,
        leading=24,
    )
    h_style = ParagraphStyle(
        "DocH2",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=accent,
        spaceBefore=14,
        spaceAfter=6,
        leading=16,
    )
    h3_style = ParagraphStyle(
        "DocH3",
        parent=styles["Heading3"],
        fontSize=11,
        textColor=ink,
        spaceBefore=8,
        spaceAfter=4,
        leading=14,
    )
    body = ParagraphStyle(
        "DocBody", parent=styles["Normal"], fontSize=10, leading=14, textColor=ink
    )
    meta_style = ParagraphStyle(
        "DocMeta",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=muted,
        spaceAfter=10,
    )
    quote_style = ParagraphStyle(
        "DocQuote",
        parent=styles["Normal"],
        fontSize=12,
        leading=16,
        textColor=ink,
        leftIndent=12,
        rightIndent=12,
        spaceBefore=6,
        spaceAfter=6,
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

    # Bandeau titre
    banner = Table(
        [[Paragraph(xml_escape(doc_title), title_style)]],
        colWidths=[doc.width],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), HexColor("#f7f5f1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("BOX", (0, 0), (-1, -1), 0, accent),
                ("LINEBEFORE", (0, 0), (0, -1), 4, accent),
            ]
        )
    )
    story.append(banner)
    story.append(Spacer(1, 8))

    meta_bits: list[str] = []
    if dtype:
        meta_bits.append(f"Type : {xml_escape(dtype)}")
    if date:
        meta_bits.append(f"Date : {xml_escape(date)}")
    if project:
        meta_bits.append(f"Projet : {xml_escape(project)}")
    if status:
        meta_bits.append(f"Statut : {xml_escape(status)}")
    meta_bits.append(f"Thème : {xml_escape(pal['name'])}")
    if meta_bits:
        story.append(Paragraph(" · ".join(meta_bits), meta_style))
    story.append(HRFlowable(width="100%", thickness=1, color=accent, spaceAfter=10))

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
                if name == "action":
                    t = _text(child)
                    owner = (child.attrib.get("owner") or "").strip()
                    due = (child.attrib.get("due") or "").strip()
                    bits = []
                    if owner:
                        bits.append(owner)
                    if due:
                        bits.append(f"due {due}")
                    suffix = f" ({', '.join(bits)})" if bits else ""
                    t = f"[ ] {t}{suffix}" if t else f"[ ]{suffix}"
                    html_t = xml_escape(t)
                else:
                    html_t = _item_md_link(child)
                if html_t:
                    bullets.append(ListItem(Paragraph(html_t, body)))
            elif name == "slide":
                if bullets:
                    story.append(ListFlowable(bullets, bulletType="bullet"))
                    bullets = []
                stitle = (child.attrib.get("title") or "").strip()
                layout = (child.attrib.get("layout") or "").strip().lower()
                block: list = []
                if stitle:
                    block.append(Paragraph(xml_escape(stitle), h3_style))
                slide_bullets: list = []
                for sub in list(child):
                    st = _text(sub)
                    if not st and _local(sub.tag) != "item":
                        continue
                    sub_name = _local(sub.tag)
                    if sub_name == "p":
                        if slide_bullets:
                            block.append(
                                ListFlowable(slide_bullets, bulletType="bullet")
                            )
                            slide_bullets = []
                        style = quote_style if layout == "quote" else body
                        txt = f"« {xml_escape(st)} »" if layout == "quote" else xml_escape(st)
                        block.append(Paragraph(txt, style))
                    elif sub_name == "item":
                        slide_bullets.append(
                            ListItem(Paragraph(_item_md_link(sub), body))
                        )
                    elif sub_name == "column":
                        for csub in list(sub):
                            ct = _text(csub)
                            if ct:
                                slide_bullets.append(
                                    ListItem(Paragraph(xml_escape(ct), body))
                                )
                if slide_bullets:
                    block.append(ListFlowable(slide_bullets, bulletType="bullet"))
                if block:
                    story.append(KeepTogether(block))
                    story.append(Spacer(1, 6))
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
