"""Moteur causal — règles, évaluation d'agenda, prédictions, file d'actions.

Déterministe de bout en bout : l'évaluation reçoit les anomalies du capteur
(Phase 3), compare avec les règles déclarées, déclenche l'action prévue
et juge les prédictions échues. L'horloge est injectable (tests sans sleep).
"""

from __future__ import annotations

import json
import operator
import os
from datetime import datetime, timedelta

from causality.clock import Horloge, HorlogeReelle
from db import get_connection

# Ajustement de confiance par verdict de prédiction (borné [0, 1])
DELTA_VERDICT = {"correcte": +0.05, "fausse": -0.15}
DELTA_INDETERMINE = 0.0

# Phase 11 : ne déclencher les règles `predire` qu'au-dessus de ce seuil.
PREDICTION_MIN_CONFIANCE = float(os.getenv("PREDICTION_MIN_CONFIANCE", "0.30"))

# Outils exécutables d'office par une règle : lecture/consultation (aucun
# effet hors SINDIA). Tout le reste passe par la file d'actions, sauf si le
# tool a été approuvé explicitement (opt-in par tool).
AUTO_SAFE_TOOLS = frozenset(
    {
        "web_search",
        "recall_memory",
        "agenda_list",
        "mail_list",
        "list_documents",
        "list_files",
        "read_pdf_invoice",
        "weather_free",
        "github_rest",
        "desktop_notify",
        "ensure_world_plan",
        "ensure_daily_objectives",
        "set_day_goal",
        "increment_day_goal",
        "day_goal_status",
        "list_day_opportunities",
        "decide_next",
        "decide_status",
        "agent_tick",
        "agent_status",
        "agent_enable",
        "system_stats",
    }
)

_OPS = {
    ">": operator.gt,
    "<": operator.lt,
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
}


# ------------------------------------------------------------ règles CRUD

