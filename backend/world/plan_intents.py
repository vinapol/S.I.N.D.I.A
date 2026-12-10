"""Intents de planification semi-dynamiques — catalogue fermé + peek doc.

Classification goal (+ aperçu document) → templates d'étapes allowlistées.
Fallback LLM si aucun intent ne matche.
"""

from __future__ import annotations

import re
from typing import Any

# Évite l'import circulaire avec plan_generate (validate_steps / resolve_document_text lazy).
_MAX_URLS_DEFAULT = 10

# --------------------------------------------------------------------------- intents
DOC_EXTRACT_EMAILS = "doc_extract_emails"
DOC_ENRICH_URLS = "doc_enrich_urls"
DOC_READ_ONLY = "doc_read_only"
DOC_TO_STRUCTURED = "doc_to_structured"
DOC_TO_MEMORY = "doc_to_memory"
GRAPH_FILL_FROM_TEXT = "graph_fill_from_text"
RELATIONS_REVIEW = "relations_review"
MAIL_TRIAGE = "mail_triage"
MAIL_DRAFT = "mail_draft"
AGENDA_OVERVIEW = "agenda_overview"
AGENDA_CREATE = "agenda_create_event"
PROSPECT_LIST = "prospect_list"
STARTUP_PRODUCT_RESEARCH = "startup_product_research"
WEB_RESEARCH = "web_research"
CODE_PLAN = "code_plan"
CODE_SUIVI = "code_suivi"
EXPLORE_SUJETS = "explore_sujets"

ALL_INTENTS = frozenset(
    {
        DOC_EXTRACT_EMAILS,
        DOC_ENRICH_URLS,
        DOC_READ_ONLY,
        DOC_TO_STRUCTURED,
        DOC_TO_MEMORY,
        GRAPH_FILL_FROM_TEXT,
        RELATIONS_REVIEW,
        MAIL_TRIAGE,
        MAIL_DRAFT,
        AGENDA_OVERVIEW,
        AGENDA_CREATE,
        PROSPECT_LIST,
        STARTUP_PRODUCT_RESEARCH,
        WEB_RESEARCH,
        CODE_PLAN,
        CODE_SUIVI,
        EXPLORE_SUJETS,
    }
)

_EMAIL_RE = re.compile(r"(?i)\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b")
_URL_RE = re.compile(r"(?i)https?://[^\s|>\]]+")
_EMAIL_HEADER_RE = re.compile(
    r"(?i)\b(email\s*public|e-?mails?|adresses?\s+mails?|courriels?)\b"
)
_HAS_DOC_RE = re.compile(
    r"(?i)\[joint:|\bfichier\b|\bdocument\b|\.xlsx|\.csv|\.md|\.txt\b|\.pdf\b"
)

