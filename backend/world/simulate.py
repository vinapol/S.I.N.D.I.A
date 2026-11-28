"""Phase 12 — simulateur déterministe sur copie d'état.

Lit règles + dernières mesures (DB) ; applique une hypothèse en mémoire ;
projette les déclenchements sans aucun WRITE (ni facts, ni predictions).
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from causality.engine import PREDICTION_MIN_CONFIANCE, declenchee
from db import get_connection
from core.identity import DEFAULT_USER_ID

DEFAULT_HORIZON_S = int(os.getenv("SIMULATE_HORIZON_S", "3600"))

# Alias langage naturel → métrique stockée
_METRIC_ALIASES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)\b(cpu|processeur|charge\s*cpu)\b"), "cpu_pct"),
    (re.compile(r"(?i)\b(ram|m[eé]moire\s*vive)\b"), "ram_pct"),
    (re.compile(r"(?i)\b(swap)\b"), "swap_pct"),
    (re.compile(r"(?i)\b(disque|disk)\b"), "disk_pct"),
    (re.compile(r"(?i)\b(load|charge\s*syst[eè]me)\b"), "load5"),
    (re.compile(r"(?i)\b(latence|r[eé]seau)\b"), "latence_ms"),
    (re.compile(r"(?i)\b(nuit)\b"), "nuit"),
    (re.compile(r"(?i)\b(weekend|week[\s-]?end)\b"), "weekend"),
    (re.compile(r"(?i)\b(messages?|chat|session)\b"), "messages_10m"),
    (re.compile(r"(?i)\bcandidates?\b"), "candidates_pending"),
]

_NUM = re.compile(r"(\d+(?:[.,]\d+)?)")
_SIM_PREFIX = re.compile(
    r"(?i)^\s*(?:et\s+si\b|si\b|simule(?:r)?\b|simulation\b|hypoth[eè]se\b)"
)


def parse_hypothesis(text: str) -> dict[str, Any]:
    """Extrait une hypothèse structurée depuis une phrase FR.

    Retour : {metrique, valeur, op, raw} ou {error}.
    """
    raw = (text or "").strip()
    if not raw:
        return {"error": "hypothèse vide"}

    metrique: str | None = None
    for pat, name in _METRIC_ALIASES:
        if pat.search(raw):
            metrique = name
            break

    nums = _NUM.findall(raw)
    valeur: float | None = None
    if nums:
        valeur = float(nums[-1].replace(",", "."))

    # Booléens synthétiques
    if metrique in {"nuit", "weekend"} and valeur is None:
        valeur = 1.0

    if metrique is None:
        return {"error": f"métrique non reconnue dans : {raw[:80]}"}
    if valeur is None:
        # défauts raisonnables pour « et si le cpu… » sans chiffre
        defaults = {
            "cpu_pct": 95.0,
            "ram_pct": 90.0,
            "swap_pct": 90.0,
            "disk_pct": 95.0,
            "load5": 4.0,
            "latence_ms": 500.0,
            "messages_10m": 20.0,
            "candidates_pending": 50.0,
        }
        valeur = defaults.get(metrique, 1.0)

    op = ">"
    if re.search(r"(?i)(sous|moins\s+de|inf[eé]rieur|<|≤)", raw):
        op = "<"
    elif re.search(r"(?i)(égale?|==|à\s+\d)", raw) and not re.search(
        r"(?i)(d[eé]passe|sup[eé]rieur|>)", raw
    ):
        op = "=="

    return {
        "metrique": metrique,
        "valeur": valeur,
        "op": op,
        "raw": raw,
    }


def _latest_measures(user_id: str) -> dict[str, dict]:
    """Dernière valeur connue par métrique (lecture seule)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT ON (metrique)
                metrique, valeur, unite, anomalie, capteur, mesure_at
            FROM mesures
            WHERE user_id = %s
            ORDER BY metrique, mesure_at DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    out: dict[str, dict] = {}
    for r in rows or []:
        d = dict(r) if not isinstance(r, dict) else r
        out[str(d["metrique"])] = {
            "metrique": str(d["metrique"]),
            "valeur": float(d["valeur"]),
            "unite": d.get("unite") or "",
            "anomalie": bool(d.get("anomalie")),
            "capteur": d.get("capteur"),
        }
    return out