def upsert_regle(
    user_id: str,
    metrique: str,
    seuil: float,
    action_kind: str,
    op: str = ">",
    declencheur: str = "anomalie",
    periodes: int = 1,
    evenement: str | None = None,
    tool_name: str | None = None,
    args_json: dict | None = None,
    prediction: str | None = None,
    delai_s: int | None = None,
    verification: dict | None = None,
    anti_spam_s: int = 300,
    active: bool = True,
    confiance: float | None = None,
) -> dict:
    """Crée une règle causale : « si métrique P op seuil pendant N périodes → action ».

    confiance None → défaut DB (0.5) ; les règles apprises (Phase 7) naissent
    volontairement plus basses (0.30) et évoluent avec les verdicts.
    """
    metrique = (metrique or "").strip()
    if not metrique:
        return {"ok": False, "error": "métrique requise"}
    if op not in _OPS:
        return {"ok": False, "error": f"op inconnu : {op} — opérateurs : {sorted(_OPS)}"}
    periodes = max(1, int(periodes or 1))
    anti_spam_s = max(0, int(anti_spam_s or 0))

    if action_kind == "evenement":
        if not (evenement or "").strip():
            return {"ok": False, "error": "action evenement : contenu requis"}
    elif action_kind == "tool":
        from tools.registry import TOOL_FUNCS

        if not tool_name or tool_name not in TOOL_FUNCS:
            return {"ok": False, "error": f"tool inconnu : {tool_name}"}
        args_json = dict(args_json or {})
        manquants = _args_req_manquants(tool_name, args_json)
        if manquants:
            return {"ok": False, "error": f"args requis manquants pour {tool_name} : {sorted(manquants)}"}
    elif action_kind == "predire":
        if not (prediction or "").strip():
            return {"ok": False, "error": "action predire : contenu prédit requis"}
        delai_s = int(delai_s or 0)
        if delai_s <= 0:
            return {"ok": False, "error": "action predire : delai_s > 0 requis"}
    else:
        return {"ok": False, "error": "action_kind doit être evenement, tool ou predire"}

    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO causal_rules (
                user_id, declencheur, metrique, op, seuil, periodes,
                action_kind, evenement, tool_name, args_json,
                prediction, delai_s, verification, anti_spam_s, active, confiance
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s::jsonb, %s, %s, COALESCE(%s, 0.5))
            RETURNING id
            """,
            (
                user_id, declencheur, metrique, op, float(seuil), periodes,
                action_kind, evenement, tool_name, json.dumps(args_json or {}),
                prediction, delai_s, json.dumps(verification or {}), anti_spam_s,
                active, None if confiance is None else float(
                    max(0.0, min(1.0, float(confiance)))
                ),
            ),
        ).fetchone()
        conn.commit()
        return {"ok": True, "id": str(row["id"])}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _args_req_manquants(tool_name: str, args: dict) -> set:
    """Args requis de TOOL_SPECS absents des args déclarés de la règle."""
    from core.sets import TOOL_SPECS

    spec = TOOL_SPECS.get(tool_name) or {}
    return {req for req in spec.get("req", ()) if req != "user_id" and req not in args}


def list_regles(user_id: str) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, declencheur, metrique, op, seuil, periodes, action_kind,
                   evenement, tool_name, args_json, prediction, delai_s,
                   verification, anti_spam_s, confiance, active,
                   dernier_declenchement, created_at
            FROM causal_rules WHERE user_id = %s ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return {"ok": True, "data": [_regle_iso(r) for r in rows or []]}


def supprimer_regle(user_id: str, regle_id: str) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            "DELETE FROM causal_rules WHERE user_id = %s AND id = %s RETURNING id",
            (user_id, regle_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "règle introuvable"}
        conn.commit()
        return {"ok": True, "id": str(row["id"])}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _regle_iso(row: dict) -> dict:
    row = dict(row)
    row["id"] = str(row["id"])
    row["confiance"] = round(float(row.get("confiance") or 0.0), 3)
    for cle in ("dernier_declenchement", "created_at"):
        if hasattr(row.get(cle), "isoformat"):
            row[cle] = row[cle].isoformat()
    return row


# ------------------------------------------------------------- évaluation

def declenchee(regle: dict, anomalies: list[dict], dernieres_mesures: list[dict]) -> bool:
    """Logique pure : le déclencheur de la règle est-il satisfait maintenant ?

    anomalies : relevé courant du capteur [{metrique, valeur, …}].
    dernieres_mesures : N dernières mesures de la métrique ([0] = la plus
    récente) ; N périodes = toutes récentes et toutes en anomalie.
    """
    if regle.get("declencheur") != "anomalie":
        return False
    op = _OPS.get(regle.get("op", ">"))
    if op is None:
        return False
    seuil = float(regle.get("seuil") or 0.0)
    maintenant = any(
        a.get("metrique") == regle["metrique"] and op(float(a.get("valeur") or 0.0), seuil)
        for a in anomalies
    )
    if not maintenant:
        return False
    periodes = int(regle.get("periodes") or 1)
    if len(dernieres_mesures) < periodes:
        return False
    return all(bool(m.get("anomalie")) for m in dernieres_mesures[:periodes])


def evaluer(
    user_id: str,
    anomalies: list[dict] | None = None,
    clock: Horloge | None = None,
) -> dict:
    """Un tour d'agenda : déclenche les règles satisfaites, juge les
    prédictions échues. `anomalies` = relevé courant du capteur."""
    now = (clock or HorlogeReelle()).maintenant()
    anomalies = list(anomalies or [])
    declenchements: list[dict] = []
    verdicts: list[dict] = []

    conn = get_connection()
    try:
        regles = conn.execute(
            """
            SELECT id, declencheur, metrique, op, seuil, periodes, action_kind,
                   evenement, tool_name, args_json, prediction, delai_s,
                   verification, anti_spam_s, confiance, dernier_declenchement
            FROM causal_rules WHERE user_id = %s AND active ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()

        for regle in regles or []:
            regle = dict(regle)
            # Phase 11 : les prédictions ne partent que si la règle est assez fiable.
            if (
                regle.get("action_kind") == "predire"
                and float(regle.get("confiance") or 0.0) < PREDICTION_MIN_CONFIANCE
            ):
                continue
            dernieres = conn.execute(
                """
                SELECT anomalie FROM mesures
                WHERE user_id = %s AND metrique = %s
                ORDER BY mesure_at DESC LIMIT %s
                """,
                (user_id, regle["metrique"], int(regle.get("periodes") or 1)),
            ).fetchall()
            if not declenchee(regle, anomalies, dernieres or []):
                continue
            if _anti_spam(regle, now):
                continue
            resultat = _appliquer(conn, user_id, regle, clock, now)
            conn.execute(
                """
                UPDATE causal_rules SET dernier_declenchement = %s
                WHERE id = %s
                """,
                (now, regle["id"]),
            )
            declenchements.append({"regle": str(regle["id"]), **resultat})
        conn.commit()

        verdicts = _verifier_predictions(conn, user_id, clock, now)
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    return {"ok": True, "declenchements": declenchements, "verdicts": verdicts}


