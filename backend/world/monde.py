"""Monde commun : une couche d'atomes, trois projections.

Le graphe symbolique et ``DigitalState`` restent les stockages qu'ils sont.
``assemble`` les projette dans un même monde d'atomes ``(domaine, prédicat,
arguments, valeur)``. Une couche physique (capteurs, robot, entités) se
branche sur le même contrat, sans nouveau modèle.

Domaines réservés : ``symbolic``, ``digital``, ``physical``.
Un domaine supplémentaire s'enregistre avec ``register_domain``.

Les actions (``imagine``) ont des préconditions et des effets sur ce monde.
Elles ne persistent rien : le résultat est un successeur hypothétique, à
faire valider (HITL). Le planificateur regex et la file ``world/ops.py``
ne sont pas remplacés ici.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable

from core.compare import canon_op, holds_number
from core.infer import infer_all
from core.write_guard import new_contradictions

DOMAINS = ("symbolic", "digital", "physical")

# Vocabulaire attendu côté physique. Un prédicat hors liste est quand même
# projeté : la couche future n'est pas fermée.
PHYSICAL_PREDICATES = ("entity", "pose", "contact", "sensor")

Projector = Callable[[Any], list["Atom"]]
_EXTRA: dict[str, Projector] = {}


@dataclass(frozen=True)
class Atom:
    """Fait du monde commun.

    ``value is None`` : pas de charge. ``cmp`` est une précondition numérique
    (``eq`` ``ne`` ``gt`` ``ge`` ``lt`` ``le`` ``range``). ``range`` lit
    ``value`` comme borne basse et ``high`` comme borne haute, inclusives.

    ``confidence`` (0–1) est optionnelle : ``None`` = non spécifiée
    (télémétrie / trust plus tard). Elle n'entre pas dans l'égalité ni
    ``key()`` : deux atomes qui ne diffèrent que par la confiance restent
    le même fait pour ``holds`` / dédoublonnage.
    """

    domain: str
    pred: str
    args: tuple[str, ...]
    value: str | None = None
    cmp: str | None = None
    high: str | None = None
    confidence: float | None = field(default=None, compare=False)

    def key(self) -> tuple:
        return (self.domain, self.pred, self.args, self.value, self.cmp, self.high)


def _canon_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _canon_confidence(raw: Any) -> float | None:
    """Confiance ∈ [0, 1], ou ``None`` si absente / invalide."""
    if raw is None or raw == "":
        return None
    try:
        conf = float(raw)
    except (TypeError, ValueError):
        return None
    if conf != conf:  # NaN
        return None
    return max(0.0, min(1.0, conf))


def register_domain(name: str, projector: Projector) -> None:
    """Point d'extension. ``symbolic``, ``digital`` et ``physical`` sont fixes."""
    if name in DOMAINS:
        raise ValueError(f"domaine réservé : {name}")
    if not name or not name.replace("_", "").isalnum():
        raise ValueError("nom de domaine invalide")
    _EXTRA[name] = projector


def unregister_domain(name: str) -> None:
    _EXTRA.pop(name, None)


def _graph_sets(graph: dict | None) -> dict[str, set]:
    g = graph or {}
    return {
        "subsets": set(g.get("subsets") or set()),
        "instances": set(g.get("instances") or set()),
        "set_ops": set(g.get("set_ops") or set()),
        "decls": set(g.get("decls") or set()),
        "pairs": set(g.get("pairs") or set()),
        "rules": set(g.get("rules") or set()),
        "negatives": set(g.get("negatives") or set()),
    }


def _infer(graph: dict) -> dict:
    return infer_all(
        graph["subsets"],
        graph["instances"],
        graph["set_ops"],
        graph["decls"],
        graph["pairs"],
        graph["rules"],
        graph["negatives"],
        backend="python",
    )


def project_symbolic(inferred: dict) -> list[Atom]:
    atoms: list[Atom] = []
    for child, parent in inferred.get("subsets") or ():
        atoms.append(Atom("symbolic", "subset", (str(child), str(parent))))
    for element, set_name in inferred.get("instances") or ():
        atoms.append(Atom("symbolic", "in", (str(element), str(set_name))))
    for rel, left, right in inferred.get("pairs") or ():
        atoms.append(Atom("symbolic", "link", (str(rel), str(left), str(right))))
    for element, set_name in inferred.get("neg_instances") or ():
        atoms.append(Atom("symbolic", "not_in", (str(element), str(set_name))))
    for child, parent in inferred.get("neg_subsets") or ():
        atoms.append(Atom("symbolic", "not_subset", (str(child), str(parent))))
    for eq in inferred.get("equivalences") or ():
        sets = tuple(str(s) for s in eq.get("sets") or ())
        if sets:
            atoms.append(Atom("symbolic", "equiv", sets))
    return atoms


