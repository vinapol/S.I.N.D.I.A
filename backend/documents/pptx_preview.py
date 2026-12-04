"""Aperçu texte d'un .pptx (slides) pour le frontend — sans Office."""

from __future__ import annotations

from io import BytesIO
from typing import Any


def preview_pptx_bytes(data: bytes, *, max_slides: int = 40) -> dict[str, Any]:
    """Extrait titres + puces des diapositives."""
    try:
        from pptx import Presentation
    except ImportError as exc:
        return {"ok": False, "error": f"python-pptx requis: {exc}"}
    try:
        prs = Presentation(BytesIO(data))
    except Exception as exc:
        return {"ok": False, "error": f"pptx illisible: {exc}"}

    slides: list[dict[str, Any]] = []
    for i, slide in enumerate(prs.slides, 1):
        if i > max_slides:
            break
        texts: list[str] = []
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                t = (para.text or "").strip()
                if not t:
                    continue
                # puces stylées export SINDIA
                if t.startswith("▸"):
                    t = t.lstrip("▸").strip()
                # ignorer numéros de page seuls
                if t.isdigit() and len(t) <= 3:
                    continue
                texts.append(t)
        title = texts[0] if texts else f"Diapo {i}"
        bullets = texts[1:] if len(texts) > 1 else []
        slides.append({"index": i, "title": title, "bullets": bullets})

    return {
        "ok": True,
        "kind": "pptx",
        "slide_count": len(slides),
        "slides": slides,
    }