# Signaux goal (ordre de priorité dans classify)
_MAIL_TRIAGE_RE = re.compile(
    r"(?i)\b(trier|tri)\b.{0,40}\b(bo[iî]te|mails?|inbox|courrier)\b"
    r"|\b(mails?|inbox)\b.{0,40}\b(trier|tri|archive)\b"
)
_MAIL_DRAFT_RE = re.compile(
    r"(?i)\b(r[eé]dige|draft|brouillon|pr[eé]pare)\b.{0,60}\b(mail|e-?mail|courriel)\b"
    r"|\b(mail|e-?mail)\b.{0,40}\b(r[eé]dige|draft|envoie?\s+un\s+brouillon)\b"
)
_AGENDA_CREATE_RE = re.compile(
    r"(?i)\b(cr[eé]e|ajoute|planifie)\b.{0,40}\b(rdv|rendez-vous|event|ev[eé]nement|cr[eé]neau)\b"
    r"|\b(rdv|rendez-vous)\b.{0,30}\b(cr[eé]e|ajoute|agenda)\b"
)
_AGENDA_LIST_RE = re.compile(
    r"(?i)\b(agenda|calendrier|semaine)\b.{0,40}\b(voir|montre|liste|quoi|pr[eé]vu)\b"
    r"|\b(voir|montre|liste)\b.{0,40}\b(agenda|calendrier|rdv)\b"
    r"|\bqu['’]est[- ]ce\s+que\s+j['’]ai\b.{0,20}\b(agenda|semaine|aujourd)"
)
_PROSPECT_RE = re.compile(
    r"(?i)\b(prospects?|liste\s+prospect|mcp_prospect)\b"
)
_CODE_SUIVI_RE = re.compile(
    r"(?i)\b(suivi\s+codeur|missions?\s+codeur|codeur\.com)\b"
)
_CODE_PLAN_RE = re.compile(
    r"(?i)\b(plan\s+de\s+code|code_plan|forge|scaffold)\b"
    r"|\b(cr[eé]e|ecris|écris)\b.{0,40}\b(plan\s+code|outil|tool)\b.{0,20}\b(code|python|backend)\b"
)
_EXPLORE_RE = re.compile(
    r"(?i)\b(explore|exploration|veille)\b.{0,40}\b(sujets?|th[eè]mes?)\b"
    r"|\bexplore_sujets\b"
)
_RELATIONS_REVIEW_RE = re.compile(
    r"(?i)\b(relations?\s+(en\s+)?attente|candidates?\s+[aà]\s+valider|file\s+relations?)\b"
    r"|\b(valider|voir|montre|afficher|ouvre)\b.{0,40}\b(relations?|candidates?)\b"
    r"|\b(relations?|candidates?)\b.{0,40}\b([aà]\s+valider|en\s+attente)\b"
)
_STARTUP_PRODUCT_RE = re.compile(
    r"(?i)\b(souvenir|m[eé]morise|r[eé]sum[eé]s?)\b.{0,80}\b(produit|startups?|sites?)\b"
    r"|\b(produits?\s+des?\s+startups?|r[eé]sum[eé].{0,40}sites?\s+(lus|des\s+startups?))\b"
)
_WEB_RESEARCH_RE = re.compile(
    r"(?i)\b(recherche\s+web|cherche\s+sur\s+le\s+web|fais\s+une\s+recherche)\b"
    r"|\bcherche\s+(?:moi\s+)?(?:des\s+)?infos?\s+sur\b"
    r"|\b(web_search|google)\b.{0,40}\b(et\s+)?(lis|r[eé]sume|m[eé]morise)?\b"
)
_WEB_NOTE_RE = re.compile(
    r"(?i)\b(?:note[rs]?|m[eé]morise|synth[eè]se|powerpoint|power\s*point|"
    r"\.pptx|pr[eé]sentation|slides?|fichier\s+\.md)\b"
)
_DOC_EMAIL_RE = re.compile(
    r"(?i)"
    r"(?:adresses?\s+mails?|adresses?\s+e-?mails?|e-?mails?|mails?\b|courriels?)"
    r".{0,160}"
    r"(?:relations?|graph|graphe|ajoute|ajout|extrais?|r[eé]cup|cr[eé]e|ancr)"
    r"|"
    r"(?:relations?|graph|graphe|ajoute|ajout|extrais?|r[eé]cup|cr[eé]e)"
    r".{0,160}"
    r"(?:adresses?\s+mails?|adresses?\s+e-?mails?|e-?mails?|mails?\b|courriels?)"
)
_DOC_URL_RE = re.compile(
    r"(?i)"
    r"(?:urls?|adresses?\s+web|sites?\s+web|sites?|liens?|pages?\s+web|https?)"
    r".{0,160}"
    r"(?:relations?|enrich|visite|cherche|lis|lire|extrais?|r[eé]cup|cr[eé]e)"
    r"|"
    r"(?:relations?|enrich|cr[eé]e)"
    r".{0,160}"
    r"(?:urls?|adresses?\s+web|sites?\s+web|sites?|liens?|pages?\s+web|https?)"
    r"|"
    r"(?:fichier|document|joint|extrait)"
    r".{0,160}"
    r"(?:urls?|adresses?\s+web|sites?\s+web|sites?|liens?)"
    r".{0,100}"
    r"(?:relations?|enrich|visite)"
)
_DOC_STRUCTURED_RE = re.compile(
    r"(?i)\b(note|extrais?|r[eé]dige|cr[eé]e)\b.{0,80}\b(\.md|markdown|document\s+structur|fiche)\b"
    r"|\bdans\s+un\s+\.md\b|\bexport(e)?\s+(en\s+)?md\b"
)
_DOC_MEMORY_RE = re.compile(
    r"(?i)\b(souviens|m[eé]morise|ancre|retiens)\b.{0,60}\b(doc|document|fichier|joint|texte)\b"
    r"|\b(doc|document|fichier)\b.{0,40}\b(m[eé]moire|souvenir|create_memory)\b"
)
_GRAPH_FILL_RE = re.compile(
    r"(?i)\b(cr[eé]e|ajoute|extrais?|remplis)\b.{0,60}\b(relations?)\b.{0,60}"
    r"\b(texte|document|fichier|joint)\b"
    r"|\b(relations?\s+depuis\s+(ce\s+)?(texte|document|fichier))\b"
    r"|\bfill_relations\b|\bfill_doc_relations\b"
)
_DOC_READ_RE = re.compile(
    r"(?i)\b(lis|lire|r[eé]sume|r[eé]sum[eé]|qu['’]y\s+a[- ]t[- ]il|contenu\s+du)\b"
    r".{0,40}\b(doc|document|fichier|joint|tableur)\b"
    r"|\b(doc|document|fichier)\b.{0,30}\b(contient|dit|parle)\b"
)


