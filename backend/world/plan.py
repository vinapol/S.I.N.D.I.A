"""Phase 15 — planification courte (1–2 pas) via simulateur + HITL.

But → scénario machine et/ou code → étapes auditées `pending`.
Aucun outil n'est exécuté tant que le plan n'est pas accepté.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from db import get_connection
from world.simulate import parse_hypothesis, simulate

ACTIVE = os.getenv("WORLD_PLAN_ACTIVE", "1") not in ("", "0", "false", "False")
MAX_STEPS = int(os.getenv("WORLD_PLAN_MAX_STEPS", "2"))

_GOAL_PREFIX = re.compile(
    r"(?i)^\s*(?:pr[eé]pare(?:r)?\s+(?:un\s+)?plan(?:\s+pour)?|"
    r"planifie(?:r)?|comment\s+(?:faire|puis[- ]je)|"
    r"objectif\s*[: ]|but\s*[: ])\s*(.+)$"
)

_ORG_RE = re.compile(
    r"(?i)\b(organis|priorit|agenda|semaine|journ[eé]e|planning|"
    r"r[eé]union|cr[eé]neau|bloquer?|calendrier)\b"
)
_MAIL_RE = re.compile(
    r"(?i)\b(?:mail|e-?mail|courriel|relance\s+mail|envoyer\s+(un\s+)?mail|"
    r"r[eé]dig\w*.{0,40}\b(?:mail|e-?mail|courriel))\b"
)
_PROSPECT_RE = re.compile(
    r"(?i)\b(prospect|lead|opportunité|opportunite|commercial|"
    r"pipeline\s+(?:commercial|sdr|vente)|"
    r"relance(?:r)?\s+(?:les\s+)?(?:clients?|leads?|prospects?))\b"
)
_CODE_RE = re.compile(
    r"(?i)\b(code|snippet|challenge|explorer?|errance|apprendre|"
    r"python|algorithme|fonction|react|fichier|"
    r"plan\s+de\s+code|outil|scaffold|tool)\b"
)
_MACHINE_RE = re.compile(
    r"(?i)\b(cpu|ram|disque|machine|serveur|anomalie\s+machine)\b"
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
    return bool(_GOAL_PREFIX.match((message or "").strip()))


def extract_goal(message: str) -> str:
    m = _GOAL_PREFIX.match((message or "").strip())
    if m:
        return m.group(1).strip().rstrip(".!?")
    return (message or "").strip()


def detect_scenario(goal: str) -> str:
    """Scénarios métier : organisation / mail / prospection / code.

    Le scénario machine n'est plus poussé (causal learn off) — si seul CPU
    match → organisation neutre.
    """
    g = goal or ""
    scores = {
        "organisation": bool(_ORG_RE.search(g)),
        "mail": bool(_MAIL_RE.search(g)),
        "prospection": bool(_PROSPECT_RE.search(g)),
        "code": bool(_CODE_RE.search(g)),
    }
    hits = [k for k, v in scores.items() if v]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        # priorité métier
        for pref in ("prospection", "mail", "organisation", "code"):
            if pref in hits:
                return pref
    if _MACHINE_RE.search(g):
        return "organisation"  # plus de plans CPU
    return "organisation"


def _metric_from_goal(goal: str) -> tuple[str, str]:
    """(métrique, libellé hyp simulation) selon le but."""
    if re.search(r"(?i)\bram\b|m[eé]moire", goal):
        return "ram_pct", "et si la ram depasse 90"
    if re.search(r"(?i)\bdisque|disk\b", goal):
        return "disk_pct", "et si le disque depasse 90"
    return "cpu_pct", "et si le cpu depasse 90"


def _current_metric(user_id: str, metrique: str) -> dict | None:
    """Dernière mesure connue (user puis sindia-system)."""
    from world.state import SYSTEM_USER

    conn = get_connection()
    try:
        for uid in (user_id, SYSTEM_USER):
            row = conn.execute(
                """
                SELECT metrique, valeur, unite, anomalie, mesure_at
                FROM mesures
                WHERE user_id = %s AND metrique = %s
                ORDER BY mesure_at DESC LIMIT 1
                """,
                (uid, metrique),
            ).fetchone()
            if row:
                return dict(row)
    except Exception:
        return None
    finally:
        conn.close()
    return None


def _pending_causal_for(user_id: str, metrique: str) -> dict | None:
    try:
        from causality.learn import list_candidates

        res = list_candidates(user_id, statut="pending", limit=20)
        for c in res.get("data") or []:
            if c.get("metrique_a") == metrique or c.get("metrique_b") == metrique:
                return c
    except Exception:
        pass
    return None


def _rules_for_metric(user_id: str, metrique: str) -> list[dict]:
    try:
        from causality.engine import list_regles

        res = list_regles(user_id)
        return [
            r
            for r in (res.get("data") or [])
            if r.get("active") and r.get("metrique") == metrique
        ]
    except Exception:
        return []


def _rule_stats(user_id: str, rule_id: str) -> dict | None:
    if not rule_id:
        return None
    try:
        from causality.engine import stats_regles

        for s in stats_regles(user_id) or []:
            if str(s.get("rule_id")) == str(rule_id):
                return s
    except Exception:
        pass
    return None


def _machine_fallback_steps(
    user_id: str, goal: str, metrique: str, sim: dict | None
) -> list[dict]:
    """Pas concrets quand aucune règle utile ne se déclenche."""
    from causality.engine import PREDICTION_MIN_CONFIANCE

    cur = _current_metric(user_id, metrique)
    if cur is None:
        base = ((sim or {}).get("hypothesis") or {}).get("baseline")
        if base:
            cur = base
    cand = _pending_causal_for(user_id, metrique)
    rules = _rules_for_metric(user_id, metrique)
    ignored = [
        e
        for e in ((sim or {}).get("timeline") or [])
        if e.get("kind") == "ignoree"
    ]
    steps: list[dict] = []

    if cur is not None:
        unite = cur.get("unite") or "%"
        flag = " ⚠ anomalie" if cur.get("anomalie") else " — stable"
        steps.append(
            {
                "kind": "observe",
                "label": (
                    f"Constater l'état : {metrique} = {cur.get('valeur')}"
                    f"{unite}{flag} ; relever à nouveau pour confirmer"
                ),
                "action": {"type": "perception_run", "metrique": metrique},
            }
        )
    else:
        steps.append(
            {
                "kind": "observe",
                "label": "Activer/relever le capteur machine (perception)",
                "action": {"type": "perception_run"},
            }
        )

    # Règle présente mais confiance trop basse (ex. 0 % après faux positifs)
    weak = [
        r
        for r in rules
        if float(r.get("confiance") or 0) < PREDICTION_MIN_CONFIANCE
    ]
    if weak or ignored:
        r = weak[0] if weak else None
        conf = float((r or {}).get("confiance") or 0)
        pred = (r or {}).get("prediction") or (
            ignored[0].get("label") if ignored else "prédiction"
        )
        stats = _rule_stats(user_id, (r or {}).get("id") or "") if r else None
        taux = ""
        if stats and int(stats.get("jugees") or 0) > 0:
            ok_n = int(stats.get("correctes") or 0)
            tot = int(stats.get("jugees") or 0)
            taux = f" — bilan {ok_n}/{tot}"
        steps.append(
            {
                "kind": "revise_rule",
                "label": (
                    f"Règle {metrique} présente mais hors service "
                    f"(confiance {conf:.0%} < seuil {PREDICTION_MIN_CONFIANCE:.0%}"
                    f"{taux}) : la revoir ou la supprimer, puis ré-apprendre"
                ),
                "action": {
                    "type": "revise_causal_rule",
                    "rule_id": (r or {}).get("id") or (ignored[0].get("regle_id") if ignored else None),
                    "prediction": pred,
                },
            }
        )
        return steps[:MAX_STEPS]

    if cand:
        steps.append(
            {
                "kind": "causal_accept",
                "label": (
                    f"Valider la candidate causale "
                    f"{cand.get('metrique_a')}→{cand.get('metrique_b')} "
                    f"(taux {round(100 * float(cand.get('taux') or 0))} %)"
                ),
                "action": {
                    "type": "accept_causal_candidate",
                    "id": cand.get("id"),
                },
            }
        )
    elif rules:
        r = rules[0]
        steps.append(
            {
                "kind": "predire",
                "label": r.get("prediction") or f"Suivre la règle sur {metrique}",
                "confiance": r.get("confiance"),
                "regle_id": r.get("id"),
                "action": {"type": "follow_rule", "rule_id": r.get("id")},
            }
        )
    else:
        steps.append(
            {
                "kind": "learn",
                "label": (
                    f"Pas de règle active sur {metrique} : baisser le seuil "
                    f"capteur / laisser le watcher proposer une candidate, "
                    f"puis l'accepter dans le journal causal"
                ),
                "action": {
                    "type": "open_causal_learn",
                    "metrique": metrique,
                    "goal": goal,
                },
            }
        )
    return steps[:MAX_STEPS]


def _machine_steps(user_id: str, goal: str) -> tuple[list[dict], dict | None]:
    """1–2 pas machine à partir d'une simulation déterministe."""
    metrique, hyp_text = _metric_from_goal(goal)
    sim = simulate(user_id=user_id, text=hyp_text)
    steps: list[dict] = []
    if not sim.get("ok"):
        return _machine_fallback_steps(user_id, goal, metrique, sim), sim

    events = [
        e
        for e in (sim.get("timeline") or [])
        if e.get("kind") in {"predire", "tool", "evenement"}
    ]
    for e in events[:MAX_STEPS]:
        steps.append(
            {
                "kind": e.get("kind"),
                "label": e.get("label"),
                "t": e.get("t"),
                "confiance": e.get("confiance"),
                "regle_id": e.get("regle_id"),
                "action": {
                    "type": "simulate_followup",
                    "hypothesis": (sim.get("hypothesis") or {}),
                },
            }
        )
    if not steps:
        steps = _machine_fallback_steps(user_id, goal, metrique, sim)
    return steps[:MAX_STEPS], sim


