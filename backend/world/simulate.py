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
from core.identity import DEFAULT_USER_ID
from core.lexicons import get_metric_alias_patterns
from db import get_connection

DEFAULT_HORIZON_S = int(os.getenv("SIMULATE_HORIZON_S", "3600"))


def _metric_aliases(user_id: str | None = None) -> list[tuple[re.Pattern[str], str]]:
    return get_metric_alias_patterns(user_id)


def __getattr__(name: str):
    """Compat : ``_METRIC_ALIASES`` charge depuis le lexique commun."""
    if name == "_METRIC_ALIASES":
        return _metric_aliases(None)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

_NUM = re.compile(r"(\d+(?:[.,]\d+)?)")
_SIM_PREFIX = re.compile(
    r"(?i)^\s*(?:et\s+si\b|si\b|simule(?:r)?\b|simulation\b|hypoth[eè]se\b)"
)
# Ne pas découper « entre 80 et 90 % » sur le « et » de plage.
_RANGE_ET = re.compile(r"(?i)\bentre\s+\d+(?:[.,]\d+)?\s+et\s+\d+(?:[.,]\d+)?")
_SEG_SPLIT = re.compile(r"(?i)\s*(?:,|;|\bet\b)\s*")

_DEFAULT_VALEURS = {
    "cpu_pct": 95.0,
    "ram_pct": 90.0,
    "swap_pct": 90.0,
    "disk_pct": 95.0,
    "load5": 4.0,
    "latence_ms": 500.0,
    "messages_10m": 20.0,
    "candidates_pending": 50.0,
}


_OP_LT_RE = re.compile(r"(?i)(sous|moins\s+de|inf[eé]rieur|<|≤)")
_OP_EQ_RE = re.compile(r"(?i)(égale?|==|à\s+\d)")
_OP_GT_RE = re.compile(r"(?i)(d[eé]passe|sup[eé]rieur|>)")


def _op_from_text(raw: str) -> str:
    """F7 — motifs compilés une seule fois."""
    op = ">"
    if _OP_LT_RE.search(raw):
        op = "<"
    elif _OP_EQ_RE.search(raw) and not _OP_GT_RE.search(raw):
        op = "=="
    return op


def _valeur_proche(segment: str, metric_span: tuple[int, int]) -> float | None:
    """Nombre le plus proche (en caractères) de la métrique dans le segment."""
    best: tuple[float, float] | None = None  # (distance, valeur)
    mid = (metric_span[0] + metric_span[1]) / 2.0
    for m in _NUM.finditer(segment):
        val = float(m.group(1).replace(",", "."))
        dist = abs(((m.start() + m.end()) / 2.0) - mid)
        if best is None or dist < best[0]:
            best = (dist, val)
    return None if best is None else best[1]


def _parse_segment(
    segment: str,
    user_id: str | None = None,
) -> dict[str, Any] | None:
    """Une métrique + nombre associé, ou None si pas de métrique."""
    raw = (segment or "").strip()
    if not raw:
        return None
    metrique: str | None = None
    span: tuple[int, int] | None = None
    for pat, name in _metric_aliases(user_id):
        m = pat.search(raw)
        if m:
            metrique = name
            span = (m.start(), m.end())
            break
    if metrique is None or span is None:
        return None

    valeur = _valeur_proche(raw, span)
    if metrique in {"nuit", "weekend"} and valeur is None:
        valeur = 1.0
    if valeur is None:
        valeur = _DEFAULT_VALEURS.get(metrique, 1.0)

    return {
        "metrique": metrique,
        "valeur": float(valeur),
        "op": _op_from_text(raw),
        "raw": raw,
    }