def _anti_spam(regle: dict, now: datetime) -> bool:
    dernier = regle.get("dernier_declenchement")
    if dernier is None:
        return False
    if isinstance(dernier, str):
        dernier = datetime.fromisoformat(dernier)
    return (now - dernier).total_seconds() < int(regle.get("anti_spam_s") or 0)


def _appliquer(conn, user_id: str, regle: dict, clock: Horloge | None, now: datetime) -> dict:
    kind = regle["action_kind"]
    if kind == "evenement":
        from memory.events import create_event

        contenu = str(regle["evenement"])
        # anti-pollution : le même événement n'est pas réécrit tant que
        # l'anti-spam de la règle n'est pas écoulé (Phase 8 : table events,
        # journaux horodatés — plus de « fait » à validité pour ça).
        fen = int(regle.get("anti_spam_s") or 0)
        deja = conn.execute(
            """
            SELECT id FROM events
            WHERE user_id = %s AND contenu = %s AND source = %s
              AND rule_id = %s
              AND created_at >= %s
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id, contenu, "inference:regle", regle["id"],
             now - timedelta(seconds=fen)),
        ).fetchone()
        if deja:
            return {"action": "evenement", "ok": True, "deduplique": True,
                    "erreur": None}

        rep = create_event(
            contenu=contenu,
            user_id=user_id,
            source="inference:regle",
            tags=["causalite", "regle"],
            rule_id=str(regle["id"]),
            conn=conn,
        )
        return {"action": "evenement", "ok": bool(rep.get("ok")),
                "erreur": rep.get("error")}

    if kind == "tool":
        tool = regle["tool_name"]
        args = regle.get("args_json") or {}
        if isinstance(args, str):
            args = json.loads(args or "{}")
        if tool not in AUTO_SAFE_TOOLS and not _approuve(conn, user_id, tool):
            conn.execute(
                """
                INSERT INTO action_queue (user_id, rule_id, tool_name, args, statut)
                VALUES (%s, %s, %s, %s::jsonb, 'pending')
                """,
                (user_id, regle["id"], tool, json.dumps(args)),
            )
            return {"action": "tool", "tool": tool, "ok": True,
                    "en_attente": True, "erreur": None}
        rep = executer_tool(user_id, tool, args)
        return {"action": "tool", "tool": tool, "ok": bool(rep.get("ok")),
                "en_attente": False, "erreur": rep.get("error")}

    # kind == "predire"
    verification = regle.get("verification")
    if isinstance(verification, str):
        verification = json.loads(verification or "{}") or None
    echeance = now + timedelta(seconds=int(regle.get("delai_s") or 0))
    conn.execute(
        """
        INSERT INTO predictions (user_id, rule_id, contenu, echeance, verification)
        VALUES (%s, %s, %s, %s, %s::jsonb)
        """,
        (user_id, regle["id"], str(regle["prediction"]), echeance, json.dumps(verification or {})),
    )
    return {"action": "predire", "ok": True, "echeance": echeance.isoformat()}


def executer_tool(user_id: str, tool_name: str, args: dict) -> dict:
    """Exécution effective d'un tool par une règle (args JSONB + user_id)."""
    from tools.registry import TOOL_FUNCS

    fn = TOOL_FUNCS.get(tool_name)
    if fn is None:
        return {"ok": False, "error": f"tool inconnu : {tool_name}"}
    try:
        return fn(user_id, **_args_purs(args))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _args_purs(args: dict) -> dict:
    """Ne passe que les valeurs non nulles (param omis ≠ param vide)."""
    return {k: v for k, v in (args or {}).items() if v is not None}


def _approuve(conn, user_id: str, tool_name: str) -> bool:
    row = conn.execute(
        """
        SELECT approuve FROM tool_approvals
        WHERE user_id = %s AND tool_name = %s
        """,
        (user_id, tool_name),
    ).fetchone()
    return bool(row and row["approuve"])


def _verifier_predictions(conn, user_id: str, clock: Horloge | None, now: datetime) -> list[dict]:
    """Juge les prédictions échues ; verdict → confiance de la règle."""
    rows = conn.execute(
        """
        SELECT id, rule_id, contenu, verification
        FROM predictions
        WHERE user_id = %s AND verdict IS NULL AND echeance <= %s
        ORDER BY echeance
        """,
        (user_id, now),
    ).fetchall()
    out: list[dict] = []
    for pred in rows or []:
        pred = dict(pred)
        verification = pred.get("verification")
        if isinstance(verification, str):
            verification = json.loads(verification or "{}")
        verdict = verifier_contenu(conn, user_id, verification or {})
        conn.execute(
            """
            UPDATE predictions SET verdict = %s, verifie_at = %s
            WHERE id = %s
            """,
            (verdict, now, pred["id"]),
        )
        delta = DELTA_VERDICT.get(verdict, DELTA_INDETERMINE)
        conn.execute(
            """
            UPDATE causal_rules
            SET confiance = GREATEST(0, LEAST(1, confiance + %s))
            WHERE id = %s
            RETURNING confiance
            """,
            (delta, pred["rule_id"]),
        ).fetchone()
        out.append({
            "prediction": str(pred["id"]),
            "regle": str(pred["rule_id"]),
            "contenu": pred["contenu"],
            "verdict": verdict,
            "delta_confiance": delta,
        })
    return out


def verifier_contenu(conn, user_id: str, verification: dict) -> str:
    """Vérification déterministe d'une prédiction.

    Formats :
      {type: metrique_inf | metrique_sup, metrique, seuil} — table mesures
      {type: slot_sup | slot_inf, slot_id, seuil} — DigitalState (lecture)
    Sans format connu → indeterminee (la confiance ne bouge pas).
    """
    t = verification.get("type")
    if t in {"slot_sup", "slot_inf"}:
        try:
            from world.continuous import get_cached_state
            from world.digital_state import build_digital_state

            state = get_cached_state(user_id) or build_digital_state(user_id)
            sid = str(verification.get("slot_id") or verification.get("metrique") or "")
            slot = ((state.get("slots") or {}).get(sid) or {})
            raw = slot.get("value")
            if raw is None:
                return "indeterminee"
            valeur = float(raw)
            seuil = float(verification.get("seuil") or 0.0)
            if t == "slot_inf":
                return "correcte" if valeur <= seuil else "fausse"
            return "correcte" if valeur >= seuil else "fausse"
        except Exception:
            return "indeterminee"
    if t not in {"metrique_inf", "metrique_sup"}:
        return "indeterminee"
    row = conn.execute(
        """
        SELECT valeur FROM mesures WHERE user_id = %s AND metrique = %s
        ORDER BY mesure_at DESC LIMIT 1
        """,
        (user_id, verification.get("metrique", "")),
    ).fetchone()
    if row is None:
        return "indeterminee"
    valeur, seuil = float(row["valeur"]), float(verification.get("seuil") or 0.0)
    if t == "metrique_inf":
        return "correcte" if valeur <= seuil else "fausse"
    return "correcte" if valeur >= seuil else "fausse"


# --------------------------------------------------------- file d'actions

def actions_en_attente(user_id: str) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, tool_name, args, statut, erreur, created_at, decided_at
            FROM action_queue WHERE user_id = %s AND statut = 'pending'
            ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return {"ok": True, "data": [_action_iso(r) for r in rows or []]}


def decider_action(user_id: str, action_id: str, approuve: bool) -> dict:
    """Confirme (exécute) ou rejette une action en file."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, tool_name, args FROM action_queue
            WHERE user_id = %s AND id = %s AND statut = 'pending'
            """,
            (user_id, action_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "action introuvable ou déjà traitée"}
    finally:
        conn.close()

    if approuve:
        args = row["args"]
        if isinstance(args, str):
            args = json.loads(args or "{}")
        rep = executer_tool(user_id, row["tool_name"], args or {})
        statut = "executed" if rep.get("ok") else "erreur"
        erreur = rep.get("error")
    else:
        statut, erreur = "rejected", None

    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE action_queue SET statut = %s, erreur = %s, decided_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (statut, erreur, row["id"]),
        )
        conn.commit()
        return {"ok": statut != "erreur", "statut": statut, "erreur": erreur}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def upsert_approbation(user_id: str, tool_name: str, approuve: bool) -> dict:
    """Auto-approval opt-in par tool : enregistré = exécution sans file."""
    from tools.registry import TOOL_FUNCS

    if tool_name not in TOOL_FUNCS:
        return {"ok": False, "error": f"tool inconnu : {tool_name}"}
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO tool_approvals (user_id, tool_name, approuve)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, tool_name) DO UPDATE SET approuve = EXCLUDED.approuve
            """,
            (user_id, tool_name, bool(approuve)),
        )
        conn.commit()
        return {"ok": True, "tool": tool_name, "approuve": bool(approuve)}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


# ---------------------------------------------------------------- journal

def stats_regles(user_id: str) -> list[dict]:
    """Taux de réussite des prédictions par règle (Phase 11 journal UI)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT r.id::text AS rule_id,
                   r.metrique,
                   r.confiance,
                   r.active,
                   COUNT(p.id) FILTER (WHERE p.verdict IS NOT NULL) AS jugees,
                   COUNT(p.id) FILTER (WHERE p.verdict = 'correcte') AS correctes,
                   COUNT(p.id) FILTER (WHERE p.verdict = 'fausse') AS fausses,
                   COUNT(p.id) FILTER (WHERE p.verdict IS NULL) AS en_attente
            FROM causal_rules r
            LEFT JOIN predictions p ON p.rule_id = r.id AND p.user_id = r.user_id
            WHERE r.user_id = %s
            GROUP BY r.id, r.metrique, r.confiance, r.active
            ORDER BY r.confiance DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows or []:
        d = dict(r) if not isinstance(r, dict) else dict(r)
        jugees = int(d.get("jugees") or 0)
        correctes = int(d.get("correctes") or 0)
        taux = round(correctes / jugees, 3) if jugees else None
        out.append(
            {
                "rule_id": str(d["rule_id"]),
                "metrique": d.get("metrique"),
                "confiance": round(float(d.get("confiance") or 0.0), 3),
                "active": bool(d.get("active")),
                "jugees": jugees,
                "correctes": correctes,
                "fausses": int(d.get("fausses") or 0),
                "en_attente": int(d.get("en_attente") or 0),
                "taux_reussite": taux,
            }
        )
    return out


