"""État du monde numérique — réponse chat déterministe (slots s_t)."""

from __future__ import annotations

from typing import Any

from core.identity import DEFAULT_USER_ID

# Slots prioritaires pour le rappel conversationnel
_KEY_SLOTS: tuple[str, ...] = (
    "mail.utile_pending",
    "network.reachable",
    "network.latence_ms",
    "machine.cpu_pct",
    "machine.ram_pct",
    "machine.disk_pct",
    "time.heure_bureau",
    "time.nuit",
    "agenda.events_today",
    "agenda.soon_h",
    "sindia.candidates_pending",
    "sindia.daily_objectives_open",
    "web.facts_recent_n",
    "doc.facts_recent_n",
)


def _fmt(slot_id: str, value: float | None, unit: str | None) -> str:
    if value is None:
        return "—"
    u = unit or ""
    if u == "bool":
        return "oui" if value >= 0.5 else "non"
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}{(' ' + u) if u and u != 'count' else ''}"
    return f"{value:.1f}{(' ' + u) if u else ''}"


def _short(slot_id: str) -> str:
    return slot_id.replace(".", " · ").replace("_", " ")


def format_world_status(user_id: str = DEFAULT_USER_ID) -> str:
    """Narration courte des slots clés (sans LLM)."""
    try:
        from world.digital_state import build_digital_state, digital_state_enabled
    except Exception:
        return "État du monde indisponible (module DigitalState)."

    if not digital_state_enabled():
        return "DigitalState désactivé (DIGITAL_STATE_V1=0)."

    st = build_digital_state(user_id)
    slots = st.get("slots") or {}
    lines = ["État du monde numérique :"]
    observed = 0
    for sid in _KEY_SLOTS:
        slot = slots.get(sid) or {}
        val = slot.get("value")
        if val is None and not slot.get("observed"):
            continue
        observed += 1
        num = None if val is None else float(val)
        lines.append(f"— {_short(sid)} : {_fmt(sid, num, slot.get('unit'))}")
    summary = st.get("summary") or {}
    n_obs = summary.get("n_observed")
    n_slots = summary.get("n_slots")
    if n_obs is not None and n_slots is not None:
        lines.append(f"Couverture : {n_obs}/{n_slots} slots observés.")
    if observed == 0:
        return (
            "État du monde : aucun slot clé observé pour l’instant "
            "(attente d’un tick perception)."
        )
    return "\n".join(lines)


def world_status_payload(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    return {
        "ok": True,
        "reply": format_world_status(user_id),
        "deterministic": True,
    }


def format_world_model_plan(user_id: str = DEFAULT_USER_ID) -> str:
    """Roadmap technique plan-world-model + flags live (pas les plans HITL)."""
    lines = [
        "Plan world model (technique) — fondations livrées (phases 0→15).",
        "Couches actives :",
    ]
    flags: list[tuple[str, bool]] = []
    try:
        from world.digital_state import SCHEMA_VERSION, digital_state_enabled

        flags.append((f"DigitalState v{SCHEMA_VERSION}", digital_state_enabled()))
    except Exception:
        flags.append(("DigitalState", False))
    try:
        from world.continuous import continuous_enabled, snapshots_enabled

        flags.append(("s_t continue (P1)", continuous_enabled()))
        flags.append(("snapshots audit", snapshots_enabled()))
    except Exception:
        pass
    try:
        from world.ops import ops_enabled

        flags.append(("ops HITL (P2)", ops_enabled()))
    except Exception:
        pass
    try:
        from world.event_rules import event_rules_enabled

        flags.append(("event rules (P3)", event_rules_enabled()))
    except Exception:
        pass
    try:
        from world.predict import predict_enabled

        flags.append(("predict s_t (P6)", predict_enabled()))
    except Exception:
        flags.append(("predict s_t (P6)", False))

    for label, on in flags:
        lines.append(f"— {label} : {'ON' if on else 'OFF'}")

    try:
        from world.state import get_world_state

        st = get_world_state(user_id)
        graphe = st.get("graphe") or {}
        lines.append(
            "Graphe : "
            f"{graphe.get('backend', '?')} · "
            f"{graphe.get('subsets', 0)} ⊆ · "
            f"{graphe.get('instances', 0)} ∈ · "
            f"{graphe.get('pairs', 0)} pairs."
        )
        summary = (st.get("state") or {}).get("summary") or {}
        if summary:
            lines.append(
                f"Couverture slots : {summary.get('n_observed', 0)}/"
                f"{summary.get('n_slots', 0)} observés."
            )
    except Exception as exc:
        lines.append(f"État live indisponible : {exc}")

    lines.append(
        "Prochaines priorités : vision caméra→symboles stable, "
        "calibration predict, slots toujours plus denses."
    )
    lines.append(
        "(Pour les plans HITL du jour, demande « objectifs » / « plans HITL ».)"
    )
    return "\n".join(lines)


def world_model_plan_payload(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    return {
        "ok": True,
        "reply": format_world_model_plan(user_id),
        "deterministic": True,
    }
