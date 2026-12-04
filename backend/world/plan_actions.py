"""Traduit un but du planificateur en Action (préconditions, effets).

CPU, RAM et batterie restent des observations : elles peuvent servir de
contexte dans le monde numérique, jamais d'effet. Le tableau regex de
`world.plan` reste le repli si ce but ne devient pas une action.
"""

from __future__ import annotations

import re

from world.monde import Action, Atom

_MACHINE = re.compile(
    r"(?i)batter|\bcpu\b|processeur|\bram\b|m[eé]moire\s+vive"
)
_OTHER = re.compile(
    r"(?i)fait|mail|courriel|note|fichier|document|agenda|rappel|"
    r"[eé]v[eé]nement|calendrier|pytest|tests?|code|classer|archiv|"
    r"[eé]tiquet|r[eé]sumer|d[eé]placer"
)


def _machine_only(goal: str) -> bool:
    return bool(_MACHINE.search(goal)) and not _OTHER.search(goal)


def _parse_fact(goal: str) -> tuple[str, str, str] | None:
    """(prédicat, gauche, droite) ou None. Prédicats : in, subset, not_in, not_subset."""
    text = goal or ""
    not_sub = re.search(
        r"(?i)([a-zàâäéèêëïîôùûüç0-9_-]+)\s+n['’]est\s+pas\s+inclus\s+dans\s+"
        r"([a-zàâäéèêëïîôùûüç0-9_-]+)",
        text,
    )
    if not_sub:
        return ("not_subset", not_sub.group(1).lower(), not_sub.group(2).lower())
    not_in = re.search(
        r"(?i)([a-zàâäéèêëïîôùûüç0-9_-]+)\s+n['’]est\s+pas\s+un(?:e)?\s+"
        r"([a-zàâäéèêëïîôùûüç0-9_-]+)",
        text,
    )
    if not_in:
        return ("not_in", not_in.group(1).lower(), not_in.group(2).lower())
    subset = re.search(
        r"(?i)([a-zàâäéèêëïîôùûüç0-9_-]+)\s+est\s+inclus\s+dans\s+"
        r"([a-zàâäéèêëïîôùûüç0-9_-]+)",
        text,
    )
    if subset:
        return ("subset", subset.group(1).lower(), subset.group(2).lower())
    member = re.search(
        r"(?i)([a-zàâäéèêëïîôùûüç0-9_-]+)\s+est\s+un(?:e)?\s+"
        r"([a-zàâäéèêëïîôùûüç0-9_-]+)",
        text,
    )
    if member:
        return ("in", member.group(1).lower(), member.group(2).lower())
    return None


def _fact_action(name: str, fact: tuple[str, str, str] | None) -> Action:
    if fact is None:
        return Action(name)
    return Action(name, add=(Atom("symbolic", fact[0], (fact[1], fact[2])),))


def _mail_action(goal: str) -> Action | None:
    if not re.search(r"(?i)mail|courriel", goal):
        return None
    if re.search(r"(?i)archiv", goal):
        return Action("archiver_mails")
    if re.search(r"(?i)[eé]tiquet|marquer|\blabel\b", goal):
        label = "SINDIA/Utile"
        named = re.search(r"(SINDIA/[A-Za-z0-9_-]+)", goal)
        if named:
            label = named.group(1)
        return Action(
            "etiqueter_mails",
            add=(Atom("digital", "mail", ("*",), f"label:{label}"),),
        )
    if re.search(r"(?i)classer|trier|traiter", goal):
        guess = "promo" if re.search(r"(?i)promo|pub", goal) else "utile"
        return Action(
            "classer_mails",
            add=(Atom("digital", "mail", ("*",), f"guess:{guess}"),),
        )
    return None


def action_for_goal(goal: str, scenario: str) -> Action | None:
    """Action dont SINDIA est la cause, ou None pour le repli regex."""
    g = goal or ""
    if _machine_only(g):
        return None
    fact = _parse_fact(g)
    if re.search(r"(?i)v[eé]rifier\s+(le\s+)?fait", g):
        return _fact_action("verifier_fait", fact if fact and fact[0] == "in" else None)
    if re.search(r"(?i)corriger\s+(le\s+)?fait", g):
        return _fact_action("corriger_fait", fact)
    if re.search(r"(?i)ajouter\s+(le\s+)?fait|retenir\s+que", g):
        return _fact_action("ajouter_fait", fact)

    note = re.search(r"(?i)cr[eé]er\s+une\s+note\s+([a-z0-9_-]+)\s*:\s*(.+)", g)
    if note:
        name = re.sub(r"[^a-z0-9_-]+", "-", note.group(1).lower()).strip("-") or "note"
        body = note.group(2).strip()
        return Action("creer_note", add=(Atom("digital", "file", (f"{name}.txt",), body),))

    move = re.search(r"(?i)d[eé]placer\s+(\S+)\s+vers\s+(\S+)", g)
    if move:
        return Action(
            "deplacer_fichier",
            add=(Atom("digital", "file", (move.group(2),), f"from:{move.group(1)}"),),
        )

    summary = re.search(r"(?i)r[eé]sumer\s+(?:le\s+)?(?:document|fichier)\s+(\S+)", g)
    if summary:
        return Action("resumer_document", add=(Atom("digital", "file", (summary.group(1),), ""),))

    removed = re.search(
        r"(?i)supprimer\s+(?:le\s+|l['’])?(?:rappel|[eé]v[eé]nement)\s+(\S+)",
        g,
    )
    if removed:
        event_id = removed.group(1).strip().strip(".,;")
        return Action(
            "supprimer_rappel",
            add=(Atom("digital", "event", (event_id,), "absent"),),
        )

    if re.search(r"(?i)rappel|agenda|[eé]v[eé]nement|calendrier", g):
        timed = re.search(
            r"(?i)(?:rappel|agenda|[eé]v[eé]nement|calendrier)\s+(.+?)\s+"
            r"(\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?)\s*$",
            g.strip(),
        )
        if not timed:
            return Action("creer_rappel")
        title = timed.group(1).strip(" :")
        return Action("creer_rappel", add=(Atom("digital", "event", (title,), timed.group(2)),))

    tests = re.search(r"(?i)(?:pytest|lancer\s+les\s+tests)\s+(\S+)", g)
    if tests:
        return Action("lancer_tests", add=(Atom("digital", "report", (tests.group(1),), ""),))

    if scenario == "code" or re.search(r"(?i)explorer\s+(?:le\s+)?code", g):
        return Action(
            "explorer_code",
            add=(Atom("digital", "slot", ("code.exploration_active",), "1"),),
        )

    mail = _mail_action(g)
    if mail is not None:
        return mail
    if scenario == "mail" and re.search(r"(?i)classer|trier|traiter|archiv|[eé]tiquet", g):
        return _mail_action(g + " mail")
    return None