def journal(user_id: str) -> dict:
    """Journal causal : règles (avec confiance), prédictions, actions, stats."""
    conn = get_connection()
    try:
        regles = conn.execute(
            """
            SELECT id, declencheur, metrique, op, seuil, periodes, action_kind,
                   evenement, tool_name, prediction, delai_s, confiance, active,
                   dernier_declenchement, created_at
            FROM causal_rules WHERE user_id = %s ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()
        predictions = conn.execute(
            """
            SELECT id, rule_id, contenu, echeance, verdict, verifie_at, created_at
            FROM predictions WHERE user_id = %s ORDER BY echeance DESC LIMIT 50
            """,
            (user_id,),
        ).fetchall()
        actions = conn.execute(
            """
            SELECT id, tool_name, args, statut, erreur, rule_id, created_at, decided_at
            FROM action_queue WHERE user_id = %s ORDER BY created_at DESC LIMIT 50
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return {
        "ok": True,
        "data": {
            "regles": [_regle_iso(r) for r in regles or []],
            "predictions": [_prediction_iso(p) for p in predictions or []],
            "actions": [_action_iso(a) for a in actions or []],
            "stats_regles": stats_regles(user_id),
            "prediction_min_confiance": PREDICTION_MIN_CONFIANCE,
            "causal_learn_active": os.getenv("CAUSAL_LEARN_ACTIVE", "1")
            not in ("", "0", "false", "False"),
        },
    }


def _prediction_iso(row: dict) -> dict:
    row = dict(row)
    row["id"] = str(row["id"])
    row["rule_id"] = str(row["rule_id"])
    for cle in ("echeance", "verifie_at", "created_at"):
        if hasattr(row.get(cle), "isoformat"):
            row[cle] = row[cle].isoformat()
    return row


def _action_iso(row: dict) -> dict:
    row = dict(row)
    row["id"] = str(row["id"])
    if row.get("rule_id") is not None:
        row["rule_id"] = str(row["rule_id"])
    args = row.get("args")
    if isinstance(args, str):
        args = json.loads(args or "{}")
    row["args"] = args
    for cle in ("created_at", "decided_at"):
        if hasattr(row.get(cle), "isoformat"):
            row[cle] = row[cle].isoformat()
    return row
