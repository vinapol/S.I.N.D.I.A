"""Relations d'équivalence — fermeture réflexive / symétrique / transitive.

Une relation R est traitée comme équivalence si elle est marquée
``R ∈ equivalence`` (ou nom canonique egal/equiv/…).

Effet causal : si a ≡_R b et x ∈ S pour a, alors b ∈ S (propagation des
appartenances le long des classes).
"""

from __future__ import annotations

# Noms reconnus d'office comme équivalence (sans marquage graphe)
EQUIV_NAMES = frozenset(
    {
        "egal",
        "égale",
        "equiv",
        "equivalence",
        "equivalent",
        "meme",
        "identique",
        "same_as",
        "eq",
    }
)


def is_equivalence_rel(
    rel: str,
    *,
    marked: set[str] | None = None,
) -> bool:
    r = (rel or "").strip().casefold()
    if not r:
        return False
    if r in EQUIV_NAMES:
        return True
    return r in (marked or set())


def close_equivalence(
    pairs: set[tuple[str, str, str]],
    rel: str,
    *,
    universe: set[str] | None = None,
) -> set[tuple[str, str, str]]:
    """Fermeture ≡ pour une relation : réflexive + symétrique + transitive."""
    rel_n = (rel or "").strip()
    if not rel_n:
        return set()

    edges: dict[str, set[str]] = {}
    nodes: set[str] = set(universe or ())
    for r, a, b in pairs:
        if r != rel_n:
            continue
        nodes.add(a)
        nodes.add(b)
        edges.setdefault(a, set()).add(b)

    # Symétrie
    for a, bs in list(edges.items()):
        for b in list(bs):
            edges.setdefault(b, set()).add(a)

    # Réflexivité
    for n in nodes:
        edges.setdefault(n, set()).add(n)

    # Transitivité (Floyd-like sur voisins)
    changed = True
    while changed:
        changed = False
        for a in list(edges.keys()):
            reach = set(edges[a])
            for b in list(reach):
                for c in edges.get(b, ()):
                    if c not in edges[a]:
                        edges[a].add(c)
                        changed = True

    out: set[tuple[str, str, str]] = set()
    for a, bs in edges.items():
        for b in bs:
            out.add((rel_n, a, b))
    return out


def close_all_equivalences(
    pairs: set[tuple[str, str, str]],
    *,
    marked: set[str] | None = None,
    universe: set[str] | None = None,
) -> set[tuple[str, str, str]]:
    """Ferme toutes les relations d'équivalence présentes dans ``pairs``."""
    rels = {r for r, _a, _b in pairs if is_equivalence_rel(r, marked=marked)}
    # Aussi les marquées même sans paire encore
    for r in marked or ():
        if is_equivalence_rel(r, marked=marked):
            rels.add(r)
    out = set(pairs)
    for rel in rels:
        out |= close_equivalence(pairs, rel, universe=universe)
    return out


def propagate_instances_via_equiv(
    instances: set[tuple[str, str]],
    equiv_pairs: set[tuple[str, str, str]],
) -> set[tuple[str, str]]:
    """a ≡ b ∧ a ∈ S ⇒ b ∈ S (toutes relations d'équivalence confondues)."""
    # Graphe d'équivalence global (union des ≡)
    edges: dict[str, set[str]] = {}
    for _r, a, b in equiv_pairs:
        edges.setdefault(a, set()).add(b)
        edges.setdefault(b, set()).add(a)
        edges.setdefault(a, set()).add(a)
        edges.setdefault(b, set()).add(b)

    if not edges:
        return set(instances)

    # Composantes
    classes: dict[str, set[str]] = {}
    seen: set[str] = set()

    def _comp(start: str) -> set[str]:
        stack = [start]
        comp: set[str] = set()
        while stack:
            n = stack.pop()
            if n in comp:
                continue
            comp.add(n)
            stack.extend(edges.get(n, ()))
        return comp

    for n in edges:
        if n in seen:
            continue
        c = _comp(n)
        seen |= c
        for x in c:
            classes[x] = c

    out = set(instances)
    for x, s in list(instances):
        for y in classes.get(x, {x}):
            out.add((y, s))
    return out