def _load_regles(user_id: str) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id::text AS id, declencheur, metrique, op, seuil, periodes,
                   action_kind, evenement, tool_name, prediction, delai_s,
                   confiance, active, anti_spam_s
            FROM causal_rules
            WHERE user_id = %s AND active
            ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) if not isinstance(r, dict) else dict(r) for r in (rows or [])]


def _graph_hints(user_id: str, metrique: str) -> list[str]:
    """Indices graphe optionnels (lecture seule) — symboles liés à la métrique."""
    try:
        from core.relations_graph import get_full_graph

        g = get_full_graph(user_id)
    except Exception:
        return []
    needle = metrique.split("_")[0].lower()
    hints: list[str] = []
    for child, parent in g.get("subsets") or []:
        if needle in f"{child} {parent}".lower():
            hints.append(f"{child} ⊆ {parent}")
    for rel, left, right in g.get("pairs") or []:
        if needle in f"{rel} {left} {right}".lower():
            hints.append(f"{rel}({left}, {right})")
    return hints[:8]


def simulate(
    user_id: str = DEFAULT_USER_ID,
    *,
    hypothesis: dict[str, Any] | None = None,
    text: str | None = None,
    horizon_s: int | None = None,
) -> dict[str, Any]:
    """Projette les conséquences d'une hypothèse — zéro écriture DB."""
    if hypothesis is None:
        hypothesis = parse_hypothesis(text or "")
    if hypothesis.get("error"):
        return {"ok": False, "error": hypothesis["error"], "persisted": False}

    horizon = int(horizon_s if horizon_s is not None else DEFAULT_HORIZON_S)
    now = datetime.now(timezone.utc)
    metrique = str(hypothesis["metrique"])
    valeur = float(hypothesis["valeur"])

    baseline = _latest_measures(user_id)
    avant = baseline.get(metrique)
    # Copie d'état : override la métrique hypothétique
    etat = dict(baseline)
    etat[metrique] = {
        "metrique": metrique,
        "valeur": valeur,
        "unite": (avant or {}).get("unite") or "",
        "anomalie": True,
        "capteur": "simulation",
    }

    anomalies = [
        {
            "metrique": metrique,
            "valeur": valeur,
            "unite": etat[metrique]["unite"],
            "seuil": hypothesis.get("seuil"),
        }
    ]

    # Pour periodes>1 : on simule N mesures toutes en anomalie
    regles = _load_regles(user_id)
    timeline: list[dict] = []
    confiances: list[float] = []

    timeline.append(
        {
            "t": 0,
            "at": now.isoformat(),
            "kind": "hypothese",
            "label": (
                f"Hypothèse : {metrique} = {valeur}"
                + (f" (était {avant['valeur']})" if avant else "")
            ),
            "metrique": metrique,
            "valeur": valeur,
            "confiance": 1.0,
        }
    )

    for regle in regles:
        if regle.get("metrique") != metrique and not _regle_touche(regle, anomalies):
            # Ne garde que les règles dont le déclencheur matche l'hypothèse
            # via declenchee (même métrique typiquement).
            pass
        periodes = int(regle.get("periodes") or 1)
        synthetiques = [{"anomalie": True} for _ in range(periodes)]
        if not declenchee(regle, anomalies, synthetiques):
            continue

        conf = float(regle.get("confiance") or 0.0)
        if (
            regle.get("action_kind") == "predire"
            and conf < PREDICTION_MIN_CONFIANCE
        ):
            timeline.append(
                {
                    "t": 0,
                    "at": now.isoformat(),
                    "kind": "ignoree",
                    "label": (
                        f"Règle {regle['id'][:8]}… predire ignorée "
                        f"(confiance {conf:.2f} < {PREDICTION_MIN_CONFIANCE})"
                    ),
                    "regle_id": regle["id"],
                    "confiance": conf,
                }
            )
            continue

        delai = int(regle.get("delai_s") or 0)
        if delai > horizon:
            continue

        when = now + timedelta(seconds=delai)
        kind = str(regle.get("action_kind") or "evenement")
        if kind == "predire":
            label = f"Prédiction : {regle.get('prediction') or '—'}"
        elif kind == "tool":
            label = f"Outil proposé : {regle.get('tool_name') or '—'}"
        else:
            label = f"Événement : {regle.get('evenement') or '—'}"

        confiances.append(conf)
        timeline.append(
            {
                "t": delai,
                "at": when.isoformat(),
                "kind": kind,
                "label": label,
                "regle_id": regle["id"],
                "metrique": regle.get("metrique"),
                "seuil": regle.get("seuil"),
                "confiance": round(conf, 3),
            }
        )

    timeline.sort(key=lambda e: (int(e.get("t") or 0), e.get("kind") or ""))
    conf_agg = (
        round(sum(confiances) / len(confiances), 3) if confiances else None
    )
    hints = _graph_hints(user_id, metrique)

    return {
        "ok": True,
        "persisted": False,
        "user_id": user_id,
        "hypothesis": {
            "metrique": metrique,
            "valeur": valeur,
            "op": hypothesis.get("op"),
            "raw": hypothesis.get("raw"),
            "baseline": avant,
        },
        "horizon_s": horizon,
        "timeline": timeline,
        "declenchements": len(
            [e for e in timeline if e.get("kind") in {"predire", "tool", "evenement"}]
        ),
        "confiance_agregee": conf_agg,
        "graph_hints": hints,
    }


