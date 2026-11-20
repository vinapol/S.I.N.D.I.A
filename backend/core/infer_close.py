"""Fermetures ⊆ et propagation ∈ via inclusion."""


def close_subsets(subsets: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """A ⊆ B ∧ B ⊆ C ⇒ A ⊆ C."""
    closed = set(subsets)
    changed = True
    while changed:
        changed = False
        snap = list(closed)
        for a, b in snap:
            for b2, c in snap:
                if b == b2 and (a, c) not in closed:
                    closed.add((a, c))
                    changed = True
    return closed


def close_instances(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
) -> set[tuple[str, str]]:
    """x ∈ A ∧ A ⊆ B ⇒ x ∈ B."""
    derived = set(instances)
    changed = True
    while changed:
        changed = False
        for x, a in list(derived):
            for a2, b in subsets:
                if a == a2 and (x, b) not in derived:
                    derived.add((x, b))
                    changed = True
    return derived
