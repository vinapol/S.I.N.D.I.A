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
    "sindia.candidates_pending",
    "sindia.daily_objectives_open",
    "agenda.events_today",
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