def _parse_segment_aliases(
    segment: str,
    aliases: list[tuple[re.Pattern[str], str]],
) -> dict[str, Any] | None:
    raw = (segment or "").strip()
    if not raw:
        return None
    metrique: str | None = None
    span: tuple[int, int] | None = None
    for pat, name in aliases:
        m = pat.search(raw)
        if m:
            metrique = name
            span = (m.start(), m.end())
            break
    if metrique is None or span is None:
        return None
    valeur = _valeur_proche(raw, span)
    if metrique in {"nuit", "weekend"} and valeur is None:
        valeur = 1.0
    if valeur is None:
        valeur = _DEFAULT_VALEURS.get(metrique, 1.0)
    return {
        "metrique": metrique,
        "valeur": float(valeur),
        "op": _op_from_text(raw),
        "raw": raw,
    }


def parse_hypotheses_lexicon(text: str, lex) -> tuple[list[dict[str, Any]], str]:
    """Parse SIMULATE sur un ``Lexicon`` déjà fusionné (témoins L2)."""
    from core.lexicons import compile_alternation

    raw = (text or "").strip()
    if not raw:
        return [], ""
    aliases: list[tuple[re.Pattern[str], str]] = []
    ordered = (
        list(lex._group_lists.keys())
        if getattr(lex, "_group_lists", None)
        else list(lex.groups.keys())
    )
    for metric in ordered:
        vals = lex.group_list(metric)
        if vals:
            aliases.append((compile_alternation(vals), metric))

    masked = _RANGE_ET.sub(lambda m: m.group(0).replace(" et ", " __ET__ "), raw)
    parts = [p.replace(" __ET__ ", " et ").strip() for p in _SEG_SPLIT.split(masked)]
    parts = [p for p in parts if p]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for part in parts:
        hyp = _parse_segment_aliases(part, aliases)
        if hyp is None:
            continue
        key = str(hyp["metrique"])
        if key in seen:
            continue
        seen.add(key)
        out.append(hyp)
    if not out:
        hyp = _parse_segment_aliases(raw, aliases)
        if hyp is not None:
            out.append(hyp)
    return out, ""


