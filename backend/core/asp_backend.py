"""Backend ASP (clingo) du moteur symbolique.

Compile le graphe (∈, ⊆, opérations, relations, règles si-alors, négations)
en faits et règles ASP dont le modèle stable reproduit ``infer_all``.

Les étapes du pipeline Python (clôture, opérations, règles, paires) sont
déroulées en strates : la différence ensembliste et les exceptions restent
fidèles au moteur actuel (accumulation, pas de rétractation ; l'exception
se juge sur la base d'avant les règles).

Au-dessus de cette image, des règles à variables et des contraintes
d'intégrité peuvent étendre le programme. Les contraintes sont compilées
en violations observables (``violated/1``) : un conflit se signale, il ne
rend pas le programme insatisfiable — même philosophie HITL.

Prédicats utilisables dans les règles ajoutées :

- ``in(X, S)`` — X ∈ S (avant le filtre final des négations)
- ``subset(A, B)`` — A ⊆ B (clôture transitive, arêtes niées retirées)
- ``link(R, A, B)`` — (A, B) ∈ R

Les éléments de produit cartésien sont des termes ``tuple(A, B)``, rendus
``(A,B)`` en sortie, comme ``pair_symbol``.
"""

from __future__ import annotations

from core.inconsistencies import (
    detect_equivalences,
    detect_inconsistencies,
    sort_inconsistencies,
)
from core.infer_symbols import pair_symbol, parse_pair

# Bornes alignées sur le point fixe Python (apply_rules plafonne à 25).
# Au-delà, le backend ASP peut rester en deçà d'une chaîne plus profonde.
OPS_STEPS = 16
RULE_STEPS = 25

_ASP_REQUIRED = {
    "kind": "asp_required",
    "detail": (
        "Règles à variables et contraintes d'intégrité : "
        "backend clingo requis (INFER_BACKEND=clingo)."
    ),
}


class AspError(RuntimeError):
    """Programme refusé ou clingo en échec."""


