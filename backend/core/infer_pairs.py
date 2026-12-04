"""Relations binaires R ⊆ A × B et paires (a,b) ∈ R."""

from __future__ import annotations

from core.infer_symbols import pair_symbol, parse_pair


def derive_pairs(
    decls: set[tuple[str, str, str]],
    pairs: set[tuple[str, str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]],
) -> tuple[set[tuple[str, str, str]], set[tuple[str, str]]]:
    """
    decls: (name, domain, codomain) — R ⊆ A × B
    pairs: (rel, a, b)
    Retourne (pairs dérivées, instances enrichies).
    """
    out = set(pairs)
    extra = set(instances)

    for result, op, _l, _r in set_ops:
        if op != "product":
            continue
        for el, s in list(extra):
            if s != result:
                continue
            parsed = parse_pair(el)
            if parsed:
                out.add((result, parsed[0], parsed[1]))

    # Même ordre que le backend clingo (sorted) : le chaînage entre
    # déclarations devient reproductible.
    for name, domain, codomain in sorted(decls):
        prod = f"{domain}×{codomain}"
        for rel, a, b in list(out):
            if rel != name:
                continue
            out.add((prod, a, b))
            extra.add((pair_symbol(a, b), prod))
            extra.add((a, domain))
            extra.add((b, codomain))

    return out, extra
