"""Applications (fonctions) — R ⊆ A × B fonctionnelle.

Une relation R est une **application** si :
  - elle est marquée ``R ∈ application``, OU
  - elle est fonctionnelle à gauche (chaque a a au plus une image b).

Causalité : a --[R]→ b signifie que a détermine b via R.
Composition : si R: A→B et S: B→C alors (S∘R)(a)=S(R(a)).
"""

from __future__ import annotations

APP_NAMES = frozenset(
    {
        "application",
        "fonction",
        "function",
        "map",
        "route_ver",  # norm(route_vers)
        "route_vers",
    }
)


def is_application_rel(
    rel: str,
    *,
    marked: set[str] | None = None,
) -> bool:
    r = (rel or "").strip().casefold()
    if not r:
        return False
    if r in APP_NAMES or r in (marked or set()):
        return True
    return False


def is_functional(
    pairs: set[tuple[str, str, str]],
    rel: str,
) -> bool:
    """True ssi chaque source a au plus une image sous ``rel``."""
    seen: dict[str, str] = {}
    for r, a, b in pairs:
        if r != rel:
            continue
        prev = seen.get(a)
        if prev is not None and prev != b:
            return False
        seen[a] = b
    return True


def images(
    pairs: set[tuple[str, str, str]],
    rel: str,
) -> dict[str, str]:
    """a → b pour une application (dernier gagne si multi — pré-check functional)."""
    out: dict[str, str] = {}
    for r, a, b in pairs:
        if r != rel:
            continue
        out[a] = b
    return out


def apply_rel(
    pairs: set[tuple[str, str, str]],
    rel: str,
    arg: str,
) -> str | None:
    """Évalue R(arg) si défini et unique."""
    hits = [b for r, a, b in pairs if r == rel and a == arg]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1 and len(set(hits)) == 1:
        return hits[0]
    return None


def list_applications(
    pairs: set[tuple[str, str, str]],
    decls: set[tuple[str, str, str]] | None = None,
    *,
    marked: set[str] | None = None,
    exclude: set[str] | None = None,
) -> list[dict]:
    """Catalogue des applications : marquées + déclarées fonctionnelles."""
    from core.infer_equiv import is_equivalence_rel

    rels: set[str] = set(marked or ())
    for name, _d, _c in decls or ():
        rels.add(name)
    for r, _a, _b in pairs:
        rels.add(r)

    skip = set(exclude or ())
    out: list[dict] = []
    for rel in sorted(rels):
        if rel in skip or is_equivalence_rel(rel):
            continue
        marked_app = is_application_rel(rel, marked=marked)
        functional = is_functional(pairs, rel)
        if not (marked_app or functional):
            continue
        # Ignorer relations clairement non-apps (sauf marquées)
        if not marked_app and rel in {"situé_dan", "situé_dans", "sur", "dans"}:
            continue
        img = images(pairs, rel)
        if not img and not marked_app:
            continue
        # Heuristique : relation dense / symétrique → pas une app métier
        if not marked_app and len(img) > 50 and not functional:
            continue
        out.append(
            {
                "rel": rel,
                "functional": functional,
                "marked": marked_app,
                "size": len(img),
                "sample": list(img.items())[:5],
            }
        )
    return out


def compose_applications(
    pairs: set[tuple[str, str, str]],
    apps: list[dict],
) -> set[tuple[str, str, str]]:
    """Ajoute des pairs dérivées S∘R quand R puis S s'enchaînent.

    Nom de composition : ``comp_<S>_<R>`` (déterministe, court).
    """
    by_rel = {a["rel"]: images(pairs, a["rel"]) for a in apps if a.get("functional")}
    derived: set[tuple[str, str, str]] = set()
    rels = sorted(by_rel.keys())
    for r in rels:
        for s in rels:
            if r == s:
                continue
            img_r = by_rel[r]
            img_s = by_rel[s]
            # S∘R : a --R→ b --S→ c
            for a, b in img_r.items():
                c = img_s.get(b)
                if c is None:
                    continue
                name = f"comp_{s}_{r}"
                if len(name) > 48:
                    name = f"comp_{s[:12]}_{r[:12]}"
                derived.add((name, a, c))
    return derived


def causal_steps_via_apps(
    pairs: set[tuple[str, str, str]],
    apps: list[dict],
    start: str,
    *,
    max_depth: int = 4,
) -> list[dict]:
    """Chaîne causale : start --[R]→ … (BFS borné)."""
    functional = {a["rel"] for a in apps if a.get("functional")}
    frontiers = [(start, [])]
    seen = {start}
    steps: list[dict] = []
    depth = 0
    while frontiers and depth < max_depth:
        nxt = []
        for node, path in frontiers:
            for r, a, b in pairs:
                if a != node or r not in functional:
                    continue
                if b in seen and b != node:
                    continue
                step = {"rel": r, "from": a, "to": b, "path": path + [r]}
                steps.append(step)
                if b not in seen:
                    seen.add(b)
                    nxt.append((b, path + [r]))
        frontiers = nxt
        depth += 1
    return steps
