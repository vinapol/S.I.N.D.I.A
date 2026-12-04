"""Régénération ciblée d'un document structuré (slide N, ton plus court, thème)."""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree as ET

from documents.structured import create_structured_document, render_markdown
from memory.documents import list_documents, read_document


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return " ".join("".join(el.itertext()).split()).strip()


def _shorten(text: str, max_words: int = 12) -> str:
    words = (text or "").split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",;:") + "…"


def _find_xml_for_doc(user_id: str, document_id: str | None, query: str | None) -> dict[str, Any]:
    """Retrouve le XML source (fichier .xml) ou erreur."""
    listed = list_documents(user_id)
    rows = listed.get("data") or listed.get("documents") or []
    if not isinstance(rows, list):
        rows = []

    target_id = (document_id or "").strip()
    q = (query or "").strip().lower()

    # 1) xml exact par id
    pick = None
    if target_id:
        for r in rows:
            if not isinstance(r, dict):
                continue
            if str(r.get("id") or "") == target_id:
                pick = r
                break
    # 2) titre / filename match
    if pick is None and q:
        for r in rows:
            if not isinstance(r, dict):
                continue
            title = (r.get("title") or "").lower()
            fn = (r.get("filename") or "").lower()
            if q in title or q in fn:
                pick = r
                break
    # 3) dernier xml source / présentation
    if pick is None:
        for r in reversed(rows):
            if not isinstance(r, dict):
                continue
            fn = (r.get("filename") or "").lower()
            mime = (r.get("mime_type") or "").lower()
            if fn.endswith(".xml") or "xml" in mime:
                pick = r
                break
        if pick is None:
            for r in reversed(rows):
                if not isinstance(r, dict):
                    continue
                fn = (r.get("filename") or "").lower()
                if fn.endswith((".pptx", ".md")):
                    # chercher sibling xml
                    stem = re.sub(r"\.(pptx|md|pdf|html|docx)$", "", fn, flags=re.I)
                    for r2 in rows:
                        if not isinstance(r2, dict):
                            continue
                        fn2 = (r2.get("filename") or "").lower()
                        if fn2 == f"{stem}.xml" or fn2 == f"{stem}.source.xml":
                            pick = r2
                            break
                    if pick:
                        break

    if pick is None:
        return {"ok": False, "error": "document introuvable (id/titre/xml)"}

    doc_id = str(pick.get("id") or "")
    try:
        raw = read_document(user_id, document_id=doc_id)
    except Exception as exc:
        return {"ok": False, "error": f"lecture : {exc}"}

    text = ""
    if isinstance(raw, dict):
        data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        text = (
            (data or {}).get("text_content")
            or (data or {}).get("text")
            or (data or {}).get("content")
            or raw.get("text")
            or ""
        )
    if not text or not str(text).strip().startswith("<"):
        return {
            "ok": False,
            "error": (
                "XML source introuvable pour ce document. "
                "Régénère avec formats incluant xml, ou précise document_id du .xml."
            ),
            "document_id": doc_id,
            "filename": pick.get("filename"),
        }
    return {
        "ok": True,
        "xml": str(text).strip(),
        "document_id": doc_id,
        "title": pick.get("title") or "",
        "filename": pick.get("filename") or "",
    }


def _apply_tone(root: ET.Element, tone: str, slide_index: int | None) -> int:
    """Modifie les textes in-place. Retourne nb de nœuds touchés."""
    tone_l = (tone or "").strip().lower()
    shorten = bool(
        re.search(r"(?i)court|condens|r[eé]sum|succinct|short|tighten", tone_l)
    ) or tone_l in {"short", "shorter", "court"}
    longer = bool(re.search(r"(?i)d[eé]taill|long|expand|enrich", tone_l))
    touched = 0

    slides: list[ET.Element] = []
    for section in list(root):
        if _local(section.tag) != "section":
            continue
        for child in list(section):
            if _local(child.tag) == "slide":
                slides.append(child)

    targets = slides
    if slide_index is not None and slide_index >= 1:
        # index 1 = 1ère slide contenu (hors titre meta)
        i = slide_index - 1
        if 0 <= i < len(slides):
            targets = [slides[i]]
        else:
            return -1

    for slide in targets:
        for node in list(slide.iter()):
            name = _local(node.tag)
            if name not in ("p", "item", "quote", "action"):
                continue
            t = _text(node)
            if not t:
                continue
            if shorten:
                node.clear()
                node.text = _shorten(t, 10 if name == "p" else 14)
                touched += 1
            elif longer and len(t) < 80:
                # léger padding déterministe (pas de LLM)
                node.clear()
                node.text = t.rstrip(".") + " — à approfondir selon les sources."
                touched += 1
    return touched


def _set_theme(root: ET.Element, theme: str) -> None:
    root.set("theme", theme)
    meta = None
    for child in list(root):
        if _local(child.tag) == "meta":
            meta = child
            break
    if meta is None:
        return
    theme_el = None
    for child in list(meta):
        if _local(child.tag) == "theme":
            theme_el = child
            break
    if theme_el is None:
        theme_el = ET.SubElement(meta, "theme")
    theme_el.text = theme


