"""Exploration web → liste de besoins d'outils (tool_requests), sans bruter le graphe.

Ne crée PAS d'INSTANCE / COMPOSE / faits mémoire bruts.
Uniquement des lignes `tool_requests` pending (HITL) + markdown, plafonnées.
"""

from __future__ import annotations

import re
from typing import Any

from tools.registry import TOOL_FUNCS, TOOL_META, list_tools
from world.tool_request import list_requests, propose_request, slugify
from core.identity import DEFAULT_USER_ID

# Plafonds anti-bruit
MAX_QUERIES = 6
MAX_RESULTS_PER_QUERY = 4
MAX_CANDIDATES = 12
MAX_PROPOSE = 6
MIN_TITLE_LEN = 8

# Requêtes courtes / concrètes — DuckDuckGo rate les phrases trop marketing
_DEFAULT_QUERIES = (
    "PDF OCR API for developers",
    "whisper speech to text API tool",
    "github issues bot automation API",
    "weather API for chatbots",
    "MCP servers filesystem github",
    "RSS feed reader API python",
)

# Catégories / motifs d'outils utiles (FR+EN)
_NEED_PAT = re.compile(
    r"(?i)\b("
    r"pdf|ocr|transcri\w*|speech|tts|stt|whisper|"
    r"github|gitlab|git\b|slack|discord|notion|trello|"
    r"weather|meteo|maps?|geocod\w*|calendar|"
    r"spreadsheet|excel|csv|json\s*api|"
    r"scrap\w*|crawl\w*|rss|podcast|"
    r"image\s*(gen|edit)|screenshot|browser|"
    r"translate|traduct\w*|summar\w*|résum\w*|"
    r"docker|kubernetes|ssh|sftp|"
    r"stripe|payment|invoice|facture|"
    r"linkedin|twitter|mastodon|"
    r"vector\s*db|embedding|rag|"
    r"mcp\s*server|plugin|integration|connector"
    r")\b"
)

_NOISE = frozenset(
    {
        "best",
        "top",
        "list",
        "guide",
        "how",
        "what",
        "why",
        "the",
        "and",
        "for",
        "with",
        "from",
        "tools",
        "tool",
        "ai",
        "agent",
        "agents",
        "chatgpt",
        "openai",
        "claude",
        "article",
        "blog",
        "news",
        "review",
        "vs",
        "2023",
        "2024",
        "2025",
        "2026",
    }
)

# Déjà couvert par le registre (mots-clés → pas proposer)
_COVERED_HINTS: dict[str, tuple[str, ...]] = {
    "mail_list": ("gmail", "email", "inbox", "mail"),
    "mail_send": ("send email", "envoyer mail"),
    "agenda_list": ("calendar", "agenda", "google calendar"),
    "agenda_create": ("create event", "créer événement"),
    "web_search": ("web search", "duckduckgo", "search the web"),
    "read_page": ("read page", "fetch url", "scrape page"),
    "drive_list": ("google drive",),
    "sheets_read": ("google sheets", "spreadsheet read"),
    "sheets_append": ("sheets append",),
    "create_file": ("write file", "create file"),
    "read_local_file": ("read file", "local file"),
    "read_pdf_invoice": ("pdf invoice", "read invoice", "facture pdf", "parse invoice"),
    "ocr_pdf": ("ocr pdf", "pdf ocr", "tesseract pdf"),
    "pdf_adobe": ("adobe pdf", "pdf services", "adobe ocr"),
    "github_rest": ("github issues", "github rest", "github api"),
    "weather_free": ("weather api", "meteo", "open-meteo", "forecast"),
    "whisper_speech": ("whisper", "speech to text whisper"),
    "speech_text": ("speech to text", "stt", "transcription audio"),
    "list_files": ("list directory", "list files"),
    "system_stats": ("system monitor", "cpu ram"),
    "mcp_call": ("mcp call", "mcp tool"),
    "mcp_list": ("mcp list", "mcp servers"),
}


def _existing_slugs(user_id: str) -> set[str]:
    out = {slugify(n) for n in list_tools()}
    for st in ("pending", "approved", "fulfilled"):
        rows = list_requests(user_id, statut=st, limit=100).get("data") or []
        for r in rows:
            if r.get("name_slug"):
                out.add(slugify(r["name_slug"]))
    return out


def _covered_by_registry(text: str) -> bool:
    low = (text or "").casefold()
    for tool, hints in _COVERED_HINTS.items():
        if tool not in TOOL_FUNCS:
            continue
        if any(h in low for h in hints):
            return True
    # meta overlap
    for name, desc in TOOL_META.items():
        blob = f"{name} {desc}".casefold()
        # trop large — seulement si un token fort du candidat = nom d'outil
        if name.replace("_", " ") in low:
            return True
        _ = blob
    return False


def _tokens(title: str, snippet: str) -> list[str]:
    raw = f"{title} {snippet}"
    toks = [
        t
        for t in re.split(r"[^\w]+", raw.casefold())
        if len(t) > 2 and t not in _NOISE and not t.isdigit()
    ]
    return toks[:12]


