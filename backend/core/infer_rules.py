"""Règles si/alors : x ∈ A ⇒ x ∈ B (sauf si x ∈ E).

Représentation d'une règle : (condition, conclusion, exception), exception=''
pour une règle sans exception. Les exceptions sont évaluées sur la fermeture
de base (avant règles) : une dérivation par règle ne peut ni créer ni bloquer
une exception — simple et prévisible.

Application en point fixe : une règle peut alimenter la condition d'une autre
(A → B, B → C). Cap d'itérations pour toute sécurité.
"""

from __future__ import annotations

_RULE_CAP = 25


def apply_rules(
    derived: set[tuple[str, str]],
    rules: set[tuple[str, str, str]],
    base: set[tuple[str, str]] | None = None,
    neg_inst: set[tuple[str, str]] | None = None,
) -> set[tuple[str, str]]:
    """derived ∈ courant + fermeture par les règles ; base = fermeture sans règles."""
    if not rules:
        return derived
    base = base if base is not None else set(derived)
    neg = neg_inst or set()

    out = set(derived)
    for _ in range(_RULE_CAP):
        changed = False
        for cond, concl, exc in rules:
            excepted: set[str] = set()
            if exc:
                excepted = {x for x, s in base if s == exc}
            for x, s in list(out):
                if s != cond or x in excepted:
                    continue
                if (x, concl) in out or (x, concl) in neg:
                    continue
                out.add((x, concl))
                changed = True
        if not changed:
            break
    return out
