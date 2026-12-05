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

La surprise est en bits : ``-log2(p_obs)`` par atome vérifiable, avec
``p_obs = conf`` si conforme et ``1 - conf`` sinon, plus 1 bit par effet de
bord (au plus 3). Tout est déterministe.
"""

from __future__ import annotations

import math
from typing import Any

from world.monde import Monde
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


def side_effects(
    before: Monde | None,
    after: Monde | None,
    prediction: dict | None,
    checks: list[dict] | None = None,
) -> list[dict[str, Any]] | None:
    """Changements non annoncés. ``None`` si avant/après manquent."""
    if before is None or after is None:
        return None
    announced = expected_refs(prediction)
    for check in checks or []:
        atom = check.get("atom")
        if isinstance(atom, dict):
            announced.add(atom_ref(atom))
    b = {a.key(): a for a in before.atoms}
    a = {x.key(): x for x in after.atoms}
    out: list[dict[str, Any]] = []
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
            out.append(row)
    # Une valeur remplacée apparaît en « added » et « removed » : on garde l'ajout.
    added = {atom_ref(r) for r in out if r["change"] == "added"}
    out = [r for r in out if r["change"] == "added" or atom_ref(r) not in added]
    return out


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


def compare(
    prediction: dict | None,
    checks: list[dict] | None,
    *,
    before: Monde | None = None,
    after: Monde | None = None,
    run: dict | None = None,
    model_only: bool = False,
) -> dict[str, Any]:
    checks = list(checks or [])
    run_failed = bool(run) and run.get("ok") is False
    klass = classify(checks, run_failed=run_failed, model_only=model_only)
    side = side_effects(before, after, prediction, checks)
    n_side = len(side or [])
    verdicts = [str(c.get("verdict") or "") for c in checks]
    out: dict[str, Any] = {
        "class": klass,
        "label": _LABELS[klass],
        "surprise_bits": surprise_bits(
            checks, prediction, n_side=n_side, run_failed=run_failed
        ),
        "n_confirmed": verdicts.count("confirmed"),
        "n_contradicted": verdicts.count("contradicted"),
        "n_missing": verdicts.count("missing"),
        "n_unverifiable": verdicts.count("unverifiable"),
        "side_effects": bool(side),
        "side_effects_checked": side is not None,
        "side_effect_atoms": (side or [])[:MAX_SIDE_LISTED],
        "p_success": (prediction or {}).get("p_success"),
        "basis": (prediction or {}).get("basis"),
        "predicted": prediction is not None,
    }
    return out
