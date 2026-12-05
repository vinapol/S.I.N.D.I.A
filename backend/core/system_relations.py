"""Relations système réservées — non modifiables par l'utilisateur.

Ces relations pilotent le routage déterministe et l'exécution d'outils.
Elles ne peuvent être créées / modifiées / supprimées que par le code de
seed interne (`allow_system=True`). Lecture API autorisée.
"""

from __future__ import annotations

from typing import Any

# Noms canoniques + formes normalisées (norm_symbol coupe le « s » final).
# Déclencheurs d'outils : table dédiée ``relation_tool_triggers`` / nœuds
# ``Trigger`` — pas de PAIR homonyme ; on réserve quand même les alias
# symboliques susceptibles d'être injectés via fill_relations / API.
SYSTEM_RELATIONS = frozenset(
    {
        "route_vers",
        "route_ver",  # norm(route_vers)
        "execute_via",
        "etape_suivante",
        "a_pour_etape",
        "declenche_outil",
        "tool_trigger",
        "assert_tool_trigger",
    }
)

SYSTEM_RELATION_CODE = "system_relation_forbidden"
SYSTEM_RELATION_HTTP = 403


def _variants(name: str) -> set[str]:
    raw = (name or "").strip()
    if not raw:
        return set()
    out = {raw, raw.casefold()}
    try:
        from core.relations_store import norm_symbol

        n = norm_symbol(raw)
        if n:
            out.add(n)
            out.add(n.casefold())
    except Exception:
        pass
    return out


def is_system_relation(name: str | None) -> bool:
    """True si ``name`` (brut ou normalisé) est une relation système."""
    if not name:
        return False
    return bool(_variants(str(name)) & SYSTEM_RELATIONS)


def system_relation_error(name: str | None = None) -> dict[str, Any]:
    """Payload d'erreur standard (API / ops / auto-accept)."""
    label = (name or "").strip() or "?"
    return {
        "ok": False,
        "error": (
            f"Relation système réservée : {label!r} — "
            "création / modification / suppression interdites"
        ),
        "code": SYSTEM_RELATION_CODE,
        "http_status": SYSTEM_RELATION_HTTP,
        "rel_name": label,
    }


def refuse_system_relation(name: str | None) -> dict[str, Any] | None:
    """None si l'écriture est autorisée ; sinon dict d'erreur."""
    if is_system_relation(name):
        return system_relation_error(name)
    return None


def filter_extracted_relations(extracted: dict) -> dict:
    """Retire pairs/decls système d'un extrait fill_relations (copie)."""
    pairs = []
    dropped_pairs = []
    for row in extracted.get("pairs") or []:
        rel = (row.get("rel_name") or row.get("rel") or "").strip()
        if is_system_relation(rel):
            dropped_pairs.append(row)
        else:
            pairs.append(row)
    decls = []
    dropped_decls = []
    for row in extracted.get("decls") or []:
        name = (row.get("name") or "").strip()
        if is_system_relation(name):
            dropped_decls.append(row)
        else:
            decls.append(row)
    out = dict(extracted)
    out["pairs"] = pairs
    out["decls"] = decls
    out["dropped_system_pairs"] = dropped_pairs
    out["dropped_system_decls"] = dropped_decls
    return out