def _code_steps(goal: str) -> list[dict]:
    """1–2 pas code : forge outil / plan md, sinon errance + challenge."""
    g = goal or ""
    if re.search(
        r"(?i)outil|scaffold|plan\s+de\s+code|cr[eé]er?\s+(?:un\s+)?tool|"
        r"coder?\s+(?:un\s+)?outil",
        g,
    ):
        from world.code_forge import extract_tool_intent

        intent = extract_tool_intent(g)
        tool = intent["name"]
        purpose = intent["purpose"]
        steps = [
            {
                "kind": "code_plan",
                "label": f"Écrire le plan de code pour `{tool}`",
                "action": {
                    "type": "code_plan_write",
                    "name": tool,
                    "purpose": purpose,
                    "goal": g[:300],
                },
            },
            {
                "kind": "scaffold_tool",
                "label": f"Demander l'outil `{tool}` (HITL tool_request, pas de hot-reload)",
                "action": {
                    "type": "scaffold_tool",
                    "name": tool,
                    "purpose": purpose,
                    "goal": g[:300],
                },
            },
        ]
        return steps[:MAX_STEPS]

    sujet = extract_sujet_from_goal(g)
    return [
        {
            "kind": "explore_sujet",
            "label": f"Recentrer l'errance sur le sujet « {sujet} »",
            "action": {"type": "explore_sujets", "sujets": [sujet]},
        },
    ][:MAX_STEPS]