def _quote(symbol: str) -> str:
    esc = (
        (symbol or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )
    return f'"{esc}"'


def _term(element: str) -> str:
    """Chaîne ASP. Les paires plates deviennent des termes ``tuple/2``."""
    parsed = parse_pair(element)
    if parsed and pair_symbol(parsed[0], parsed[1]) == (element or "").strip():
        return f"tuple({_quote(parsed[0])},{_quote(parsed[1])})"
    return _quote(element)


def _check_fragment(text: str, what: str) -> str:
    raw = (text or "").strip()
    if not raw:
        raise AspError(f"{what} vide")
    low = raw.lower()
    if "#script" in low or "#include" in low or "@" in raw:
        raise AspError(f"{what} refusé : pas de #script, #include ni @")
    if raw.count(".") > 1:
        raise AspError(f"{what} refusé : une seule clause")
    if not raw.endswith("."):
        raw += "."
    return raw


def _negatives(
    negatives: set[tuple[str, str, str]] | None,
) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    neg = negatives or set()
    neg_inst = {(a, b) for k, a, b in neg if k == "not_instance"}
    neg_sub = {(a, b) for k, a, b in neg if k == "not_subset"}
    return neg_inst, neg_sub


class _Prog:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self._n = 0

    def add(self, line: str) -> None:
        self.lines.append(line)

    def pred(self) -> str:
        self._n += 1
        return f"m{self._n}"

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


def _close(prog: _Prog, src: str) -> str:
    dst = prog.pred()
    prog.add(f"{dst}(X,S) :- {src}(X,S).")
    prog.add(f"{dst}(X,B) :- {src}(X,A), subset(A,B).")
    return dst


def _ops(prog: _Prog, src: str) -> str:
    cur = src
    for _ in range(OPS_STEPS):
        nxt = prog.pred()
        prog.add(f"{nxt}(X,S) :- {cur}(X,S).")
        prog.add(f'{nxt}(X,R) :- setop(R,"union",L,Rt), {cur}(X,L).')
        prog.add(f'{nxt}(X,R) :- setop(R,"union",L,Rt), {cur}(X,Rt).')
        prog.add(
            f'{nxt}(X,R) :- setop(R,"intersection",L,Rt), {cur}(X,L), {cur}(X,Rt).'
        )
        prog.add(
            f'{nxt}(X,R) :- setop(R,"difference",L,Rt), {cur}(X,L), not {cur}(X,Rt).'
        )
        prog.add(
            f'{nxt}(tuple(A,B),R) :- setop(R,"product",L,Rt), {cur}(A,L), {cur}(B,Rt).'
        )
        cur = nxt
    return cur


def _rules(prog: _Prog, src: str) -> str:
    cur = src
    for _ in range(RULE_STEPS):
        nxt = prog.pred()
        prog.add(f"{nxt}(X,S) :- {cur}(X,S).")
        prog.add(
            f'{nxt}(X,C) :- {cur}(X,Cond), hrule(Cond,C,Exc), Exc="", '
            f"not neg_in(X,C)."
        )
        prog.add(
            f'{nxt}(X,C) :- {cur}(X,Cond), hrule(Cond,C,Exc), Exc!="", '
            f"not base_exc(X,Exc), not neg_in(X,C)."
        )
        cur = nxt
    return cur


def compile_program(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
    rules: set[tuple[str, str, str]] | None = None,
    negatives: set[tuple[str, str, str]] | None = None,
    var_rules: list[str] | None = None,
    constraints: list[str] | None = None,
) -> tuple[str, list[tuple[str, str]]]:
    """Retourne (programme, [(id, contrainte originale), ...])."""
    ops = set_ops or set()
    dcls = sorted(decls or set())
    prs = pairs or set()
    rls = rules or set()
    neg_inst, neg_sub = _negatives(negatives)

    prog = _Prog()
    prog.add("% ancre : prédicats de négation toujours déclarés")
    prog.add('neg_sub("__","__") :- #false.')
    prog.add('neg_in(tuple("__","__"),"__") :- #false.')

    for a, b in sorted(subsets):
        prog.add(f"given_sub({_quote(a)},{_quote(b)}).")
    for a, b in sorted(neg_sub):
        prog.add(f"neg_sub({_quote(a)},{_quote(b)}).")
    for x, s in sorted(neg_inst):
        prog.add(f"neg_in({_term(x)},{_quote(s)}).")
    for x, s in sorted(instances):
        prog.add(f"given_in({_term(x)},{_quote(s)}).")
    for result, op, left, right in sorted(ops):
        prog.add(
            f"setop({_quote(result)},{_quote(op)},{_quote(left)},{_quote(right)})."
        )
    for rel, a, b in sorted(prs):
        prog.add(f"given_link({_quote(rel)},{_quote(a)},{_quote(b)}).")
    for cond, concl, exc in sorted(rls):
        prog.add(
            f"hrule({_quote(cond)},{_quote(concl)},{_quote(exc or '')})."
        )

    prog.add("sub_tc(A,B) :- given_sub(A,B).")
    prog.add("sub_tc(A,C) :- sub_tc(A,B), given_sub(B,C).")
    prog.add("subset(A,B) :- sub_tc(A,B), not neg_sub(A,B).")

    # 1–3. clôture ∈, opérations, re-clôture  → base des exceptions
    cur = _close(prog, "given_in")
    cur = _ops(prog, cur)
    cur = _close(prog, cur)
    prog.add(f"base_exc(X,S) :- {cur}(X,S), not neg_in(X,S).")

    # 4–8. règles, opérations, clôture, règles (la base d'exception est figée)
    cur = _rules(prog, cur)
    cur = _ops(prog, cur)
    cur = _close(prog, cur)
    cur = _rules(prog, cur)

    # 9. paires : faits, produits déjà présents, puis chaque déclaration
    link = prog.pred()
    prog.add(f"{link}(R,A,B) :- given_link(R,A,B).")
    prog.add(
        f'{link}(Result,A,B) :- setop(Result,"product",Lf,Rt), '
        f"{cur}(tuple(A,B),Result)."
    )
    extra = prog.pred()
    prog.add(f'{extra}(X,S) :- {cur}(X,S), #false.')  # tête ancrée, aucun fait
    for name, domain, codomain in dcls:
        nxt = prog.pred()
        prod = f"{domain}×{codomain}"
        prog.add(f"{nxt}(R,A,B) :- {link}(R,A,B).")
        prog.add(f"{nxt}({_quote(prod)},A,B) :- {link}({_quote(name)},A,B).")
        prog.add(f"{extra}(tuple(A,B),{_quote(prod)}) :- {link}({_quote(name)},A,B).")
        prog.add(f"{extra}(A,{_quote(domain)}) :- {link}({_quote(name)},A,B).")
        prog.add(f"{extra}(B,{_quote(codomain)}) :- {link}({_quote(name)},A,B).")
        link = nxt

    cur2 = prog.pred()
    prog.add(f"{cur2}(X,S) :- {cur}(X,S).")
    prog.add(f"{cur2}(X,S) :- {extra}(X,S).")

    # 10–12. opérations, clôture, règles
    cur2 = _ops(prog, cur2)
    cur2 = _close(prog, cur2)
    cur2 = _rules(prog, cur2)

    prog.add(f"in(X,S) :- {cur2}(X,S).")
    prog.add(f"link(R,A,B) :- {link}(R,A,B).")

    checked_rules: list[str] = []
    for raw in var_rules or []:
        checked_rules.append(_check_fragment(raw, "règle à variables"))
    prog.lines.extend(checked_rules)

    originals: list[tuple[str, str]] = []
    for i, raw in enumerate(constraints or []):
        text = _check_fragment(raw, "contrainte")
        body = text[:-1].strip()
        if not body.startswith(":-"):
            raise AspError("contrainte d'intégrité : elle doit commencer par :-")
        cond = body[2:].strip()
        if not cond:
            raise AspError("contrainte d'intégrité vide")
        cid = f"c{i}"
        prog.add(f'violated("{cid}") :- {cond}.')
        originals.append((cid, text if text.endswith(".") else text + "."))

    prog.add("out_in(X,S) :- in(X,S), not neg_in(X,S), not neg_sub(X,S).")
    prog.add("out_sub(A,B) :- subset(A,B).")
    prog.add("out_link(R,A,B) :- link(R,A,B).")
    prog.add("pre_out(X,S) :- in(X,S).")
    prog.add("#show out_in/2.")
    prog.add("#show out_sub/2.")
    prog.add("#show out_link/3.")
    prog.add("#show pre_out/2.")
    prog.add("#show violated/1.")
    return prog.text(), originals


def _plain(sym) -> str:
    from clingo import SymbolType

    if sym.type == SymbolType.String:
        return sym.string
    if (
        sym.type == SymbolType.Function
        and sym.name == "tuple"
        and len(sym.arguments) == 2
    ):
        return f"({_plain(sym.arguments[0])},{_plain(sym.arguments[1])})"
    if sym.type == SymbolType.Function and not sym.arguments:
        return sym.name
    return str(sym).strip('"')


def _solve(program: str) -> list[tuple[str, tuple[str, ...]]]:
    try:
        from clingo import Control
    except ImportError as e:
        raise AspError(
            "Paquet Python « clingo » absent. "
            "pip install clingo, ou INFER_BACKEND=python."
        ) from e

    ctl = Control(["--models=1", "-Wno-atom-undefined"])
    ctl.add("base", [], program)
    try:
        ctl.ground([("base", [])])
    except Exception as e:
        raise AspError(f"grounding ASP : {e}") from e

    captured: list[list[tuple[str, tuple[str, ...]]]] = []

    def on_model(model) -> None:
        rows = []
        for sym in model.symbols(shown=True):
            rows.append((sym.name, tuple(_plain(a) for a in sym.arguments)))
        captured.append(rows)

    try:
        ret = ctl.solve(on_model=on_model)
    except Exception as e:
        raise AspError(f"solve ASP : {e}") from e
    if not captured or not ret.satisfiable:
        raise AspError("programme ASP insatisfiable")
    return captured[0]


def infer_clingo(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
    rules: set[tuple[str, str, str]] | None = None,
    negatives: set[tuple[str, str, str]] | None = None,
    *,
    var_rules: list[str] | None = None,
    constraints: list[str] | None = None,
) -> dict:
    """Même dictionnaire que ``infer_all``, calculé par clingo."""
    neg_inst, neg_sub = _negatives(negatives)
    program, originals = compile_program(
        subsets,
        instances,
        set_ops,
        decls,
        pairs,
        rules,
        negatives,
        var_rules,
        constraints,
    )
    rows = _solve(program)
    out_in: set[tuple[str, str]] = set()
    pre_out: set[tuple[str, str]] = set()
    out_sub: set[tuple[str, str]] = set()
    out_link: set[tuple[str, str, str]] = set()
    violated: set[str] = set()
    for name, args in rows:
        if name == "out_in" and len(args) == 2:
            out_in.add((args[0], args[1]))
        elif name == "pre_out" and len(args) == 2:
            pre_out.add((args[0], args[1]))
        elif name == "out_sub" and len(args) == 2:
            out_sub.add((args[0], args[1]))
        elif name == "out_link" and len(args) == 3:
            out_link.add((args[0], args[1], args[2]))
        elif name == "violated" and len(args) == 1:
            violated.add(args[0])

    inconsistencies = detect_inconsistencies(subsets, neg_sub, neg_inst, pre_out)
    by_id = dict(originals)
    for cid in sorted(violated):
        inconsistencies.append(
            {
                "kind": "integrity",
                "id": cid,
                "constraint": by_id.get(cid, cid),
            }
        )
    return {
        "subsets": out_sub,
        "instances": out_in,
        "pairs": out_link,
        "neg_instances": neg_inst,
        "neg_subsets": neg_sub,
        "inconsistencies": sort_inconsistencies(inconsistencies),
        "equivalences": detect_equivalences(subsets),
    }


def note_asp_required(inconsistencies: list[dict]) -> list[dict]:
    return sort_inconsistencies([*inconsistencies, dict(_ASP_REQUIRED)])
