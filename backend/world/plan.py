"""Phase 15 — planification HITL dynamique (LLM, sans templates pré-faits).

But libre → steps générés (allowlist outils) → `pending`.
Aucun outil n'est exécuté tant que le plan n'est pas accepté.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from db import get_connection
from world.simulate import parse_hypothesis

ACTIVE = os.getenv("WORLD_PLAN_ACTIVE", "1") not in ("", "0", "false", "False")
MAX_STEPS = int(os.getenv("WORLD_PLAN_MAX_STEPS", "12"))

_GOAL_PREFIX = re.compile(
    r"(?i)^\s*(?:pr[eé]pare(?:r)?\s+(?:un\s+)?plan(?:\s+pour)?|"
    r"planifie(?:r)?|comment\s+(?:faire|puis[- ]je)|"
    r"objectif\s*[: ]|but\s*[: ])\s*(.+)$"
)
# Demande multi-étapes libre (fichier / URLs / relations / recherche) sans « planifie »
_FREEFORM_PLAN_RE = re.compile(
    r"(?i)"
    r"(?:"
    r"(?:[àa]\s+partir\s+(?:du|de\s+(?:ce|cet|cette)\s+)?(?:fichier|document|joint|extrait))"
    r".{0,160}(?:relation|recherche|site|url|adresse|visite|enrich)"
    r")"
    r"|(?:"
    r"(?:r[eé]cup[eè]re|extrais?|extrait|visite|lis|lire|cherche|enrichis?)"
    r".{0,100}(?:adresse|url|site|lien|page)"
    r".{0,80}(?:et|puis|ensuite|,)"
    r".{0,80}(?:relation|enrich|cr[eé]e)"
    r")"
    r"|(?:"
    r"(?:fichier|document|joint).{0,80}(?:url|adresse\s+web|site).{0,80}"
    r"(?:relation|recherche|visite)"
    r")"
)

# Locutions figées : ne pas en tirer un « sujet » (ex. « partir » via « à partir de »)
_FROZEN_PHRASES_RE = re.compile(
    r"(?i)\b(?:"
    r"[àa]\s+partir\s+de|"
    r"au\s+lieu\s+de|"
    r"en\s+fonction\s+de|"
    r"[àa]\s+propos\s+de"
    r")\b"
)
_DOC_SUBJECT_RE = re.compile(
    r"(?i)(?:document|doc)\s*[«\"'](?P<title>.+?)[»\"']"
    r"|\bfichier\s+[«\"']?(?P<file>[\w.\- ]+\.(?:xlsx|xlsm|csv|tsv|ods|txt|md|py|json))[»\"']?"
    r"|\[joint:\s*(?P<joint>[^|\]]+)"
)
_SUJET_STOP = frozenset(
    {
        "code",
        "apprendre",
        "explorer",
        "errance",
        "pour",
        "une",
        "des",
        "les",
        "plan",
        "faire",
        "dans",
        "ce",
        "cette",
        "cet",
        "avec",
        "sans",
        "sous",
        "sur",
        "par",
        "que",
        "qui",
        "dont",
        "fichier",
        "document",
        "joint",
        "partir",  # résidu éventuel de « à partir »
        "lieu",
        "fonction",
        "propos",
    }
)


def extract_sujet_from_goal(goal: str) -> str:
    """Sujet d'errance : document joint prioritaire, locutions figées ignorées."""
    g = (goal or "").strip()
    if not g:
        return "structures"

    m_doc = _DOC_SUBJECT_RE.search(g)
    if m_doc:
        raw = (
            m_doc.group("title")
            or m_doc.group("file")
            or m_doc.group("joint")
            or ""
        ).strip()
        # « name.xlsx | id=… » → name
        raw = raw.split("|", 1)[0].strip()
        stem = re.sub(r"\.[A-Za-z0-9]+$", "", raw).strip()
        if stem:
            return stem[:80]

    cleaned = _FROZEN_PHRASES_RE.sub(" ", g)
    tokens = [
        t
        for t in re.split(r"[^\w]+", cleaned.casefold())
        if len(t) > 2 and t not in _SUJET_STOP
    ]
    return tokens[0] if tokens else "structures"


def is_plan_utterance(message: str) -> bool:
    msg = (message or "").strip()
    if not msg:
        return False
    if _GOAL_PREFIX.match(msg):
        return True
    return bool(_FREEFORM_PLAN_RE.search(msg))


def extract_goal(message: str) -> str:
    m = _GOAL_PREFIX.match((message or "").strip())
    if m:
        return m.group(1).strip().rstrip(".!?")
    return (message or "").strip()


def detect_scenario(goal: str) -> str:
    """Label métier soft pour la colonne DB — ne construit plus de steps.

    Les plans dynamiques restent ``organisation`` (contrainte CHECK) ;
    la provenance est dans ``source`` (``llm_plan:v1`` / ``fast_plan:v1``).
    """
    del goal
    return "organisation"


def build_steps(
    user_id: str,
    goal: str,
    scenario: str | None = None,
    doc_hints: dict | None = None,
    *,
    llm_call=None,
) -> tuple[list[dict], dict | None]:
    """Unique source : génération LLM (pas de templates scénario)."""
    del scenario  # label métier uniquement côté propose_plan
    from world.plan_generate import generate_plan_steps

    gen = generate_plan_steps(
        user_id, goal, doc_hints=doc_hints, llm_call=llm_call
    )
    if not gen.get("ok"):
        return [], {"error": gen.get("error"), "source": gen.get("source")}
    sim_out: dict = {
        "source": gen.get("source"),
        "doc_hints": gen.get("doc_hints") or {},
    }
    if gen.get("plan_intent"):
        sim_out["plan_intent"] = gen["plan_intent"]
    return list(gen.get("steps") or []), sim_out


def _queue_plan_action(
    user_id: str,
    goal: str,
    scenario: str,
    monde: Any | None,
) -> dict | None:
    """Met une Action en file si le but s'y prête et que les préconditions tiennent."""
    from world.plan_actions import action_for_goal

    action = action_for_goal(goal, scenario)
    if action is None:
        return None
    if monde is None:
        try:
            from world.monde import assemble_live

            monde = assemble_live(user_id)
        except Exception:
            from world.monde import assemble

            monde = assemble()
    try:
        from world.monde_hitl import submit_action

        queued = submit_action(user_id, action, monde)
    except Exception:
        return None
    if not queued.get("queued"):
        return None
    return queued.get("proposal")