def _org_steps(goal: str) -> list[dict]:
    return [
        {
            "kind": "agenda_list",
            "label": "Lister l'agenda de la semaine (créneaux libres / conflits)",
            "action": {"type": "agenda_list", "days": 7},
        },
        {
            "kind": "agenda_create",
            "label": f"Bloquer un créneau pour : {goal[:80]}",
            "action": {"type": "agenda_create", "title": goal[:80]},
        },
    ][:MAX_STEPS]


def _mail_steps(goal: str) -> list[dict]:
    return [
        {
            "kind": "draft_mail",
            "label": f"Rédiger un brouillon de mail pour : {goal[:80]}",
            "action": {"type": "draft_mail", "goal": goal},
        },
        {
            "kind": "confirm_send",
            "label": "Relire puis confirmer l'envoi (HITL — pas d'envoi auto)",
            "action": {"type": "confirm_mail"},
        },
    ][:MAX_STEPS]


def _prospect_steps(goal: str) -> list[dict]:
    return [
        {
            "kind": "prospect_list",
            "label": "Lister les opportunités / leads (MCP prospection si connecté)",
            "action": {"type": "mcp_prospect_list"},
        },
        {
            "kind": "prospect_message",
            "label": f"Préparer un message de relance : {goal[:80]}",
            "action": {"type": "draft_mail", "goal": goal},
        },
    ][:MAX_STEPS]


