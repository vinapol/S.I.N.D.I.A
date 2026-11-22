"""Fermetures ⊆ et propagation ∈ via inclusion."""


def close_subsets(subsets: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """A ⊆ B ∧ B ⊆ C ⇒ A ⊆ C."""
    enfants: dict[str, set[str]] = {}
    for a, b in subsets:
        enfants.setdefault(a, set()).add(b)
    closed = set()
    for a in enfants:
        vus: set[str] = set()
        frontiere = list(enfants[a])
        while frontiere:
            b = frontiere.pop()
            if b in vus:
                continue
            vus.add(b)
            frontiere.extend(enfants.get(b, ()))
        closed.update((a, b) for b in vus)
    return closed


def close_instances(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
) -> set[tuple[str, str]]:
    """x ∈ A ∧ A ⊆ B ⇒ x ∈ B."""
    parents: dict[str, set[str]] = {}
    for a, b in subsets:
        parents.setdefault(a, set()).add(b)
    derived = set(instances)
    for x, a in instances:
        if a not in parents:
            continue
        vus: set[str] = set()
        frontiere = list(parents[a])
        while frontiere:
            b = frontiere.pop()
            if b in vus:
                continue
            vus.add(b)
            frontiere.extend(parents.get(b, ()))
        derived.update((x, b) for b in vus)
    return derived