def has_document_signal(goal: str, hints: dict[str, Any] | None = None) -> bool:
    h = hints or {}
    if h.get("document_id") or h.get("filename") or h.get("title"):
        return True
    return bool(_HAS_DOC_RE.search(goal or ""))


def peek_document(
    user_id: str | None,
    hints: dict[str, Any] | None = None,
    *,
    max_chars: int = 4000,
) -> dict[str, Any]:
    """Aperçu léger du document joint (pas de LLM)."""
    h = hints or {}
    empty = {
        "ok": False,
        "has_emails": False,
        "email_count": 0,
        "email_col": False,
        "url_count": 0,
        "sample_headers": [],
    }
    if not (h.get("document_id") or h.get("filename") or h.get("title")):
        return empty
    if not (user_id or "").strip():
        return empty
    try:
        from world.plan_generate import resolve_document_text

        doc = resolve_document_text(
            user_id,
            document_id=h.get("document_id"),
            filename=h.get("filename") or h.get("title"),
        )
    except Exception:
        return empty
    if not doc.get("ok"):
        return {**empty, "error": doc.get("error")}
    text = str((doc.get("data") or {}).get("text") or "")[: max(500, max_chars)]
    emails = _EMAIL_RE.findall(text)
    urls = _URL_RE.findall(text)
    headers: list[str] = []
    for ln in text.splitlines()[:30]:
        if ln.strip().startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if cells and not all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "") or "") for c in cells):
                headers = cells
                break
    email_col = bool(_EMAIL_HEADER_RE.search(" | ".join(headers))) or bool(
        _EMAIL_HEADER_RE.search(text[:800])
    )
    return {
        "ok": True,
        "has_emails": len(emails) >= 1,
        "email_count": len(emails),
        "email_col": email_col,
        "url_count": len(urls),
        "sample_headers": headers[:12],
        "document_id": (doc.get("data") or {}).get("id"),
        "filename": (doc.get("data") or {}).get("filename"),
    }


def classify_plan_intent(
    goal: str,
    *,
    peek: dict[str, Any] | None = None,
    has_doc: bool = False,
) -> str | None:
    """Premier intent qui matche (priorité métier → doc)."""
    g = (goal or "").strip()
    if not g:
        return None
    pk = peek or {}

    # --- métier (pas besoin de doc) ---
    if _MAIL_TRIAGE_RE.search(g):
        return MAIL_TRIAGE
    if _MAIL_DRAFT_RE.search(g):
        return MAIL_DRAFT
    if _AGENDA_CREATE_RE.search(g):
        return AGENDA_CREATE
    if _AGENDA_LIST_RE.search(g):
        return AGENDA_OVERVIEW
    if _PROSPECT_RE.search(g):
        return PROSPECT_LIST
    if _CODE_SUIVI_RE.search(g):
        return CODE_SUIVI
    if _CODE_PLAN_RE.search(g):
        return CODE_PLAN
    if _EXPLORE_RE.search(g):
        return EXPLORE_SUJETS
    if _RELATIONS_REVIEW_RE.search(g):
        return RELATIONS_REVIEW
    if _STARTUP_PRODUCT_RE.search(g):
        return STARTUP_PRODUCT_RESEARCH
    if _WEB_RESEARCH_RE.search(g):
        return WEB_RESEARCH

    # --- document / graphe ---
    email_goal = bool(_DOC_EMAIL_RE.search(g))
    email_peek = bool(pk.get("has_emails") or pk.get("email_col"))
    if has_doc and (email_goal or (email_peek and re.search(r"(?i)relations?|graph|graphe|ajoute|extrais?", g))):
        # Collision « adresses » : si goal email OU peek emails + demande extract
        if email_goal or email_peek:
            return DOC_EXTRACT_EMAILS
    if has_doc and _DOC_STRUCTURED_RE.search(g):
        return DOC_TO_STRUCTURED
    if has_doc and _DOC_MEMORY_RE.search(g):
        return DOC_TO_MEMORY
    if has_doc and _GRAPH_FILL_RE.search(g):
        # Si le peek montre surtout des emails, préférer extract emails
        if email_peek and not _DOC_URL_RE.search(g):
            return DOC_EXTRACT_EMAILS
        return GRAPH_FILL_FROM_TEXT
    if has_doc and _DOC_URL_RE.search(g) and not email_goal:
        return DOC_ENRICH_URLS
    if has_doc and _DOC_READ_RE.search(g):
        return DOC_READ_ONLY

    # Peek fort sans verbe clair : emails denses + « graph/relations » déjà couvert ;
    # si joint + beaucoup de @ et verbe extract implicite dans goal court
    if has_doc and email_peek and re.search(r"(?i)\b(extrais?|ajoute|graph|graphe|relations?)\b", g):
        return DOC_EXTRACT_EMAILS

    return None


