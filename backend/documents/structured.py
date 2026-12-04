"""XML structuré → validation déterministe → Markdown / HTML / PPTX → save_document."""

from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from memory.documents import save_document

def _env_flag_on(*names: str, default: str = "0") -> bool:
    """True si le premier env défini non-vide est truthy ; sinon ``default``."""
    for name in names:
        raw = os.getenv(name)
        if raw is not None and str(raw).strip() != "":
            return str(raw).strip().lower() not in (
                "0",
                "false",
                "no",
                "off",
            )
    return str(default).strip().lower() not in ("", "0", "false", "no", "off")


# HITL léger : ne pas persister tout de suite ; créer un world_plan pending.
# Défaut 0 = comportement historique (save immédiat).
# HITL_DOCS=1 est un alias (docs + mail via documents.hitl_gate).
HITL_STRUCTURED_DOCS = _env_flag_on("HITL_STRUCTURED_DOCS", "HITL_DOCS", default="0")
HITL_STRUCTURED_REPLY = "Plan HITL créé — Approuver / Modifier ci-dessous (ou Suivi→Plans)."

# Catalogue des types de documents structurés (XML → MD/HTML).
# « generic » = filet pour tout document hors catalogue.
_DOC_CATALOG: dict[str, dict] = {
    "meeting-notes": {
        "label": "Compte-rendu de réunion",
        "required": ("summary", "decisions", "actions"),
        "require_actions": True,
    },
    "spec": {
        "label": "Spécification / cahier des charges",
        "required": ("goal", "scope", "acceptance"),
    },
    "note": {"label": "Note / mémo", "required": ("body",)},
    "memo": {"label": "Mémo interne", "required": ("body",)},
    "brief": {
        "label": "Brief projet",
        "required": ("context", "objectives", "deliverables"),
    },
    "report": {
        "label": "Rapport",
        "required": ("summary", "findings", "recommendations"),
    },
    "proposal": {
        "label": "Proposition / offre",
        "required": ("context", "offer", "next-steps"),
    },
    "offer": {
        "label": "Offre commerciale",
        "required": ("context", "offer", "next-steps"),
    },
    "status-update": {
        "label": "Point d'avancement",
        "required": ("progress", "blockers", "next"),
    },
    "decision-log": {
        "label": "Journal de décisions",
        "required": ("decisions", "rationale"),
    },
    "checklist": {"label": "Checklist", "required": ("items",)},
    "todo-list": {
        "label": "Liste de tâches",
        "required": ("actions",),
        "require_actions": True,
    },
    "howto": {"label": "Procédure / how-to", "required": ("steps",)},
    "release-notes": {
        "label": "Notes de version",
        "required": ("changes",),
    },
    "rfc": {
        "label": "RFC / proposition technique",
        "required": ("problem", "proposal", "alternatives"),
    },
    "letter": {"label": "Courrier / lettre", "required": ("body",)},
    "interview-notes": {
        "label": "Notes d'entretien",
        "required": ("summary", "quotes", "actions"),
        "require_actions": True,
    },
    "research-notes": {
        "label": "Notes de recherche",
        "required": ("sources", "findings"),
    },
    "risk-log": {
        "label": "Journal des risques",
        "required": ("risks", "mitigations"),
    },
    "contract-summary": {
        "label": "Synthèse contrat",
        "required": ("parties", "terms", "dates"),
    },
    "presentation": {
        "label": "Présentation / slides",
        "required": ("slides",),
    },
    "slides": {
        "label": "Slides (alias présentation)",
        "required": ("slides",),
    },
    "generic": {
        "label": "Document libre (sections libres)",
        "required": ("body",),
    },
}

DOC_TYPES = tuple(_DOC_CATALOG.keys())
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_SECTION_LABELS = {
    "summary": "Résumé",
    "decisions": "Décisions",
    "actions": "Actions",
    "notes": "Notes",
    "goal": "Objectif",
    "scope": "Périmètre",
    "out-of-scope": "Hors périmètre",
    "acceptance": "Critères d'acceptation",
    "body": "Contenu",
    "context": "Contexte",
    "objectives": "Objectifs",
    "deliverables": "Livrables",
    "findings": "Constatations",
    "recommendations": "Recommandations",
    "offer": "Offre",
    "next-steps": "Prochaines étapes",
    "progress": "Avancement",
    "blockers": "Blocages",
    "next": "Suite",
    "rationale": "Justification",
    "items": "Éléments",
    "steps": "Étapes",
    "changes": "Changements",
    "breaking": "Breaking changes",
    "migration": "Migration",
    "problem": "Problème",
    "proposal": "Proposition",
    "alternatives": "Alternatives",
    "quotes": "Citations",
    "sources": "Sources",
    "risks": "Risques",
    "mitigations": "Mitigations",
    "parties": "Parties",
    "terms": "Termes",
    "dates": "Dates clés",
    "slides": "Diapositives",
    "takeaways": "Points clés",
}

_REQUIRED_SECTIONS: dict[str, tuple[str, ...]] = {
    k: tuple(v["required"]) for k, v in _DOC_CATALOG.items()
}
_ACTION_REQUIRED_TYPES = frozenset(
    k for k, v in _DOC_CATALOG.items() if v.get("require_actions")
)