def propose_plan(
    user_id: str,
    goal: str,
    monde: Any | None = None,
    doc_hints: dict | None = None,
    *,
    llm_call: Any | None = None,
) -> dict[str, Any]:
    if not ACTIVE:
        return {"ok": False, "error": "WORLD_PLAN_ACTIVE=0"}
    goal = (goal or "").strip()
    if len(goal) < 3:
        return {"ok": False, "error": "objectif trop court"}
    from world.plan_feasibility import assess_feasibility

    feas = assess_feasibility(goal, user_id=user_id)
    if not feas.get("feasible", True):
        try:
            from core.lexicon_hitl import note_infeasible_from_propose

            note_infeasible_from_propose(user_id, goal, feas)
        except Exception:
            pass
        return {
            "ok": False,
            "infeasible": True,
            "error": feas.get("reason") or "objectif irréaliste",
            "alternative": feas.get("alternative") or "",
        }
    # Label DB (CHECK world_plans_scenario) — le vrai mode est dans source (llm_plan/fast_plan)
    scenario = "organisation"
    prior_hint_txt = ""
    try:
        from world.loop_learn import load_prior, prior_hint

        prior_hint_txt = prior_hint(load_prior(user_id, "plan", limit=8), max_items=3)
    except Exception:
        prior_hint_txt = ""
    try:
        from world.plan_learn import score_goal

        sw = score_goal(user_id, goal, scenario)
        if sw.get("reasons"):
            bits = "; ".join(sw["reasons"][:3])
            prior_hint_txt = (
                (prior_hint_txt + "\n" if prior_hint_txt else "")
                + f"Poids plan : {bits}"
            )
    except Exception:
        pass

    proposal = _queue_plan_action(user_id, goal, scenario, monde)
    priority_meta: dict[str, Any] | None = None
    try:
        from world.action_stats import planning_priority
        from world.plan_actions import action_for_goal

        queued_action = action_for_goal(goal, scenario)
        if queued_action is not None:
            priority_meta = planning_priority(user_id, queued_action.name)
    except Exception:
        priority_meta = None

    steps, sim = build_steps(
        user_id, goal, scenario, doc_hints=doc_hints, llm_call=llm_call
    )
    plan_source = (
        (sim or {}).get("source")
        if isinstance(sim, dict) and (sim or {}).get("source")
        else "llm_plan:v1"
    )
    if not steps:
        err = (sim or {}).get("error") if isinstance(sim, dict) else None
        return {
            "ok": False,
            "error": err
            or "impossible de générer un plan valide — reformule ta demande",
            "source": plan_source,
        }

    # Simulation DigitalState optionnelle (lente) — off par défaut
    if os.getenv("WORLD_PLAN_SIMULATE", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        try:
            from world.simulate import simulate_digital

            dig = simulate_digital(user_id, text=goal, run_event_rules=True)
            if dig.get("ok"):
                sim = {
                    **(sim or {}),
                    "digital": {
                        "ok": True,
                        "overrides": dig.get("overrides"),
                        "delta": dig.get("delta") or dig.get("deltas"),
                        "vector": dig.get("vector"),
                        "persisted": False,
                    },
                }
                if steps and (
                    dig.get("overrides") or dig.get("delta") or dig.get("deltas")
                ):
                    first = dict(steps[0])
                    first["simulation_hint"] = "impact DigitalState joint (lecture)"
                    steps = [first, *steps[1:]]
            elif dig.get("error") and not sim:
                sim = {
                    "digital": {
                        "ok": False,
                        "error": dig.get("error"),
                        "persisted": False,
                    }
                }
        except Exception as exc:
            if not sim:
                sim = {
                    "digital": {"ok": False, "error": str(exc), "persisted": False}
                }
    if prior_hint_txt and steps:
        first = dict(steps[0])
        label = first.get("label") or first.get("kind") or ""
        first["prior_hint"] = prior_hint_txt
        if "prior :" not in label.casefold():
            first["label"] = f"{label} (prior : leçons du domaine)"
        steps = [first, *steps[1:]]

    plan_id = None
    created = None
    plan_error = None
    conn = None
    try:
        conn = get_connection()
        row = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, steps, simulation, source)
            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s)
            RETURNING id, created_at
            """,
            (
                user_id,
                goal,
                scenario,
                json.dumps(steps, ensure_ascii=False),
                json.dumps(sim, ensure_ascii=False, default=str) if sim else None,
                plan_source,
            ),
        ).fetchone()
        conn.commit()
        plan_id = str(row["id"])
        created = row["created_at"]
        if hasattr(created, "isoformat"):
            created = created.isoformat()
    except Exception as e:
        plan_error = str(e)
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    if plan_id is None and proposal:
        data_via = {
            "id": proposal["id"],
            "user_id": user_id,
            "goal": goal,
            "scenario": scenario,
            "steps": steps,
            "simulation": sim,
            "statut": "pending",
            "created_at": proposal.get("created_at"),
            "source": plan_source,
        }
        if priority_meta is not None:
            data_via["planning_priority"] = priority_meta
        return {
            "ok": True,
            "via": "action",
            "proposal": proposal,
            "plan_error": plan_error,
            "data": data_via,
        }
    if plan_id is None:
        return {"ok": False, "error": plan_error or "plan non enregistré"}

    data = {
        "id": plan_id,
        "user_id": user_id,
        "goal": goal,
        "scenario": scenario,
        "steps": steps,
        "simulation": sim,
        "statut": "pending",
        "created_at": created,
        "source": plan_source,
    }
    if prior_hint_txt:
        data["prior_hint"] = prior_hint_txt
    if priority_meta is not None:
        data["planning_priority"] = priority_meta
        if priority_meta.get("has_data") and priority_meta.get("reasons"):
            bits = "; ".join(priority_meta["reasons"][:2])
            data["prior_hint"] = (
                (data.get("prior_hint") + "\n" if data.get("prior_hint") else "")
                + f"Priorité action : {bits}"
            )
    # Gate : auto-accept sauf destructif / doute (E[U])
    try:
        from world.plan_gate import evaluate_plan_gate

        gate = evaluate_plan_gate(
            user_id,
            steps,
            goal=goal,
            priority_meta=priority_meta,
        )
    except Exception as exc:
        gate = {
            "auto": False,
            "hitl": True,
            "reason": f"gate erreur : {exc}",
            "destructive": False,
            "doubt": True,
        }
    data["gate"] = gate
    if isinstance(sim, dict):
        sim = {**sim, "gate": gate}
        data["simulation"] = sim
        try:
            conn_g = get_connection()
            try:
                conn_g.execute(
                    """
                    UPDATE world_plans
                    SET simulation = %s::jsonb
                    WHERE id = %s AND user_id = %s
                    """,
                    (
                        json.dumps(sim, ensure_ascii=False, default=str),
                        plan_id,
                        user_id,
                    ),
                )
                conn_g.commit()
            finally:
                conn_g.close()
        except Exception:
            pass

    out: dict[str, Any] = {
        "ok": True,
        "via": "llm",
        "data": data,
    }
    if proposal:
        out["proposal"] = proposal
        out["via"] = "action"

    if gate.get("auto") and plan_id:
        try:
            decided = decide_plan(user_id, plan_id, True)
        except Exception as exc:
            decided = {"ok": False, "error": str(exc)}
        data["statut"] = (
            (decided.get("data") or {}).get("statut")
            if decided.get("ok")
            else "pending"
        )
        if decided.get("ok"):
            data["auto_executed"] = True
            data["execution"] = (
                decided.get("execution")
                or (decided.get("data") or {}).get("execution")
            )
            out["auto_executed"] = True
            out["execution"] = data.get("execution")
            out["decide"] = decided
        else:
            # Échec auto → reste pending HITL
            data["auto_executed"] = False
            data["auto_error"] = decided.get("error") or "auto-accept échoué"
            data["statut"] = "pending"
            data["gate"] = {
                **gate,
                "auto": False,
                "hitl": True,
                "reason": data["auto_error"],
            }
    return out


def list_plans(user_id: str, statut: str = "pending", limit: int = 20) -> dict:
    # active = pending + running (barre HITL / panneau)
    if statut not in (
        "pending",
        "running",
        "accepted",
        "rejected",
        "executed",
        "active",
    ):
        return {"ok": False, "error": "statut invalide"}
    conn = get_connection()
    try:
        if statut == "active":
            rows = conn.execute(
                """
                SELECT id, user_id, goal, scenario, steps, simulation, statut,
                       source, created_at, decided_at
                FROM world_plans
                WHERE user_id = %s AND statut IN ('pending', 'running')
                ORDER BY
                  CASE statut WHEN 'running' THEN 0 ELSE 1 END,
                  created_at DESC
                LIMIT %s
                """,
                (user_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, user_id, goal, scenario, steps, simulation, statut,
                       source, created_at, decided_at
                FROM world_plans
                WHERE user_id = %s AND statut = %s
                ORDER BY created_at DESC LIMIT %s
                """,
                (user_id, statut, limit),
            ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            r["id"] = str(r["id"])
            for k in ("steps", "simulation"):
                v = r.get(k)
                if isinstance(v, str):
                    try:
                        r[k] = json.loads(v)
                    except Exception:
                        pass
            for k in ("created_at", "decided_at"):
                if r.get(k) is not None and hasattr(r[k], "isoformat"):
                    r[k] = r[k].isoformat()
            data.append(r)
        return {"ok": True, "data": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def get_plan(user_id: str, plan_id: str) -> dict:
    """Détail d'un plan (pour rafraîchir le statut UI)."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, user_id, goal, scenario, steps, simulation, statut,
                   source, created_at, decided_at
            FROM world_plans
            WHERE user_id = %s AND id = %s::uuid
            """,
            (user_id, plan_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "plan introuvable"}
        r = dict(row)
        r["id"] = str(r["id"])
        for k in ("steps", "simulation"):
            v = r.get(k)
            if isinstance(v, str):
                try:
                    r[k] = json.loads(v)
                except Exception:
                    pass
        for k in ("created_at", "decided_at"):
            if r.get(k) is not None and hasattr(r[k], "isoformat"):
                r[k] = r[k].isoformat()
        return {"ok": True, "data": r}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _default_agenda_start(minutes_ahead: int = 60) -> str:
    from datetime import datetime, timedelta, timezone

    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(os.getenv("GOOGLE_TZ", "Europe/Paris"))
        now = datetime.now(tz)
    except Exception:
        now = datetime.now(timezone.utc)
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=minutes_ahead)
    if start.minute:
        start = start.replace(minute=0) + timedelta(hours=1)
    return start.isoformat()


