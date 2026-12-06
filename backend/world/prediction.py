"""Prédiction avant l'action : ce que le monde devrait devenir.

``predict`` rejoue ``imagine`` sur une copie du monde et en tire la
différence : effets directs (``expected_add`` / ``expected_remove``) et
conséquences dérivées par l'inférence (``expected_derived``). Chaque atome
porte une confiance. Tant qu'aucune statistique n'existe, elle vient d'un
prior par exécuteur (``basis = "prior"``).

Rien n'est écrit ici. La prédiction est stockée avec la proposition HITL
(colonne ``monde_proposals.prediction``) puis comparée à l'observation par
``world.compare_outcome`` après exécution.

CPU, RAM et batterie restent des observations : une action machine n'a
pas d'effet prédit, seulement une note.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from world.action_models import CATALOG, catalog_priors
from world.monde import Action, Atom, Monde, imagine

VERSION = 1

# Source unique : catalogue ``action_models`` (mêmes valeurs qu'avant).
EXECUTOR_PRIORS: dict[str, float] = catalog_priors()
DEFAULT_PRIOR = 0.6
# Nombre (décru) d'essais à partir duquel les statistiques remplacent le prior.
STATS_MIN_N = 5.0
MODEL_ONLY_PRIOR = 0.5
# Une conséquence dérivée dépend de l'effet direct et de la règle.
DERIVED_FACTOR = 0.95
MAX_DERIVED = 50

DEFAULT_HORIZON_S = 60
# Mêmes clés qu'avant (y compris verifier_fait = 60 s).
HORIZON_S: dict[str, int] = {
    name: CATALOG[name].horizon_s
    for name in ("lancer_tests", "explorer_code", "verifier_fait", "resumer_document")
}

MACHINE_ACTIONS = frozenset(
    {"reduire_cpu", "reduire_ram", "verifier_batterie", "traiter_mails"}
)


def atom_dict(atom: Atom) -> dict[str, Any]:
    out: dict[str, Any] = {
        "domain": atom.domain,
        "pred": atom.pred,
        "args": list(atom.args),
        "value": atom.value,
        "cmp": atom.cmp,
        "high": atom.high,
    }
    if atom.confidence is not None:
        out["confidence"] = atom.confidence
    return out


def atom_ref(atom: Atom | dict) -> tuple[str, str, tuple[str, ...]]:
    """Identité sans charge : (domaine, prédicat, arguments)."""
    if isinstance(atom, Atom):
        return (atom.domain, atom.pred, tuple(atom.args))
    return (
        str(atom.get("domain") or ""),
        str(atom.get("pred") or ""),
        tuple(str(a) for a in (atom.get("args") or ())),
    )


def prior_for(name: str, execution: dict | None = None) -> float:
    if name in MACHINE_ACTIONS:
        return MODEL_ONLY_PRIOR
    plan = execution or {}
    if plan and (plan.get("model_only") or plan.get("real") is False):
        return MODEL_ONLY_PRIOR
    return EXECUTOR_PRIORS.get(name, DEFAULT_PRIOR)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _before(monde: Monde, atoms: list[Atom]) -> list[dict[str, Any]]:
    """Valeurs présentes avant l'action pour chaque atome cité."""
    seen: set[tuple] = set()
    out: list[dict[str, Any]] = []
    for atom in atoms:
        ref = atom_ref(atom)
        if ref in seen:
            continue
        seen.add(ref)
        values = [a.value for a in monde.atoms if atom_ref(a) == ref]
        out.append(
            {
                "domain": ref[0],
                "pred": ref[1],
                "args": list(ref[2]),
                "present": bool(values),
                "value": values[0] if values else None,
            }
        )
    return out


def _passive_lookup(passive: Any, ref: tuple, current: Any, horizon: float, now: float) -> dict | None:
    """``passive`` : callable ``(ref, horizon, current)`` / ``expected_change``-like, ou dict."""
    if passive is None:
        return None
    try:
        if callable(passive):
            out = passive(ref, horizon, current)
        elif isinstance(passive, dict):
            key = f"{ref[0]}:{ref[1]}:{':'.join(ref[2])}"
            out = passive.get(ref)
            if out is None:
                out = passive.get(key)
        else:
            out = None
        return out if isinstance(out, dict) else None
    except Exception:
        return None