def list_structured_templates(user_id: str = "") -> dict:
    """Catalogue des types + exemples XML (pour le LLM / UI)."""
    del user_id
    examples = []
    for path in sorted(_TEMPLATES_DIR.glob("*.example.xml")):
        dtype = path.name.split(".", 1)[0]
        examples.append(
            {
                "file": path.name,
                "type": dtype,
                "label": (_DOC_CATALOG.get(dtype) or {}).get("label") or dtype,
                "xml": path.read_text(encoding="utf-8"),
            }
        )
    return {
        "ok": True,
        "types": list(DOC_TYPES),
        "catalog": {
            k: {"label": v["label"], "required_sections": list(v["required"])}
            for k, v in _DOC_CATALOG.items()
        },
        "required_sections": {k: list(v) for k, v in _REQUIRED_SECTIONS.items()},
        "examples": examples,
    }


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


def validate_document_xml(xml: str, doc_type: str | None = None) -> dict:
    """Valide un document XML SINDIA (déterministe, sans LLM)."""
    raw = (xml or "").strip()
    if not raw:
        return {"ok": False, "error": "xml vide"}

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return {"ok": False, "error": f"xml invalide : {exc}"}

    if _local(root.tag) != "document":
        return {"ok": False, "error": "racine <document> requise"}

    dtype = (root.attrib.get("type") or doc_type or "").strip()
    if dtype not in DOC_TYPES:
        return {
            "ok": False,
            "error": f"type inconnu « {dtype} » — attendu : {', '.join(DOC_TYPES)}",
        }

    meta = _child(root, "meta")
    if meta is None:
        return {"ok": False, "error": "<meta> requis"}

    title = _text(_child(meta, "title"))
    if not title:
        return {"ok": False, "error": "<meta><title> requis"}

    sections = {
        (s.attrib.get("id") or "").strip(): s
        for s in _children(root, "section")
        if (s.attrib.get("id") or "").strip()
    }
    missing = [sid for sid in _REQUIRED_SECTIONS[dtype] if sid not in sections]
    if missing:
        return {
            "ok": False,
            "error": f"sections manquantes pour {dtype} : {', '.join(missing)}",
        }

    if dtype in _ACTION_REQUIRED_TYPES:
        actions = sections.get("actions")
        if actions is not None and not _children(actions, "action"):
            return {"ok": False, "error": "section actions : au moins une <action>"}

    if dtype == "checklist":
        items_sec = sections.get("items")
        if items_sec is not None and not (
            _children(items_sec, "item") or _children(items_sec, "action")
        ):
            return {"ok": False, "error": "section items : au moins un <item>"}

    if dtype in ("presentation", "slides"):
        slides_sec = sections.get("slides")
        if slides_sec is not None and not _children(slides_sec, "slide"):
            return {"ok": False, "error": "section slides : au moins un <slide>"}

    return {
        "ok": True,
        "type": dtype,
        "title": title,
        "label": (_DOC_CATALOG.get(dtype) or {}).get("label") or dtype,
        "template": root.attrib.get("template") or "default",
        "section_ids": list(sections.keys()),
    }


def _render_section_md(section: ET.Element) -> list[str]:
    sid = (section.attrib.get("id") or "").strip()
    label = _SECTION_LABELS.get(sid, sid.replace("-", " ").title() or "Section")
    lines = [f"## {label}", ""]

    for child in list(section):
        name = _local(child.tag)
        if name == "p":
            t = _text(child)
            if t:
                lines.append(t)
                lines.append("")
        elif name == "item":
            t = _text(child)
            url = (child.attrib.get("url") or "").strip()
            title_attr = (child.attrib.get("title") or "").strip()
            if url:
                label = title_attr or t.replace(f" — {url}", "").replace(url, "").strip(" —") or t or url
                lines.append(f"- [{label}]({url})")
                if t and url not in t and title_attr and t != title_attr:
                    lines.append(f"  {t}")
            elif t:
                # Auto-lien si « Title — https://… »
                m = re.search(r"(https?://\S+)\s*$", t)
                if m:
                    url_m = m.group(1)
                    label = t[: m.start()].strip(" —–-") or url_m
                    lines.append(f"- [{label}]({url_m})")
                else:
                    lines.append(f"- {t}")
        elif name == "action":
            owner = (child.attrib.get("owner") or "").strip()
            due = (child.attrib.get("due") or "").strip()
            t = _text(child)
            bits = []
            if owner:
                bits.append(f"**{owner}**")
            if due:
                bits.append(f"due `{due}`")
            prefix = f" ({', '.join(bits)})" if bits else ""
            lines.append(f"- [ ] {t}{prefix}" if t else f"- [ ]{prefix}")
        elif name == "slide":
            stitle = (child.attrib.get("title") or "").strip()
            if stitle:
                lines.append(f"### {stitle}")
                lines.append("")
            for sub in list(child):
                sub_name = _local(sub.tag)
                st = _text(sub)
                if not st:
                    continue
                if sub_name == "p":
                    lines.append(st)
                    lines.append("")
                elif sub_name in ("item", "action"):
                    lines.append(f"- {st}")
    if lines[-1] != "":
        lines.append("")
    return lines


def render_markdown(root: ET.Element) -> str:
    meta = _child(root, "meta")
    title = _text(_child(meta, "title")) if meta is not None else "Document"
    date = _text(_child(meta, "date")) if meta is not None else ""
    project = _text(_child(meta, "project")) if meta is not None else ""
    status = _text(_child(meta, "status")) if meta is not None else ""
    dtype = root.attrib.get("type") or ""

    lines = [f"# {title}", ""]
    meta_bits = []
    if dtype:
        meta_bits.append(f"**Type:** `{dtype}`")
    if date:
        meta_bits.append(f"**Date:** {date}")
    if project:
        meta_bits.append(f"**Projet:** {project}")
    if status:
        meta_bits.append(f"**Statut:** {status}")
    if meta is not None:
        part = _child(meta, "participants")
        if part is not None:
            people = [_text(p) for p in _children(part, "person") if _text(p)]
            if people:
                meta_bits.append(f"**Participants:** {', '.join(people)}")
    if meta_bits:
        lines.extend(meta_bits)
        lines.append("")

    for section in _children(root, "section"):
        lines.extend(_render_section_md(section))

    return "\n".join(lines).rstrip() + "\n"


