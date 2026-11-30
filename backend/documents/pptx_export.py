"""Export XML structuré → bytes PowerPoint (.pptx) via python-pptx.

Séparé de structured.py pour limiter les conflits de merge et isoler
la dépendance optionnelle ``python-pptx``.
"""

from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET

PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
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


def _bullet_lines(el: ET.Element) -> list[str]:
    lines: list[str] = []
    for child in list(el):
        name = _local(child.tag)
        if name == "p":
            t = _text(child)
            if t:
                lines.append(t)
        elif name in ("item", "action"):
            t = _text(child)
            if t:
                owner = (child.attrib.get("owner") or "").strip()
                due = (child.attrib.get("due") or "").strip()
                bits = []
                if owner:
                    bits.append(owner)
                if due:
                    bits.append(f"due {due}")
                suffix = f" ({', '.join(bits)})" if bits else ""
                lines.append(f"{t}{suffix}")
        elif name == "slide":
            # nested slide ignored here; handled by collector
            continue
    return lines


def _collect_slides(root: ET.Element) -> list[tuple[str, list[str]]]:
    """Retourne [(titre_slide, bullets), ...] depuis le XML document."""
    slides: list[tuple[str, list[str]]] = []
    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Présentation"

    for section in _children(root, "section"):
        sid = (section.attrib.get("id") or "").strip()
        slide_els = _children(section, "slide")
        if slide_els:
            for slide in slide_els:
                title = (slide.attrib.get("title") or "").strip() or doc_title
                slides.append((title, _bullet_lines(slide)))
            continue
        # fallback : chaque section devient une diapo
        label = sid.replace("-", " ").title() if sid else "Slide"
        bullets = _bullet_lines(section)
        if bullets or sid:
            slides.append((label, bullets))

    if not slides:
        slides.append((doc_title, ["(contenu vide)"]))
    return slides


def render_pptx(root: ET.Element) -> bytes:
    """Rend un arbre ``<document>`` en bytes ``.pptx``.

    Raises:
        ImportError: si ``python-pptx`` n'est pas installé.
        RuntimeError: si la génération échoue.
    """
    try:
        from pptx import Presentation
        from pptx.util import Pt
    except ImportError as exc:
        raise ImportError(
            "python-pptx requis pour formats=pptx — "
            "pip install python-pptx"
        ) from exc

    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Présentation"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""

    prs = Presentation()
    # Diapo titre
    title_layout = prs.slide_layouts[0]
    slide0 = prs.slides.add_slide(title_layout)
    slide0.shapes.title.text = doc_title
    subtitle = ""
    if project:
        subtitle = project
    if date:
        subtitle = f"{subtitle} — {date}".strip(" —") if subtitle else date
    if slide0.placeholders and len(slide0.placeholders) > 1:
        slide0.placeholders[1].text = subtitle or "SINDIA"

    body_layout = prs.slide_layouts[1]  # title + content
    for slide_title, bullets in _collect_slides(root):
        s = prs.slides.add_slide(body_layout)
        s.shapes.title.text = slide_title
        if len(s.placeholders) > 1:
            tf = s.placeholders[1].text_frame
            tf.clear()
            if not bullets:
                p = tf.paragraphs[0]
                p.text = ""
                p.font.size = Pt(18)
            else:
                first = True
                for line in bullets:
                    if first:
                        p = tf.paragraphs[0]
                        first = False
                    else:
                        p = tf.add_paragraph()
                    p.text = line
                    p.level = 0
                    p.font.size = Pt(18)

    buf = BytesIO()
    try:
        prs.save(buf)
    except Exception as exc:
        raise RuntimeError(f"échec génération pptx : {exc}") from exc
    return buf.getvalue()


def render_pptx_from_xml(xml: str) -> bytes:
    """Parse XML puis ``render_pptx``."""
    root = ET.fromstring((xml or "").strip())
    return render_pptx(root)
