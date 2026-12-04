"""Export XML structuré → bytes PowerPoint (.pptx) via python-pptx.

Layouts : title / bullets / two-column / quote.
Palettes : charcoal | ocean | paper | forest (meta.theme ou document@theme).
"""

from __future__ import annotations

from io import BytesIO
from xml.etree import ElementTree as ET

from documents.pptx_themes import resolve_layout, resolve_theme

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
        elif name == "column":
            for sub in list(child):
                st = _text(sub)
                if st:
                    lines.append(st)
        elif name == "quote":
            t = _text(child)
            if t:
                lines.append(t)
        elif name == "slide":
            continue
    return lines


def _columns_from_slide(slide: ET.Element) -> tuple[list[str], list[str]] | None:
    cols = _children(slide, "column")
    if len(cols) >= 2:
        left = _bullet_lines(cols[0])
        right = _bullet_lines(cols[1])
        return left, right
    return None


def _collect_slides(root: ET.Element) -> list[dict]:
    """Liste de dicts {title, bullets, layout, columns?}."""
    slides: list[dict] = []
    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Présentation"

    for section in _children(root, "section"):
        sid = (section.attrib.get("id") or "").strip()
        slide_els = _children(section, "slide")
        if slide_els:
            for slide in slide_els:
                title = (slide.attrib.get("title") or "").strip() or doc_title
                layout_hint = (slide.attrib.get("layout") or "").strip()
                cols = _columns_from_slide(slide)
                bullets = _bullet_lines(slide) if not cols else (cols[0] + cols[1])
                layout = resolve_layout(
                    layout_hint or ("two-column" if cols else None),
                    bullets=bullets,
                )
                entry: dict = {
                    "title": title,
                    "bullets": bullets,
                    "layout": layout,
                }
                if cols:
                    entry["columns"] = cols
                elif layout == "two-column" and bullets:
                    mid = max(1, len(bullets) // 2)
                    entry["columns"] = (bullets[:mid], bullets[mid:])
                slides.append(entry)
            continue
        label = sid.replace("-", " ").title() if sid else "Slide"
        bullets = _bullet_lines(section)
        if bullets or sid:
            layout = resolve_layout(None, bullets=bullets)
            entry = {"title": label, "bullets": bullets, "layout": layout}
            if layout == "two-column" and bullets:
                mid = max(1, len(bullets) // 2)
                entry["columns"] = (bullets[:mid], bullets[mid:])
            slides.append(entry)

    if not slides:
        slides.append(
            {
                "title": doc_title,
                "bullets": ["(contenu vide)"],
                "layout": "bullets",
            }
        )
    return slides


def _theme_name(root: ET.Element) -> str:
    meta = _child(root, "meta")
    if meta is not None:
        t = _text(_child(meta, "theme"))
        if t:
            return t
        t = (meta.attrib.get("theme") or "").strip()
        if t:
            return t
    return (root.attrib.get("theme") or "").strip() or "charcoal"


def _rgb(rgb: tuple[int, int, int]):
    from pptx.dml.color import RGBColor

    return RGBColor(*rgb)


def _set_run(run, *, size_pt: int, bold: bool, color: tuple[int, int, int]) -> None:
    from pptx.util import Pt

    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.color.rgb = _rgb(color)
    run.font.name = "Calibri"


def _fill_slide(slide, rgb: tuple[int, int, int]) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(rgb)


def _accent_bar(slide, prs, accent: tuple[int, int, int], *, left_strip: bool = True) -> None:
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0),
        Inches(0),
        prs.slide_width,
        Inches(0.12),
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = _rgb(accent)
    bar.line.fill.background()
    if left_strip:
        strip = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(0),
            Inches(0),
            Inches(0.14),
            prs.slide_height,
        )
        strip.fill.solid()
        strip.fill.fore_color.rgb = _rgb(accent)
        strip.line.fill.background()


def _add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    *,
    size_pt: int,
    bold: bool = False,
    color: tuple[int, int, int],
):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    if p.runs:
        _set_run(p.runs[0], size_pt=size_pt, bold=bold, color=color)
    else:
        run = p.add_run()
        run.text = text
        _set_run(run, size_pt=size_pt, bold=bold, color=color)
    return box