def _apply_passive_conf(row: dict[str, Any], info: dict[str, Any] | None) -> None:
    """Réduit la confiance par ``1 − p_expired`` si base passif connue ; ajoute drift/p_persist."""
    if not info:
        return
    basis = str(info.get("basis") or "")
    if not basis.startswith("passif("):
        return
    p_expired = float(info.get("p_expired") or 0.0)
    p_persist = min(1.0, max(0.05, 1.0 - p_expired))
    notable = p_expired > 0.0 or abs(float(info.get("sigma") or 0.0)) > 0.0
    notable = notable or abs(float(info.get("p_change") or 0.0)) > 0.0
    if row.get("expires_at") is not None or notable:
        row["conf"] = round(float(row.get("conf") or 0.0) * p_persist, 3)
        row["p_persist"] = round(p_persist, 4)
        if info.get("expected_value") is not None and info.get("kind") == "drift":
            row["drift"] = {
                "expected": info.get("expected_value"),
                "sigma": info.get("sigma"),
                "mean_rate": info.get("mean_rate"),
            }


def predict(
    monde: Monde,
    action: Action,
    *,
    execution: dict | None = None,
    now: float | None = None,
    horizon_s: int | None = None,
    stats: dict | None = None,
    passive: Any = None,
) -> dict[str, Any] | None:
    """Prédiction sérialisable, ou ``None`` si l'action est impossible."""
    imagined = imagine(monde, action)
    if not imagined.get("ok"):
        return None
    successor: Monde = imagined["monde"]
    now = time.time() if now is None else float(now)
    horizon = int(horizon_s if horizon_s is not None else HORIZON_S.get(action.name, DEFAULT_HORIZON_S))
    base = prior_for(action.name, execution)
    plan = execution or {}
    model_only = (
        action.name in MACHINE_ACTIONS
        or bool(plan.get("model_only"))
        or (bool(plan) and plan.get("real") is False)
    )
    basis = "prior"
    top = ((stats or {}).get("action_stats") or {}) if not model_only else {}
    effects = ((stats or {}).get("effects") or {}) if not model_only else {}
    if float(top.get("n_model") or 0) >= STATS_MIN_N:
        base = float(top["model_mean"])
        basis = f"stats(n={round(float(top['n_model']))})"
    exec_rel = 1.0
    if float(top.get("n_exec") or 0) >= STATS_MIN_N:
        exec_rel = float(top.get("exec_mean") or 1.0)

    def conf_for(atom: Atom, effect: str) -> float:
        row = effects.get(f"{effect}:{atom.domain}:{atom.pred}") or {}
        if float(row.get("n_model") or 0) >= STATS_MIN_N:
            return float(row["model_mean"])
        return base
    expires = round(now + horizon, 3)
    notes: list[str] = []
    if action.name in MACHINE_ACTIONS:
        notes.append("CPU, RAM et batterie sont observés, pas modifiés : aucun effet prédit.")

    def entry(atom: Atom, conf: float, kind: str) -> dict[str, Any]:
        row = atom_dict(atom)
        row["conf"] = round(conf, 3)
        row["kind"] = kind
        if atom.domain == "physical":
            row["expires_at"] = expires
        return row

    direct_add = {atom_ref(a) for a in action.add}
    direct_del = {atom_ref(a) for a in action.delete}
    expected_add = [entry(a, conf_for(a, "add"), "direct") for a in action.add]
    expected_remove = [entry(a, conf_for(a, "delete"), "direct") for a in action.delete]

    before_keys = {a.key() for a in monde.atoms}
    after_keys = {a.key() for a in successor.atoms}
    derived: list[dict[str, Any]] = []
    for atom in successor.atoms:
        if atom.key() in before_keys or atom_ref(atom) in direct_add:
            continue
        derived.append(entry(atom, base * DERIVED_FACTOR, "derived"))
    for atom in monde.atoms:
        if atom.key() in after_keys or atom_ref(atom) in direct_del:
            continue
        # Une valeur remplacée par un effet direct n'est pas une perte.
        if atom_ref(atom) in direct_add:
            continue
        expected_remove.append(entry(atom, base * DERIVED_FACTOR, "derived"))
    if len(derived) > MAX_DERIVED:
        notes.append(f"{len(derived) - MAX_DERIVED} conséquence(s) dérivée(s) non listée(s).")
        derived = derived[:MAX_DERIVED]

    n_direct = len(expected_add) + len(action.delete)
    p_success = (base * (0.98 ** max(0, n_direct - 1)) if n_direct else base) * exec_rel
    before_atoms = [*action.preconditions, *action.add, *action.delete]
    # Slots des tunables (même inactifs) : valeur au moment de la décision.
    try:
        from world.action_models import get_model

        model = get_model(action.name)
        if model is not None:
            seen_slots = {
                a.args[0]
                for a in before_atoms
                if a.domain == "digital" and a.pred == "slot" and a.args
            }
            for tunable in model.tunables:
                if tunable.slot in seen_slots:
                    continue
                before_atoms.append(Atom("digital", "slot", (tunable.slot,)))
                seen_slots.add(tunable.slot)
    except Exception:
        pass

    # Dérive passive : atomes touchés / préconditions / tunables, si base connue.
    expected_passive: list[dict[str, Any]] = []
    seen_passive: set[tuple] = set()
    current_by_ref: dict[tuple, Any] = {}
    for atom in monde.atoms:
        current_by_ref[atom_ref(atom)] = atom.value
    for atom in before_atoms:
        ref = atom_ref(atom)
        if ref in seen_passive:
            continue
        seen_passive.add(ref)
        cur = current_by_ref.get(ref, atom.value)
        info = _passive_lookup(passive, ref, cur, float(horizon), now)
        if not info:
            continue
        if not str(info.get("basis") or "").startswith("passif("):
            continue
        expected_passive.append(
            {
                "domain": ref[0],
                "pred": ref[1],
                "args": list(ref[2]),
                "current": cur,
                "expected": info.get("expected_value"),
                "sigma": info.get("sigma"),
                "p_change": info.get("p_change"),
                "p_expired": info.get("p_expired"),
                "basis": info.get("basis"),
            }
        )

    # Confiance des effets attendus : persistance / dérive.
    for row in expected_add:
        ref = atom_ref(row)
        cur = row.get("value")
        info = _passive_lookup(passive, ref, cur, float(horizon), now)
        _apply_passive_conf(row, info)

    # Séquence des effets directs (socle chaînes causales S2) — min des conf.
    sequence_meta: dict[str, Any] | None = None
    if expected_add:
        try:
            from world.sequences import combine_confidences

            joint = combine_confidences(row.get("conf") for row in expected_add)
            sequence_meta = {
                "length": len(expected_add),
                "joint_confidence": joint,
                "combine": "min",
            }
        except Exception:
            sequence_meta = None

    out: dict[str, Any] = {
        "version": VERSION,
        "action": action.name,
        "made_at": _iso(now),
        "made_at_ts": round(now, 3),
        "horizon_s": horizon,
        "expires_at": expires,
        "basis": basis,
        "prior": round(prior_for(action.name, execution), 3),
        "model_conf": round(base, 3),
        "stats": dict(top) if (stats or {}).get("has_data") and not model_only else None,
        "p_success": round(p_success, 3),
        "real": not model_only,
        "expected_add": expected_add,
        "expected_derived": derived,
        "expected_remove": expected_remove,
        "expected_passive": expected_passive,
        "before": _before(monde, before_atoms),
        "notes": notes,
    }
    if sequence_meta is not None:
        out["sequence"] = sequence_meta
    return out


