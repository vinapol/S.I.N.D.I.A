"""Comparaison prédit / observé après une action approuvée.

Entrées : la prédiction (``world.prediction.predict``), les vérifications
atome par atome (``world.executors._judge``), les mondes observés avant et
après l'exécution, et le résultat brut de ``run``.

Classes :

- ``confirmed`` : tout ce qui est vérifiable est conforme ;
- ``partial`` : une partie seulement ;
- ``contradicted`` : rien de vérifiable n'est conforme ;
- ``unverifiable`` : rien n'a pu être observé (modèle seulement, pas de capteur) ;
- ``run_failed`` : l'exécution elle-même a échoué. Ce n'est pas une erreur de
  prédiction, mais ça compte pour la fiabilité d'exécution.

Les effets de bord sont les changements observés entre avant et après, moins
ce qui était annoncé (direct ou dérivé), moins les flux d'observation seule
(faits physiques à durée de validité, CPU/RAM/disque, heure, réseau).
Parmi le reste, la dynamique passive peut expliquer un changement
(``passive_changes``) : seuls les ``caused`` restent des effets de bord.

Un check ``contradicted`` expliqué par la dérive / TTL devient
``drift_explained`` (``ok is None``) : ignoré par la classification et la
surprise, sans changer les valeurs possibles de ``status`` côté outcome.

La surprise est en bits : ``-log2(p_obs)`` par atome vérifiable, avec
``p_obs = conf`` si conforme et ``1 - conf`` sinon, plus 1 bit par effet de
bord (au plus 3). Tout est déterministe.
"""

from __future__ import annotations

import math
from typing import Any

from world.monde import Atom, Monde
from world.prediction import atom_ref, conf_of, expected_refs

CLASSES = ("confirmed", "partial", "contradicted", "unverifiable", "run_failed")

# Slots numériques qui bougent seuls : jamais un effet de bord d'une action.
OBSERVATION_ONLY_SLOT_PREFIXES = ("machine.", "time.", "network.", "battery.", "batterie.")
P_MIN, P_MAX = 0.05, 0.95
MAX_SIDE_BITS = 3.0
MAX_SIDE_LISTED = 20

_LABELS = {
    "confirmed": "Conforme à la prédiction",
    "partial": "Partiellement conforme",
    "contradicted": "Contredit la prédiction",
    "unverifiable": "Non vérifiable",
    "run_failed": "Échec d'exécution",
}


def is_observation_only(atom: dict) -> bool:
    domain = str(atom.get("domain") or "")
    if domain == "physical":
        return True
    if domain == "digital" and str(atom.get("pred") or "") == "slot":
        args = atom.get("args") or []
        sid = str(args[0]) if args else ""
        return sid.startswith(OBSERVATION_ONLY_SLOT_PREFIXES)
    return False


def _atom_row(atom: Atom) -> dict[str, Any]:
    out: dict[str, Any] = {
        "domain": atom.domain,
        "pred": atom.pred,
        "args": list(atom.args),
        "value": atom.value,
    }
    if atom.confidence is not None:
        out["confidence"] = atom.confidence
    return out


def _call_explains(
    passive: Any,
    before: dict,
    after: dict | None,
    dt_s: float,
) -> dict | None:
    if passive is None:
        return None
    try:
        if callable(passive):
            return passive(before, after, dt_s)
        if isinstance(passive, dict):
            key = (atom_ref(before), atom_ref(after) if after else None, round(float(dt_s), 3))
            hit = passive.get(key)
            if hit is not None:
                return hit
            # Forme libre : {(domain, pred, args_key): explanation}
            ref = atom_ref(before)
            return passive.get(ref) or passive.get(f"{ref[0]}:{ref[1]}:{':'.join(ref[2])}")
    except Exception:
        return None
    return None