def _attach_doc(action: dict[str, Any], hints: dict[str, Any]) -> dict[str, Any]:
    out = dict(action)
    if hints.get("document_id"):
        out["document_id"] = hints["document_id"]
    fn = hints.get("filename") or hints.get("title")
    if fn:
        out["filename"] = fn
    return out


def _tool(name: str, args: dict[str, Any] | None = None, *, label: str | None = None) -> dict:
    return {
        "kind": name,
        "label": label or name,
        "action": {"type": "tool", "name": name, "args": dict(args or {})},
    }


def _native(atype: str, payload: dict[str, Any] | None = None, *, label: str | None = None) -> dict:
    action = {"type": atype, **(payload or {})}
    return {
        "kind": atype,
        "label": label or atype,
        "action": action,
    }


def _max_urls() -> int:
    try:
        from world.plan_generate import MAX_URLS

        return int(MAX_URLS)
    except Exception:
        return _MAX_URLS_DEFAULT


def steps_for_intent(
    intent: str,
    hints: dict[str, Any] | None = None,
    *,
    goal: str = "",
) -> list[dict]:
    """Templates d'étapes pour un intent connu."""
    from world.plan_generate import validate_steps

    h = hints or {}
    g = (goal or "").strip()

    raw: list[dict]
    if intent == DOC_EXTRACT_EMAILS:
        raw = [
            _native(
                "fill_doc_relations",
                _attach_doc({}, h),
                label="Extraire les emails du document → candidats graphe",
            )
        ]
    elif intent == DOC_ENRICH_URLS:
        raw = [
            _native(
                "enrich_doc_urls",
                _attach_doc({"max_urls": _max_urls()}, h),
                label="Visiter les URLs du document → candidats relations",
            )
        ]
    elif intent == DOC_READ_ONLY:
        args: dict[str, Any] = {}
        if h.get("document_id"):
            args["document_id"] = h["document_id"]
        if h.get("filename") or h.get("title"):
            args["title"] = h.get("filename") or h.get("title")
        raw = [_tool("read_document", args, label="Lire le document joint")]
    elif intent == DOC_TO_STRUCTURED:
        title = "extrait"
        m = re.search(r"(?i)(?:note|extrais?|fiche)\s+(.+?)(?:\s+dans|\s+en\s+\.md|$)", g)
        if m:
            title = m.group(1).strip()[:80] or title
        safe_title = (
            title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        stub_xml = (
            f'<document type="note"><meta><title>{safe_title}</title></meta>'
            '<section id="body"><p>Brouillon depuis le document joint '
            "— à enrichir après validation du plan.</p></section></document>"
        )
        raw = [
            _native(
                "create_structured_document",
                {
                    "title": title,
                    "formats": "md",
                    "doc_type": "note",
                    "xml": stub_xml,
                },
                label="Créer un document structuré (.md)",
            )
        ]
    elif intent == DOC_TO_MEMORY:
        args = {}
        if h.get("document_id"):
            args["document_id"] = h["document_id"]
        if h.get("filename") or h.get("title"):
            args["title"] = h.get("filename") or h.get("title")
        raw = [
            _tool("read_document", args, label="Lire le document"),
            _tool(
                "create_memory",
                {"content": "faits extraits du document lu", "tags": ["doc"]},
                label="Ancrer en mémoire / graphe",
            ),
        ]
    elif intent == GRAPH_FILL_FROM_TEXT:
        raw = [
            _native(
                "fill_doc_relations",
                _attach_doc({}, h),
                label="Relations depuis le texte du document",
            )
        ]
    elif intent == RELATIONS_REVIEW:
        raw = [
            _native(
                "relations_pending_count",
                {},
                label="Compter les relations en attente",
            ),
            _native(
                "open_panel",
                {"panel": "relation_validate"},
                label="Ouvrir Relation → À valider",
            ),
        ]
    elif intent == MAIL_TRIAGE:
        raw = [
            _native("mail_triage_run", {}, label="Lancer le triage mail"),
            _native(
                "open_panel",
                {"panel": "suivi_tri"},
                label="Ouvrir Suivi → Tri mail",
            ),
        ]
    elif intent == MAIL_DRAFT:
        raw = [
            _native(
                "draft_mail",
                {},
                label="Rédiger un brouillon mail (HITL, pas d'envoi auto)",
            )
        ]
    elif intent == AGENDA_OVERVIEW:
        raw = [_native("agenda_list", {"days": 7}, label="Lister l'agenda (7 jours)")]
    elif intent == AGENDA_CREATE:
        raw = [
            _native(
                "agenda_create",
                {"summary": g[:120] or "Événement"},
                label="Créer un événement agenda",
            )
        ]
    elif intent == PROSPECT_LIST:
        raw = [
            _native("mcp_prospect_list", {}, label="Lister les prospects (MCP)")
        ]
    elif intent == STARTUP_PRODUCT_RESEARCH:
        raw = [
            _tool(
                "read_site",
                {},
                label="Explorer les sites startups (home + about/product)",
            ),
            _tool(
                "create_memory",
                {"content": "résumés produits sites lus", "tags": ["startup", "produit"]},
                label="Mémoriser les résumés produits",
            ),
        ]
    elif intent == WEB_RESEARCH:
        from world.plan_generate import _notes_path

        q = re.sub(
            r"(?i)\s+et\s+(?:note|m[eé]morise|r[eé]sume).*$",
            "",
            g,
        ).strip() or g[:200]
        raw = [
            _tool("web_search", {"query": q[:200]}, label="Recherche web"),
            _tool("read_page", {}, label="Lire les pages trouvées"),
            _tool(
                "create_memory",
                {"content": "notes de recherche web", "tags": ["web", "research"]},
                label="Mémoriser la recherche",
            ),
        ]
        if _WEB_NOTE_RE.search(g):
            raw.append(
                _tool(
                    "create_file",
                    {
                        "path": _notes_path(g),
                        "content": "synthèse à compléter depuis la recherche",
                    },
                    label="Écrire la synthèse en Markdown (pas de PowerPoint natif)",
                )
            )
    elif intent == CODE_PLAN:
        raw = [
            _native(
                "code_plan_write",
                {"goal": g[:300]},
                label="Écrire un plan de code",
            )
        ]
    elif intent == CODE_SUIVI:
        raw = [
            _native("codeur_suivi_list", {}, label="Lister le suivi Codeur"),
            _native(
                "open_panel",
                {"panel": "suivi_codeur"},
                label="Ouvrir Suivi → Codeur",
            ),
        ]
    elif intent == EXPLORE_SUJETS:
        raw = [_native("explore_sujets", {}, label="Explorer des sujets / veille")]
    else:
        return []

    return validate_steps(raw, doc_hints=h)


def resolve_fast_plan(
    user_id: str | None,
    goal: str,
    hints: dict[str, Any] | None = None,
) -> tuple[str | None, list[dict]]:
    """Classify + steps. Retourne (intent|None, steps)."""
    h = dict(hints or {})
    doc = has_document_signal(goal, h)
    peek = peek_document(user_id, h) if doc else {}
    # Enrichir hints depuis peek si id manquant
    if peek.get("document_id") and not h.get("document_id"):
        h["document_id"] = peek["document_id"]
    if peek.get("filename") and not h.get("filename"):
        h["filename"] = peek["filename"]
    intent = classify_plan_intent(goal, peek=peek, has_doc=doc)
    if not intent:
        return None, []
    steps = steps_for_intent(intent, h, goal=goal)
    if not steps:
        return intent, []
    # Annoter le premier step
    steps[0] = {**steps[0], "plan_intent": intent}
    return intent, steps