_PLACEHOLDER_MEMORY = frozenset(
    {
        "résumé des produits des startups",
        "resume des produits des startups",
        "résumé du produit de [nom_startup] : [résumé]",
        "resume du produit de [nom_startup] : [resume]",
        "souvenir",
        "create_memory",
        "notes de recherche web",
        "synthèse de la recherche",
        "synthese de la recherche",
        "synthèse à compléter depuis la recherche",
        "synthese a completer depuis la recherche",
    }
)

_PLACEHOLDER_FILE_RE = re.compile(
    r"(?i)^\s*(?:synth[eè]se\s+[aà]\s+compl[eé]ter|notes?\s+de\s+recherche|"
    r"synth[eè]se\s+de\s+la\s+recherche|todo|tbd|placeholder)\b"
)

_NOISE_PRODUCT_RE = re.compile(
    r"(?i)^(?:"
    r"produit|product|"
    r"s[eé]rie\s*a\b|"
    r".*\b\d+\s*m\s*€|"
    r"r[eé]duisons?\b|"
    r"ensemble\b|"
    r"http|"
    r"www\b"
    r")"
)

# Args LLM non résolus : {startup}, {url_du_site}, [nom_startup], …
_UNRESOLVED_PLACEHOLDER_RE = re.compile(
    r"(?:"
    r"\{[a-zA-Z_][a-zA-Z0-9_]*\}"
    r"|\[nom_[^\]]+\]"
    r"|\{url[^}]*\}"
    r")"
)


