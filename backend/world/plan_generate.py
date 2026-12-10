"""Génération LLM de plans world_plan — unique source de steps (pas de templates)."""

from __future__ import annotations

import json
import os
import re
from typing import Any

MAX_STEPS = int(os.getenv("WORLD_PLAN_MAX_STEPS", "12"))
MAX_URLS = int(os.getenv("WORLD_PLAN_MAX_URLS", "10"))

# Outils registry autorisés dans un step {type: tool, name, args}
ALLOWED_TOOLS = frozenset(
    {
        "read_document",
        "read_local_file",
        "web_search",
        "read_page",
        "read_site",
        "fill_relations",
        "agenda_list",
        "mail_list",
        "create_memory",
        "create_file",
    }
)

# Actions natives encore exécutées par _execute_accepted_steps
ALLOWED_NATIVE = frozenset(
    {
        "agenda_list",
        "agenda_create",
        "mail_triage_run",
        "mcp_prospect_list",
        "code_plan_write",
        "scaffold_tool",
        "codeur_suivi_list",
        "relations_pending_count",
        "open_panel",
        "create_structured_document",
        "mail_send",
        "draft_mail",
        "confirm_mail",
        "explore_sujets",
        "enrich_doc_urls",
        "fill_doc_relations",
        "tool",
        "noop",
    }
)