def project_digital(state: dict | None) -> list[Atom]:
    """Un slot observé devient ``slot(id) = valeur``. Slot vide : ignoré."""
    if not state:
        return []
    atoms: list[Atom] = []
    slots = state.get("slots") or {}
    for sid in sorted(slots):
        slot = slots[sid] or {}
        if not isinstance(slot, dict):
            continue
        value = slot.get("value")
        slot_conf = _canon_confidence(slot.get("confidence"))
        if value is None and not slot_conf:
            continue
        atoms.append(
            Atom(
                "digital",
                "slot",
                (str(sid),),
                _canon_value(value),
                confidence=slot_conf,
            )
        )
    return atoms


def project_physical(
    observations: list[dict] | None, now: float | None = None
) -> list[Atom]:
    """Observations déjà normalisées. Aucun capteur n'est lu ici.

    Une ligne avec ``expires_at`` dépassé n'est pas projetée : le raisonnement
    ne voit que les faits physiques encore valides.
    """
    from world.physical_sensors import is_live

    atoms: list[Atom] = []
    for row in observations or []:
        if not isinstance(row, dict):
            continue
        if not is_live(row, now):
            continue
        pred = str(row.get("pred") or "").strip()
        if not pred:
            continue
        args = tuple(str(a) for a in (row.get("args") or ()))
        atoms.append(
            Atom(
                "physical",
                pred,
                args,
                _canon_value(row.get("value")),
                confidence=_canon_confidence(row.get("confidence")),
            )
        )
    return atoms


@dataclass
class Monde:
    """Instantané du monde commun. Les sources brutes servent à ré-inférer."""

    atoms: tuple[Atom, ...]
    equivalences: tuple[dict, ...]
    inconsistencies: tuple[dict, ...]
    symbolic: dict
    digital: dict | None
    physical: tuple[dict, ...]
    extra: dict

    def holds(self, atom: Atom) -> bool:
        """Vrai si l'atome est projeté.

        Sans ``cmp`` (ou ``eq``) : égalité de la charge, ou charge ignorée
        si ``value is None``. Avec un seuil, la charge observée est un nombre.
        """
        kind = None
        if atom.cmp:
            kind = canon_op(atom.cmp)
        elif atom.value is not None:
            kind = "eq"
        for got in self.atoms:
            if got.domain != atom.domain or got.pred != atom.pred:
                continue
            if got.args != atom.args:
                continue
            if kind is None:
                return True
            if kind == "eq" and atom.cmp is None:
                if got.value == atom.value:
                    return True
                continue
            if holds_number(got.value, kind, atom.value, atom.high):
                return True
        return False

    def domain(self, name: str) -> tuple[Atom, ...]:
        return tuple(a for a in self.atoms if a.domain == name)


def _sort_atoms(atoms: list[Atom]) -> tuple[Atom, ...]:
    return tuple(sorted(set(atoms), key=lambda a: a.key()))


def assemble(
    *,
    graph: dict | None = None,
    digital: dict | None = None,
    physical: list[dict] | None = None,
    extra: dict[str, Any] | None = None,
    now: float | None = None,
) -> Monde:
    """Projette les sources fournies. Aucune lecture disque ni réseau."""
    raw = _graph_sets(graph)
    inferred = _infer(raw) if graph is not None else {
        "subsets": set(),
        "instances": set(),
        "pairs": set(),
        "neg_instances": set(),
        "neg_subsets": set(),
        "equivalences": [],
        "inconsistencies": [],
    }
    atoms: list[Atom] = []
    if graph is not None:
        atoms.extend(project_symbolic(inferred))
    atoms.extend(project_digital(digital))
    phys = [dict(row) for row in (physical or []) if isinstance(row, dict)]
    atoms.extend(project_physical(phys, now))
    extra = dict(extra or {})
    for name, source in extra.items():
        projector = _EXTRA.get(name)
        if projector is None:
            raise KeyError(f"domaine non enregistré : {name}")
        atoms.extend(projector(source))
    return Monde(
        atoms=_sort_atoms(atoms),
        equivalences=tuple(inferred.get("equivalences") or ()),
        inconsistencies=tuple(inferred.get("inconsistencies") or ()),
        symbolic=raw if graph is not None else _graph_sets(None),
        digital=deepcopy(digital) if digital is not None else None,
        physical=tuple(phys),
        extra=extra,
    )


def assemble_live(user_id: str) -> Monde:
    """Lecture Postgres/Neo4j + DigitalState. Réservé à l'appel explicite."""
    from core.relations_graph import get_full_graph
    from world.digital_state import build_digital_state
    from world.physical_sensors import live_facts

    return assemble(
        graph=get_full_graph(user_id),
        digital=build_digital_state(user_id),
        physical=live_facts(user_id),
    )