def _has_unresolved_placeholder(value: Any) -> bool:
    """True si une string (ou nested) contient encore un placeholder LLM."""
    if isinstance(value, str):
        return bool(_UNRESOLVED_PLACEHOLDER_RE.search(value))
    if isinstance(value, dict):
        return any(_has_unresolved_placeholder(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_unresolved_placeholder(v) for v in value)
    return False


def _is_placeholder_memory(content: str) -> bool:
    c = (content or "").strip().casefold()
    if not c or len(c) < 24:
        return True
    if c in _PLACEHOLDER_MEMORY:
        return True
    if _PLACEHOLDER_FILE_RE.match(c):
        return True
    # template non remplacé
    if "[" in c and "]" in c and "nom_" in c:
        return True
    return False


def _synthesis_markdown_from_chain(
    chain_ctx: dict[str, Any],
    *,
    goal: str = "",
) -> str:
    """Construit un .md utilisable depuis pages lues / meta recherche."""
    pages_meta = list(chain_ctx.get("pages_meta") or [])
    page_texts = [t for t in (chain_ctx.get("page_texts") or []) if str(t).strip()]
    query = str(chain_ctx.get("query") or goal or "").strip()
    lines: list[str] = []
    title = query or "Synthèse recherche"
    lines.append(f"# {title[:120]}")
    lines.append("")
    if pages_meta:
        lines.append("## Sources")
        for row in pages_meta[:12]:
            if not isinstance(row, dict):
                continue
            t = str(row.get("title") or "").strip()
            u = str(row.get("url") or "").strip()
            if t or u:
                lines.append(f"- {t or u}" + (f" — {u}" if t and u else ""))
        lines.append("")
    if page_texts:
        lines.append("## Notes")
        lines.append("")
        body = "\n\n---\n\n".join(page_texts)[:8000]
        lines.append(body)
    elif pages_meta:
        lines.append("## Notes")
        lines.append("")
        for row in pages_meta[:8]:
            if not isinstance(row, dict):
                continue
            excerpt = str(row.get("text") or row.get("excerpt") or "").strip()
            if excerpt:
                lines.append(excerpt[:1200])
                lines.append("")
    text = "\n".join(lines).strip()
    return text if len(text) > 40 else ""


def _promote_workspace_file_to_docs(
    user_id: str,
    *,
    path: str,
    content: str,
    title: str | None = None,
    trusted: bool = False,
) -> dict[str, Any]:
    """Enregistre dans Documents (Docs / RAG) seulement si ``trusted``.

    Contenu web / synthèse pages → refus (empoisonnement persistant).
    Le fichier workspace peut exister ; Docs/RAG exigent une source fiable
    ou une validation explicite hors plan auto.
    """
    if not trusted:
        return {
            "ok": False,
            "skipped": True,
            "error": "contenu non fiable — pas de promotion Docs/RAG",
        }
    try:
        from memory.documents import save_document

        name = Path(path).name if path else "synthese.md"
        # Ne pas réutiliser un nom dérivé d'un message / URL
        safe = re.sub(r"[^a-zA-Z0-9._\-]+", "_", name).strip("._") or "synthese.md"
        if not safe.endswith(".md"):
            safe = f"{safe}.md"
        out = save_document(
            user_id,
            filename=safe[:120],
            data=(content or "").encode("utf-8"),
            mime_type="text/markdown",
            title=(title or Path(safe).stem)[:120],
        )
        return out if isinstance(out, dict) else {"ok": False, "error": "save_document"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _product_symbol_from_title(title: str) -> str:
    """Court symbole produit depuis un titre / blurb (pour pairs graphe)."""
    from core.relations_store import norm_symbol

    raw = (title or "").strip()
    if not raw or _NOISE_PRODUCT_RE.match(raw):
        return ""
    # Première proposition utile
    head = re.split(r"[.:;(]| — ", raw, maxsplit=1)[0].strip()
    if _NOISE_PRODUCT_RE.match(head):
        return ""
    words = [
        w
        for w in re.split(r"\W+", head)
        if len(w) >= 3
        and w.casefold()
        not in {
            "the",
            "and",
            "pour",
            "avec",
            "une",
            "des",
            "les",
            "http",
            "https",
            "www",
            "sept",
            "octobre",
            "novembre",
            "decembre",
            "décembre",
        }
    ]
    if not words or len(words) < 2:
        return ""
    sym = norm_symbol("_".join(words[:6]))[:80]
    if sym in {"produit", "product"} or _NOISE_PRODUCT_RE.match(sym.replace("_", " ")):
        return ""
    return sym


def _structured_product_memory(
    pages: list[dict[str, str]],
    url_to_startup: dict[str, str],
) -> str:
    """Résumé souvenir lisible startup → produit (agrège multi-pages / site)."""
    by_startup: dict[str, dict[str, str]] = {}
    for page in pages or []:
        url = str(page.get("url") or "").strip()
        title = str(page.get("title") or "").strip()
        excerpt = str(page.get("excerpt") or "").strip()
        startup = _startup_for_url(url, url_to_startup)
        if not startup and title:
            for cand in url_to_startup.values():
                if cand and cand.casefold() in title.casefold():
                    startup = cand
                    break
        if not startup:
            continue
        key = startup.casefold()
        slot = by_startup.setdefault(
            key, {"name": startup, "titles": [], "excerpts": []}
        )
        if title and title not in slot["titles"]:
            slot["titles"].append(title)
        if excerpt:
            slot["excerpts"].append(excerpt[:500])

    lines: list[str] = []
    for slot in by_startup.values():
        blurb = ""
        for candidate in slot["titles"] + [
            ex.split("\n", 1)[0] for ex in slot["excerpts"]
        ]:
            cand = (candidate or "").strip()
            if not cand or cand.lower().startswith("http"):
                continue
            if " — http" in cand:
                cand = cand.split(" — http", 1)[0].strip()
            if _NOISE_PRODUCT_RE.match(cand):
                continue
            if len(cand) >= 12:
                blurb = cand[:220]
                break
        if not blurb and slot["excerpts"]:
            # repli : 2 phrases du corps multi-pages
            joined = " ".join(slot["excerpts"])
            sentences = [
                s.strip()
                for s in re.split(r"(?<=[.!?])\s+", joined)
                if len(s.strip()) >= 40
            ]
            blurb = " ".join(sentences[:2])[:280]
        if not blurb:
            continue
        extra = ""
        if len(slot["excerpts"]) > 1:
            extra = f" ({len(slot['excerpts'])} pages lues)"
        lines.append(f"{slot['name']} : {blurb}{extra}")
    if not lines:
        return ""
    return "Produits des startups (sites lus) :\n" + "\n".join(lines)


def _startup_for_url(url: str, url_to_startup: dict[str, str]) -> str | None:
    if not url:
        return None
    if url in url_to_startup:
        return url_to_startup[url]
    # match par host
    host = ""
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").casefold()
    except Exception:
        host = ""
    if not host:
        return None
    for u, name in url_to_startup.items():
        try:
            from urllib.parse import urlparse

            h = (urlparse(u).hostname or "").casefold()
        except Exception:
            h = ""
        if h and (h == host or h.endswith("." + host) or host.endswith("." + h)):
            return name
    return None


def _anchor_product_summaries_to_graph(
    user_id: str,
    *,
    fact_id: str,
    pages: list[dict[str, str]],
    url_to_startup: dict[str, str],
) -> dict[str, Any]:
    """Écrit startup —a_pour_produit→ label + liens fait↔startup."""
    from core.relations_ops import add_pair
    from core.relations_store import add_instance
    from db import get_connection
    from memory.fact_graph_links import ensure_table, upsert_link

    written = 0
    linked = 0
    conn = get_connection()
    try:
        ensure_table(conn)
        for page in pages or []:
            url = str(page.get("url") or "").strip()
            title = str(page.get("title") or "").strip()
            startup = _startup_for_url(url, url_to_startup)
            if not startup:
                # repli : nom dans le titre
                for cand in url_to_startup.values():
                    if cand and cand.casefold() in title.casefold():
                        startup = cand
                        break
            if not startup:
                continue
            add_instance(user_id, startup, "startup")
            excerpt = str(page.get("excerpt") or "").strip()
            label = _product_symbol_from_title(title)
            if not label and excerpt:
                # 1re ligne utile hors URL
                for line in excerpt.splitlines():
                    line = line.strip()
                    if not line or line.lower().startswith("http"):
                        continue
                    if " — http" in line:
                        line = line.split(" — http", 1)[0].strip()
                    label = _product_symbol_from_title(line)
                    if label:
                        break
            if not label:
                continue
            add_pair(user_id, "a_pour_produit", startup, label)
            written += 1
            if fact_id:
                if upsert_link(
                    conn,
                    fact_id=fact_id,
                    user_id=user_id,
                    kind="instance",
                    gauche=startup,
                    droite="startup",
                    via="extract",
                ):
                    linked += 1
                if upsert_link(
                    conn,
                    fact_id=fact_id,
                    user_id=user_id,
                    kind="pair",
                    gauche=startup,
                    rel="a_pour_produit",
                    droite=label,
                    via="extract",
                ):
                    linked += 1
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": str(exc), "written": written, "linked": linked}
    finally:
        conn.close()
    return {"ok": True, "written": written, "linked": linked}


def _execute_accepted_steps(user_id: str, plan_id: str, steps: list) -> dict | None:
    """Exécute les actions connues du plan (agenda, triage, MCP, panels…)."""
    results: list[dict[str, Any]] = []
    hints: list[str] = []
    # Contexte chaîné entre steps (URLs web_search → read_page, etc.)
    chain_ctx: dict[str, Any] = {}
    # Prefill URLs depuis le graphe (startups connues) si le plan en parle
    try:
        blob = " ".join(
            str((s or {}).get("label") or "")
            + " "
            + str(((s or {}).get("action") or {}).get("name") or "")
            for s in (steps or [])
        ).casefold()
        if (
            "startup" in blob
            or "create_memory" in blob
            or "read_page" in blob
            or "read_site" in blob
        ):
            from core.relations_store import get_graph

            g = get_graph(user_id)
            startups = {
                str(el)
                for el, s in (g.get("instances") or set())
                if str(s).casefold() in {"startup", "startups"}
            }
            urls: list[str] = []
            for rel, left, right in g.get("pairs") or set():
                if left not in startups and str(left).casefold() not in {
                    x.casefold() for x in startups
                }:
                    # match normalisé
                    from core.relations_store import norm_symbol

                    if norm_symbol(left) not in {norm_symbol(x) for x in startups}:
                        continue
                if str(right).lower().startswith("http"):
                    urls.append(str(right))
            chain_ctx["startup_names"] = sorted(startups)
            if urls:
                # dédup en gardant l'ordre
                seen_u: set[str] = set()
                uniq: list[str] = []
                for u in urls:
                    if u in seen_u:
                        continue
                    seen_u.add(u)
                    uniq.append(u)
                chain_ctx["urls"] = uniq[:12]
                chain_ctx["graph_startup_urls"] = True
                # url → nom startup (pour ancrer produits au graphe)
                url_to_startup: dict[str, str] = {}
                for rel, left, right in g.get("pairs") or set():
                    if not str(right).lower().startswith("http"):
                        continue
                    if norm_symbol(left) not in {norm_symbol(x) for x in startups}:
                        continue
                    url_to_startup[str(right)] = str(left)
                chain_ctx["url_to_startup"] = url_to_startup
    except Exception:
        pass

    for step in steps or []:
        action = (step or {}).get("action") or {}
        atype = (action.get("type") or "").strip()
        if not atype or atype == "noop":
            continue

        if atype == "mail_triage_apply":
            from session.mail_triage import apply_triage_action

            return apply_triage_action(
                user_id,
                promo_ids=list(action.get("promo_ids") or []),
                utile_ids=list(action.get("utile_ids") or []),
                plan_id=str(action.get("plan_id") or plan_id),
            )

        if atype == "mail_triage_run":
            try:
                from session.mail_triage import run_triage

                out = run_triage(user_id)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {"type": atype, **(out if isinstance(out, dict) else {"ok": False})}
            )
            if isinstance(out, dict) and out.get("ok"):
                hints.append("Scan triage lancé — valide dans Suivi → Tri mail")
            continue

        if atype == "agenda_list":
            try:
                from tools.google_api import agenda_list

                out = agenda_list(user_id, days=int(action.get("days") or 7))
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {
                    "type": atype,
                    "ok": bool(out.get("ok")),
                    "error": out.get("error"),
                    "count": out.get("count") or len(out.get("data") or []),
                }
            )
            continue

        if atype == "agenda_create":
            title = str(action.get("title") or step.get("label") or "Bloc SINDIA")[:120]
            try:
                from tools.google_api import agenda_create

                start = str(action.get("start") or _default_agenda_start())
                out = agenda_create(
                    user_id,
                    title=title,
                    start=start,
                    minutes=int(action.get("minutes") or 45),
                )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {
                    "type": atype,
                    "ok": bool(out.get("ok")),
                    "error": out.get("error"),
                    "title": title,
                }
            )
            if out.get("ok"):
                hints.append(f"Créneau agenda créé : {title}")
            continue

        if atype == "mcp_prospect_list":
            try:
                from tools.mcp_client import mcp_call

                server = (os.getenv("TEXER_MCP_SERVER") or "texer").strip()
                out = mcp_call(
                    user_id,
                    server,
                    "opportunity_list",
                    {"limit": int(action.get("limit") or 15)},
                )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {"type": atype, "ok": bool(out.get("ok")), "error": out.get("error")}
            )
            continue

        if atype == "code_plan_write":
            try:
                from world.code_forge import write_code_plan

                out = write_code_plan(
                    user_id,
                    goal=str(action.get("goal") or step.get("label") or ""),
                    name=str(action.get("name") or ""),
                    purpose=str(action.get("purpose") or ""),
                )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append({"type": atype, **(out if isinstance(out, dict) else {"ok": False})})
            if out.get("ok"):
                hints.append(f"Plan écrit : {out.get('path')}")
            continue

        if atype == "scaffold_tool":
            try:
                from world.code_forge import scaffold_user_tool

                out = scaffold_user_tool(
                    user_id,
                    name=str(action.get("name") or ""),
                    purpose=str(action.get("purpose") or ""),
                    goal=str(action.get("goal") or ""),
                )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append({"type": atype, **(out if isinstance(out, dict) else {"ok": False})})
            if out.get("ok"):
                hints.append(f"Demande d'outil déposée : {out.get('tool')}")
            continue

        if atype == "codeur_suivi_list":
            try:
                from world.slack_codeur import list_codeur_suivi

                out = list_codeur_suivi(limit=20)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            n = int(out.get("count") or len(out.get("data") or []))
            results.append({"type": atype, "ok": bool(out.get("ok")), "count": n})
            hints.append(
                f"{n} pitch(s) Codeur en Suivi → Codeur"
                if n
                else "Aucun pitch Codeur en attente"
            )
            continue

        if atype == "relations_pending_count":
            try:
                from memory.relations_candidates import list_candidates

                out = list_candidates(user_id, statut="pending", limit=50)
                n = int(out.get("count") or len(out.get("data") or []))
                results.append({"type": atype, "ok": True, "count": n})
                hints.append(f"{n} relation_candidate(s) à valider")
            except Exception as exc:
                results.append({"type": atype, "ok": False, "error": str(exc)})
            continue

        if atype == "open_panel":
            panel = str(action.get("panel") or "")
            panel_hints = {
                "suivi_tri": "Ouvre Suivi → Tri mail",
                "suivi_codeur": "Ouvre Suivi → Codeur",
                "relation_validate": "Ouvre Relation → À valider",
                "suivi_relances": "Ouvre Suivi → Relances",
            }
            hints.append(panel_hints.get(panel, f"Ouvre le panneau {panel}"))
            results.append(
                {"type": atype, "ok": True, "panel": panel, "deferred": True}
            )
            continue

        if atype == "create_structured_document":
            try:
                from documents.structured import create_structured_document

                out = create_structured_document(
                    user_id=user_id,
                    xml=action.get("xml"),
                    doc_type=action.get("doc_type"),
                    formats=action.get("formats") or "md",
                    title=action.get("title"),
                    schedule_actions=action.get("schedule_actions"),
                    propose_plans=action.get("propose_plans"),
                    hitl_execute=True,
                )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            ok_doc = bool(out.get("ok"))
            results.append(
                {
                    "type": atype,
                    "ok": ok_doc,
                    "error": out.get("error"),
                    "saved": out.get("saved") or [],
                    "title": out.get("title"),
                    "reply": out.get("reply"),
                }
            )
            if ok_doc:
                n_saved = len(out.get("saved") or [])
                title = out.get("title") or action.get("title") or "document"
                hints.append(f"Document « {title} » persisté ({n_saved} fichier(s))")
            continue

        if atype == "mail_send":
            inv = str(action.get("invoice_number") or "").strip()
            try:
                if inv or action.get("pending_send_invoice"):
                    # Facture : rejouer send_invoice (PJ + registre + relance)
                    from tools.invoice_lifecycle import send_invoice

                    out = send_invoice(
                        user_id,
                        invoice_number=inv or None,
                        to=str(action.get("to") or ""),
                        subject=str(action.get("subject") or "") or None,
                        body=str(action.get("body") or "") or None,
                        hitl_bypass=True,
                    )
                else:
                    from tools.google_api import mail_send

                    out = mail_send(
                        user_id,
                        to=str(action.get("to") or ""),
                        subject=str(action.get("subject") or "(sans objet)"),
                        body=str(action.get("body") or ""),
                        hitl_bypass=True,
                    )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            ok_mail = bool(out.get("ok"))
            results.append(
                {
                    "type": atype,
                    "ok": ok_mail,
                    "error": out.get("error"),
                    "to": action.get("to") or out.get("to"),
                    "invoice_number": out.get("invoice_number") or inv or None,
                    "hitl_pending": out.get("hitl_pending"),
                }
            )
            if ok_mail and not out.get("hitl_pending"):
                num = out.get("invoice_number") or inv
                if num:
                    hints.append(f"Facture {num} envoyée à {out.get('to') or action.get('to')}")
                else:
                    hints.append(f"Mail envoyé à {action.get('to')}")
            continue

        if atype in {"draft_mail", "confirm_mail"}:
            hints.append("Rédige / confirme le mail dans le chat (pas d'envoi auto)")
            results.append({"type": atype, "ok": True, "deferred": True})
            continue

        if atype == "explore_sujets":
            try:
                from exploration.engine import set_sujets

                sujets = list(action.get("sujets") or [])
                out = (
                    set_sujets(sujets)
                    if sujets
                    else {"ok": False, "error": "pas de sujet"}
                )
                results.append(
                    {
                        "type": atype,
                        "ok": True,
                        "soft": True,
                        "detail": out if isinstance(out, dict) else {},
                    }
                )
            except Exception as exc:
                results.append(
                    {"type": atype, "ok": True, "soft": True, "error": str(exc)}
                )
            continue

        if atype == "tool":
            try:
                from world.workflow_graph import (
                    _execute_action,
                    _flatten_tool_args,
                )

                name = str(action.get("name") or "")
                flat_args = _flatten_tool_args(action.get("args") or {})

                def _real_http_urls(vals: list[str]) -> list[str]:
                    out_u: list[str] = []
                    for u in vals:
                        ul = u.lower()
                        if not ul.startswith("http"):
                            continue
                        if any(
                            bad in ul
                            for bad in (
                                "startup1.com",
                                "startup2.com",
                                "startup3.com",
                                "example.com",
                                "example.org",
                            )
                        ):
                            continue
                        out_u.append(u)
                    return out_u

                # web_search : ne jamais exécuter une query template {startup}
                if name == "web_search":
                    query = str(flat_args.get("query") or "").strip()
                    if chain_ctx.get("graph_startup_urls") and chain_ctx.get("urls"):
                        out = {
                            "ok": True,
                            "skipped": True,
                            "reason": "graph_urls",
                            "count": len(chain_ctx.get("urls") or []),
                            "data": [
                                {"url": u, "title": "", "snippet": "url graphe"}
                                for u in (chain_ctx.get("urls") or [])[:12]
                            ],
                        }
                        hints.append(
                            "web_search ignoré — URLs startups déjà dans le graphe"
                        )
                    elif _has_unresolved_placeholder(query) or not query:
                        names = [
                            str(n)
                            for n in (chain_ctx.get("startup_names") or [])
                            if str(n).strip()
                        ][:8]
                        found: list[str] = []
                        url_map = dict(chain_ctx.get("url_to_startup") or {})
                        if names:
                            for nm in names:
                                try:
                                    one = _execute_action(
                                        user_id,
                                        {
                                            "type": "tool",
                                            "name": "web_search",
                                            "args": {
                                                "query": f"{nm} site officiel",
                                                "max_results": 3,
                                            },
                                        },
                                        ctx=chain_ctx,
                                    )
                                except Exception:
                                    one = {"ok": False}
                                if not one.get("ok"):
                                    continue
                                for row in one.get("data") or []:
                                    if not isinstance(row, dict) or not row.get("url"):
                                        continue
                                    u = str(row["url"]).strip()
                                    if u not in found and _real_http_urls([u]):
                                        found.append(u)
                                        if nm and u not in url_map:
                                            url_map[u] = nm
                        if found:
                            chain_ctx["urls"] = found[:12]
                            chain_ctx["url_to_startup"] = url_map
                            out = {
                                "ok": True,
                                "expanded": True,
                                "count": len(found),
                                "data": [{"url": u} for u in found],
                            }
                            hints.append(
                                f"web_search élargi : {len(found)} URL(s) startups"
                            )
                        else:
                            out = {
                                "ok": False,
                                "skipped": True,
                                "error": "query web_search non résolue (placeholder)",
                            }
                    else:
                        out = _execute_action(
                            user_id,
                            {**action, "args": flat_args},
                            ctx=chain_ctx,
                        )
                        if out.get("ok"):
                            found = []
                            for row in out.get("data") or []:
                                if isinstance(row, dict) and row.get("url"):
                                    found.append(str(row["url"]))
                            if found and not chain_ctx.get("graph_startup_urls"):
                                chain_ctx["urls"] = found
                            elif found:
                                chain_ctx["search_urls"] = found
                            if flat_args.get("query"):
                                chain_ctx["query"] = flat_args["query"]

                # read_page / read_site : urls[] LLM / URLs graphe / web_search
                elif name in {"read_page", "read_site"}:
                    site_mode = name == "read_site"
                    # read_site = plus profond par domaine, moins de domaines/batch
                    page_limit = (
                        8
                        if site_mode and chain_ctx.get("graph_startup_urls")
                        else (12 if chain_ctx.get("graph_startup_urls") else 5)
                    )
                    if site_mode:
                        page_limit = min(page_limit, 8)
                    urls: list[str] = []
                    raw_urls = flat_args.get("urls")
                    if isinstance(raw_urls, list):
                        urls = _real_http_urls(
                            [str(u).strip() for u in raw_urls if str(u).strip()]
                        )
                    one = str(flat_args.get("url") or "").strip()
                    if one and not _has_unresolved_placeholder(one):
                        urls = _real_http_urls([one]) + [u for u in urls if u != one]
                    # Priorité : URLs graphe startups, puis chaîne, puis args
                    if not urls and chain_ctx.get("urls"):
                        urls = _real_http_urls(list(chain_ctx.get("urls") or []))[
                            :page_limit
                        ]
                    if not urls:
                        out = {
                            "ok": False,
                            "deferred": True,
                            "error": "aucune URL réelle à lire",
                        }
                    else:
                        pages = []
                        last: dict[str, Any] = {"ok": False}
                        tool_name = "read_site" if site_mode else "read_page"
                        for u in urls[:page_limit]:
                            args: dict[str, Any] = {"url": u}
                            if site_mode:
                                args["max_pages"] = int(
                                    flat_args.get("max_pages") or 6
                                )
                            last = _execute_action(
                                user_id,
                                {
                                    "type": "tool",
                                    "name": tool_name,
                                    "args": args,
                                },
                                ctx=chain_ctx,
                            )
                            if last.get("ok"):
                                pages.append(last)
                        out = {
                            "ok": any(p.get("ok") for p in pages)
                            or bool(last.get("ok")),
                            "url": (pages[0].get("url") if pages else urls[0]),
                            "pages": pages,
                            "count": len(pages),
                            "site": site_mode,
                            "error": None
                            if pages
                            else (last.get("error") or "lecture échouée"),
                        }
                        if pages:
                            bits: list[str] = []
                            pages_meta: list[dict[str, str]] = []
                            excerpt_cap = 900 if site_mode else 400
                            chunk_cap = 4500 if site_mode else 2000
                            for p in pages:
                                if not p.get("ok"):
                                    continue
                                data = p.get("data")
                                # read_site : plusieurs sous-pages dans data[]
                                sub_rows: list[dict[str, Any]] = []
                                if isinstance(data, list) and data:
                                    if site_mode or (
                                        len(data) > 1
                                        and any(
                                            isinstance(x, dict) and x.get("text")
                                            for x in data
                                        )
                                    ):
                                        sub_rows = [
                                            x for x in data if isinstance(x, dict)
                                        ]
                                    else:
                                        sub_rows = [data[0]]
                                elif isinstance(data, dict):
                                    sub_rows = [data]
                                else:
                                    sub_rows = [
                                        {
                                            "title": p.get("title"),
                                            "url": p.get("url"),
                                            "text": p.get("text") or p.get("content"),
                                        }
                                    ]
                                # texte fusionné site (si présent)
                                site_text = str(p.get("text") or "").strip()
                                if site_mode and site_text and len(sub_rows) <= 1:
                                    title = str(p.get("title") or "").strip()
                                    url = str(p.get("url") or "").strip()
                                    head = " — ".join(x for x in (title, url) if x)
                                    chunk = (
                                        f"{head}\n{site_text}".strip()
                                        if head
                                        else site_text
                                    )
                                    bits.append(chunk[:chunk_cap])
                                    pages_meta.append(
                                        {
                                            "title": title,
                                            "url": url,
                                            "excerpt": site_text[:excerpt_cap],
                                        }
                                    )
                                    continue
                                for row in sub_rows:
                                    title = str(
                                        row.get("title") or p.get("title") or ""
                                    ).strip()
                                    url = str(
                                        row.get("url") or p.get("url") or ""
                                    ).strip()
                                    body = str(
                                        row.get("text")
                                        or row.get("content")
                                        or ""
                                    )
                                    head = " — ".join(x for x in (title, url) if x)
                                    chunk = (
                                        f"{head}\n{body}".strip() if head else body
                                    )
                                    if chunk:
                                        bits.append(chunk[:chunk_cap])
                                        pages_meta.append(
                                            {
                                                "title": title,
                                                "url": url,
                                                "excerpt": body[:excerpt_cap],
                                            }
                                        )
                            if bits:
                                chain_ctx["page_texts"] = bits
                                chain_ctx["pages_meta"] = pages_meta
                else:
                    # create_memory : enrichir / refuser placeholders vides
                    if name == "create_memory":
                        content = str(flat_args.get("content") or "").strip()
                        pages_meta = list(chain_ctx.get("pages_meta") or [])
                        url_map = dict(chain_ctx.get("url_to_startup") or {})
                        structured = _structured_product_memory(pages_meta, url_map)
                        if structured and (
                            _is_placeholder_memory(content) or len(content) < 80
                        ):
                            flat_args = {**flat_args, "content": structured}
                            content = structured
                        elif _is_placeholder_memory(content):
                            page_bits = [
                                t
                                for t in (chain_ctx.get("page_texts") or [])
                                if t.strip()
                            ]
                            if page_bits:
                                flat_args = {
                                    **flat_args,
                                    "content": "Résumés produits (sites lus) :\n"
                                    + "\n---\n".join(page_bits)[:3500],
                                }
                                content = str(flat_args["content"])
                        if _is_placeholder_memory(content):
                            out = {
                                "ok": False,
                                "error": "souvenir vide / placeholder — pages non résumées",
                                "skipped": True,
                            }
                            results.append(
                                {
                                    "type": atype,
                                    "name": name,
                                    "ok": False,
                                    "deferred": False,
                                    "error": out["error"],
                                    "detail": {},
                                }
                            )
                            continue
                    # create_file : remplir depuis pages lues (workspace only ;
                    # Docs/RAG seulement si contenu de confiance, jamais web brut)
                    from_web = False
                    if name == "create_file":
                        # Chemin fixe sous notes/ — ignore un path dérivé du message
                        from world.plan_generate import _notes_path

                        flat_args = {
                            **flat_args,
                            "path": _notes_path(
                                str(chain_ctx.get("query") or plan_id or "synthese")
                            ),
                        }
                        content = str(flat_args.get("content") or "").strip()
                        if _is_placeholder_memory(content) or len(content) < 80:
                            synth = _synthesis_markdown_from_chain(
                                chain_ctx,
                                goal=str(
                                    chain_ctx.get("query")
                                    or ""
                                ),
                            )
                            if synth:
                                flat_args = {**flat_args, "content": synth}
                                content = synth
                                from_web = bool(
                                    chain_ctx.get("page_texts")
                                    or chain_ctx.get("pages_meta")
                                )
                        if _is_placeholder_memory(content) or len(content) < 40:
                            # Pas skipped : le plan doit échouer si le livrable manque
                            out = {
                                "ok": False,
                                "error": "fichier vide — aucune page lue à synthétiser",
                            }
                            results.append(
                                {
                                    "type": atype,
                                    "name": name,
                                    "ok": False,
                                    "deferred": False,
                                    "error": out["error"],
                                    "detail": {},
                                }
                            )
                            continue
                    # Arg critique encore placeholder → skip (sauf content géré plus haut)
                    if name not in {"create_memory", "create_file"} and _has_unresolved_placeholder(
                        {
                            k: flat_args.get(k)
                            for k in ("url", "query", "path", "filename")
                            if k in flat_args
                        }
                    ):
                        out = {
                            "ok": False,
                            "skipped": True,
                            "error": f"args non résolus pour `{name}`",
                        }
                    else:
                        out = _execute_action(
                            user_id,
                            {
                                **action,
                                "args": flat_args,
                            },
                            ctx=chain_ctx,
                        )
                    # Ancrer les résumés produits au graphe (pairs + liens fait)
                    # Contenu web → pas d'ancrage auto (empoisonnement graphe)
                    if (
                        name == "create_memory"
                        and out.get("ok")
                        and chain_ctx.get("page_texts")
                    ):
                        hints.append(
                            "Souvenir créé — ancrage graphe/RAG web non appliqué "
                            "(contenu non fiable, validation séparée)"
                        )
                    # create_file réussi → Docs/RAG seulement si trusted (pas web)
                    if name == "create_file" and out.get("ok"):
                        body = str(flat_args.get("content") or "")
                        path_written = str(
                            out.get("path") or flat_args.get("path") or "notes/synthese.md"
                        )
                        doc = _promote_workspace_file_to_docs(
                            user_id,
                            path=path_written,
                            content=body,
                            title="synthèse",
                            trusted=not from_web
                            and not bool(
                                chain_ctx.get("page_texts")
                                or chain_ctx.get("pages_meta")
                            ),
                        )
                        if doc.get("ok"):
                            out["document_id"] = (doc.get("data") or {}).get("id") or doc.get(
                                "id"
                            )
                            out["document_title"] = (doc.get("data") or {}).get(
                                "title"
                            ) or doc.get("title")
                            hints.append(
                                f"Document « {out.get('document_title') or Path(path_written).name} » "
                                f"dans Docs"
                                + (
                                    f" (fichier {path_written})"
                                    if path_written
                                    else ""
                                )
                            )
                        else:
                            hints.append(
                                f"Fichier workspace : {path_written}"
                                + (
                                    f" — {doc.get('error')}"
                                    if doc.get("error")
                                    else ""
                                )
                            )
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            ok_tool = bool(out.get("ok"))
            name = str(action.get("name") or "")
            results.append(
                {
                    "type": atype,
                    "name": name,
                    "ok": ok_tool,
                    "deferred": bool(out.get("deferred")),
                    "skipped": bool(out.get("skipped")),
                    "error": out.get("error"),
                    "detail": {
                        k: out.get(k)
                        for k in (
                            "count",
                            "stored",
                            "url",
                            "title",
                            "data",
                            "pages",
                            "reason",
                            "expanded",
                        )
                        if k in out
                    },
                }
            )
            if ok_tool and name == "fill_relations":
                hints.append("Candidats relations créés — Relation → À valider")
            elif ok_tool:
                hints.append(f"Outil `{name}` exécuté")
            elif out.get("deferred"):
                hints.append(f"`{name}` reporté : {out.get('error')}")
            continue

        if atype == "fill_doc_relations":
            try:
                from world.plan_generate import execute_fill_doc_relations

                out = execute_fill_doc_relations(user_id, action)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {
                    "type": atype,
                    "ok": bool(out.get("ok")),
                    "error": out.get("error"),
                    "mode": out.get("mode"),
                    "pairs": out.get("pairs"),
                    "document_id": out.get("document_id"),
                }
            )
            if out.get("hint"):
                hints.append(str(out["hint"]))
            continue

        if atype == "enrich_doc_urls":
            try:
                from world.plan_generate import execute_enrich_doc_urls

                out = execute_enrich_doc_urls(user_id, action)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            results.append(
                {
                    "type": atype,
                    "ok": bool(out.get("ok")),
                    "error": out.get("error"),
                    "urls": out.get("urls") or [],
                    "fills": out.get("fills") or [],
                    "document_id": out.get("document_id"),
                }
            )
            if out.get("hint"):
                hints.append(str(out["hint"]))
            continue

        results.append({"type": atype, "ok": True, "skipped": True})

    if not results:
        return None
    hard_fail = [
        r
        for r in results
        if r.get("ok") is False and not r.get("deferred") and not r.get("skipped")
    ]
    return {
        "ok": len(hard_fail) == 0,
        "actions": results,
        "hint": " · ".join(hints) if hints else None,
        "error": hard_fail[0].get("error") if hard_fail else None,
    }


