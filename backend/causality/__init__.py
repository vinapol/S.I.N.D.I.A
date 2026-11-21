"""Phase 4 — causalité : règles agenda, prédictions, file d'actions.

Une règle relie un déclencheur perceptif (métrique ± seuil pendant N
périodes) à une action : créer un événement, lancer un tool (file de
confirmation si effet sortant), ou émettre une prédiction datée. Les
verdicts ajustent la confiance de la règle (+0,05 max / −0,15 borné).
Tout est déterministe : rien ne passe par le parsing LLM.
"""

from causality.engine import (
    decider_action,
    evaluer,
    journal,
    supprimer_regle,
    upsert_approbation,
    upsert_regle,
)

__all__ = [
    "evaluer",
    "journal",
    "upsert_regle",
    "supprimer_regle",
    "decider_action",
    "upsert_approbation",
]