def parse_hypotheses(
    text: str,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extrait une ou plusieurs hypothèses (métrique + valeur) depuis une phrase FR.

    Découpe sur ``et`` / ``,`` / ``;`` en préservant les plages « entre X et Y ».
    Chaque segment reçoit sa métrique et le nombre le plus proche dans ce segment.
    """
    raw = (text or "").strip()
    if not raw:
        return []

    # Masque temporaire du « et » de plage pour ne pas scinder le segment.
    masked = _RANGE_ET.sub(lambda m: m.group(0).replace(" et ", " __ET__ "), raw)
    parts = [p.replace(" __ET__ ", " et ").strip() for p in _SEG_SPLIT.split(masked)]
    parts = [p for p in parts if p]

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for part in parts:
        hyp = _parse_segment(part, user_id=user_id)
        if hyp is None:
            continue
        key = str(hyp["metrique"])
        if key in seen:
            continue
        seen.add(key)
        out.append(hyp)

    # Filet : phrase non découpée (une seule métrique sur le texte entier).
    if not out:
        hyp = _parse_segment(raw, user_id=user_id)
        if hyp is not None:
            out.append(hyp)
    return out


def parse_hypothesis(
    text: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Extrait une hypothèse structurée depuis une phrase FR.

    Compatibilité : renvoie la **première** hypothèse de ``parse_hypotheses``.
    Retour : {metrique, valeur, op, raw} ou {error}.
    """
    raw = (text or "").strip()
    if not raw:
        return {"error": "hypothèse vide"}
    hyps = parse_hypotheses(raw, user_id=user_id)
    if not hyps:
        return {"error": f"métrique non reconnue dans : {raw[:80]}"}
    return hyps[0]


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
    hypotheses: list[dict[str, Any]] | None = None,
    text: str | None = None,
    horizon_s: int | None = None,
) -> dict[str, Any]:
    """Projette les conséquences d'une ou plusieurs hypothèses — zéro écriture DB."""
    hyps: list[dict[str, Any]]
    if hypotheses is not None:
        hyps = [h for h in hypotheses if isinstance(h, dict) and not h.get("error")]
    elif hypothesis is not None:
        if hypothesis.get("error"):
            return {"ok": False, "error": hypothesis["error"], "persisted": False}
        hyps = [hypothesis]
    else:
        hyps = parse_hypotheses(text or "", user_id=user_id)

    if not hyps:
        err = parse_hypothesis(text or "", user_id=user_id)
        error_msg = err.get("error") or "hypothèse vide"
        lexicon_hitl = None
        err_fold = str(error_msg).casefold()
        if "métrique non reconnue" in err_fold or "metrique non reconnue" in err_fold:
            try:
                from core.lexicon_hitl import on_metric_unrecognized

                lexicon_hitl = on_metric_unrecognized(user_id, text or "")
            except Exception:
                lexicon_hitl = None
        out = {
            "ok": False,
            "error": error_msg,
            "persisted": False,
        }
        if lexicon_hitl is not None:
            out["lexicon_hitl"] = lexicon_hitl
        return out

    horizon = int(horizon_s if horizon_s is not None else DEFAULT_HORIZON_S)
    now = datetime.now(timezone.utc)
    primary = hyps[0]
    metrique = str(primary["metrique"])
    valeur = float(primary["valeur"])

    baseline = _latest_measures(user_id)
    # Copie d'état : override toutes les métriques hypothétiques
    etat = dict(baseline)
    anomalies: list[dict] = []
    hyp_views: list[dict[str, Any]] = []
    for h in hyps:
        m = str(h["metrique"])
        v = float(h["valeur"])
        avant_m = baseline.get(m)
        etat[m] = {
            "metrique": m,
            "valeur": v,
            "unite": (avant_m or {}).get("unite") or "",
            "anomalie": True,
            "capteur": "simulation",
        }
        anomalies.append(
            {
                "metrique": m,
                "valeur": v,
                "unite": etat[m]["unite"],
                "seuil": h.get("seuil"),
            }
        )
        hyp_views.append(
            {
                "metrique": m,
                "valeur": v,
                "op": h.get("op"),
                "raw": h.get("raw"),
                "baseline": avant_m,
            }
        )

    avant = baseline.get(metrique)

    # Pour periodes>1 : on simule N mesures toutes en anomalie
    regles = _load_regles(user_id)
    timeline: list[dict] = []
    confiances: list[float] = []

    if len(hyp_views) == 1:
        label_h = (
            f"Hypothèse : {metrique} = {valeur}"
            + (f" (était {avant['valeur']})" if avant else "")
        )
    else:
        bits = " ; ".join(f"{h['metrique']} = {h['valeur']}" for h in hyp_views)
        label_h = f"Hypothèses : {bits}"

    timeline.append(
        {
            "t": 0,
            "at": now.isoformat(),
            "kind": "hypothese",
            "label": label_h,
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
    hints: list[str] = []
    for h in hyp_views:
        for tip in _graph_hints(user_id, str(h["metrique"])):
            if tip not in hints:
                hints.append(tip)
        if len(hints) >= 8:
            break
    hints = hints[:8]

    return {
        "ok": True,
        "persisted": False,
        "user_id": user_id,
        "hypothesis": hyp_views[0],
        "hypotheses": hyp_views,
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


def simulate_digital(
    user_id: str = DEFAULT_USER_ID,
    *,
    overrides: dict[str, float] | None = None,
    text: str | None = None,
    base_state: dict[str, Any] | None = None,
    run_event_rules: bool = True,
    run_causal: bool = True,
    horizon_s: int | None = None,
) -> dict[str, Any]:
    """P4 — contrefactuel multi-slots sur DigitalState (zéro WRITE).

    `overrides` : {slot_id: valeur} à injecter. Si `text` fourni sans overrides,
    parse une hypothèse métrique legacy et la mappe vers un slot.
    """
    from copy import deepcopy

    from world.digital_state import build_digital_state, slot_vector
    from world.ops import apply_op, make_op

    overrides = dict(overrides or {})
    if not overrides and text:
        hyp = parse_hypothesis(text)
        if hyp.get("error"):
            return {"ok": False, "error": hyp["error"], "persisted": False}
        # Map métrique capteur → slot si possible
        metric = str(hyp["metrique"])
        slot_map = {
            "cpu_pct": "machine.cpu_pct",
            "ram_pct": "machine.ram_pct",
            "disk_pct": "machine.disk_pct",
            "latence_ms": "network.latence_ms",
            "nuit": "time.nuit",
            "weekend": "time.weekend",
            "candidates_pending": "sindia.candidates_pending",
        }
        sid = slot_map.get(metric, metric if "." in metric else f"machine.{metric}")
        overrides[sid] = float(hyp["valeur"])

    if not overrides:
        return {"ok": False, "error": "aucun override de slot", "persisted": False}

    base = base_state or build_digital_state(user_id)
    counterfactual = deepcopy(base)
    applied = []
    for sid, val in sorted(overrides.items()):
        op = make_op(kind="set", slot_id=sid, value=float(val), source="simulate:digital")
        apply_op(counterfactual, op, inplace=True)
        applied.append({"slot_id": sid, "value": float(val)})

    timeline: list[dict[str, Any]] = [
        {
            "t": 0,
            "kind": "contrefactuel",
            "label": "Overrides : "
            + ", ".join(f"{a['slot_id']}={a['value']}" for a in applied),
            "overrides": applied,
        }
    ]

    event_out: dict[str, Any] | None = None
    if run_event_rules:
        try:
            from world.event_rules import evaluate_state

            event_out = evaluate_state(
                counterfactual,
                user_id=user_id,
                propose_ops=False,
                emit_events=False,
                emit_notify=False,
                create_plans=False,
            )
            for f in event_out.get("fired") or []:
                if f.get("skipped"):
                    continue
                timeline.append(
                    {
                        "t": 0,
                        "kind": "event_rule",
                        "label": f.get("label") or f.get("rule_id"),
                        "slot_id": f.get("slot_id"),
                        "value": f.get("value"),
                    }
                )
        except Exception as exc:
            event_out = {"ok": False, "error": str(exc)}

    causal_out: dict[str, Any] | None = None
    if run_causal and len(overrides) == 1:
        # Réutilise le simulateur métrique legacy pour 1 slot machine.*
        only_sid, only_val = next(iter(overrides.items()))
        metric = only_sid.split(".")[-1] if "." in only_sid else only_sid
        if only_sid.startswith("machine.") or metric in {
            "cpu_pct",
            "ram_pct",
            "disk_pct",
            "latence_ms",
        }:
            causal_out = simulate(
                user_id,
                hypothesis={
                    "metrique": metric if metric.endswith("_pct") or metric.endswith("_ms") else only_sid,
                    "valeur": only_val,
                    "op": ">",
                    "raw": text or f"slot {only_sid}={only_val}",
                },
                horizon_s=horizon_s,
            )
            for e in (causal_out.get("timeline") or [])[1:]:
                timeline.append(dict(e))

    return {
        "ok": True,
        "persisted": False,
        "mode": "digital_multi_slot",
        "user_id": user_id,
        "overrides": applied,
        "baseline_vector": slot_vector(base),
        "counterfactual_vector": slot_vector(counterfactual),
        "counterfactual_summary": counterfactual.get("summary"),
        "timeline": timeline,
        "event_rules": event_out,
        "causal": causal_out,
        "declenchements": len(
            [
                e
                for e in timeline
                if e.get("kind") in {"event_rule", "predire", "tool", "evenement"}
            ]
        ),
    }


def format_simulation_reply(result: dict) -> str:
    """Narration déterministe pour le chat."""
    if not result.get("ok"):
        return f"Simulation impossible : {result.get('error') or 'erreur'}."

    hyps = result.get("hypotheses") or []
    hyp = result.get("hypothesis") or (hyps[0] if hyps else {})
    if len(hyps) > 1:
        bits = " ; ".join(f"{h.get('metrique')} = {h.get('valeur')}" for h in hyps)
        hyp_line = f"Hypothèses : {bits}."
    else:
        hyp_line = f"Hypothèse : {hyp.get('metrique')} = {hyp.get('valeur')}."
    lines = [
        "Simulation (aucune écriture en mémoire).",
        hyp_line,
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