def assemble_observed(user_id: str) -> Monde:
    """Monde observé pour comparer avant / après une action.

    Comme ``assemble_live``, mais l'état numérique vient du cache
    ``world.continuous`` (pas de reconstruction complète, qui relit machine,
    mails et agenda). Chaque source absente est simplement omise.
    """
    graph = None
    digital = None
    physical: list[dict] = []
    try:
        from core.relations_graph import get_full_graph

        graph = get_full_graph(user_id)
    except Exception:
        graph = None
    try:
        import world.continuous as cont

        cached = cont.get_cached_state(user_id)
        digital = cached if isinstance(cached, dict) else None
    except Exception:
        digital = None
    try:
        from world.physical_sensors import live_facts

        physical = live_facts(user_id)
    except Exception:
        physical = []
    return assemble(graph=graph, digital=digital, physical=physical)


@dataclass(frozen=True)
class Action:
    """Préconditions et effets sur le monde commun. Pas d'exécution."""

    name: str
    preconditions: tuple[Atom, ...] = ()
    add: tuple[Atom, ...] = ()
    delete: tuple[Atom, ...] = ()


def applicable(monde: Monde, action: Action) -> tuple[bool, list[Atom]]:
    missing = [atom for atom in action.preconditions if not monde.holds(atom)]
    return (not missing), missing


def _effect_on_symbolic(raw: dict, atom: Atom, *, remove: bool) -> None:
    if atom.domain != "symbolic":
        return
    if atom.pred == "in" and len(atom.args) == 2:
        target = raw["instances"]
        fact = (atom.args[0], atom.args[1])
    elif atom.pred == "subset" and len(atom.args) == 2:
        target = raw["subsets"]
        fact = (atom.args[0], atom.args[1])
    elif atom.pred == "link" and len(atom.args) == 3:
        target = raw["pairs"]
        fact = (atom.args[0], atom.args[1], atom.args[2])
    elif atom.pred == "not_in" and len(atom.args) == 2:
        target = raw["negatives"]
        fact = ("not_instance", atom.args[0], atom.args[1])
    elif atom.pred == "not_subset" and len(atom.args) == 2:
        target = raw["negatives"]
        fact = ("not_subset", atom.args[0], atom.args[1])
    else:
        return
    if remove:
        target.discard(fact)
    else:
        target.add(fact)


def _effect_on_digital(state: dict | None, atom: Atom, *, remove: bool) -> dict | None:
    if atom.domain != "digital" or atom.pred != "slot" or len(atom.args) != 1:
        return state
    state = deepcopy(state) if state is not None else {"slots": {}}
    slots = state.setdefault("slots", {})
    sid = atom.args[0]
    slot = dict(slots.get(sid) or {"id": sid, "confidence": 1.0})
    if remove:
        slot["value"] = None
        slot["confidence"] = 0.0
    else:
        slot["value"] = atom.value
        slot["confidence"] = 1.0
        slot["id"] = sid
    slots[sid] = slot
    return state


def _effect_on_physical(rows: list[dict], atom: Atom, *, remove: bool) -> None:
    if atom.domain != "physical":
        return
    def _same(row: dict) -> bool:
        args = tuple(str(a) for a in (row.get("args") or ()))
        return str(row.get("pred") or "") == atom.pred and args == atom.args

    if remove:
        rows[:] = [row for row in rows if not _same(row)]
        return
    kept = [row for row in rows if not _same(row)]
    kept.append(
        {
            "pred": atom.pred,
            "args": list(atom.args),
            "value": atom.value,
        }
    )
    rows[:] = kept


def imagine(monde: Monde, action: Action) -> dict:
    """Successeur hypothétique. ``written`` reste faux : rien n'est persisté.

    Une effet qui introduirait une contradiction ∈/∉ ou ⊆/⊄ est refusé,
    le monde de départ est inchangé.
    """
    ok, missing = applicable(monde, action)
    if not ok:
        return {
            "ok": False,
            "written": False,
            "hitl": "not_applicable",
            "error": "préconditions non satisfaites",
            "missing": [
                {"domain": a.domain, "pred": a.pred, "args": list(a.args), "value": a.value}
                for a in missing
            ],
        }
    raw = _graph_sets(monde.symbolic)
    digital = deepcopy(monde.digital) if monde.digital is not None else None
    physical = [dict(row) for row in monde.physical]
    extra = dict(monde.extra)
    for atom in action.delete:
        _effect_on_symbolic(raw, atom, remove=True)
        digital = _effect_on_digital(digital, atom, remove=True)
        _effect_on_physical(physical, atom, remove=True)
    for atom in action.add:
        _effect_on_symbolic(raw, atom, remove=False)
        digital = _effect_on_digital(digital, atom, remove=False)
        _effect_on_physical(physical, atom, remove=False)
    fresh = new_contradictions(monde.symbolic, raw)
    if fresh:
        detail = fresh[0]
        return {
            "ok": False,
            "written": False,
            "refused": True,
            "hitl": "contradiction",
            "error": "effet refusé : contradiction",
            "contradictions": fresh,
            "detail": detail,
        }
    successor = assemble(
        graph=raw,
        digital=digital,
        physical=physical,
        extra=extra,
    )
    return {
        "ok": True,
        "written": False,
        "hitl": "pending",
        "action": action.name,
        "monde": successor,
    }
