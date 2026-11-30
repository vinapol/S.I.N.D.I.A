"""DigitalState : état monde versionné (s_t).

P0 — schéma slots + projecteurs lecture (legacy / mesures / mail).
P1 — s_t continue post-tick (`world.continuous`) + snapshots TTL opt.
P5 — slots web/docs/code (schema_version ≥ 2).

Contrat world-model (pas un dashboard collage) :
- `schema_version` fixe le shape des slots
- `slots` = dimensions observées du monde numérique

Feature flag : DIGITAL_STATE_V1 (défaut ON). Si OFF, `get_world_state`
retourne uniquement le legacy Phase 14.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from core.identity import DEFAULT_USER_ID

# P5 : slots web/docs/code structurés → schema 2 (additif, rétrocompatible lecture).
SCHEMA_VERSION = 2

# Kill switch — défaut ON (P0 livré). Fallback legacy si OFF.
DIGITAL_STATE_V1 = os.getenv("DIGITAL_STATE_V1", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

# Ordre canonique des slots (déterministe pour snapshots / tests).
SLOT_ORDER: tuple[str, ...] = (
    "time.heure_bureau",
    "time.nuit",
    "time.weekend",
    "machine.cpu_pct",
    "machine.ram_pct",
    "machine.disk_pct",
    "network.latence_ms",
    "network.reachable",
    "mail.utile_pending",
    "mail.promo_pending",
    "mail.pending_total",
    "sindia.candidates_pending",
    "sindia.snippets_passed",
    "sindia.daily_objectives_open",
    "sindia.causal_rules_active",
    "sindia.consol_pending",
    "agenda.events_today",
    "agenda.soon_h",
    "code.exploration_active",
    "code.files_remaining",
    "code.snippets_passed_n",
    "graph.pairs",
    "memoire.faits_sample_n",
    # P5 — perception web / docs structurée
    "web.facts_recent_n",
    "web.wander_active",
    "doc.facts_recent_n",
)

# Mapping métrique capteur → slot id (projecteurs lecture).
_MESURE_TO_SLOT: dict[str, str] = {
    "heure_bureau": "time.heure_bureau",
    "nuit": "time.nuit",
    "weekend": "time.weekend",
    "cpu_pct": "machine.cpu_pct",
    "ram_pct": "machine.ram_pct",
    "disk_pct": "machine.disk_pct",
    "latence_ms": "network.latence_ms",
    "reachable": "network.reachable",
    "mail_utile_pending": "mail.utile_pending",
    "candidates_pending": "sindia.candidates_pending",
    "snippets_passed": "sindia.snippets_passed",
    "daily_objectives_open": "sindia.daily_objectives_open",
    "consol_pending": "sindia.consol_pending",
    "agenda_events_today": "agenda.events_today",
    "agenda_soon_h": "agenda.soon_h",
}

_SLOT_UNITS: dict[str, str] = {
    "time.heure_bureau": "bool",
    "time.nuit": "bool",
    "time.weekend": "bool",
    "machine.cpu_pct": "%",
    "machine.ram_pct": "%",
    "machine.disk_pct": "%",
    "network.latence_ms": "ms",
    "network.reachable": "bool",
    "mail.utile_pending": "count",
    "mail.promo_pending": "count",
    "mail.pending_total": "count",
    "sindia.candidates_pending": "count",
    "sindia.snippets_passed": "count",
    "sindia.daily_objectives_open": "count",
    "sindia.causal_rules_active": "count",
    "sindia.consol_pending": "count",
    "agenda.events_today": "count",
    "agenda.soon_h": "count",
    "code.exploration_active": "bool",
    "code.files_remaining": "count",
    "code.snippets_passed_n": "count",
    "graph.pairs": "count",
    "memoire.faits_sample_n": "count",
    "web.facts_recent_n": "count",
    "web.wander_active": "bool",
    "doc.facts_recent_n": "count",
}


def digital_state_enabled() -> bool:
    return DIGITAL_STATE_V1


def _empty_slot(slot_id: str) -> dict[str, Any]:
    return {
        "id": slot_id,
        "value": None,
        "unit": _SLOT_UNITS.get(slot_id, ""),
        "anomalie": False,
        "source": None,
        "confidence": 0.0,
        "observed_at": None,
    }


def _fill_slot(
    slot: dict[str, Any],
    *,
    value: Any,
    source: str,
    anomalie: bool = False,
    observed_at: str | None = None,
    unit: str | None = None,
    confidence: float = 1.0,
) -> dict[str, Any]:
    out = dict(slot)
    out["value"] = value
    out["source"] = source
    out["anomalie"] = bool(anomalie)
    out["observed_at"] = observed_at
    out["confidence"] = float(confidence)
    if unit is not None:
        out["unit"] = unit
    return out


def _mesures_index(mesures: list[dict] | None) -> dict[str, dict]:
    """Dernière mesure par métrique (déjà DISTINCT ON côté state)."""
    idx: dict[str, dict] = {}
    for m in mesures or []:
        key = str(m.get("metrique") or "")
        if key and key not in idx:
            idx[key] = m
    return idx


def project_from_mesures(
    slots: dict[str, dict[str, Any]],
    mesures: list[dict] | None,
    *,
    source_prefix: str = "capteur",
) -> None:
    """Projecteur lecture : mesures → slots machine/time/network/sindia."""
    idx = _mesures_index(mesures)
    for metrique, slot_id in _MESURE_TO_SLOT.items():
        if slot_id not in slots:
            continue
        row = idx.get(metrique)
        if not row:
            continue
        observed = row.get("mesure_at")
        if observed is not None and hasattr(observed, "isoformat"):
            observed = observed.isoformat()
        unit = row.get("unite") or _SLOT_UNITS.get(slot_id, "")
        slots[slot_id] = _fill_slot(
            slots[slot_id],
            value=_coerce_number(row.get("valeur")),
            source=f"{source_prefix}:{row.get('source') or metrique}",
            anomalie=bool(row.get("anomalie")),
            observed_at=str(observed) if observed else None,
            unit=str(unit),
        )


def project_from_mail_brief(
    slots: dict[str, dict[str, Any]],
    mail_brief: dict[str, Any] | None,
) -> None:
    """Projecteur lecture : brief triage mail → slots mail.* (source HITL)."""
    brief = mail_brief or {}
    mapping = (
        ("mail.utile_pending", "utile"),
        ("mail.promo_pending", "promo"),
        ("mail.pending_total", "pending"),
    )
    for slot_id, key in mapping:
        if slot_id not in slots or key not in brief:
            continue
        val = _coerce_number(brief.get(key))
        slots[slot_id] = _fill_slot(
            slots[slot_id],
            value=val,
            source="mail_triage:brief",
            anomalie=bool(key == "utile" and (val or 0) > 0),
        )


def project_from_legacy_facets(
    slots: dict[str, dict[str, Any]],
    legacy: dict[str, Any] | None,
) -> None:
    """Projecteur lecture : facettes legacy (code/graphe/mémoire/causal)."""
    leg = legacy or {}
    machine = leg.get("machine") or {}
    causal = machine.get("causal") or {}
    if "sindia.causal_rules_active" in slots and "active_rules" in causal:
        slots["sindia.causal_rules_active"] = _fill_slot(
            slots["sindia.causal_rules_active"],
            value=_coerce_number(causal.get("active_rules")),
            source="causal:list_regles",
        )

    code = leg.get("code") or {}
    expl = code.get("exploration") or {}
    if "code.exploration_active" in slots and expl:
        slots["code.exploration_active"] = _fill_slot(
            slots["code.exploration_active"],
            value=1.0 if expl.get("active") else 0.0,
            source="exploration:status",
        )
    if "code.files_remaining" in slots and "files_remaining" in expl:
        slots["code.files_remaining"] = _fill_slot(
            slots["code.files_remaining"],
            value=_coerce_number(expl.get("files_remaining")),
            source="exploration:status",
        )

    graphe = leg.get("graphe") or {}
    if "graph.pairs" in slots and "pairs" in graphe:
        slots["graph.pairs"] = _fill_slot(
            slots["graph.pairs"],
            value=_coerce_number(graphe.get("pairs")),
            source="graph:counts",
        )

    memoire = leg.get("memoire") or {}
    faits = memoire.get("faits_recents") or []
    if "memoire.faits_sample_n" in slots:
        slots["memoire.faits_sample_n"] = _fill_slot(
            slots["memoire.faits_sample_n"],
            value=float(len(faits)),
            source="memory:facts_sample",
        )

    # P5 — web / docs / code structurés depuis facettes + provenances
    snippets = code.get("snippets_passed") or []
    if "code.snippets_passed_n" in slots:
        slots["code.snippets_passed_n"] = _fill_slot(
            slots["code.snippets_passed_n"],
            value=float(len(snippets)),
            source="exploration:snippets",
        )

    web_info = expl.get("web") if isinstance(expl, dict) else {}
    web_info = web_info or {}
    if "web.wander_active" in slots:
        pending_web = web_info.get("pending")
        active_web = bool(web_info.get("active")) or (
            pending_web is not None and float(pending_web or 0) > 0
        )
        slots["web.wander_active"] = _fill_slot(
            slots["web.wander_active"],
            value=1.0 if active_web else 0.0,
            source="exploration:web",
        )

    by_prov = memoire.get("par_provenance") or {}
    if "web.facts_recent_n" in slots:
        n_web = by_prov.get("web")
        if n_web is None:
            n_web = sum(1 for f in faits if str(f.get("provenance") or "") == "web")
        slots["web.facts_recent_n"] = _fill_slot(
            slots["web.facts_recent_n"],
            value=float(n_web or 0),
            source="memory:provenance:web",
        )
    if "doc.facts_recent_n" in slots:
        n_doc = by_prov.get("doc")
        if n_doc is None:
            n_doc = sum(1 for f in faits if str(f.get("provenance") or "") == "doc")
        slots["doc.facts_recent_n"] = _fill_slot(
            slots["doc.facts_recent_n"],
            value=float(n_doc or 0),
            source="memory:provenance:doc",
        )


def _coerce_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_digital_state(
    user_id: str | None = None,
    *,
    legacy: dict[str, Any] | None = None,
    now: datetime | None = None,
    mesures: list[dict] | None = None,
    mail_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construit s_t versionné à partir des capteurs / facettes déjà en DB.

    Lecture seule. `legacy` optionnel évite un double fetch quand appelé
    depuis `get_world_state`. Injecteurs (`mesures`, `mail_brief`, `now`)
    rendent les tests snapshot déterministes.
    """
    uid = user_id or DEFAULT_USER
    t = now or datetime.now(timezone.utc)
    t_iso = t.isoformat() if hasattr(t, "isoformat") else str(t)

    slots: dict[str, dict[str, Any]] = {
        sid: _empty_slot(sid) for sid in SLOT_ORDER
    }

    # Sources : injectées OU extraites du legacy OU fetch minimal
    leg = legacy
    if leg is None and (mesures is None or mail_brief is None):
        # Lazy import pour éviter cycle ; fetch legacy complet si besoin
        from world.state import build_legacy_world_state

        leg = build_legacy_world_state(uid)

    if mesures is None:
        mesures = ((leg or {}).get("machine") or {}).get("mesures") or []
    if mail_brief is None:
        mail_brief = (leg or {}).get("mail") or {}

    project_from_mesures(slots, mesures)
    project_from_mail_brief(slots, mail_brief)
    project_from_legacy_facets(slots, leg)

    n_observed = sum(1 for s in slots.values() if s.get("confidence", 0) > 0)
    n_anomalies = sum(1 for s in slots.values() if s.get("anomalie"))

    return {
        "schema_version": SCHEMA_VERSION,
        "user_id": uid,
        "t": t_iso,
        "read_only": True,
        "slot_order": list(SLOT_ORDER),
        "slots": slots,
        "summary": {
            "n_slots": len(SLOT_ORDER),
            "n_observed": n_observed,
            "n_anomalies": n_anomalies,
        },
    }


def slots_as_list(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Vue ordonnée des slots (UI / snapshots)."""
    order = state.get("slot_order") or list(SLOT_ORDER)
    slots = state.get("slots") or {}
    return [slots[sid] for sid in order if sid in slots]


def slot_vector(state: dict[str, Any]) -> list[float | None]:
    """Projection dense s_t (ordre canonique) — utile P1 dynamique / tests."""
    return [s.get("value") for s in slots_as_list(state)]