def render_html(root: ET.Element) -> str:
    mdish = render_markdown(root)
    # HTML minimal lisible (pas de dépendance markdown)
    body_parts: list[str] = []
    for line in mdish.splitlines():
        if line.startswith("# "):
            body_parts.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body_parts.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("### "):
            body_parts.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("- [ ] "):
            body_parts.append(f"<li>{html.escape(line[6:])}</li>")
        elif line.startswith("- ["):
            # Markdown link : - [label](url)
            m = re.match(r"- \[([^\]]+)\]\(([^)]+)\)\s*$", line)
            if m:
                label, url = m.group(1), m.group(2)
                body_parts.append(
                    f'<li><a href="{html.escape(url, quote=True)}">'
                    f"{html.escape(label)}</a></li>"
                )
            else:
                body_parts.append(f"<li>{html.escape(line[2:])}</li>")
        elif line.startswith("- "):
            body_parts.append(f"<li>{html.escape(line[2:])}</li>")
        elif line.startswith("**") and line.endswith("**") is False and "**" in line:
            body_parts.append(f"<p>{html.escape(line)}</p>")
        elif line.strip():
            body_parts.append(f"<p>{html.escape(line)}</p>")
    # wrap consecutive li
    joined: list[str] = []
    in_ul = False
    for part in body_parts:
        if part.startswith("<li>"):
            if not in_ul:
                joined.append("<ul>")
                in_ul = True
            joined.append(part)
        else:
            if in_ul:
                joined.append("</ul>")
                in_ul = False
            joined.append(part)
    if in_ul:
        joined.append("</ul>")

    title = "Document"
    for part in joined:
        if part.startswith("<h1>"):
            title = part[4:-5]
            break

    return (
        "<!DOCTYPE html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\"/>"
        f"<title>{title}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:42rem;"
        "margin:2rem auto;padding:0 1rem;line-height:1.5}"
        "h1,h2{color:#1a1a1a}ul{padding-left:1.2rem}</style>"
        f"</head><body>\n{''.join(joined)}\n</body></html>\n"
    )


def render_document_xml(xml: str, fmt: str = "md") -> dict:
    check = validate_document_xml(xml)
    if not check.get("ok"):
        return check
    root = ET.fromstring(xml.strip())
    fmt = (fmt or "md").strip().lower()
    if fmt == "html":
        content = render_html(root)
    elif fmt in ("md", "markdown"):
        content = render_markdown(root)
    elif fmt == "pptx":
        from documents.pptx_export import render_pptx

        try:
            content = render_pptx(root)
        except ImportError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"pptx : {exc}"}
        return {
            "ok": True,
            "type": check["type"],
            "title": check["title"],
            "format": "pptx",
            "content": content,
        }
    elif fmt == "docx":
        from documents.docx_export import render_docx

        try:
            content = render_docx(root)
        except ImportError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"docx : {exc}"}
        return {
            "ok": True,
            "type": check["type"],
            "title": check["title"],
            "format": "docx",
            "content": content,
        }
    elif fmt == "pdf":
        from documents.pdf_export import render_pdf

        try:
            content = render_pdf(root)
        except ImportError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"pdf : {exc}"}
        return {
            "ok": True,
            "type": check["type"],
            "title": check["title"],
            "format": "pdf",
            "content": content,
        }
    else:
        return {
            "ok": False,
            "error": "format inconnu — md, html, pptx, docx ou pdf",
        }
    return {
        "ok": True,
        "type": check["type"],
        "title": check["title"],
        "format": "html" if fmt == "html" else "md",
        "content": content,
    }


def _slug(title: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._\-]+", "_", (title or "document").strip())[:80]
    return s or "document"


def _as_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().lower() in ("1", "true", "yes", "oui", "on")