def _machine_neutral_steps() -> list[dict]:
    """Plus de plans CPU : message neutre."""
    return [
        {
            "kind": "noop",
            "label": (
                "Pas de plan machine utile (apprentissage causal coupé). "
                "Reformule un but d'organisation, mail, prospection ou code."
            ),
            "action": {"type": "noop"},
        }
    ]


def _triage_steps(goal: str) -> list[dict]:
    del goal
    return [
        {
            "kind": "mail_triage_run",
            "label": "Lancer un scan triage pub / utiles",
            "action": {"type": "mail_triage_run"},
        },
        {
            "kind": "open_triage",
            "label": "Ouvrir Suivi → Tri mail pour valider",
            "action": {"type": "open_panel", "panel": "suivi_tri"},
        },
    ][:MAX_STEPS]


def _codeur_suivi_steps(goal: str) -> list[dict]:
    del goal
    return [
        {
            "kind": "codeur_list",
            "label": "Lister les pitches Codeur/Texer prêts (Suivi)",
            "action": {"type": "codeur_suivi_list"},
        },
        {
            "kind": "open_codeur",
            "label": "Ouvrir Suivi → Codeur pour répondre (HITL)",
            "action": {"type": "open_panel", "panel": "suivi_codeur"},
        },
    ][:MAX_STEPS]


def _relations_review_steps(goal: str) -> list[dict]:
    del goal
    return [
        {
            "kind": "relations_list",
            "label": "Compter les relation_candidates pending",
            "action": {"type": "relations_pending_count"},
        },
        {
            "kind": "open_relations",
            "label": "Ouvrir Relation → À valider",
            "action": {"type": "open_panel", "panel": "relation_validate"},
        },
    ][:MAX_STEPS]


