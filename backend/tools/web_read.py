"""Lecture de page web — tool `read_page`.

Complète `web_search` (snippets DuckDuckGo) : télécharge la page et extrait
le texte lisible (script/style/nav/form retirés). Format de retour proche
de web_search pour la narration : data = [{title, url, text}].

SPA (React/Vite) : si le body est quasi vide, lit les bundles JS liés et
extrait les chaînes lisibles (ex. GitHub Pages).
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urljoin

import httpx
from lxml import html as lhtml

# Sindice: robot sobre ; certains sites 403 sans UA navigateur
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 SINDIA/1.0(+https://github.com/)"
)

_MAX_TEXT = int(os.getenv("READ_PAGE_MAX_TEXT", "9000"))
_MIN_TEXT = int(os.getenv("READ_PAGE_MIN_TEXT", "40"))
_MAX_JS_BYTES = int(os.getenv("READ_PAGE_MAX_JS_BYTES", str(800_000)))
_MAX_JS_FILES = int(os.getenv("READ_PAGE_MAX_JS_FILES", "2"))

_BINARY_RE = re.compile(
    r"\.(pdf|jpe?g|png|gif|svg|webp|zip|gz|mp[34]|webm|docx?|xlsx?)(\?|$)", re.I
)

_DROP_XPATH = (
    "//script|//style|//noscript|//nav|//footer|//aside|//form|//iframe|"
    "//button|//input|//svg|//template"
)

_JS_STR_RE = re.compile(r'["`]([^"`\n]{24,240})["`]')
_NOISE_RE = re.compile(
    r"(?i)(function\s*\(|=>|https?://|data:|application/|text/css|"
    r"node_modules|webpack|vite/|chrome-extension|@font-face|"
    r"rgba?\(|#[0-9a-f]{3,8}\b|\\u[0-9a-f]{4}|"
    r"===|!==|\.relList|querySelector|addedNodes|childList|"
    r"integrity|referrerPolicy|crossOrigin|"
    r"\bReact\b|javascript:|forceFrameRate|composition(end|start|update)|"
    r"focusout|keydown|keyup|mousedown|mouseup|selectionchange|"
    r"children|createElement|useState|useEffect|window\.)"
)
_HUMAN_HINT_RE = re.compile(
    r"(?i)(€|moïse|wordpress|site|devis|offre|intégr|prix|page|"
    r"je |des |les |une |pour |avec |quand |entre |"
    r"custom|deliver|business|priced)"
)


def _meta_bits(doc) -> tuple[str, str]:
    title_el = doc.find(".//title")
    title = (title_el.text or "").strip() if title_el is not None else ""
    desc = ""
    for sel in (
        '//meta[@name="description"]/@content',
        '//meta[@property="og:description"]/@content',
        '//meta[@name="og:description"]/@content',
    ):
        vals = doc.xpath(sel)
        if vals:
            desc = str(vals[0]).strip()
            break
    if not title:
        og = doc.xpath('//meta[@property="og:title"]/@content')
        if og:
            title = str(og[0]).strip()
    return title, desc


def _extract_text(text: str, max_chars: int) -> tuple[str, str]:
    doc = lhtml.fromstring(text)
    title, desc = _meta_bits(doc)
    for bad in doc.xpath(_DROP_XPATH):
        parent = bad.getparent()
        if parent is not None:
            parent.remove(bad)
    bodies = doc.xpath("//body")
    body = bodies[0] if bodies else doc
    chunks = [
        re.sub(r"\s+", " ", t).strip()
        for t in body.text_content().splitlines()
        if t.strip()
    ]
    body_text = " \n".join(chunks)
    parts = []
    if title:
        parts.append(title)
    if desc and desc not in body_text:
        parts.append(desc)
    if body_text:
        parts.append(body_text)
    return title, " \n".join(parts)[:max_chars]


def _script_srcs(html_text: str, base_url: str) -> list[str]:
    doc = lhtml.fromstring(html_text)
    out: list[str] = []
    for el in doc.xpath("//script[@src]"):
        src = (el.get("src") or "").strip()
        if not src:
            continue
        # Priorité aux modules / bundles index
        out.append(urljoin(base_url, src))
    # Dédup en gardant l'ordre ; préfère *index* / *main* / *app*
    def score(u: str) -> int:
        low = u.lower()
        if "index" in low or "main" in low or "app." in low or "bundle" in low:
            return 0
        return 1

    seen: set[str] = set()
    ranked = sorted(out, key=score)
    clean: list[str] = []
    for u in ranked:
        if u in seen:
            continue
        seen.add(u)
        clean.append(u)
    return clean[:_MAX_JS_FILES]


def _strings_from_js(js: str, max_chars: int) -> str:
    seen: set[str] = set()
    kept: list[str] = []
    total = 0
    for m in _JS_STR_RE.finditer(js):
        s = m.group(1).strip()
        if len(s) < 24 or s in seen:
            continue
        if _NOISE_RE.search(s):
            continue
        # Garde surtout du texte « humain » (espaces / ponctuation)
        letters = sum(c.isalpha() for c in s)
        if letters < 12 or letters / max(len(s), 1) < 0.55:
            continue
        # Trop de ponctuation code → bruit de bundle
        codeish = sum(s.count(c) for c in "{}();=<>")
        if codeish >= 3:
            continue
        spaces = s.count(" ")
        if spaces < 3 and "€" not in s:
            continue
        if not _HUMAN_HINT_RE.search(s):
            continue
        seen.add(s)
        kept.append(s)
        total += len(s) + 1
        if total >= max_chars:
            break
    return "\n".join(kept)[:max_chars]


def _spa_fallback(
    client: httpx.Client,
    html_text: str,
    page_url: str,
    max_chars: int,
) -> str:
    chunks: list[str] = []
    for src in _script_srcs(html_text, page_url):
        try:
            r = client.get(src)
            r.raise_for_status()
            raw = r.content[:_MAX_JS_BYTES]
            text = raw.decode(r.encoding or "utf-8", errors="ignore")
        except Exception:
            continue
        extracted = _strings_from_js(text, max_chars)
        if extracted:
            chunks.append(extracted)
        if sum(len(c) for c in chunks) >= max_chars:
            break
    return "\n".join(chunks)[:max_chars]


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
                return {
                    "ok": False,
                    "url": url,
                    "error": f"type non lu : {ctype or 'inconnu'}",
                }
            final_url = str(resp.url)
            html_text = resp.text
            title, page_text = _extract_text(html_text, cap)
            spa = False
            if len(page_text) < _MIN_TEXT or (
                len(page_text) < 200 and 'id="root"' in html_text
            ):
                spa_text = _spa_fallback(client, html_text, final_url, cap)
                if spa_text:
                    # Préfixe méta déjà dans page_text si présent
                    merged = (page_text + "\n" + spa_text).strip() if page_text else spa_text
                    page_text = merged[:cap]
                    spa = True
    except httpx.HTTPError as e:
        err = f"téléchargement échoué : {e}"
        if "linkedin.com" in (url or "").lower():
            err = (
                "LinkedIn bloque la lecture automatique (anti-bot). "
                "Colle le texte du profil (À propos / expériences) ou exporte "
                "le PDF LinkedIn, et je l'analyse. "
                f"Détail : {e}"
            )
        return {"ok": False, "url": url, "error": err}

    if len(page_text) < _MIN_TEXT:
        return {"ok": False, "url": url, "error": "page quasi vide après extraction"}

    return {
        "ok": True,
        "user_id": user_id,
        "url": final_url,
        "title": title,
        "chars": len(page_text),
        "spa": spa,
        "data": [{"title": title, "url": final_url, "text": page_text}],
    }