def _escape_xml(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _detect_doc_type(text: str) -> str:
    rules = (
        (r"(?i)\b(?:compte[- ]?rendu|meeting[- ]?notes|cr\s+de\s+r[eé]union)\b", "meeting-notes"),
        (r"(?i)\b(?:spec|sp[eé]cification|cahier\s+des\s+charges)\b", "spec"),
        (r"(?i)\b(?:brief\b|cahier\s+brief)\b", "brief"),
        (r"(?i)\b(?:rapport|report)\b", "report"),
        (r"(?i)\b(?:proposition\b|proposal)\b", "proposal"),
        (r"(?i)\b(?:offre\s+commerciale|devis\b)\b", "offer"),
        (r"(?i)\b(?:status|avancement|point\s+d['’]?[eé]tat)\b", "status-update"),
        # « journal de décisions / decision-log » — pas le mot « décisions » seul
        # (souvent présent dans un brief de meeting-notes).
        (r"(?i)\b(?:decision[- ]?log|journal\s+de\s+d[eé]cisions?)\b", "decision-log"),
        (r"(?i)\bchecklist\b", "checklist"),
        (r"(?i)\b(?:todo[- ]?list|liste\s+de\s+t[aâ]ches)\b", "todo-list"),
        (r"(?i)\b(?:how[- ]?to|proc[eé]dure|mode\s+d['’]?emploi)\b", "howto"),
        (r"(?i)\b(?:release\s*notes|notes?\s+de\s+version)\b", "release-notes"),
        (r"(?i)\b(?:\brfc\b|proposition\s+technique)\b", "rfc"),
        (r"(?i)\b(?:lettre|courrier)\b", "letter"),
        (r"(?i)\b(?:entretien|interview)\b", "interview-notes"),
        (r"(?i)\b(?:notes?\s+de\s+recherche|research[- ]?notes)\b", "research-notes"),
        (r"(?i)\b(?:risque|risk[- ]?log)\b", "risk-log"),
        (r"(?i)\b(?:contrat|contract[- ]?summary)\b", "contract-summary"),
        (r"(?i)\b(?:pr[eé]sentation|slides?|powerpoint|pptx)\b", "presentation"),
        (r"(?i)\b(?:m[eé]mo\b|note\b)\b", "note"),
    )
    for pat, dtype in rules:
        if re.search(pat, text):
            return dtype
    return "generic"


_BRIEF_NOISE_RE = re.compile(
    r"(?i)\b(?:"
    r"r[eé]dige(?:r)?|cr[eé]e(?:r)?|g[eé]n[eè]re(?:r)?|"
    r"document\s+structur\w*|en\s+document\s+structur\w*|"
    r"xml\s*\(\s*meeting[- ]?notes\s*\)|meeting[- ]?notes|"
    r"create_structured_document|"
    r"enregistre?(?:\s+en)?\s+md(?:\s*\+?\s*html)?|"
    r"formats?\s*[:=]?\s*md(?:\s*,\s*html)?|"
    r"planifie(?:r)?\s+les\s+actions(?:\s+dans\s+l['’]?agenda)?|"
    r"dans\s+l['’]?agenda|schedule_actions|propose_plans|"
    r"et\s+planifie(?:r)?(?:\s+les\s+actions)?|"
    r"deux\s+actions\s*:"
    r")\b[^.«\"'\n]*[.,:]?\s*"
)


def _quoted_or_plain(group_quoted: str | None, group_plain: str | None) -> str:
    return ((group_quoted or group_plain) or "").strip(" \t-—–:;")


def _split_people(raw: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|/|\bet\b|\b&\b)\s*", raw or "", flags=re.I)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        name = re.sub(r"\s+", " ", p).strip(" \t.:;«»\"'")
        if not name or len(name) > 60:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out[:12]


def _extract_brief_title(text: str, dtype: str) -> str:
    title_m = re.search(
        r"(?i)\btitre\s*[:=]?\s*[«\"']([^»\"']+)[»\"']"
        r"|\btitre\s*[:=]\s*([^\n.;]+)",
        text,
    )
    if title_m:
        title = _quoted_or_plain(title_m.group(1), title_m.group(2))
        if title:
            return title[:120]
    title_m2 = re.search(
        r"(?i)\b(?:compte[- ]?rendu|cr|spec|document|note|rapport|brief|"
        r"proposition|offre|checklist|rfc|pr[eé]sentation)\b"
        r"(?:\s+de)?\s+[«\"']([^»\"']+)[»\"']",
        text,
    )
    if title_m2:
        return title_m2.group(1).strip()[:120]
    return (_DOC_CATALOG.get(dtype) or {}).get("label") or "Document structuré"


def _extract_brief_participants(text: str) -> list[str]:
    m = re.search(
        r"(?i)\b(?:participants?|pr[eé]sent[es]?|avec)\s*[:=]\s*"
        r"(?:[«\"']([^»\"']+)[»\"']|([^\n.;]+))",
        text,
    )
    if not m:
        return []
    return _split_people(_quoted_or_plain(m.group(1), m.group(2)))


def _looks_like_instruction(fragment: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b(?:r[eé]dige|document\s+structur|meeting[- ]?notes|"
            r"enregistre|agenda|schedule_actions|create_structured)\b",
            fragment or "",
        )
    )


def _extract_brief_actions(text: str) -> list[tuple[str | None, str | None, str]]:
    """Retourne [(due, owner, label), ...] — due/owner optionnels."""
    actions: list[tuple[str | None, str | None, str]] = []
    seen: set[str] = set()

    def _add(due: str | None, owner: str | None, label: str) -> None:
        clean = re.sub(r"\s+", " ", (label or "")).strip(" \t.,;:«»\"'")
        if not clean or len(clean) < 2 or _looks_like_instruction(clean):
            return
        key = clean.casefold()
        if key in seen:
            return
        seen.add(key)
        actions.append(
            (
                (due or "").strip() or None,
                (owner or "").strip() or None,
                clean[:200],
            )
        )

    for m in re.finditer(
        r"(?i)(?:action|t[aâ]che)\s*[:=]?\s*[«\"']([^»\"']+)[»\"']"
        r"(?:\s*(?:\(|—|-|,)?\s*(?:owner|assignee|pour)\s*[:=]?\s*"
        r"[«\"']?([^»\"'\n,;)]+)[»\"']?)?"
        r"(?:\s*(?:\(|—|-|,)?\s*due\s*[:=]?\s*(\d{4}-\d{2}-\d{2}))?",
        text,
    ):
        _add(m.group(3), m.group(2), m.group(1))

    for m in re.finditer(
        r"(?i)(?:due|pour|échéance|echeance)\s*[:=]?\s*"
        r"(\d{4}-\d{2}-\d{2})\s*[:=]?\s*[«\"']?([^»\"'\n.;]+)[»\"']?",
        text,
    ):
        _add(m.group(1), None, m.group(2))

    for m in re.finditer(
        r"(?i)une\s+due\s+(\d{4}-\d{2}-\d{2})\s*[«\"']([^»\"']+)[»\"']",
        text,
    ):
        _add(m.group(1), None, m.group(2))

    return actions


