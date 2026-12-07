"""Séquences d'atomes : chaînes causales multi-étapes (socle S2).

Une ``AtomSequence`` ordonne des faits du monde commun et porte une
confiance jointe. Pour une chaîne A→B→C, on combine les confidences
individuelles par **minimum** (choix conservateur) : un maillon faible
limite toute la chaîne. Le produit serait plus pessimiste encore et
pénaliserait les longues chaînes même avec des maillons solides.

``None`` sur un atome = confiance non spécifiée. Si tous les atomes sont
non spécifiés, la confiance jointe reste ``None``. Si au moins une
confiance est connue, les ``None`` sont ignorés pour le ``min`` (on ne
force pas 0).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Literal

from world.monde import Atom
from world.prediction import atom_dict

CombineMode = Literal["min", "product"]


def combine_confidences(
    confidences: Iterable[float | None],
    *,
    mode: CombineMode = "min",
) -> float | None:
    """Confiance jointe d'une chaîne.

    - ``min`` (défaut) : conservateur pour les chaînes causales.
    - ``product`` : indépendance approximative (plus sévère sur la longueur).
    """
    known = [float(c) for c in confidences if c is not None]
    if not known:
        return None
    clamped = [max(0.0, min(1.0, c)) for c in known]
    if mode == "product":
        joint = 1.0
        for c in clamped:
            joint *= c
        return round(joint, 6)
    return round(min(clamped), 6)


@dataclass(frozen=True)
class AtomSequence:
    """Suite ordonnée d'atomes + confiance jointe (min par défaut)."""

    atoms: tuple[Atom, ...]
    joint_confidence: float | None = None
    combine: CombineMode = "min"

    def __post_init__(self) -> None:
        if self.joint_confidence is None and self.atoms:
            object.__setattr__(
                self,
                "joint_confidence",
                combine_confidences(
                    (a.confidence for a in self.atoms),
                    mode=self.combine,
                ),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "atoms": [atom_dict(a) for a in self.atoms],
            "joint_confidence": self.joint_confidence,
            "combine": self.combine,
            "length": len(self.atoms),
        }


def make_sequence(
    atoms: Iterable[Atom],
    *,
    combine: CombineMode = "min",
    joint_confidence: float | None = None,
) -> AtomSequence:
    """Construit une séquence ; calcule la confiance jointe si omise."""
    ordered = tuple(atoms)
    if joint_confidence is None:
        joint_confidence = combine_confidences(
            (a.confidence for a in ordered),
            mode=combine,
        )
    return AtomSequence(
        atoms=ordered,
        joint_confidence=joint_confidence,
        combine=combine,
    )


def sequence_from_dicts(
    rows: Iterable[dict[str, Any]],
    *,
    combine: CombineMode = "min",
    action: str | None = None,
    stats: dict | None = None,
    execution: dict | None = None,
    effect: str = "add",
) -> AtomSequence:
    """Reconstruit une séquence depuis des dicts style ``atom_dict`` / HITL.

    La ``confidence`` fournie par le client est ignorée ; elle est recalculée
    côté serveur (``action_stats`` / prior du modèle d'action) quand ``action``
    est fourni. La confiance jointe reste le ``min`` (ou ``product``) des
    confiances d'atomes serveur.
    """
    from world.monde_hitl import atom_from_dict

    atoms = tuple(
        atom_from_dict(
            dict(row),
            action=action,
            stats=stats,
            execution=execution,
            effect=effect,
        )
        for row in rows
    )
    return make_sequence(atoms, combine=combine)