def expected_refs(prediction: dict | None) -> set[tuple]:
    """Atomes que la prédiction annonce (ajout, dérivé, retrait)."""
    refs: set[tuple] = set()
    for key in ("expected_add", "expected_derived", "expected_remove"):
        for row in (prediction or {}).get(key) or []:
            if isinstance(row, dict):
                refs.add(atom_ref(row))
    return refs


def conf_of(prediction: dict | None, atom: dict, default: float = 0.8) -> float:
    ref = atom_ref(atom)
    for key in ("expected_add", "expected_remove", "expected_derived"):
        for row in (prediction or {}).get(key) or []:
            if isinstance(row, dict) and atom_ref(row) == ref:
                try:
                    return float(row.get("conf"))
                except (TypeError, ValueError):
                    return default
    if prediction and (prediction.get("model_conf") or prediction.get("prior")) is not None:
        try:
            return float(prediction.get("model_conf") or prediction["prior"])
        except (TypeError, ValueError):
            pass
    return default


def describe(prediction: dict | None, describe_atom) -> list[str]:
    """Lignes « Je m'attends à… » pour le résumé texte du popup."""
    if not prediction:
        return []
    lines = [
        f"Réussite estimée : {round(100 * float(prediction.get('p_success') or 0))} % "
        f"(base : {'a priori' if prediction.get('basis') == 'prior' else prediction.get('basis')})"
    ]
    st = prediction.get("stats") or {}
    if st:
        lines.append(
            f"Historique : réussi {st.get('k_confirmed', 0):g}/{st.get('n_model', 0):g} fois, "
            f"{st.get('k_run_failed', 0):g} échec(s) d'exécution, {st.get('k_rejected', 0):g} refus"
        )
    for row in prediction.get("expected_add") or []:
        lines.append(f"+ {describe_atom(row)} ({round(100 * float(row.get('conf') or 0))} %)")
    for row in prediction.get("expected_remove") or []:
        lines.append(f"− {describe_atom(row)} ({round(100 * float(row.get('conf') or 0))} %)")
    n_der = len(prediction.get("expected_derived") or [])
    if n_der:
        lines.append(f"… et {n_der} conséquence(s) dérivée(s)")
    lines.extend(prediction.get("notes") or [])
    return lines