def classify_side_effects(
    before: Monde | None,
    after: Monde | None,
    prediction: dict | None,
    checks: list[dict] | None = None,
    *,
    passive: Any = None,
    dt_s: float | None = None,
) -> tuple[list[dict[str, Any]] | None, list[dict[str, Any]]]:
    """Changements non annoncés, séparés en causés / passifs.

    Retourne ``(caused_or_None, passive_changes)``. ``None`` pour caused si
    avant/après manquent (effets de bord non vérifiés).
    """
    if before is None or after is None:
        return None, []
    announced = expected_refs(prediction)
    for check in checks or []:
        atom = check.get("atom")
        if isinstance(atom, dict):
            announced.add(atom_ref(atom))
    b = {a.key(): a for a in before.atoms}
    a = {x.key(): x for x in after.atoms}
    b_by_ref: dict[tuple, Atom] = {}
    for atom in before.atoms:
        b_by_ref[atom_ref(atom)] = atom
    a_by_ref: dict[tuple, Atom] = {}
    for atom in after.atoms:
        a_by_ref[atom_ref(atom)] = atom

    raw: list[dict[str, Any]] = []
    for change, keys, src in (("added", a.keys() - b.keys(), a), ("removed", b.keys() - a.keys(), b)):
        for key in sorted(keys):
            atom = src[key]
            row = {
                "domain": atom.domain,
                "pred": atom.pred,
                "args": list(atom.args),
                "value": atom.value,
                "change": change,
            }
            if is_observation_only(row) or atom_ref(row) in announced:
                continue
            raw.append(row)
    added = {atom_ref(r) for r in raw if r["change"] == "added"}
    raw = [r for r in raw if r["change"] == "added" or atom_ref(r) not in added]

    caused: list[dict[str, Any]] = []
    passive_changes: list[dict[str, Any]] = []
    dt = 0.0 if dt_s is None else max(0.0, float(dt_s))
    for row in raw:
        ref = atom_ref(row)
        before_atom = b_by_ref.get(ref)
        after_atom = a_by_ref.get(ref)
        before_row = _atom_row(before_atom) if before_atom is not None else {
            "domain": row["domain"],
            "pred": row["pred"],
            "args": list(row["args"]),
            "value": None if row["change"] == "added" else row.get("value"),
        }
        after_row = _atom_row(after_atom) if after_atom is not None else (
            None
            if row["change"] == "removed"
            else {
                "domain": row["domain"],
                "pred": row["pred"],
                "args": list(row["args"]),
                "value": row.get("value"),
            }
        )
        expl = _call_explains(passive, before_row, after_row, dt)
        if expl:
            passive_changes.append(
                {
                    "domain": row["domain"],
                    "pred": row["pred"],
                    "args": list(row["args"]),
                    "before": before_row.get("value"),
                    "after": None if after_row is None else after_row.get("value"),
                    "kind": expl.get("kind"),
                    "p": expl.get("p"),
                }
            )
        else:
            caused.append(row)
    return caused, passive_changes


def side_effects(
    before: Monde | None,
    after: Monde | None,
    prediction: dict | None,
    checks: list[dict] | None = None,
    *,
    passive: Any = None,
    dt_s: float | None = None,
) -> list[dict[str, Any]] | None:
    """Changements non annoncés causés (compatibilité). ``None`` si avant/après manquent."""
    caused, _ = classify_side_effects(
        before, after, prediction, checks, passive=passive, dt_s=dt_s
    )
    return caused


def _clip(p: float) -> float:
    return min(P_MAX, max(P_MIN, p))


def surprise_bits(
    checks: list[dict],
    prediction: dict | None,
    *,
    n_side: int = 0,
    run_failed: bool = False,
) -> float:
    if run_failed:
        p = float((prediction or {}).get("p_success") or 0.5)
        return round(-math.log2(_clip(1.0 - p)), 3)
    bits: list[float] = []
    for check in checks:
        ok = check.get("ok")
        if ok is None:
            continue
        conf = check.get("conf")
        if conf is None:
            conf = conf_of(prediction, check.get("atom") or {})
        p_obs = float(conf) if ok else 1.0 - float(conf)
        bits.append(-math.log2(_clip(p_obs)))
    base = sum(bits) / len(bits) if bits else 0.0
    return round(base + min(MAX_SIDE_BITS, float(n_side)), 3)


def classify(checks: list[dict], *, run_failed: bool = False, model_only: bool = False) -> str:
    if run_failed:
        return "run_failed"
    if model_only:
        return "unverifiable"
    verifiable = [c for c in checks if c.get("ok") is not None]
    if not verifiable:
        return "unverifiable"
    n_ok = sum(1 for c in verifiable if c["ok"])
    if n_ok == len(verifiable):
        return "confirmed"
    if n_ok:
        return "partial"
    return "contradicted"