def _extract_brief_decisions(text: str) -> list[str]:
    decisions: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        clean = re.sub(r"\s+", " ", (raw or "")).strip(" \t.,;:«»\"'-—")
        if not clean or len(clean) < 3:
            return
        if _looks_like_instruction(clean) or re.search(
            r"(?i)\b(?:action|due\s+\d{4})\b",
            clean,
        ):
            return
        key = clean.casefold()
        if key in seen:
            return
        seen.add(key)
        decisions.append(clean[:200])

    for m in re.finditer(
        r"(?i)\bd[eé]cisions?\s*[:=]\s*[«\"']([^»\"']+)[»\"']",
        text,
    ):
        _add(m.group(1))
    for m in re.finditer(
        r"(?i)\bd[eé]cisions?\s*[:=]\s*([^\n]+)",
        text,
    ):
        chunk = m.group(1).strip()
        # Couper avant « Deux actions », « une due », etc.
        chunk = re.split(
            r"(?i)(?:\.\s*)?\b(?:(?:deux|une|des|les|plusieurs|\d+)\s+)?"
            r"(?:actions?|due|t[aâ]ches?|participants?)\b",
            chunk,
            maxsplit=1,
        )[0]
        chunk = re.sub(
            r"(?i)\s+(?:deux|une|des|les|plusieurs|\d+)\s*$",
            "",
            chunk,
        ).strip(" .;")
        for part in re.split(r"\s*(?:;|/|\bet\b|\bn°?\d+[.)])\s*", chunk):
            _add(part)
    for m in re.finditer(
        r"(?i)\bd[eé]cid[eé]\s+(?:de\s+)?[«\"']?([^»\"'\n.;]+)[»\"']?",
        text,
    ):
        _add(m.group(1))
    return decisions


def _extract_labeled_paragraph(text: str, labels: str) -> str:
    m = re.search(
        rf"(?i)\b(?:{labels})\s*[:=]\s*"
        rf"(?:[«\"']([^»\"']+)[»\"']|([^\n]+))",
        text,
    )
    if not m:
        return ""
    return _quoted_or_plain(m.group(1), m.group(2))[:280]


def _synthetic_summary(
    dtype: str,
    title: str,
    *,
    decisions: list[str],
    actions: list[tuple[str | None, str | None, str]],
    explicit: str = "",
) -> str:
    if explicit:
        return re.sub(r"\s+", " ", explicit).strip()[:280]
    label = (_DOC_CATALOG.get(dtype) or {}).get("label") or "Document"
    bits = [f"{label} « {title} »."]
    if decisions:
        bits.append(
            f"{len(decisions)} décision(s) : {decisions[0]}"
            + ("…" if len(decisions) > 1 else ".")
        )
    elif actions:
        bits.append(f"{len(actions)} action(s) planifiée(s).")
    else:
        bits.append("Points principaux à préciser.")
    return re.sub(r"\s+", " ", " ".join(bits)).strip()[:280]


def _items_for_section(
    sid: str,
    *,
    decisions: list[str],
    actions: list[tuple[str | None, str | None, str]],
    fallback: str,
) -> list[str]:
    if sid == "decisions":
        return decisions or ["Aucune décision explicitée."]
    if sid in {
        "acceptance",
        "items",
        "steps",
        "deliverables",
        "recommendations",
        "next-steps",
    }:
        labels = [label for _, _, label in actions]
        if labels:
            return labels
    return [fallback]


