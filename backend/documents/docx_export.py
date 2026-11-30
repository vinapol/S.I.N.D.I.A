"""Export XML structuré → bytes Word (.docx) via python-docx.

Même pattern que ``pptx_export`` : dépendance optionnelle isolée.
"""

from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET

DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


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


def render_docx(root: ET.Element) -> bytes:
    """Rend un arbre ``<document>`` en bytes ``.docx``.

    Raises:
        ImportError: si ``python-docx`` n'est pas installé.
        RuntimeError: si la génération échoue.
    """
    try:
        from docx import Document
        from docx.shared import Pt
    except ImportError as exc:
        raise ImportError(
            "python-docx requis pour formats=docx — "
            "pip install python-docx"
        ) from exc

    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Document"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""
    status = _text(_child(meta, "status")) if meta is not None else ""
    dtype = root.attrib.get("type") or ""

    doc = Document()
    doc.add_heading(doc_title, level=0)

    meta_bits: list[str] = []
    if dtype:
        meta_bits.append(f"Type : {dtype}")
    if date:
        meta_bits.append(f"Date : {date}")
    if project:
        meta_bits.append(f"Projet : {project}")
    if status:
        meta_bits.append(f"Statut : {status}")
    if meta is not None:
        part = _child(meta, "participants")
        if part is not None:
            people = [_text(p) for p in _children(part, "person") if _text(p)]
            if people:
                meta_bits.append(f"Participants : {', '.join(people)}")
    if meta_bits:
        p = doc.add_paragraph(" · ".join(meta_bits))
        for run in p.runs:
            run.font.size = Pt(10)

    for section in _children(root, "section"):
        sid = (section.attrib.get("id") or "").strip()
        label = _SECTION_LABELS.get(sid, sid.replace("-", " ").title() or "Section")
        doc.add_heading(label, level=1)
        for child in list(section):
            name = _local(child.tag)
            if name == "p":
                t = _text(child)
                if t:
                    doc.add_paragraph(t)
            elif name == "item":
                t = _text(child)
                if t:
                    doc.add_paragraph(t, style="List Bullet")
            elif name == "action":
                owner = (child.attrib.get("owner") or "").strip()
                due = (child.attrib.get("due") or "").strip()
                t = _text(child)
                bits = []
                if owner:
                    bits.append(owner)
                if due:
                    bits.append(f"due {due}")
                suffix = f" ({', '.join(bits)})" if bits else ""
                doc.add_paragraph(f"[ ] {t}{suffix}" if t else f"[ ]{suffix}", style="List Bullet")
            elif name == "slide":
                stitle = (child.attrib.get("title") or "").strip()
                if stitle:
                    doc.add_heading(stitle, level=2)
                for sub in list(child):
                    st = _text(sub)
                    if not st:
                        continue
                    sub_name = _local(sub.tag)
                    if sub_name == "p":
                        doc.add_paragraph(st)
                    else:
                        doc.add_paragraph(st, style="List Bullet")

    buf = BytesIO()
    try:
        doc.save(buf)
    except Exception as exc:
        raise RuntimeError(f"échec génération docx : {exc}") from exc
    return buf.getvalue()


def render_docx_from_xml(xml: str) -> bytes:
    """Parse XML puis ``render_docx``."""
    root = ET.fromstring((xml or "").strip())
    return render_docx(root)