def _set_slide_layout(root: ET.Element, slide_index: int, layout: str) -> bool:
    slides: list[ET.Element] = []
    for section in list(root):
        if _local(section.tag) != "section":
            continue
        for child in list(section):
            if _local(child.tag) == "slide":
                slides.append(child)
    i = slide_index - 1
    if i < 0 or i >= len(slides):
        return False
    slides[i].set("layout", layout)
    return True


def revise_structured_document(
    user_id: str,
    document_id: str | None = None,
    query: str | None = None,
    content: str | None = None,
    slide_index: int | None = None,
    tone: str | None = None,
    theme: str | None = None,
    layout: str | None = None,
    formats: str | None = None,
    **_extra,
) -> dict:
    """Modifie une slide / le ton / le thème sans relancer la recherche web.

    slide_index : 1-based sur les diapos contenu (pas la couverture meta).
    tone : « plus court », « plus détaillé », etc.
    """
    del _extra
    msg = (content or query or "").strip()
    # Extraire « slide 3 » du message si non fourni
    idx = slide_index
    if idx is None:
        m = re.search(r"(?i)\b(?:slide|diapo(?:sitive)?)\s*[#:]?\s*(\d+)\b", msg)
        if m:
            idx = int(m.group(1))
    if tone is None:
        if re.search(r"(?i)plus\s+court|condens|raccourci|succinct", msg):
            tone = "court"
        elif re.search(r"(?i)plus\s+(?:d[eé]taill|long)|enrich", msg):
            tone = "detail"
    if theme is None:
        m = re.search(
            r"(?i)\b(?:th[eè]me|palette)\s*[:=]?\s*"
            r"(charcoal|ocean|paper|forest)\b",
            msg,
        )
        if m:
            theme = m.group(1).lower()
    if layout is None:
        m = re.search(
            r"(?i)\b(?:layout|mise\s+en\s+page)\s*[:=]?\s*"
            r"(bullets|quote|two-column|2\s*col(?:onnes?)?|titre|title)\b",
            msg,
        )
        if m:
            layout = m.group(1).lower().replace(" ", "")
            if layout in {"2col", "2colonnes", "2colonne"}:
                layout = "two-column"
            if layout in {"titre", "title"}:
                layout = "title"

    found = _find_xml_for_doc(user_id, document_id, query or content)
    if not found.get("ok"):
        return found

    try:
        root = ET.fromstring(found["xml"])
    except Exception as exc:
        return {"ok": False, "error": f"xml invalide : {exc}"}

    changes: list[str] = []
    if tone:
        n = _apply_tone(root, tone, idx)
        if n == -1:
            return {"ok": False, "error": f"slide_index {idx} hors limites"}
        changes.append(f"ton={tone} ({n} nœud(s))")
    if theme:
        _set_theme(root, theme)
        changes.append(f"thème={theme}")
    if layout and idx:
        if _set_slide_layout(root, idx, layout):
            changes.append(f"layout slide {idx}={layout}")
        else:
            return {"ok": False, "error": f"slide_index {idx} hors limites"}
    elif layout and not idx:
        return {"ok": False, "error": "layout nécessite slide_index (ex. slide 3)"}

    if not changes:
        return {
            "ok": False,
            "error": (
                "Rien à modifier — précise slide N, ton (plus court), "
                "thème (ocean/paper/…) ou layout."
            ),
        }

    new_xml = ET.tostring(root, encoding="unicode")
    if not new_xml.strip().startswith("<?xml"):
        new_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + new_xml

    title = _text(None)
    meta = None
    for child in list(root):
        if _local(child.tag) == "meta":
            meta = child
            break
    doc_title = ""
    if meta is not None:
        for child in list(meta):
            if _local(child.tag) == "title":
                doc_title = _text(child)
                break
    doc_title = doc_title or found.get("title") or "Document révisé"
    # suffixe pour ne pas écraser mentalement
    if not re.search(r"\(r[eé]vis", doc_title, re.I):
        doc_title = f"{doc_title} (révisé)"

    fmt = (formats or "").strip() or "md,pptx,pdf,xml"
    dtype = (root.attrib.get("type") or "").strip() or None
    save = create_structured_document(
        user_id=user_id,
        xml=new_xml,
        doc_type=dtype,
        formats=fmt,
        title=doc_title,
        hitl_execute=True,  # révision = déjà validée / action explicite
    )
    preview = ""
    try:
        preview = render_markdown(root)[:2000]
    except Exception:
        preview = ""

    ok = bool(save.get("ok"))
    return {
        "ok": ok,
        "title": doc_title,
        "changes": changes,
        "source_document_id": found.get("document_id"),
        "saved": save.get("saved") or [],
        "xml": new_xml,
        "preview_md": preview,
        "document": save,
        "reply": (
            f"Document révisé « {doc_title} » — {', '.join(changes)}. "
            f"{len(save.get('saved') or [])} fichier(s)."
            if ok
            else (save.get("error") or "échec révision")
        ),
        "error": save.get("error"),
        "errors": save.get("errors") or [],
    }