def _mark_drift_explained(
    checks: list[dict],
    *,
    passive: Any,
    dt_s: float | None,
    before: Monde | None,
    after: Monde | None,
) -> int:
    """Passe les ``contradicted`` explicables en ``drift_explained`` (ok=None)."""
    if passive is None:
        return 0
    dt = 0.0 if dt_s is None else max(0.0, float(dt_s))
    b_by_ref: dict[tuple, Atom] = {}
    if before is not None:
        for atom in before.atoms:
            b_by_ref[atom_ref(atom)] = atom
    a_by_ref: dict[tuple, Atom] = {}
    if after is not None:
        for atom in after.atoms:
            a_by_ref[atom_ref(atom)] = atom
    n = 0
    for check in checks:
        if check.get("verdict") != "contradicted" or check.get("ok") is not False:
            continue
        atom = check.get("atom")
        if not isinstance(atom, dict):
            continue
        ref = atom_ref(atom)
        before_atom = b_by_ref.get(ref)
        after_atom = a_by_ref.get(ref)
        # Valeur attendue (prédiction) vs observée.
        before_row = {
            "domain": atom.get("domain"),
            "pred": atom.get("pred"),
            "args": list(atom.get("args") or []),
            "value": atom.get("value") if before_atom is None else before_atom.value,
        }
        # Si le fait physique a disparu → TTL.
        if after_atom is None and str(atom.get("domain") or "") == "physical":
            after_row = None
        elif after_atom is not None:
            after_row = _atom_row(after_atom)
        else:
            # Observé via check (slot numérique, etc.).
            after_row = {
                "domain": atom.get("domain"),
                "pred": atom.get("pred"),
                "args": list(atom.get("args") or []),
                "value": check.get("observed"),
            }
        # Pour la dérive : before = valeur prédite / avant, after = observé.
        # On tente aussi expected → observed directement.
        candidates = [
            (before_row, after_row),
            (
                {
                    "domain": atom.get("domain"),
                    "pred": atom.get("pred"),
                    "args": list(atom.get("args") or []),
                    "value": check.get("expected"),
                },
                {
                    "domain": atom.get("domain"),
                    "pred": atom.get("pred"),
                    "args": list(atom.get("args") or []),
                    "value": check.get("observed"),
                },
            ),
        ]
        expl = None
        for b_row, a_row in candidates:
            expl = _call_explains(passive, b_row, a_row, dt)
            if expl:
                break
        if not expl:
            continue
        check["verdict"] = "drift_explained"
        check["ok"] = None
        check["explained_by"] = {"kind": expl.get("kind"), "p": expl.get("p")}
        n += 1
    return n


def compare(
    prediction: dict | None,
    checks: list[dict] | None,
    *,
    before: Monde | None = None,
    after: Monde | None = None,
    run: dict | None = None,
    model_only: bool = False,
    passive: Any = None,
    dt_s: float | None = None,
    user_id: str | None = None,
    action: str | None = None,
) -> dict[str, Any]:
    checks = list(checks or [])
    n_drift = _mark_drift_explained(
        checks, passive=passive, dt_s=dt_s, before=before, after=after
    )
    run_failed = bool(run) and run.get("ok") is False
    klass = classify(checks, run_failed=run_failed, model_only=model_only)
    side, passive_changes = classify_side_effects(
        before, after, prediction, checks, passive=passive, dt_s=dt_s
    )
    n_side = len(side or [])
    verdicts = [str(c.get("verdict") or "") for c in checks]
    out = {
        "class": klass,
        "label": _LABELS[klass],
        "surprise_bits": surprise_bits(
            checks, prediction, n_side=n_side, run_failed=run_failed
        ),
        "n_confirmed": verdicts.count("confirmed"),
        "n_contradicted": verdicts.count("contradicted"),
        "n_missing": verdicts.count("missing"),
        "n_unverifiable": verdicts.count("unverifiable"),
        "n_drift_explained": n_drift,
        "side_effects": bool(side),
        "side_effects_checked": side is not None,
        "side_effect_atoms": (side or [])[:MAX_SIDE_LISTED],
        "passive_changes": passive_changes[:MAX_SIDE_LISTED],
        "n_passive": len(passive_changes),
        "p_success": (prediction or {}).get("p_success"),
        "basis": (prediction or {}).get("basis"),
        "predicted": prediction is not None,
    }
    # S1 — télémétrie (no-op si SELF_IMPROVE_ENABLED=0)
    if user_id:
        try:
            from self_improve.telemetry import record_compare_outcome

            latency_ms = None if dt_s is None else float(dt_s) * 1000.0
            record_compare_outcome(
                user_id,
                out,
                module="compare_outcome",
                action=action,
                latency_ms=latency_ms,
            )
        except Exception:
            pass
    return out
