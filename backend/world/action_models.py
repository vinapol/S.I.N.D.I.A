"""Catalogue déclaratif des modèles d'action (phase D).

Un ``ActionModel`` décrit l'exécuteur, son prior, son horizon et les
seuils réglables (``Tunable``) sur des slots numériques. ``default=None``
signifie inactif : aucune précondition n'est ajoutée tant que l'humain
n'a pas approuvé une valeur (sinon ``Monde.holds`` échouerait sur un
slot absent et casserait les actions actuelles).

CPU, RAM, disque, batterie et réseau restent des observations : ils
peuvent conditionner une action, jamais en être l'effet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from world.monde import Action, Atom

OBSERVATION_SLOT_PREFIXES = ("machine.", "network.", "battery.", "time.")

# Priors et horizons historiques (source unique ; ``prediction`` les relit).
_DEFAULT_HORIZON_S = 60


@dataclass(frozen=True)
class Tunable:
    """Seuil réglable sur un slot numérique du monde digital."""

    key: str
    slot: str
    cmp: str
    default: float | None = None
    min_value: float = 0.0
    max_value: float = 100.0
    max_step: float = 25.0
    unit_fr: str = ""


@dataclass(frozen=True)
class ActionModel:
    """Modèle déclaratif d'une action exécutable (hors métriques machine)."""

    name: str
    executor: str
    horizon_s: int
    prior: float
    preconditions: tuple[Atom, ...] = ()
    tunables: tuple[Tunable, ...] = ()

    def check_effects(self, add: tuple[Atom, ...] = (), delete: tuple[Atom, ...] = ()) -> None:
        """Refuse tout effet sur un slot d'observation pure."""
        refuse_observation_effects(add, delete)


def refuse_observation_effects(
    add: tuple[Atom, ...] | list[Atom] = (),
    delete: tuple[Atom, ...] | list[Atom] = (),
) -> None:
    """Lève ``ValueError`` si un effet touche machine/network/battery/time."""
    for atom in (*add, *delete):
        if atom.domain != "digital" or atom.pred != "slot" or not atom.args:
            continue
        sid = str(atom.args[0])
        if sid.startswith(OBSERVATION_SLOT_PREFIXES):
            raise ValueError(
                f"effet interdit sur observation : {sid} "
                "(CPU, RAM, réseau, batterie et heure sont observés, pas modifiés)"
            )


def _t(
    key: str,
    slot: str,
    cmp: str,
    *,
    min_value: float,
    max_value: float,
    unit_fr: str,
    max_step: float | None = None,
) -> Tunable:
    span = float(max_value) - float(min_value)
    step = float(max_step) if max_step is not None else min(25.0, max(1.0, span * 0.25))
    return Tunable(
        key=key,
        slot=slot,
        cmp=cmp,
        default=None,
        min_value=min_value,
        max_value=max_value,
        max_step=step,
        unit_fr=unit_fr,
    )


def _model(
    name: str,
    prior: float,
    horizon_s: int = _DEFAULT_HORIZON_S,
    tunables: tuple[Tunable, ...] = (),
) -> ActionModel:
    return ActionModel(
        name=name,
        executor=name,
        horizon_s=horizon_s,
        prior=prior,
        preconditions=(),
        tunables=tunables,
    )


_RAM = _t("ram_max", "machine.ram_pct", "lt", min_value=10.0, max_value=95.0, unit_fr="%")
_CPU = _t("cpu_max", "machine.cpu_pct", "lt", min_value=10.0, max_value=95.0, unit_fr="%")
_MAILS = _t(
    "pending_max",
    "mail.pending_total",
    "le",
    min_value=1.0,
    max_value=500.0,
    unit_fr="mails",
)

CATALOG: dict[str, ActionModel] = {
    m.name: m
    for m in (
        _model("ajouter_fait", 0.9),
        _model("corriger_fait", 0.85),
        _model("verifier_fait", 0.7, horizon_s=60),
        _model("classer_mails", 0.6, tunables=(_MAILS,)),
        _model("archiver_mails", 0.85, tunables=(_MAILS,)),
        _model("etiqueter_mails", 0.8, tunables=(_MAILS,)),
        _model("creer_note", 0.95),
        _model("deplacer_fichier", 0.9),
        _model("resumer_document", 0.75, horizon_s=120),
        _model("creer_rappel", 0.85),
        _model("supprimer_rappel", 0.85),
        _model("explorer_code", 0.8, horizon_s=600, tunables=(_CPU,)),
        _model("lancer_tests", 0.7, horizon_s=300, tunables=(_RAM,)),
    )
}


def get_model(name: str) -> ActionModel | None:
    return CATALOG.get(name)


def catalog_priors() -> dict[str, float]:
    return {name: m.prior for name, m in CATALOG.items()}


def catalog_horizons(*, default_s: int = _DEFAULT_HORIZON_S) -> dict[str, int]:
    """Horizons non triviaux seulement (même forme que l'ancien ``HORIZON_S``)."""
    return {
        name: m.horizon_s
        for name, m in CATALOG.items()
        if m.horizon_s != default_s
    }


def load_params(user_id: str | None) -> dict[tuple[str, str], dict[str, Any]]:
    """Valeurs approuvées / refusées, indexées par ``(action, tunable_key)``."""
    try:
        from world.threshold_learning import list_params

        rows = list_params(user_id)
    except Exception:
        return {}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        out[(str(row["action"]), str(row["tunable_key"]))] = row
    return out


def _active_value(
    model: ActionModel,
    tunable: Tunable,
    params: dict[tuple[str, str], dict[str, Any]],
    override: dict[str, Any] | None,
) -> float | None:
    if override and tunable.key in override and override[tunable.key] is not None:
        return float(override[tunable.key])
    row = params.get((model.name, tunable.key))
    if row and str(row.get("status") or "") == "active" and row.get("value") is not None:
        return float(row["value"])
    if tunable.default is not None:
        return float(tunable.default)
    return None


def build_action(
    name: str,
    *,
    add: tuple[Atom, ...] = (),
    delete: tuple[Atom, ...] = (),
    user_id: str | None = None,
    params: dict[str, Any] | None = None,
) -> Action:
    """Instancie une ``Action`` depuis le catalogue + effets fournis.

    Les préconditions des tunables actifs (valeur approuvée, sinon
    ``default`` s'il n'est pas ``None``) sont ajoutées. Sans valeur, rien.
    """
    refuse_observation_effects(add, delete)
    model = CATALOG.get(name)
    if model is None:
        raise ValueError(f"modèle d'action inconnu : {name}")
    model.check_effects(add, delete)
    stored = load_params(user_id) if user_id else {}
    pre: list[Atom] = list(model.preconditions)
    for tunable in model.tunables:
        value = _active_value(model, tunable, stored, params)
        if value is None:
            continue
        pre.append(
            Atom(
                "digital",
                "slot",
                (tunable.slot,),
                _canon_num(value),
                cmp=tunable.cmp,
            )
        )
    return Action(name, preconditions=tuple(pre), add=tuple(add), delete=tuple(delete))


def _canon_num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def slot_label_fr(slot: str) -> str:
    """Libellé court pour le popup et les steps d'aperçu."""
    labels = {
        "machine.ram_pct": "RAM utilisée",
        "machine.cpu_pct": "CPU",
        "mail.pending_total": "mails en attente",
    }
    return labels.get(slot, slot)


def cmp_symbol(cmp: str) -> str:
    return {"lt": "<", "le": "≤", "gt": ">", "ge": "≥", "eq": "=", "ne": "≠"}.get(cmp, cmp)
