"""Lecture de page web — tool `read_page`.

Complète `web_search` (snippets DuckDuckGo) : télécharge la page et extrait
le texte lisible (script/style/nav/form retirés). Format de retour proche
de web_search pour la narration : data = [{title, url, text}].
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx
from lxml import html as lhtml

# Sindice: robot sobre ; certains sites 403 sans UA navigateur
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 SINDIA/1.0(+https://github.com/)"
)

_MAX_TEXT = int(os.getenv("READ_PAGE_MAX_TEXT", "9000"))

_BINARY_RE = re.compile(r"\.(pdf|jpe?g|png|gif|svg|webp|zip|gz|mp[34]|webm|docx?|xlsx?)(\?|$)", re.I)

_DROP_XPATH = (
    "//script|//style|//noscript|//nav|//footer|//aside|//form|//iframe|"
    "//button|//input|//svg|//template"
)


def _extract_text(text: str, max_chars: int) -> tuple[str, str]:
    doc = lhtml.fromstring(text)
    for bad in doc.xpath(_DROP_XPATH):
        parent = bad.getparent()
        if parent is not None:
            parent.remove(bad)
    title_el = doc.find(".//title")
    title = (title_el.text or "").strip() if title_el is not None else ""
    bodies = doc.xpath("//body")
    body = bodies[0] if bodies else doc
    chunks = [
        re.sub(r"\s+", " ", t).strip()
        for t in body.text_content().splitlines()
        if t.strip()
    ]
    return title, " \n".join(chunks)[:max_chars]


def read_page(
    user_id: str,
    url: str,
    max_chars: int = 0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """URL → { ok, url, title, chars, data: [{title, url, text}] }."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "URL invalide (http/https requis)", "url": url}
    if _BINARY_RE.search(url):
        return {"ok": False, "error": "document binaire non lu", "url": url}
    cap = max_chars or _MAX_TEXT

    try:
        with httpx.Client(
            transport=transport,
            follow_redirects=True,
            timeout=15.0,
            headers={"User-Agent": _UA},
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "")
        if "html" not in ctype and "xml" not in ctype:
            return {"ok": False, "url": url, "error": f"type non lu : {ctype or 'inconnu'}"}
        title, page_text = _extract_text(resp.text, cap)
    except httpx.HTTPError as e:
        return {"ok": False, "url": url, "error": f"téléchargement échoué : {e}"}

    if len(page_text) < 40:
        return {"ok": False, "url": url, "error": "page quasi vide après extraction"}

    return {
        "ok": True,
        "user_id": user_id,
        "url": str(resp.url),
        "title": title,
        "chars": len(page_text),
        "data": [{"title": title, "url": str(resp.url), "text": page_text}],
    }