def build_xml_from_brief(brief: str, doc_type: str | None = None) -> str:
    """Construit un XML minimal (n'importe quel type catalogue) depuis un brief NL.

    Ne recopie jamais le prompt utilisateur brut dans summary/decisions :
    extraction ciblée (titre, participants, décisions, actions/due) +
    contenu synthétique court.
    """
    text = (brief or "").strip()
    dtype = (doc_type or "").strip().lower()
    if dtype not in DOC_TYPES:
        dtype = _detect_doc_type(text)

    title = _extract_brief_title(text, dtype)
    participants = _extract_brief_participants(text)
    actions = _extract_brief_actions(text)
    decisions = _extract_brief_decisions(text)
    # Brief sans mot-clé explicite mais avec structure → type plus précis
    if dtype == "generic":
        if actions and decisions:
            dtype = "meeting-notes"
        elif actions:
            dtype = "todo-list"
        elif decisions:
            dtype = "decision-log"
        if title == ((_DOC_CATALOG.get("generic") or {}).get("label") or ""):
            title = _extract_brief_title(text, dtype)
    explicit_summary = _extract_labeled_paragraph(
        text, r"r[eé]sum[eé]|summary|synth[eè]se|contexte|objectif"
    )

    cleaned = _BRIEF_NOISE_RE.sub(" ", text)
    cleaned = re.sub(
        r"(?i)\btitre\s*[:=]?\s*[«\"'][^»\"']+[»\"']"
        r"|\btitre\s*[:=]\s*[^\n.;]+",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)(?:due|pour|échéance|echeance)\s*[:=]?\s*\d{4}-\d{2}-\d{2}"
        r"\s*[:=]?\s*[«\"']?[^»\"'\n.;]+[»\"']?",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)\bd[eé]cisions?\s*[:=]\s*(?:[«\"'][^»\"']+[»\"']|[^\n]+)",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)\b(?:participants?|pr[eé]sent[es]?)\s*[:=]\s*"
        r"(?:[«\"'][^»\"']+[»\"']|[^\n.;]+)",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,;:")
    if len(cleaned) > 180 or _looks_like_instruction(cleaned):
        cleaned = ""

    summary = _synthetic_summary(
        dtype,
        title,
        decisions=decisions,
        actions=actions,
        explicit=explicit_summary or cleaned,
    )

    try:
        from core.horloge import maintenant

        today = maintenant().date().isoformat()
    except Exception:
        from datetime import date

        today = date.today().isoformat()

    required = _REQUIRED_SECTIONS.get(dtype) or ("body",)
    item_ids = {
        "decisions",
        "scope",
        "out-of-scope",
        "acceptance",
        "objectives",
        "deliverables",
        "findings",
        "recommendations",
        "next-steps",
        "blockers",
        "next",
        "rationale",
        "items",
        "steps",
        "changes",
        "breaking",
        "migration",
        "alternatives",
        "quotes",
        "sources",
        "risks",
        "mitigations",
        "parties",
        "terms",
        "dates",
        "progress",
        "offer",
    }
    prose_ids = {"summary", "body", "context", "goal", "problem", "proposal", "notes"}
    short_placeholder = "À préciser."

    def _action_xml(due: str | None, owner: str | None, label: str) -> str:
        attrs = []
        if owner:
            attrs.append(f'owner="{_escape_xml(owner)}"')
        if due:
            attrs.append(f'due="{_escape_xml(due)}"')
        attr = (" " + " ".join(attrs)) if attrs else ""
        return f"    <action{attr}>{_escape_xml(label)}</action>"

    def _section_xml(sid: str) -> str:
        if sid == "actions":
            rows = "\n".join(
                _action_xml(due, owner, label) for due, owner, label in actions
            ) or f"    <action>{short_placeholder}</action>"
            return f'  <section id="actions">\n{rows}\n  </section>'
        if sid == "slides":
            bullets = [label for _, _, label in actions] or [
                summary[:160] or short_placeholder
            ]
            rows = "\n".join(
                f'    <slide title="{_escape_xml((label[:80] or title))}">'
                f"<p>{_escape_xml(label)}</p></slide>"
                for label in bullets
            )
            return f'  <section id="slides">\n{rows}\n  </section>'
        if sid in item_ids:
            items = _items_for_section(
                sid,
                decisions=decisions,
                actions=actions,
                fallback=short_placeholder,
            )
            if sid == "parties" and participants:
                items = participants
            rows = "\n".join(f"    <item>{_escape_xml(it)}</item>" for it in items)
            return f'  <section id="{sid}">\n{rows}\n  </section>'
        if sid == "goal":
            body = title
        elif sid == "notes":
            body = cleaned or "Notes complémentaires à préciser."
        elif sid in prose_ids:
            body = summary
        else:
            body = short_placeholder
        return (
            f'  <section id="{sid}">'
            f"<p>{_escape_xml(body or short_placeholder)}</p>"
            f"</section>"
        )

    sections = "\n".join(_section_xml(sid) for sid in required)

    people = participants
    if dtype == "meeting-notes" and not people:
        people = ["Moïse", "SINDIA"]
    participants_xml = ""
    if people and dtype in {"meeting-notes", "interview-notes"}:
        persons = "\n".join(
            f"      <person>{_escape_xml(p)}</person>" for p in people
        )
        participants_xml = (
            f"    <participants>\n{persons}\n    </participants>\n"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<document type="{_escape_xml(dtype)}" template="default">\n'
        f"  <meta>\n"
        f"    <title>{_escape_xml(title)}</title>\n"
        f"    <date>{today}</date>\n"
        f"{participants_xml}"
        f"  </meta>\n"
        f"{sections}\n"
        f"</document>\n"
    )


def extract_actions(root: ET.Element) -> list[dict]:
    """Liste les <action> (meeting-notes) avec owner / due / texte."""
    out: list[dict] = []
    for section in _children(root, "section"):
        if (section.attrib.get("id") or "").strip() != "actions":
            continue
        for act in _children(section, "action"):
            text = _text(act)
            if not text:
                continue
            out.append(
                {
                    "text": text,
                    "owner": (act.attrib.get("owner") or "").strip() or None,
                    "due": (act.attrib.get("due") or "").strip() or None,
                }
            )
    return out


def _schedule_actions_agenda(user_id: str, actions: list[dict], doc_title: str) -> list[dict]:
    from tools.google_api import agenda_create

    results = []
    for act in actions:
        due = act.get("due")
        if not due:
            results.append({**act, "ok": False, "skipped": "pas de due"})
            continue
        title = act["text"]
        if act.get("owner"):
            title = f"[{act['owner']}] {title}"
        title = f"{title} — {doc_title}"[:180]
        # date seule → journée ; datetime ISO accepté tel quel
        start = due if "T" in due else due[:10]
        res = agenda_create(user_id=user_id, title=title, start=start, minutes=30)
        results.append({**act, "agenda": res, "ok": bool(res.get("ok"))})
    return results


def _propose_action_plans(user_id: str, actions: list[dict], doc_title: str) -> list[dict]:
    from tools.notify import ensure_world_plan

    results = []
    for act in actions:
        goal = act["text"]
        if act.get("due"):
            goal = f"{goal} (échéance {act['due']})"
        if act.get("owner"):
            goal = f"{goal} [owner={act['owner']}]"
        goal = f"[{doc_title}] {goal}"
        res = ensure_world_plan(user_id=user_id, goal=goal[:500])
        results.append({**act, "plan": res, "ok": bool(res.get("ok"))})
    return results


def apply_structured_document_actions(
    user_id: str,
    xml: str | None = None,
    schedule_actions: bool | str | None = True,
    propose_plans: bool | str | None = False,
    title: str | None = None,
) -> dict:
    """Applique les <action> d'un XML déjà produit (agenda / plans HITL).

    Utile en 2e temps : créer le doc sans side-effects, puis appliquer après validation.
    """
    raw = (xml or "").strip()
    if not raw:
        return {"ok": False, "error": "xml requis"}
    check = validate_document_xml(raw)
    if not check.get("ok"):
        return check
    root = ET.fromstring(raw)
    doc_title = (title or check["title"]).strip()
    actions = extract_actions(root)
    if not actions:
        return {
            "ok": True,
            "title": doc_title,
            "actions": [],
            "agenda": [],
            "plans": [],
            "reply": "Aucune <action> à appliquer.",
        }

    agenda_results: list[dict] = []
    plan_results: list[dict] = []
    errors: list[str] = []
    if _as_bool(schedule_actions):
        try:
            agenda_results = _schedule_actions_agenda(user_id, actions, doc_title)
        except Exception as exc:
            errors.append(f"agenda : {exc}")
    if _as_bool(propose_plans):
        try:
            plan_results = _propose_action_plans(user_id, actions, doc_title)
        except Exception as exc:
            errors.append(f"plans HITL : {exc}")

    n_ag = sum(1 for a in agenda_results if a.get("ok"))
    n_pl = sum(1 for a in plan_results if a.get("ok"))
    return {
        "ok": not errors,
        "title": doc_title,
        "actions": actions,
        "agenda": agenda_results,
        "plans": plan_results,
        "errors": errors,
        "reply": (
            f"Actions « {doc_title} » : {len(actions)} listée(s)"
            + (f", {n_ag} agenda" if agenda_results else "")
            + (f", {n_pl} plan(s) HITL" if plan_results else "")
            + "."
        ),
    }


def _propose_structured_doc_plan(
    user_id: str,
    *,
    xml: str,
    doc_type: str | None,
    formats: str,
    title: str,
    schedule_actions: bool,
    propose_plans: bool,
) -> dict:
    """Crée un world_plan pending avec payload XML (pas de persistance fichier)."""
    from db import get_connection

    fmt = (formats or "md").strip() or "md"
    goal = f"Créer document structuré « {title} » ({fmt})"
    steps = [
        {
            "kind": "create_structured_document",
            "label": f"Persister « {title} » ({fmt})",
            "action": {
                "type": "create_structured_document",
                "xml": xml,
                "doc_type": doc_type,
                "formats": fmt,
                "title": title,
                "schedule_actions": bool(schedule_actions),
                "propose_plans": bool(propose_plans),
            },
        }
    ]
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, steps, source)
            VALUES (%s, %s, 'organisation', %s::jsonb, 'structured_docs')
            RETURNING id::text AS id, created_at
            """,
            (user_id, goal[:500], json.dumps(steps, ensure_ascii=False)),
        ).fetchone()
        conn.commit()
        plan_id = str(row["id"] if isinstance(row, dict) else row[0])
        created = row["created_at"] if isinstance(row, dict) else row[1]
        if hasattr(created, "isoformat"):
            created = created.isoformat()
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": f"plan HITL : {exc}", "hitl_pending": False}
    finally:
        conn.close()

    preview_md = ""
    try:
        preview_md = render_markdown(ET.fromstring(xml))[:4000]
    except Exception:
        preview_md = f"# {title}\n\n(aperçu indisponible)\n"
    fence_payload = {
        "plan_id": plan_id,
        "title": title,
        "formats": fmt,
        "doc_type": doc_type,
        "preview_md": preview_md,
    }
    reply = (
        f"{HITL_STRUCTURED_REPLY}\n\n"
        f"```hitl-doc\n{json.dumps(fence_payload, ensure_ascii=False)}\n```"
    )

    return {
        "ok": True,
        "hitl_pending": True,
        "plan_id": plan_id,
        "type": doc_type,
        "title": title,
        "saved": [],
        "xml_source": {
            "format": "xml-source",
            "filename": f"{_slug(title)}.source.xml",
            "xml": xml,
        },
        "actions": [],
        "agenda": [],
        "plans": [
            {
                "ok": True,
                "plan": {
                    "ok": True,
                    "data": {
                        "id": plan_id,
                        "statut": "pending",
                        "created_at": created,
                        "source": "structured_docs",
                    },
                },
            }
        ],
        "errors": [],
        "reply": reply,
        "data": {"id": plan_id, "statut": "pending", "goal": goal},
    }


def approve_structured_document(
    user_id: str,
    plan_id: str | None = None,
    **_extra,
) -> dict:
    """HITL approve : accepte le world_plan → exécute create_structured_document."""
    del _extra
    pid = (plan_id or "").strip()
    if not pid:
        return {"ok": False, "error": "plan_id requis"}
    from world.plan import decide_plan

    return decide_plan(user_id, pid, accept=True)


def create_structured_document(
    user_id: str,
    xml: str | None = None,
    doc_type: str | None = None,
    formats: str | None = "md",
    title: str | None = None,
    schedule_actions: bool | str | None = False,
    propose_plans: bool | str | None = False,
    content: str | None = None,
    hitl_execute: bool | str | None = False,
) -> dict:
    """Valide le XML, rend md/html/pptx/docx/pdf, sauvegarde via memory.documents.

    formats: \"md\", \"html\", \"pptx\", \"docx\", \"pdf\", ou CSV
    (ex. \"md,html,docx\").
    schedule_actions: crée des événements agenda pour chaque <action due=\"…\">.
    propose_plans: crée des world_plans HITL (un par action).
    content: brief NL si xml absent → build_xml_from_brief.
    hitl_execute: bypass HITL_STRUCTURED_DOCS (appel depuis accept plan).
    Si HITL_STRUCTURED_DOCS=1 et pas hitl_execute : crée un plan pending, sans save.
    """
    raw = (xml or "").strip()
    if not raw:
        brief = (content or "").strip()
        if not brief:
            return {"ok": False, "error": "xml ou content requis"}
        raw = build_xml_from_brief(brief, doc_type=doc_type)

    check = validate_document_xml(raw, doc_type=doc_type)
    if not check.get("ok"):
        return check

    root = ET.fromstring(raw)
    doc_title = (title or check["title"]).strip()
    fmt_str = (formats or "md").strip() or "md"
    want = {
        p.strip().lower()
        for p in fmt_str.split(",")
        if p.strip()
    }
    if not want:
        want = {"md"}
        fmt_str = "md"
    if "markdown" in want:
        want.discard("markdown")
        want.add("md")
    if "powerpoint" in want:
        want.discard("powerpoint")
        want.add("pptx")
    if "word" in want:
        want.discard("word")
        want.add("docx")

    do_schedule = _as_bool(schedule_actions)
    do_plans = _as_bool(propose_plans)

    # Gate HITL : proposer un plan, ne pas persister tant que non accepté.
    if HITL_STRUCTURED_DOCS and not _as_bool(hitl_execute):
        return _propose_structured_doc_plan(
            user_id,
            xml=raw,
            doc_type=check.get("type") or doc_type,
            formats=fmt_str,
            title=doc_title,
            schedule_actions=do_schedule,
            propose_plans=do_plans,
        )

    saved = []
    errors = []
    for fmt in sorted(want):
        data: bytes
        if fmt == "md":
            data = render_markdown(root).encode("utf-8")
            filename = f"{_slug(doc_title)}.md"
            mime = "text/markdown; charset=utf-8"
        elif fmt == "html":
            data = render_html(root).encode("utf-8")
            filename = f"{_slug(doc_title)}.html"
            mime = "text/html; charset=utf-8"
        elif fmt == "xml":
            data = raw.encode("utf-8")
            filename = f"{_slug(doc_title)}.xml"
            mime = "application/xml; charset=utf-8"
        elif fmt == "pptx":
            try:
                from documents.pptx_export import PPTX_MIME, render_pptx

                data = render_pptx(root)
                filename = f"{_slug(doc_title)}.pptx"
                mime = PPTX_MIME
            except ImportError as exc:
                errors.append(str(exc))
                continue
            except Exception as exc:
                errors.append(f"pptx : {exc}")
                continue
        elif fmt == "docx":
            try:
                from documents.docx_export import DOCX_MIME, render_docx

                data = render_docx(root)
                filename = f"{_slug(doc_title)}.docx"
                mime = DOCX_MIME
            except ImportError as exc:
                errors.append(str(exc))
                continue
            except Exception as exc:
                errors.append(f"docx : {exc}")
                continue
        elif fmt == "pdf":
            try:
                from documents.pdf_export import PDF_MIME, render_pdf

                data = render_pdf(root)
                filename = f"{_slug(doc_title)}.pdf"
                mime = PDF_MIME
            except ImportError as exc:
                errors.append(str(exc))
                continue
            except Exception as exc:
                errors.append(f"pdf : {exc}")
                continue
        else:
            errors.append(f"format ignoré : {fmt}")
            continue

        out = save_document(
            user_id=user_id,
            filename=filename,
            data=data,
            mime_type=mime,
            title=doc_title if fmt == "md" else f"{doc_title} ({fmt})",
        )
        if out.get("ok"):
            data = out.get("data") or {}
            saved.append(
                {
                    "format": fmt,
                    "document_id": str(data.get("id") or out.get("id") or ""),
                    "filename": data.get("filename") or filename,
                }
            )
        else:
            errors.append(out.get("error") or f"échec save {fmt}")

    # Source XML renvoyée dans la réponse (pas un 2e doc listé — l'UI ouvre le .md/.html)
    xml_source_payload = {
        "format": "xml-source",
        "filename": f"{_slug(doc_title)}.source.xml",
        "xml": raw,
    }

    actions = extract_actions(root)
    agenda_results: list[dict] = []
    plan_results: list[dict] = []

    if do_schedule and actions:
        try:
            agenda_results = _schedule_actions_agenda(user_id, actions, doc_title)
            fails = [a for a in agenda_results if not a.get("ok") and not a.get("skipped")]
            if fails:
                errors.append(f"agenda : {len(fails)} échec(s)")
        except Exception as exc:
            errors.append(f"agenda : {exc}")

    if do_plans and actions:
        try:
            plan_results = _propose_action_plans(user_id, actions, doc_title)
            fails = [a for a in plan_results if not a.get("ok")]
            if fails:
                errors.append(f"plans HITL : {len(fails)} échec(s)")
        except Exception as exc:
            errors.append(f"plans HITL : {exc}")

    ok = bool(saved) and not errors
    bits = []
    if saved:
        bits.append(f"{len(saved)} fichier(s)")
    if actions:
        bits.append(f"{len(actions)} action(s)")
    if agenda_results:
        n_ok = sum(1 for a in agenda_results if a.get("ok"))
        bits.append(f"{n_ok} événement(s) agenda")
    if plan_results:
        n_ok = sum(1 for a in plan_results if a.get("ok"))
        bits.append(f"{n_ok} plan(s) HITL")

    return {
        "ok": ok or bool(saved),
        "type": check["type"],
        "title": doc_title,
        "saved": saved,
        "xml_source": xml_source_payload,
        "actions": actions,
        "agenda": agenda_results,
        "plans": plan_results,
        "errors": errors,
        "reply": (
            f"Document structuré « {doc_title} » ({check['type']}) — "
            + ", ".join(bits)
            + "."
            if bits
            else "Aucun fichier enregistré."
        ),
    }