_JOINT_RE = re.compile(
    r"\[joint:\s*(?P<name>[^|\]]+?)(?:\s*\|\s*id=(?P<id>[^\]]+))?\]",
    re.I,
)
_ID_RE = re.compile(
    r"(?i)\bid\s*=\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)

SYSTEM_PROMPT = """Planificateur SINDIA. JSON seul, sans markdown :
{"steps":[{"kind":"...","label":"...","action":{...}}]}
Actions :
- {"type":"tool","name":"read_document|read_local_file|web_search|read_page|read_site|fill_relations|agenda_list|mail_list|create_memory|create_file","args":{}}
- {"type":"fill_doc_relations","document_id":"...","filename":"..."}  # champs du doc (emails…) → candidats graphe
- {"type":"enrich_doc_urls","document_id":"...","filename":"...","max_urls":10}  # fichier/joint → URLs → relations
- natives: agenda_list, agenda_create, mail_triage_run, mcp_prospect_list, code_plan_write, scaffold_tool, codeur_suivi_list, relations_pending_count, open_panel, explore_sujets, draft_mail, confirm_mail, noop
Règles: max STEPS_MAX steps; labels FR; emails/adresses mail du document → fill_doc_relations (pas enrich_doc_urls); 1 step enrich_doc_urls seulement si sites/urls web + relations; pas de mail_send sauf demande explicite.
Interdit: placeholders non résolus ({startup}, {url}, {url_du_site}, [nom_startup], etc.).
Args concrets seulement, ou args vides / intention courte — l'exécuteur complète depuis le graphe.
Startups déjà connues: préférer read_page + create_memory (URLs fournies à l'exécution);
web_search seulement si aucune URL graphe n'est attendue.
create_memory.content: phrase d'intention courte OK (ex. "résumés produits sites lus").
Livrables: PAS de PowerPoint/pptx/slides natifs. Pour « noter / powerpoint / présentation » →
  create_memory + create_file path notes/synthese.md (markdown). Jamais code_plan_write pour ça.
  Ne dérive jamais le chemin du texte utilisateur / page web.
code_plan_write / scaffold_tool : UNIQUEMENT si l'objectif est de forger un outil / plan de code.
"""

_CODE_GOAL_RE = re.compile(
    r"(?i)\b(?:plan\s+de\s+code|forge|scaffold|outil\s+python|creer\s+un\s+outil|"
    r"cr[eé]e[rs]?\s+(?:moi\s+)?(?:un\s+)?outil|code_plan)\b"
)
_SLIDES_RE = re.compile(
    r"(?i)\b(?:powerpoint|power\s*point|\.pptx|slides?|pr[eé]sentation)\b"
)
_NOTE_RE = re.compile(
    r"(?i)\b(?:note[rs]?|m[eé]morise|synth[eè]se|r[eé]sume|fichier\s+\.md|"
    r"dans\s+un\s+(?:fichier|doc|document|md))\b"
)


def _notes_path(goal: str = "") -> str:
    """Chemin fixe sous notes/ — pas de slug dérivé du message (injection / fuite)."""
    import hashlib

    digest = hashlib.sha256((goal or "synthese").encode("utf-8")).hexdigest()[:10]
    return f"notes/synthese_{digest}.md"


def repair_plan_steps(goal: str, steps: list[dict]) -> list[dict]:
    """Corrige les livrables impossibles (ex. PowerPoint → markdown + mémoire).

    Empêche ``code_plan_write`` d'être utilisé comme faux PowerPoint.
    """
    g = goal or ""
    if not steps:
        return steps
    wants_slides = bool(_SLIDES_RE.search(g) or _NOTE_RE.search(g))
    code_goal = bool(_CODE_GOAL_RE.search(g))
    out: list[dict] = []
    remapped = False
    for step in steps:
        if not isinstance(step, dict):
            continue
        action = step.get("action") if isinstance(step.get("action"), dict) else {}
        atype = str(action.get("type") or "").strip()
        if atype in {"code_plan_write", "scaffold_tool"} and (
            wants_slides or not code_goal
        ):
            remapped = True
            continue
        tool = str(action.get("name") or "").strip().casefold()
        if atype == "tool" and tool in {"powerpoint", "pptx", "make_pptx", "slides"}:
            remapped = True
            continue
        out.append(step)

    if remapped or (wants_slides and not any(
        (s.get("action") or {}).get("name") == "create_file"
        or (s.get("action") or {}).get("type") == "create_file"
        for s in out
        if isinstance(s, dict)
    )):
        # Ajouter mémoire + fichier md si demande de noter / slides
        if wants_slides or remapped:
            has_mem = any(
                (s.get("action") or {}).get("name") == "create_memory"
                for s in out
                if isinstance(s, dict)
            )
            if not has_mem:
                out.append(
                    {
                        "kind": "create_memory",
                        "label": "Mémoriser la synthèse",
                        "action": {
                            "type": "tool",
                            "name": "create_memory",
                            "args": {
                                "content": "synthèse de la recherche",
                                "tags": ["web", "notes"],
                            },
                        },
                    }
                )
            has_file = any(
                (s.get("action") or {}).get("name") == "create_file"
                for s in out
                if isinstance(s, dict)
            )
            if not has_file:
                out.append(
                    {
                        "kind": "create_file",
                        "label": "Écrire la synthèse en Markdown (pas de PowerPoint natif)",
                        "action": {
                            "type": "tool",
                            "name": "create_file",
                            "args": {
                                "path": _notes_path(g),
                                "content": "synthèse à compléter depuis la recherche",
                            },
                        },
                    }
                )
    return validate_steps(out)

def parse_doc_hints(goal: str, doc_hints: dict[str, Any] | None = None) -> dict[str, Any]:
    """Extrait document_id / filename depuis hints ou marqueurs [joint:]."""
    out: dict[str, Any] = {}
    if isinstance(doc_hints, dict):
        for k in ("document_id", "filename", "title", "query"):
            v = doc_hints.get(k)
            if v:
                out[k] = str(v).strip()
    g = goal or ""
    m = _JOINT_RE.search(g)
    if m:
        if m.group("id") and not out.get("document_id"):
            out["document_id"] = m.group("id").strip()
        name = (m.group("name") or "").strip()
        if name and not out.get("filename"):
            out["filename"] = name.split("|", 1)[0].strip()
    if not out.get("document_id"):
        m_id = _ID_RE.search(g)
        if m_id:
            out["document_id"] = m_id.group(1)
    return out


def _parse_json(text: str) -> Any:
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```.*$", "", t, flags=re.S).strip()
    start = t.find("{")
    if start < 0:
        raise json.JSONDecodeError("pas d'objet JSON", t, 0)
    data, _end = json.JSONDecoder().raw_decode(t[start:])
    return data


def _normalize_step(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    action = raw.get("action")
    if not isinstance(action, dict):
        return None
    atype = str(action.get("type") or "").strip()
    if not atype:
        return None

    if atype == "tool":
        name = str(action.get("name") or "").strip()
        if name not in ALLOWED_TOOLS:
            return None
        args = action.get("args") if isinstance(action.get("args"), dict) else {}
        # LLM produit parfois {"args": {"query": …}} — déplier
        for _ in range(4):
            if not isinstance(args.get("args"), dict):
                break
            inner = dict(args.pop("args") or {})
            args = {**inner, **args}
        return {
            "kind": str(raw.get("kind") or name)[:80],
            "label": str(raw.get("label") or name)[:240],
            "action": {"type": "tool", "name": name, "args": dict(args)},
        }

    if atype == "fill_doc_relations":
        return {
            "kind": str(raw.get("kind") or "fill_doc_relations")[:80],
            "label": str(
                raw.get("label") or "Extraire les champs du document vers le graphe"
            )[:240],
            "action": {
                "type": "fill_doc_relations",
                "document_id": str(action.get("document_id") or "").strip() or None,
                "filename": str(action.get("filename") or action.get("title") or "").strip()
                or None,
            },
        }

    if atype == "enrich_doc_urls":
        return {
            "kind": str(raw.get("kind") or "enrich_doc_urls")[:80],
            "label": str(raw.get("label") or "Enrichir depuis les URLs du document")[:240],
            "action": {
                "type": "enrich_doc_urls",
                "document_id": str(action.get("document_id") or "").strip() or None,
                "filename": str(action.get("filename") or action.get("title") or "").strip()
                or None,
                "max_urls": min(
                    MAX_URLS, max(1, int(action.get("max_urls") or MAX_URLS))
                ),
            },
        }

    if atype not in ALLOWED_NATIVE:
        # Autoriser shorthand tool: name at top level without type=tool
        name = atype
        if name in ALLOWED_TOOLS:
            args = {k: v for k, v in action.items() if k != "type"}
            return {
                "kind": str(raw.get("kind") or name)[:80],
                "label": str(raw.get("label") or name)[:240],
                "action": {"type": "tool", "name": name, "args": args},
            }
        return None

    cleaned = {k: v for k, v in action.items() if k != "type"}
    cleaned["type"] = atype
    return {
        "kind": str(raw.get("kind") or atype)[:80],
        "label": str(raw.get("label") or atype)[:240],
        "action": cleaned,
    }


def validate_steps(raw_steps: Any, *, doc_hints: dict[str, Any] | None = None) -> list[dict]:
    if not isinstance(raw_steps, list):
        return []
    hints = doc_hints or {}
    out: list[dict] = []
    for item in raw_steps:
        step = _normalize_step(item if isinstance(item, dict) else {})
        if not step:
            continue
        action = step["action"]
        if action.get("type") in {"enrich_doc_urls", "fill_doc_relations"}:
            if not action.get("document_id") and hints.get("document_id"):
                action["document_id"] = hints["document_id"]
            if not action.get("filename") and (
                hints.get("filename") or hints.get("title")
            ):
                action["filename"] = hints.get("filename") or hints.get("title")
        if action.get("type") == "tool" and action.get("name") == "read_document":
            args = action.setdefault("args", {})
            if not args.get("document_id") and hints.get("document_id"):
                args["document_id"] = hints["document_id"]
            if not args.get("title") and (hints.get("filename") or hints.get("title")):
                args["title"] = hints.get("filename") or hints.get("title")
        out.append(step)
        if len(out) >= MAX_STEPS:
            break
    return out


def try_fast_plan_steps(
    goal: str,
    hints: dict[str, Any] | None = None,
    *,
    user_id: str | None = None,
) -> list[dict] | None:
    """Plan immédiat via intents semi-dynamiques (pas d'appel LLM)."""
    from world.plan_intents import resolve_fast_plan

    _intent, steps = resolve_fast_plan(user_id, goal, hints)
    return steps or None


def _llm_once(user_id: str, goal: str, hints: dict[str, Any]) -> list[dict]:
    from input.models import client_for

    uid = (user_id or "").strip()
    if not uid:
        try:
            from auth.bind_user import peek_bound_user

            uid = (peek_bound_user() or "").strip()
        except Exception:
            uid = ""
    if not uid:
        raise ValueError("user_id requis pour plan LLM (évite fallback Ollama lent)")

    client, model = client_for("parse", user_id=uid)
    ctx_bits = [f"Objectif: {goal}"]
    if hints:
        ctx_bits.append(f"Document: {json.dumps(hints, ensure_ascii=False)}")
    ctx_bits.append(f"STEPS_MAX={MAX_STEPS}")
    prompt = SYSTEM_PROMPT.replace("STEPS_MAX", str(MAX_STEPS))
    max_tokens = int(os.getenv("WORLD_PLAN_MAX_TOKENS", "600") or "600")
    resp = client.chat.completions.create(
        model=model,
        temperature=0,
        max_tokens=max(128, max_tokens),
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": "\n".join(ctx_bits)[:4000]},
        ],
    )
    raw = (resp.choices[0].message.content or "").strip()
    data = _parse_json(raw)
    if not isinstance(data, dict):
        raise ValueError("réponse LLM non-objet")
    return validate_steps(data.get("steps"), doc_hints=hints)


def generate_plan_steps(
    user_id: str,
    goal: str,
    doc_hints: dict[str, Any] | None = None,
    *,
    llm_call: Any | None = None,
) -> dict[str, Any]:
    """Génère des steps. Fast-path heuristique, sinon LLM (retry optionnel)."""
    hints = parse_doc_hints(goal, doc_hints)
    if llm_call is None:
        fast = try_fast_plan_steps(goal, hints, user_id=user_id)
        if fast:
            intent = (fast[0] or {}).get("plan_intent")
            return {
                "ok": True,
                "steps": fast,
                "source": "fast_plan:v2",
                "plan_intent": intent,
                "doc_hints": hints,
            }

    retries = max(1, int(os.getenv("WORLD_PLAN_LLM_RETRIES", "1") or "1"))
    last_err = "génération échouée"
    for _attempt in range(retries):
        try:
            if llm_call is not None:
                raw = llm_call(user_id, goal, hints)
                steps = (
                    validate_steps(raw, doc_hints=hints)
                    if isinstance(raw, list)
                    else validate_steps((raw or {}).get("steps"), doc_hints=hints)
                )
            else:
                steps = _llm_once(user_id, goal, hints)
            if steps:
                steps = repair_plan_steps(goal, steps)
            if steps:
                return {
                    "ok": True,
                    "steps": steps,
                    "source": "llm_plan:v1",
                    "doc_hints": hints,
                }
            last_err = "aucune étape valide (outils hors allowlist ou JSON vide)"
        except Exception as exc:
            last_err = str(exc)
    return {"ok": False, "error": last_err, "steps": [], "source": "llm_plan:v1"}


def resolve_document_text(
    user_id: str,
    *,
    document_id: str | None = None,
    filename: str | None = None,
) -> dict[str, Any]:
    from memory.documents import read_document

    kwargs: dict[str, Any] = {}
    if document_id:
        kwargs["document_id"] = document_id
    elif filename:
        kwargs["title"] = filename
        kwargs["query"] = filename
    else:
        return {"ok": False, "error": "document_id ou filename requis"}
    return read_document(user_id=user_id, **kwargs)


def _prefer_site_roots(urls: list[str], limit: int) -> list[str]:
    """Une URL « racine » par hôte (évite legal/contact en premier)."""
    from urllib.parse import urlparse

    best: dict[str, tuple[int, str]] = {}
    for u in urls:
        try:
            p = urlparse(u)
            host = (p.netloc or "").lower()
            if not host:
                continue
            path = (p.path or "/").rstrip("/") or "/"
            # score : plus court = mieux ; pénalise pages secondaires
            score = len(path)
            low = path.casefold()
            for bad in (
                "contact",
                "legal",
                "career",
                "jobs",
                "privacy",
                "mentions",
                "cgv",
            ):
                if bad in low:
                    score += 50
            prev = best.get(host)
            if prev is None or score < prev[0]:
                best[host] = (score, u)
        except Exception:
            continue
    # garder l'ordre d'apparition des hôtes
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        host = (urlparse(u).netloc or "").lower()
        if host in best and host not in seen:
            out.append(best[host][1])
            seen.add(host)
        if len(out) >= limit:
            break
    return out[:limit]


def execute_fill_doc_relations(
    user_id: str,
    action: dict[str, Any],
) -> dict[str, Any]:
    """Lire le document et proposer des relations depuis son contenu (emails…)."""
    from tools.doc_email_pairs import extract_startup_email_pairs, pairs_as_extracted
    from tools.fill_relations import fill_relations, persist_extracted

    doc_id = str(action.get("document_id") or "").strip() or None
    filename = str(action.get("filename") or "").strip() or None
    doc = resolve_document_text(user_id, document_id=doc_id, filename=filename)
    if not doc.get("ok"):
        return {"ok": False, "error": doc.get("error") or "document introuvable"}

    data = doc.get("data") or {}
    text = str(data.get("text") or "")
    if not text.strip():
        return {"ok": False, "error": "document vide"}

    email_pairs = extract_startup_email_pairs(text)
    if email_pairs:
        stored = persist_extracted(
            user_id,
            pairs_as_extracted(email_pairs),
            source="doc:emails",
        )
        n = int(stored.get("ok_count") or 0)
        return {
            "ok": n > 0 or not stored.get("error"),
            "document_id": data.get("id"),
            "filename": data.get("filename"),
            "mode": "email_table",
            "pairs": len(email_pairs),
            "stored": stored,
            "hint": (
                f"{n} candidat(s) email → Relation → À valider"
                if n
                else "Aucun nouveau candidat email (déjà présents ?)"
            ),
            "error": stored.get("error"),
        }

    # Pas de colonne email claire → extraction LLM générale sur le texte
    fr = fill_relations(user_id=user_id, content=text[:12000])
    return {
        "ok": bool(fr.get("ok")),
        "document_id": data.get("id"),
        "filename": data.get("filename"),
        "mode": "fill_relations",
        "fill": fr,
        "hint": "Relations extraites du texte — Relation → À valider"
        if fr.get("ok")
        else None,
        "error": None if fr.get("ok") else (fr.get("error") or "extraction échouée"),
    }


def execute_enrich_doc_urls(
    user_id: str,
    action: dict[str, Any],
) -> dict[str, Any]:
    """Composite : lire doc → URLs → read_page + fill_relations (plafond)."""
    from exploration.web_wander import extract_urls_from_text
    from tools.fill_relations import fill_relations
    from tools.web_read import read_page

    doc_id = str(action.get("document_id") or "").strip() or None
    filename = str(action.get("filename") or "").strip() or None
    max_urls = min(MAX_URLS, max(1, int(action.get("max_urls") or MAX_URLS)))

    doc = resolve_document_text(user_id, document_id=doc_id, filename=filename)
    if not doc.get("ok"):
        return {"ok": False, "error": doc.get("error") or "document introuvable"}

    data = doc.get("data") or {}
    text = str(data.get("text") or "")
    urls = _prefer_site_roots(extract_urls_from_text(text), max_urls)
    if not urls:
        # fallback : tenter fill_relations sur le texte brut
        fr = fill_relations(user_id=user_id, content=text[:12000])
        return {
            "ok": bool(fr.get("ok")),
            "urls": [],
            "document_id": data.get("id"),
            "filename": data.get("filename"),
            "fill": fr,
            "error": None if fr.get("ok") else (fr.get("error") or "aucune URL"),
            "hint": "Aucune URL dans le document — relations extraites du texte seul"
            if fr.get("ok")
            else None,
        }

    pages: list[dict] = []
    fills: list[dict] = []
    for url in urls:
        pr = read_page(user_id=user_id, url=url)
        page_ok = bool(pr.get("ok"))
        page_text = ""
        if page_ok:
            row = (pr.get("data") or [{}])[0]
            page_text = str(row.get("text") or "")[:8000]
        pages.append(
            {
                "url": url,
                "ok": page_ok,
                "title": (pr.get("title") or "")[:120],
                "error": pr.get("error"),
            }
        )
        if page_text:
            fr = fill_relations(user_id=user_id, content=page_text)
            fills.append(
                {
                    "url": url,
                    "ok": bool(fr.get("ok")),
                    "stored": (fr.get("stored") or {}).get("count")
                    if isinstance(fr.get("stored"), dict)
                    else None,
                    "error": fr.get("error"),
                }
            )
        else:
            fills.append({"url": url, "ok": False, "error": "page vide"})

    n_ok = sum(1 for f in fills if f.get("ok"))
    return {
        "ok": n_ok > 0 or bool(pages),
        "document_id": data.get("id"),
        "filename": data.get("filename"),
        "urls": urls,
        "pages": pages,
        "fills": fills,
        "hint": (
            f"{n_ok}/{len(urls)} page(s) enrichie(s) → candidats relations "
            f"(Relation → À valider)"
        ),
    }
