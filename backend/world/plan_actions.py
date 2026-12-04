"""Traduit un but du planificateur en Action (préconditions, effets, seuils).

Le tableau regex de `world.plan` reste le repli si cette action ne peut pas
être mise en file.
"""

from __future__ import annotations

import re

from world.monde import Action, Atom


def action_for_goal(goal: str, scenario: str) -> Action | None:
    """Action déterministe, ou None pour laisser le scénario regex."""
    g = goal or ""
    if re.search(r"(?i)batter", g):
        return Action(
            "verifier_batterie",
            preconditions=(
                Atom("digital", "slot", ("machine.battery_pct",), "20", cmp="gt"),
            ),
            add=(Atom("digital", "slot", ("sindia.battery_checked",), "1"),),
        )
    if re.search(r"(?i)\bcpu\b|processeur", g):
        return Action(
            "reduire_cpu",
            preconditions=(
                Atom("digital", "slot", ("machine.cpu_pct",), "80", cmp="gt"),
            ),
            add=(Atom("digital", "slot", ("machine.cpu_pct",), "70"),),
        )
    if re.search(r"(?i)\bram\b|m[eé]moire\s+vive", g):
        return Action(
            "reduire_ram",
            preconditions=(
                Atom("digital", "slot", ("machine.ram_pct",), "90", cmp="ge"),
            ),
            add=(Atom("digital", "slot", ("machine.ram_pct",), "70"),),
        )
    if scenario == "mail" or re.search(r"(?i)\bmails?\b|courriel", g):
        return Action(
            "traiter_mails",
            preconditions=(
                Atom("digital", "slot", ("mail.utile_pending",), "0", cmp="gt"),
            ),
            add=(Atom("digital", "slot", ("mail.utile_pending",), "0"),),
        )
    if scenario == "code":
        return Action(
            "explorer_code",
            add=(Atom("digital", "slot", ("code.exploration_active",), "1"),),
        )
    return None