def _write_bullets(tf, lines: list[str], *, color: tuple[int, int, int], size_pt: int = 18) -> None:
    from pptx.util import Pt

    rows = lines or ["—"]
    for i, line in enumerate(rows[:10]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = f"▸  {line}"
        p.level = 0
        p.space_after = Pt(8)
        if p.runs:
            _set_run(p.runs[0], size_pt=size_pt, bold=False, color=color)
        else:
            run = p.add_run()
            run.text = p.text
            _set_run(run, size_pt=size_pt, bold=False, color=color)


def render_pptx(root: ET.Element) -> bytes:
    """Rend un arbre ``<document>`` en bytes ``.pptx`` stylé."""
    try:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches
    except ImportError as exc:
        raise ImportError(
            "python-pptx requis pour formats=pptx — "
            "pip install python-pptx"
        ) from exc

    pal = resolve_theme(_theme_name(root))
    meta = _child(root, "meta")
    doc_title = _text(_child(meta, "title")) if meta is not None else "Présentation"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # —— Diapo titre ——
    s0 = prs.slides.add_slide(blank)
    _fill_slide(s0, pal["bg"])
    _accent_bar(s0, prs, pal["accent"], left_strip=True)
    panel = s0.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(9.2),
        Inches(0),
        Inches(4.133),
        prs.slide_height,
    )
    panel.fill.solid()
    panel.fill.fore_color.rgb = _rgb(pal["bg_alt"])
    panel.line.fill.background()
    deco = s0.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(9.2),
        Inches(2.4),
        Inches(0.18),
        Inches(2.6),
    )
    deco.fill.solid()
    deco.fill.fore_color.rgb = _rgb(pal["accent"])
    deco.line.fill.background()

    _add_textbox(
        s0,
        Inches(0.7),
        Inches(2.1),
        Inches(8.2),
        Inches(2.2),
        doc_title,
        size_pt=36,
        bold=True,
        color=pal["title"],
    )
    meta_bits = [x for x in (project, date, pal["name"].title()) if x]
    subtitle = " · ".join(meta_bits)
    _add_textbox(
        s0,
        Inches(0.7),
        Inches(4.5),
        Inches(8.2),
        Inches(1.0),
        subtitle or "SINDIA",
        size_pt=16,
        bold=False,
        color=pal["muted"],
    )

    # —— Contenu ——
    for idx, slide_data in enumerate(_collect_slides(root), 1):
        s = prs.slides.add_slide(blank)
        bg = pal["bg"] if idx % 2 == 1 else pal["bg_alt"]
        _fill_slide(s, bg)
        _accent_bar(s, prs, pal["accent"], left_strip=True)
        layout = slide_data.get("layout") or "bullets"
        title = slide_data.get("title") or f"Diapo {idx}"
        bullets = list(slide_data.get("bullets") or [])

        if layout == "quote":
            quote = bullets[0] if bullets else title
            _add_textbox(
                s,
                Inches(1.2),
                Inches(2.2),
                Inches(10.8),
                Inches(3.2),
                f"« {quote} »",
                size_pt=28,
                bold=True,
                color=pal["title"],
            )
            if title and title != quote:
                _add_textbox(
                    s,
                    Inches(1.2),
                    Inches(5.6),
                    Inches(10.8),
                    Inches(0.6),
                    f"— {title}",
                    size_pt=14,
                    bold=False,
                    color=pal["muted"],
                )
        elif layout == "two-column":
            cols = slide_data.get("columns")
            if not cols:
                mid = max(1, len(bullets) // 2)
                cols = (bullets[:mid], bullets[mid:])
            left, right = cols[0], cols[1]
            _add_textbox(
                s,
                Inches(0.7),
                Inches(0.45),
                Inches(11.8),
                Inches(1.0),
                title,
                size_pt=26,
                bold=True,
                color=pal["title"],
            )
            for col_i, (col_left, col_lines) in enumerate(
                ((Inches(0.7), left), (Inches(7.0), right))
            ):
                box = s.shapes.add_textbox(
                    col_left, Inches(1.6), Inches(5.5), Inches(5.0)
                )
                _write_bullets(
                    box.text_frame, col_lines, color=pal["body"], size_pt=16
                )
                if col_i == 0:
                    sep = s.shapes.add_shape(
                        MSO_SHAPE.RECTANGLE,
                        Inches(6.55),
                        Inches(1.7),
                        Inches(0.04),
                        Inches(4.6),
                    )
                    sep.fill.solid()
                    sep.fill.fore_color.rgb = _rgb(pal["accent"])
                    sep.line.fill.background()
        else:
            _add_textbox(
                s,
                Inches(0.7),
                Inches(0.45),
                Inches(11.8),
                Inches(1.0),
                title,
                size_pt=28,
                bold=True,
                color=pal["title"],
            )
            body = s.shapes.add_textbox(
                Inches(0.7),
                Inches(1.6),
                Inches(11.8),
                Inches(5.0),
            )
            _write_bullets(body.text_frame, bullets, color=pal["body"], size_pt=18)

        _add_textbox(
            s,
            Inches(12.0),
            Inches(6.9),
            Inches(1.0),
            Inches(0.4),
            str(idx),
            size_pt=12,
            bold=True,
            color=pal["muted"],
        )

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