def build_steps(user_id: str, goal: str, scenario: str) -> tuple[list[dict], dict | None]:
    sim: dict | None = None
    g = goal or ""
    # Objectifs quotidiens / buts métier précis → étapes exécutables
    if re.search(r"(?i)triage|mails?\s+utiles|tri\s+mail", g):
        return _triage_steps(g), None
    if re.search(r"(?i)slack\s*→\s*codeur|pipeline\s+slack|pitches?\s+pr[eê]ts|codeur", g):
        return _codeur_suivi_steps(g), None
    if re.search(r"(?i)relation_candidates|candidates?\s+pending|consolidation_proposals", g):
        return _relations_review_steps(g), None
    if re.search(
        r"(?i)plan\s+de\s+code|scaffold|cr[eé]er?\s+(?:un\s+)?outil|coder?\s+(?:un\s+)?outil",
        g,
    ):
        return _code_steps(g), None

    if scenario == "machine":
        return _machine_neutral_steps(), None
    if scenario == "code":
        return _code_steps(goal)[:MAX_STEPS], None
    if scenario == "mail":
        return _mail_steps(goal), None
    if scenario == "prospection":
        return _prospect_steps(goal), None
    # organisation (défaut) — et legacy "mixte"
    if scenario in {"organisation", "mixte", "org"}:
        return _org_steps(goal), None
    return _org_steps(goal), sim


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
    scenario = detect_scenario(goal)
    # Amélioration : leçons du domaine (tâche → résultat → synthèse → prior)
    prior_hint_txt = ""
    try:
        from world.loop_learn import load_prior, prior_hint

        domain = (
            scenario
            if scenario in {"mail", "code", "prospection", "organisation", "plan"}
            else "plan"
        )
        prior_hint_txt = prior_hint(load_prior(user_id, domain, limit=8), max_items=3)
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
    # Priorité d'expérience (Wilson/β) pour l'action déduite du but, si connue.
    priority_meta: dict[str, Any] | None = None
    try:
        from world.action_stats import planning_priority
        from world.plan_actions import action_for_goal

        queued_action = action_for_goal(goal, scenario)
        if queued_action is not None:
            priority_meta = planning_priority(user_id, queued_action.name)
    except Exception:
        priority_meta = None
    steps, sim = build_steps(user_id, goal, scenario)
    # Contrefactuel DigitalState (zéro WRITE) → champ simulation (pas d'étape en plus :
    # budget MAX_STEPS déjà serré).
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
            if steps and (dig.get("overrides") or dig.get("delta") or dig.get("deltas")):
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
            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, 'plan:v1')
            RETURNING id, created_at
            """,
            (
                user_id,
                goal,
                scenario,
                json.dumps(steps, ensure_ascii=False),
                json.dumps(sim, ensure_ascii=False, default=str) if sim else None,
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
    out: dict[str, Any] = {
        "ok": True,
        "via": "action" if proposal else "regex",
        "data": data,
    }
    if proposal:
        out["proposal"] = proposal
    return out


def list_plans(user_id: str, statut: str = "pending", limit: int = 20) -> dict:
    if statut not in ("pending", "accepted", "rejected", "executed"):
        return {"ok": False, "error": "statut invalide"}
    conn = get_connection()
    try:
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


def _execute_accepted_steps(user_id: str, plan_id: str, steps: list) -> dict | None:
    """Exécute les actions connues du plan (agenda, triage, MCP, panels…)."""
    results: list[dict[str, Any]] = []
    hints: list[str] = []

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
        if row["statut"] != "pending":
            return {"ok": False, "error": f"déjà tranché ({row['statut']})"}
        steps = row["steps"]
        if isinstance(steps, str):
            steps = json.loads(steps)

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

        # Accept : d'abord marquer accepted, puis exécuter l'action réelle
        conn.execute(
            """
            UPDATE world_plans
            SET statut = 'accepted', decided_at = CURRENT_TIMESTAMP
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
        # apply_triage_action peut déjà passer en executed
        statut = "executed"
    elif executed and not executed.get("ok"):
        statut = "accepted"  # accepté mais action Gmail échouée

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
            else {}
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
    lines = [
        f"Plan proposé ({data.get('scenario')}) — en attente de validation.",
        f"Objectif : {data.get('goal')}.",
    ]
    if not steps:
        lines.append("Aucune étape générée.")
    else:
        for i, s in enumerate(steps, 1):
            lines.append(f"{i}. {s.get('label') or s.get('kind')}")
    body = "\n".join(lines)
    return (
        f"```plan\n{body}\n```\n\n"
        "Accepte ou rejette ce plan dans le panneau Système (Plans)."
    )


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
    "parse_hypothesis",
    "propose_plan",
]