def decide_plan(
    user_id: str,
    plan_id: str,
    accept: bool,
    reason: str | None = None,
) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, statut, steps, goal, scenario, source FROM world_plans
            WHERE user_id = %s AND id = %s
            """,
            (user_id, plan_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "plan introuvable"}
        steps = row["steps"]
        if isinstance(steps, str):
            steps = json.loads(steps)

        cur_statut = str(row["statut"] or "")
        # pending = 1er accept ; running/accepted = reprise (timeout ou exec échouée)
        if cur_statut not in ("pending", "running", "accepted"):
            return {"ok": False, "error": f"déjà tranché ({cur_statut})"}
        if cur_statut in ("running", "accepted") and not accept:
            return {
                "ok": False,
                "error": f"plan déjà {cur_statut} — relance via Accepter",
            }

        if not accept:
            conn.execute(
                """
                UPDATE world_plans
                SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (plan_id,),
            )
            conn.commit()
            if (row.get("source") or "") == "mail_triage":
                from session.mail_triage import reject_batch

                reject_batch(user_id, plan_id=plan_id)
            lexicon_hitl: dict | None = None
            try:
                from core.lexicon_hitl import (
                    is_irrealiste_reason,
                    on_plan_rejected_unrealistic,
                )

                if is_irrealiste_reason(reason):
                    lexicon_hitl = on_plan_rejected_unrealistic(
                        user_id,
                        plan_id,
                        str(row.get("goal") or ""),
                        reason=str(reason or "irréaliste"),
                    )
            except Exception:
                lexicon_hitl = None
            out = {
                "ok": True,
                "data": {
                    "id": plan_id,
                    "statut": "rejected",
                    "goal": row["goal"],
                    "scenario": row["scenario"],
                    "steps": steps,
                },
            }
            if lexicon_hitl is not None:
                out["lexicon_hitl"] = lexicon_hitl
            if reason:
                out["reason"] = reason
            return out

        # Accept : marquer running tout de suite (UI « en cours »), puis exécuter
        conn.execute(
            """
            UPDATE world_plans
            SET statut = 'running', decided_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (plan_id,),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    executed = _execute_accepted_steps(user_id, plan_id, steps)
    statut = "executed" if (executed and executed.get("ok")) else "accepted"
    if executed and executed.get("ok"):
        statut = "executed"
    elif executed and not executed.get("ok"):
        statut = "accepted"  # accepté mais action échouée
    elif executed is None:
        # Aucune action exécutable (noop / vide) → considérer comme exécuté
        statut = "executed"

    # Persister le statut final + résumé d'exécution (sinon reste « accepted » à jamais)
    try:
        conn2 = get_connection()
        try:
            conn2.execute(
                """
                UPDATE world_plans
                SET statut = %s,
                    simulation = COALESCE(simulation, '{}'::jsonb)
                      || %s::jsonb
                WHERE id = %s::uuid
                """,
                (
                    statut,
                    json.dumps(
                        {"execution": executed},
                        ensure_ascii=False,
                        default=str,
                    ),
                    plan_id,
                ),
            )
            conn2.commit()
        except Exception:
            conn2.rollback()
        finally:
            conn2.close()
    except Exception:
        pass

    # Boucle learn : synthèse du plan → mémoire → améliore le prochain propose
    try:
        from world.loop_learn import record_outcome

        scenario = row.get("scenario") or "plan"
        domain = (
            scenario
            if scenario in {"mail", "code", "prospection", "organisation", "plan"}
            else "plan"
        )
        ok_exec = bool(not executed or executed.get("ok"))
        record_outcome(
            user_id,
            domain,
            {
                "ok": ok_exec and accept,
                "scenario": scenario,
                "goal": row.get("goal"),
                "steps_done": len(steps or []),
                "kind": "plan_decide",
            },
            extra_tags=["plan", "hitl"],
        )
        from world.plan_learn import learn_from_decide

        learn_from_decide(
            user_id,
            ok=bool(ok_exec and accept),
            goal=str(row.get("goal") or ""),
            scenario=str(scenario or ""),
        )
    except Exception:
        pass
    # Graphe métier : candidates decide / organisation
    if accept:
        try:
            from world.graph_feed import feed_from_plan

            feed_from_plan(
                user_id,
                goal=row.get("goal"),
                scenario=row.get("scenario") or "plan",
                accept=True,
            )
        except Exception:
            pass

    # P2 — opérateurs d'état HITL dérivés des steps (file séparée, pas d'auto-apply)
    state_ops: dict | None = None
    if accept:
        try:
            from world.ops import propose_ops_for_plan

            state_ops = propose_ops_for_plan(
                user_id,
                {
                    "id": plan_id,
                    "steps": steps,
                    "goal": row.get("goal"),
                    "scenario": row.get("scenario"),
                },
            )
        except Exception as exc:
            state_ops = {"ok": False, "error": str(exc)}

    return {
        "ok": True if not executed or executed.get("ok") else False,
        "data": {
            "id": plan_id,
            "statut": statut,
            "goal": row["goal"],
            "scenario": row["scenario"],
            "steps": steps,
            "execution": executed,
            "state_ops": state_ops,
        },
        **(
            {"error": executed.get("error"), "hint": executed.get("hint")}
            if executed and not executed.get("ok")
            else (
                {"hint": executed.get("hint")}
                if executed and executed.get("hint")
                else {}
            )
        ),
    }


def format_plan_reply(result: dict) -> str:
    if not result.get("ok"):
        if result.get("infeasible"):
            reason = result.get("error") or "objectif irréaliste"
            alt = (result.get("alternative") or "").strip()
            if alt:
                return f"Je ne peux pas planifier ça : {reason}. {alt}"
            return f"Je ne peux pas planifier ça : {reason}."
        return f"Plan impossible : {result.get('error') or 'erreur'}."
    data = result.get("data") or result
    steps = data.get("steps") or []
    plan_id = str(data.get("id") or data.get("plan_id") or "")
    gate = data.get("gate") if isinstance(data.get("gate"), dict) else {}
    auto = bool(data.get("auto_executed") or result.get("auto_executed"))
    statut = str(data.get("statut") or ("executed" if auto else "pending"))
    payload = {
        "plan_id": plan_id,
        "goal": data.get("goal") or "",
        "scenario": data.get("scenario") or "organisation",
        "statut": statut,
        "steps": [
            {
                "kind": (s.get("kind") if isinstance(s, dict) else None) or "",
                "label": (s.get("label") if isinstance(s, dict) else str(s)) or "",
            }
            for s in steps
            if isinstance(s, (dict, str))
        ],
    }
    fence = json.dumps(payload, ensure_ascii=False)
    if auto and statut in {"executed", "running", "accepted"}:
        hint = ""
        exec_block = data.get("execution") or result.get("execution") or {}
        if isinstance(exec_block, dict) and exec_block.get("hint"):
            hint = f"\n{exec_block['hint']}"
        intro = f"Plan exécuté ({payload['scenario']}).{hint}"
    else:
        why = str(gate.get("reason") or "").strip()
        if gate.get("destructive"):
            intro = (
                f"Plan à valider — action sensible"
                f"{f' ({why})' if why else ''}."
            )
        elif gate.get("doubt"):
            intro = (
                f"Plan à valider — doute"
                f"{f' ({why})' if why else ''}."
            )
        else:
            intro = (
                f"Plan prêt ({payload['scenario']}) — "
                "valide-le ici ou dans la barre Plans."
            )
    return f"{intro}\n\n```hitl-plan\n{fence}\n```"


# Réexport utile aux tests
__all__ = [
    "ACTIVE",
    "build_steps",
    "decide_plan",
    "detect_scenario",
    "extract_goal",
    "extract_sujet_from_goal",
    "format_plan_reply",
    "is_plan_utterance",
    "list_plans",
    "get_plan",
    "parse_hypothesis",
    "propose_plan",
]