def _regle_touche(regle: dict, anomalies: list[dict]) -> bool:
    return any(a.get("metrique") == regle.get("metrique") for a in anomalies)


def format_simulation_reply(result: dict) -> str:
    """Narration déterministe pour le chat."""
    if not result.get("ok"):
        return f"Simulation impossible : {result.get('error') or 'erreur'}."

    hyp = result.get("hypothesis") or {}
    lines = [
        "Simulation (aucune écriture en mémoire).",
        f"Hypothèse : {hyp.get('metrique')} = {hyp.get('valeur')}.",
    ]
    base = hyp.get("baseline")
    if base:
        lines.append(f"État actuel observé : {base.get('valeur')}.")

    events = [
        e
        for e in (result.get("timeline") or [])
        if e.get("kind") in {"predire", "tool", "evenement"}
    ]
    if not events:
        lines.append(
            "Aucune règle active ne se déclencherait sous cette hypothèse "
            f"(horizon {result.get('horizon_s')} s)."
        )
    else:
        lines.append(f"{len(events)} conséquence(s) projetée(s) :")
        for e in events[:12]:
            conf = e.get("confiance")
            conf_s = f" — confiance {conf:.0%}" if isinstance(conf, float) else ""
            t = int(e.get("t") or 0)
            when = "immédiat" if t == 0 else f"t+{t}s"
            lines.append(f"• [{when}] {e.get('label')}{conf_s}")

    agg = result.get("confiance_agregee")
    if agg is not None:
        lines.append(f"Confiance agrégée : {agg:.0%}.")
    hints = result.get("graph_hints") or []
    if hints:
        lines.append("Graphe (indices) : " + " ; ".join(hints[:4]) + ".")
    lines.append("Rien n'a été persisté.")
    body = "\n".join(lines)
    return f"```simulation\n{body}\n```"


def is_simulate_utterance(message: str) -> bool:
    """True si le message ressemble à une demande de simulation."""
    msg = (message or "").strip()
    if not msg:
        return False
    if _SIM_PREFIX.search(msg):
        return True
    return bool(
        re.search(r"(?i)\b(que\s+se\s+passe[- ]t[- ]il\s+si|what\s+if)\b", msg)
    )