def extract_candidates(
    search_hits: list[dict[str, Any]],
    *,
    existing: set[str],
) -> list[dict[str, Any]]:
    """Transforme des hits web en candidats outil filtrés."""
    cands: list[dict[str, Any]] = []
    seen: set[str] = set()

    for hit in search_hits:
        title = (hit.get("title") or "").strip()
        snippet = (hit.get("snippet") or "").strip()
        url = (hit.get("url") or "").strip()
        blob = f"{title} {snippet}"
        if len(title) < MIN_TITLE_LEN:
            continue
        if not _NEED_PAT.search(blob):
            continue
        if _covered_by_registry(blob):
            continue

        toks = _tokens(title, snippet)
        if len(toks) < 2:
            continue
        # slug centré sur le motif matché
        m = _NEED_PAT.search(blob)
        focus = m.group(1).casefold() if m else toks[0]
        focus = re.sub(r"[^a-z0-9]+", "_", focus).strip("_") or "tool"
        # 2e token distinct pour éviter pdf_pdf
        extra = next((t for t in toks if t != focus and t not in _NOISE), "helper")
        slug = slugify(f"{focus}_{extra}")
        if slug in existing or slug in seen:
            # essai alternatif
            slug = slugify(f"{focus}_{extra}_api")
            if slug in existing or slug in seen:
                continue
        # un seul candidat par focus
        if any(s.startswith(f"{focus}_") for s in seen):
            continue
        seen.add(slug)

        intent = (
            f"Outil `{slug}` : capacité liée à « {focus} » "
            f"(inspiré de : {title[:100]})"
        )
        why = (
            f"Exploration web — gap vs registre actuel. "
            f"Source: {title[:120]}"
            + (f" — {url[:120]}" if url else "")
        )
        cands.append(
            {
                "name_slug": slug,
                "focus": focus,
                "intent": intent[:240],
                "why": why[:500],
                "title": title,
                "url": url,
                "priority": 5,
            }
        )
        if len(cands) >= MAX_CANDIDATES:
            break
    return cands


def explore_tool_needs(
    user_id: str = DEFAULT_USER_ID,
    *,
    queries: list[str] | None = None,
    max_propose: int = MAX_PROPOSE,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Cherche sur le web → propose jusqu'à ``max_propose`` tool_requests.

    Aucune écriture graphe (INSTANCE/COMPOSE) — file HITL seulement.
    """
    from tools.web_search import web_search

    qs = [q.strip() for q in (queries or list(_DEFAULT_QUERIES)) if q.strip()][
        :MAX_QUERIES
    ]
    existing = _existing_slugs(user_id)
    hits: list[dict[str, Any]] = []
    search_meta: list[dict[str, Any]] = []

    for q in qs:
        res = web_search(user_id, q, max_results=MAX_RESULTS_PER_QUERY)
        # un retry court si DDG flake
        if not res.get("ok"):
            res = web_search(user_id, q, max_results=MAX_RESULTS_PER_QUERY)
        search_meta.append(
            {
                "query": q,
                "ok": bool(res.get("ok")),
                "count": int(res.get("count") or 0),
                "error": res.get("error"),
            }
        )
        if not res.get("ok"):
            continue
        for row in res.get("data") or []:
            hits.append(row)

    cands = extract_candidates(hits, existing=existing)
    # diversifier par focus
    by_focus: dict[str, list[dict]] = {}
    for c in cands:
        by_focus.setdefault(c["focus"], []).append(c)
    ordered: list[dict] = []
    while len(ordered) < max_propose and by_focus:
        for focus in list(by_focus.keys()):
            if len(ordered) >= max_propose:
                break
            bucket = by_focus[focus]
            ordered.append(bucket.pop(0))
            if not bucket:
                del by_focus[focus]

    proposed = []
    skipped = []
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "searches": search_meta,
            "candidates": ordered,
            "proposed": [],
            "count": len(ordered),
            "graph_writes": 0,
        }

    for c in ordered:
        out = propose_request(
            user_id,
            intent=c["intent"],
            why=c["why"],
            name_hint=c["name_slug"],
            source="web_explore",
            context={
                "title": c.get("title"),
                "url": c.get("url"),
                "focus": c.get("focus"),
                "no_graph": True,
            },
            priority=int(c.get("priority") or 5),
            args_schema={
                "type": "object",
                "properties": {
                    "user_id": {"type": "string"},
                    "query": {"type": "string"},
                },
                "required": ["user_id"],
            },
        )
        if out.get("ok"):
            proposed.append(out.get("data") or out)
            if out.get("deduped"):
                skipped.append(c["name_slug"])
        else:
            skipped.append(c["name_slug"])

    return {
        "ok": True,
        "searches": search_meta,
        "candidates_considered": len(cands),
        "proposed": proposed,
        "proposed_count": len(proposed),
        "skipped": skipped,
        "graph_writes": 0,
        "reply": (
            f"Exploration outils : {len(proposed)} demande(s) en file "
            f"(voir `tool_requests/PENDING.md`). Aucune écriture graphe."
        ),
    }


def is_tool_explore_utterance(message: str) -> bool:
    m = (message or "").casefold()
    keys = (
        "explore les outils",
        "explorer les outils",
        "outils dont tu as besoin",
        "outils dont j'ai besoin",
        "outils dont jai besoin",
        "besoin d'outils",
        "liste d'outils",
        "liste doutils",
        "tool needs",
        "discover tools",
        "quels outils",
        "cherche des outils",
        "recherche d'outils",
    )
    return any(k in m for k in keys)
