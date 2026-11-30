"""Recherche web sourcée → document structuré (MD/HTML).

Chaîne déterministe :
  web_search → (read_page optionnel) → XML research-notes/brief/report
  → create_structured_document.

Wiring (Tech Lead) : registry TOOL_FUNCS/META, sets INTENTS/ROUTE/TOOL_SPECS,
parse_guard RESEARCH_AND_DOCUMENT, narrate TEMPLATE. Hors scope : crash,
PPTX, qualité XML catalogue (documents.structured).
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable

from documents.structured import _escape_xml, create_structured_document
from tools.web_search import web_search

MAX_RESULTS = int(os.getenv("RESEARCH_DOC_MAX_RESULTS", "5"))
READ_PAGES_DEFAULT = int(os.getenv("RESEARCH_DOC_READ_PAGES", "2"))
READ_CHARS_DEFAULT = int(os.getenv("RESEARCH_DOC_READ_CHARS", "2500"))

_DOC_TYPE_RULES = (
    (r"(?i)\bbrief\s+concurren|\bconcurren(?:t|ce|tiel)|benchmark\b", "brief"),
    (r"(?i)\brapport\b|\breport\b", "report"),
    (r"(?i)\bresearch[- ]?notes?\b|\bnotes?\s+de\s+recherche\b", "research-notes"),
)


def _as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().lower() in ("1", "true", "yes", "oui", "on")


def _as_int(v: Any, default: int, lo: int = 0, hi: int = 10) -> int:
    if v is None or v is False:
        return default if v is None else 0
    if isinstance(v, bool) and v is True:
        return default
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def detect_research_doc_type(text: str) -> str:
    for pat, dtype in _DOC_TYPE_RULES:
        if re.search(pat, text or ""):
            return dtype
    return "research-notes"


_ORCHESTRATION_HINT_RE = re.compile(
    r"(?i)\b(?:research_and_document|documente|recherche\s+et|"
    r"note(?:s)?\s+de\s+recherche|brief\s+concurren|veille\s+document|"
    r"fais\s+(?:moi\s+)?une?\s+(?:note|brief|rapport))\b"
)


def extract_research_query(msg: str, query: str | None = None) -> str:
    """Query de recherche depuis un message « recherche + documente … »."""
    candidate = (query or "").strip()
    # Query déjà « propre » (sujet court, sans verbe d'orchestration)
    if (
        candidate
        and len(candidate) <= 120
        and not _ORCHESTRATION_HINT_RE.search(candidate)
    ):
        return candidate[:300]

    text = (msg or "").strip() or candidate
    if not text:
        return ""

    # Enlever les verbes d'intention document / recherche
    cleaned = re.sub(
        r"(?i)^\s*(?:(?:peux|pourrais)(?:[- ]tu)?\s+(?:me\s+)?)?"
        r"(?:faire|fais|rédige|rédiger|crée|créer|génère|générer|"
        r"produis|produire|documente|documenter|synthétise|synthétiser)\s+"
        r"(?:moi\s+)?(?:un\s+|une\s+|le\s+|la\s+|des?\s+)?",
        "",
        text,
    )
    cleaned = re.sub(
        r"(?i)\b(?:research_and_document|"
        r"recherche(?:r)?\s+(?:et\s+)?document(?:e|er)|"
        r"document(?:e|er)\s+(?:ta\s+|la\s+)?recherche|"
        r"veille\s+document(?:[ée]e?)?|"
        r"brief\s+concurren\w*|"
        r"notes?\s+de\s+recherche|"
        r"document\s+structur\w*|"
        r"en\s+(?:md|markdown|html)|"
        r"avec\s+sources?|"
        r"sur\s+le\s+web)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)^\s*(?:sur|à\s+propos\s+de|au\s+sujet\s+de|concernant)\s+",
        "",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ?.!,;:")
    if cleaned and len(cleaned) >= 2:
        return cleaned[:300]
    # Repli : extracteur SEARCH_WEB
    try:
        from input.parse_guard import _extract_search_query

        return (_extract_search_query(text) or text)[:300]
    except Exception:
        return text[:300]


def _guess_title(query: str, doc_type: str, content: str | None = None) -> str:
    text = content or ""
    title_m = re.search(
        r"(?i)\btitre\s*[:=]?\s*[«\"']([^»\"']+)[»\"']"
        r"|\btitre\s*[:=]\s*([^\n.;]+)",
        text,
    )
    if title_m:
        t = (title_m.group(1) or title_m.group(2) or "").strip()
        if t:
            return t[:120]
    q = (query or "Recherche").strip()
    prefixes = {
        "brief": "Brief concurrent — ",
        "report": "Rapport — ",
        "research-notes": "Recherche — ",
    }
    return (prefixes.get(doc_type, "Recherche — ") + q)[:120]


def _today() -> str:
    try:
        from core.horloge import maintenant

        return maintenant().date().isoformat()
    except Exception:
        from datetime import date

        return date.today().isoformat()


def _clip(text: str, n: int) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) <= n:
        return t
    return t[: max(0, n - 1)].rstrip() + "…"


def build_research_xml(
    *,
    query: str,
    hits: list[dict],
    pages: list[dict] | None = None,
    doc_type: str = "research-notes",
    title: str | None = None,
) -> str:
    """XML catalogue avec URLs/sources + findings (snippets / pages lues)."""
    dtype = doc_type if doc_type in {
        "research-notes", "brief", "report", "note", "generic",
    } else "research-notes"
    doc_title = (title or _guess_title(query, dtype)).strip() or "Recherche"
    today = _today()
    pages = pages or []

    source_items: list[str] = []
    for h in hits:
        if not isinstance(h, dict):
            continue
        url = (h.get("url") or "").strip()
        ht = (h.get("title") or "").strip() or "sans titre"
        if url:
            source_items.append(f"{ht} — {url}")
        elif ht:
            source_items.append(ht)
    if not source_items:
        source_items.append(f"Aucun résultat web pour « {query} ».")

    findings: list[str] = []
    page_by_url = {
        (p.get("url") or "").strip(): p
        for p in pages
        if isinstance(p, dict) and (p.get("url") or "").strip()
    }
    for h in hits:
        if not isinstance(h, dict):
            continue
        url = (h.get("url") or "").strip()
        ht = (h.get("title") or "").strip() or "source"
        snip = (h.get("snippet") or "").strip()
        page = page_by_url.get(url) or {}
        body = (page.get("text") or "").strip()
        if body:
            findings.append(f"{ht} : {_clip(body, 320)}")
        elif snip:
            findings.append(f"{ht} : {_clip(snip, 220)}")
    if not findings:
        findings.append(
            f"Veille documentée sur « {query} » — sources listées, contenu à enrichir."
        )

    sources_xml = "\n".join(
        f"    <item>{_escape_xml(s)}</item>" for s in source_items[:10]
    )
    findings_xml = "\n".join(
        f"    <item>{_escape_xml(f)}</item>" for f in findings[:10]
    )
    summary = _escape_xml(
        _clip(
            f"Recherche web sur « {query} » — {len(hits)} source(s)"
            + (f", {len(pages)} page(s) lue(s)" if pages else "")
            + ".",
            280,
        )
    )

    if dtype == "brief":
        sections = (
            f'  <section id="context"><p>{summary}</p></section>\n'
            f'  <section id="objectives">\n'
            f"    <item>{_escape_xml(f'Cartographier les sources sur {query}')}</item>\n"
            f"  </section>\n"
            f'  <section id="deliverables">\n'
            f"{findings_xml}\n"
            f"  </section>\n"
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>"
        )
    elif dtype == "report":
        sections = (
            f'  <section id="summary"><p>{summary}</p></section>\n'
            f'  <section id="findings">\n'
            f"{findings_xml}\n"
            f"  </section>\n"
            f'  <section id="recommendations">\n'
            f"    <item>{_escape_xml('Vérifier les sources primaires listées.')}</item>\n"
            f"  </section>\n"
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>"
        )
    else:
        # research-notes (défaut) — sources + findings requis
        sections = (
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>\n"
            f'  <section id="findings">\n'
            f"{findings_xml}\n"
            f"  </section>"
        )
        dtype = "research-notes"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<document type="{_escape_xml(dtype)}" template="default">\n'
        f"  <meta>\n"
        f"    <title>{_escape_xml(doc_title)}</title>\n"
        f"    <date>{today}</date>\n"
        f"  </meta>\n"
        f"{sections}\n"
        f"</document>\n"
    )


def _build_offline_xml(
    *,
    query: str,
    brief: str,
    doc_type: str,
    title: str | None,
) -> str:
    """Document sans hits web : brief utilisateur + mention absence de sources."""
    dtype = doc_type if doc_type in {
        "research-notes", "brief", "report", "note", "generic",
    } else "research-notes"
    doc_title = (title or _guess_title(query, dtype, brief)).strip() or "Recherche"
    today = _today()
    summary = _clip(
        f"Document créé sans sources web (recherche vide) sur « {query} ». "
        f"Brief : {_clip(brief or query, 400)}",
        480,
    )
    sources_xml = (
        f"    <item>{_escape_xml('Aucune source web — document généré depuis le brief.')}</item>"
    )
    findings_xml = (
        f"    <item>{_escape_xml(_clip(brief or query, 500))}</item>"
    )
    if dtype == "brief":
        sections = (
            f'  <section id="context"><p>{_escape_xml(summary)}</p></section>\n'
            f'  <section id="objectives">\n'
            f"    <item>{_escape_xml(f'Cartographier {query} (offline)')}</item>\n"
            f"  </section>\n"
            f'  <section id="deliverables">\n'
            f"{findings_xml}\n"
            f"  </section>\n"
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>"
        )
    elif dtype == "report":
        sections = (
            f'  <section id="summary"><p>{_escape_xml(summary)}</p></section>\n'
            f'  <section id="findings">\n'
            f"{findings_xml}\n"
            f"  </section>\n"
            f'  <section id="recommendations">\n'
            f"    <item>{_escape_xml('Relancer la recherche web quand les providers seront dispo.')}</item>\n"
            f"  </section>\n"
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>"
        )
    else:
        sections = (
            f'  <section id="sources">\n'
            f"{sources_xml}\n"
            f"  </section>\n"
            f'  <section id="findings">\n'
            f"{findings_xml}\n"
            f"  </section>"
        )
        dtype = "research-notes"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<document type="{_escape_xml(dtype)}" template="default">\n'
        f"  <meta>\n"
        f"    <title>{_escape_xml(doc_title)}</title>\n"
        f"    <date>{today}</date>\n"
        f"  </meta>\n"
        f"{sections}\n"
        f"</document>\n"
    )


def research_and_document(
    user_id: str,
    query: str | None = None,
    content: str | None = None,
    max_results: int | None = None,
    max_sources: int | None = None,
    read_pages: int | bool | None = None,
    formats: str | None = "md",
    doc_type: str | None = None,
    title: str | None = None,
    max_chars: int | None = None,
    skip_rewrite: bool | str | None = None,
    allow_offline: bool | str | None = False,
    search_fn: Callable[..., dict] | None = None,
    read_fn: Callable[..., dict] | None = None,
    save_fn: Callable[..., dict] | None = None,
) -> dict:
    """web_search (+ read_page) → document structuré sourcé.

    formats: md par défaut (md,html accepté).
    max_sources / max_results: nb de hits web (défaut env/5).
    read_pages: True/int = lire N pages (défaut 2) ; False/0 = snippets seuls.
    allow_offline: si recherche vide, créer le doc depuis le brief (sans web).
    skip_rewrite: défaut True (query déjà nettoyée par extract_research_query).
    """
    raw_msg = (content or "").strip()
    q = extract_research_query(raw_msg, query)
    if not q:
        return {"ok": False, "error": "query requis", "sources_count": 0}

    dtype = (doc_type or "").strip().lower()
    if dtype not in {"research-notes", "brief", "report", "note", "generic"}:
        dtype = detect_research_doc_type(raw_msg or q)

    n = _as_int(
        max_sources if max_sources is not None else max_results,
        MAX_RESULTS,
        lo=1,
        hi=10,
    )
    if read_pages is False or read_pages == 0:
        n_read = 0
    elif isinstance(read_pages, int):
        n_read = _as_int(read_pages, READ_PAGES_DEFAULT, lo=0, hi=5)
    elif _as_bool(read_pages) or read_pages is None:
        # défaut : lire quelques pages (replies force True si omis)
        n_read = READ_PAGES_DEFAULT
    else:
        n_read = 0
    chars = _as_int(max_chars, READ_CHARS_DEFAULT, lo=500, hi=20000)
    fmt = (formats or "md").strip() or "md"
    # Query déjà extraite → pas de rewrite LLM (évite requêtes dégradées)
    do_skip_rewrite = True if skip_rewrite is None else _as_bool(skip_rewrite)
    offline = _as_bool(allow_offline)

    search = search_fn or web_search
    search_res = search(
        user_id,
        q,
        max_results=n,
        content=raw_msg or None,
        skip_rewrite=do_skip_rewrite,
    )
    hits = [h for h in (search_res.get("data") or []) if isinstance(h, dict)]
    search_empty = (not search_res.get("ok")) or (not hits) or bool(
        search_res.get("empty")
    )

    if search_empty and not offline:
        err = search_res.get("error") or (
            "Aucun résultat web pour cette requête "
            "(providers flaky ou clés SERPER/BRAVE absentes)."
        )
        if search_res.get("ok") and not hits:
            err = (
                f"Aucun résultat web pour « {search_res.get('query') or q} ». "
                "Relance avec une query plus courte, ou "
                "allow_offline=true pour créer le document depuis le brief sans web."
            )
        return {
            "ok": False,
            "error": err,
            "query": search_res.get("query") or q,
            "query_raw": raw_msg or q,
            "search": search_res,
            "sources_count": 0,
            "empty": True,
            "can_retry": True,
            "can_offline": True,
            "reply": (
                f"{err} "
                "Options : reformuler / réessayer, ou créer le doc hors-ligne "
                "(allow_offline)."
            ),
        }

    pages: list[dict] = []
    read_errors: list[str] = []
    used_offline = False

    if search_empty and offline:
        used_offline = True
        doc_title = (title or "").strip() or _guess_title(q, dtype, raw_msg)
        xml = _build_offline_xml(
            query=q,
            brief=raw_msg or q,
            doc_type=dtype,
            title=doc_title,
        )
        hits = []
    else:
        if n_read > 0 and hits:
            if read_fn is None:
                from tools.web_read import read_page as _read_page

                read_fn = _read_page
            for h in hits:
                if len(pages) >= n_read:
                    break
                url = (h.get("url") or "").strip()
                if not url.startswith("http"):
                    continue
                try:
                    page_res = read_fn(user_id, url, max_chars=chars)
                except Exception as exc:
                    read_errors.append(f"{url}: {exc}")
                    continue
                if page_res.get("ok"):
                    data = page_res.get("data")
                    row = data[0] if isinstance(data, list) and data else page_res
                    if isinstance(row, dict):
                        pages.append(
                            {
                                "title": (
                                    row.get("title") or h.get("title") or ""
                                ).strip(),
                                "url": url,
                                "text": (row.get("text") or "").strip(),
                            }
                        )
                else:
                    read_errors.append(
                        f"{url}: {page_res.get('error') or 'read_page failed'}"
                    )

        doc_title = (title or "").strip() or _guess_title(q, dtype, raw_msg)
        xml = build_research_xml(
            query=q,
            hits=hits,
            pages=pages,
            doc_type=dtype,
            title=doc_title,
        )

    save = save_fn or create_structured_document
    doc_res = save(
        user_id=user_id,
        xml=xml,
        doc_type=dtype,
        formats=fmt,
        title=doc_title,
        schedule_actions=False,
        propose_plans=False,
    )

    ok = bool(doc_res.get("ok"))
    hitl_pending = bool(doc_res.get("hitl_pending"))
    n_src = len(hits)
    n_pg = len(pages)
    if hitl_pending:
        reply = doc_res.get("reply") or (
            "Plan HITL créé, valide dans Suivi→Plans/Outils."
        )
    elif used_offline:
        reply = (
            f"Document « {doc_title} » créé hors-ligne (0 source web). "
            "Relance sans allow_offline pour réessayer la recherche."
        )
        if doc_res.get("saved"):
            reply += f" — {len(doc_res['saved'])} fichier(s)."
    else:
        reply_bits = [
            f"Recherche documentée « {doc_title} »",
            f"{n_src} source(s)",
        ]
        if n_pg:
            reply_bits.append(f"{n_pg} page(s) lue(s)")
        if doc_res.get("saved"):
            reply_bits.append(f"{len(doc_res['saved'])} fichier(s)")
        reply = " — ".join(reply_bits) + "."

    sources = [
        {
            "title": (h.get("title") or "").strip(),
            "url": (h.get("url") or "").strip(),
            "snippet": (h.get("snippet") or "").strip(),
        }
        for h in hits
    ]
    out: dict[str, Any] = {
        "ok": ok,
        "query": search_res.get("query") or q,
        "query_raw": raw_msg or q,
        "provider": "offline" if used_offline else search_res.get("provider"),
        "doc_type": doc_res.get("type") or dtype,
        "title": doc_title,
        "sources": sources,
        "sources_count": len(sources),
        "count": len(sources),
        "pages_read": pages,
        "read_errors": read_errors,
        "xml": xml,
        "saved": doc_res.get("saved") or [],
        "xml_source": doc_res.get("xml_source"),
        "document": doc_res,
        "hitl_pending": hitl_pending,
        "plan_id": doc_res.get("plan_id"),
        "reply": reply if ok else (doc_res.get("reply") or reply),
        "offline": used_offline,
    }
    if not ok:
        out["error"] = doc_res.get("error") or "échec create_structured_document"
        out["errors"] = doc_res.get("errors") or []
    return out
