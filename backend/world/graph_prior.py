"""Prior graphe nettoyé — recall chat + triage mail.

Priorise les relations nommées (pairs) et instances directes ; filtre le
bruit taxonomique / artefacts code (BaseModel, *Create, …).
"""

from __future__ import annotations

import re
from typing import Any

from core.relations_store import get_graph, norm_symbol

# Artefacts exploration / pydantic encore présents en subsets
_CODE_NOISE_RE = re.compile(
    r"(?i)("
    r"basemodel|pydantic|"
    r"(create|request|response|payload|schema|body|config)$|"
    r"^(assert|fact|subset|pair|instance|causal|world|mail|chat)"
    r")"
)

# Reliques produit × domaine dérivées (paris×france) — moins parlantes
_PRODUCT_REL_RE = re.compile(r".+×.+")

_UTILE_SETS = frozenset(
    {
        "humain",
        "personne",
        "contact",
        "client",
        "prospect",
        "entreprise",
        "societe",
        "société",
        "organisation",
        "partenaire",
        "fournisseur",
        "projet",
        "offre",
    }
)
_PROMO_SETS = frozenset(
    {
        "spam",
        "pub",
        "promo",
        "newsletter",
        "marketing",
        "publicite",
        "publicité",
    }
)


def _is_noise_symbol(sym: str) -> bool:
    s = (sym or "").strip()
    if not s or len(s) > 80:
        return True
    if _CODE_NOISE_RE.search(s.replace("_", "")):
        return True
    # CamelCase technique type ChatRequest
    if re.search(r"[a-z][A-Z]", s) or (s[:1].isupper() and "_" not in s and s.endswith(("Create", "Request", "Response"))):
        return True
    return False


# Ancres profil / marque → symbole graphe (parcours, pas catalogue figé)
_SEED_ALIASES: dict[str, str] = {
    "techer": "jean_sebastien_techer",
    "jean_sebastien": "jean_sebastien_techer",
    "jean_sebastien_techer": "jean_sebastien_techer",
    "jst6": "jean_sebastien_techer",
    "moise": "moise",
}

# Relations portfolio à parcourir depuis une personne / un projet
_PROFILE_RELS = frozenset(
    {
        "construit",
        "maitrise",
        "utilise",
        "porte_sur",
        "travaille_pour",
        "travaille_avec",
        "appartient_a",
        "client_de",
        "role_chez",
        "marque_de",
        "sert_a",
        "a_pour_trait",
        "ecrit_avec_ton",
    }
)


def _tokens(text: str) -> set[str]:
    toks = {norm_symbol(w) for w in re.split(r"\W+", text or "")}
    toks.discard("")
    # ignore ultra-courts FR
    return {t for t in toks if len(t) >= 3 or t in {"eu", "uk", "us"}}


def _expand_tokens(tokens: set[str]) -> set[str]:
    """Ajoute alias profil + thèmes d'offre détectés dans le message."""
    out = set(tokens)
    for t in list(tokens):
        if t in _SEED_ALIASES:
            out.add(_SEED_ALIASES[t])
    # Composés multi-mots déjà normalisés (jean_sebastien_techer)
    joined = "_".join(sorted(tokens))
    if "techer" in tokens or ("jean" in tokens and "sebastien" in tokens):
        out.add("jean_sebastien_techer")
    if "jst6" in tokens:
        out.add("jean_sebastien_techer")
        out.add("jst6")
    _ = joined  # reserved for future compound heuristics
    return out


def _hit(row: tuple | list, tokens: set[str]) -> bool:
    return any(norm_symbol(str(s)) in tokens for s in row if s)


def resolve_profile_seeds(message: str, g: dict[str, Any]) -> list[str]:
    """Ancres personne/org présentes dans le message et dans le graphe."""
    tokens = _expand_tokens(_tokens(message))
    symbols: set[str] = set()
    for rel, left, right in g.get("pairs") or set():
        symbols.add(norm_symbol(left))
        symbols.add(norm_symbol(right))
    for el, _s in g.get("instances") or set():
        symbols.add(norm_symbol(el))

    seeds: list[str] = []
    seen: set[str] = set()

    def add(sym: str) -> None:
        s = norm_symbol(sym)
        if not s or s in seen or s not in symbols:
            return
        seen.add(s)
        seeds.append(s)

    for t in tokens:
        if t in _SEED_ALIASES:
            add(_SEED_ALIASES[t])
        add(t)
        # Sous-chaîne : « techer » dans jean_sebastien_techer
        if len(t) >= 4:
            for sym in symbols:
                if t in sym or sym in t:
                    add(sym)
    return seeds


def walk_profile_for_message(
    user_id: str,
    message: str,
    *,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Parcourt le sous-graphe profil (construit / porte_sur / maitrise…).

    Aucun blurb catalogue : uniquement des faits dérivés des pairs du graphe,
    scorés par chevauchement avec les thèmes détectés dans le message.
    """
    try:
        g = get_graph(user_id)
    except Exception:
        return []

    seeds = resolve_profile_seeds(message, g)
    if not seeds:
        return []

    try:
        from world.portfolio_graph import themes_from_text

        want_themes = {norm_symbol(t) for t in themes_from_text(message)}
    except Exception:
        want_themes = set()

    pairs = list(g.get("pairs") or set())
    by_left: dict[str, list[tuple[str, str]]] = {}
    by_right: dict[str, list[tuple[str, str]]] = {}
    for rel, left, right in pairs:
        if rel not in _PROFILE_RELS:
            continue
        ln, rn = norm_symbol(left), norm_symbol(right)
        by_left.setdefault(ln, []).append((rel, rn))
        by_right.setdefault(rn, []).append((rel, ln))

    # BFS 2 hops depuis les graines
    frontier = list(seeds)
    visited = set(seeds)
    edges: list[tuple[str, str, str, int]] = []  # rel, left, right, score

    for depth in range(2):
        nxt: list[str] = []
        for node in frontier:
            for rel, other in by_left.get(node, []):
                score = 3 if rel == "construit" else 2 if rel in {"porte_sur", "maitrise"} else 1
                if rel == "porte_sur" and other in want_themes:
                    score += 5
                if other in want_themes:
                    score += 2
                edges.append((rel, node, other, score))
                if other not in visited:
                    visited.add(other)
                    nxt.append(other)
            # remonter client_de / marque seulement au 1er hop
            if depth == 0:
                for rel, other in by_right.get(node, []):
                    if rel not in {"travaille_avec", "marque_de", "sert_a"}:
                        continue
                    edges.append((rel, other, node, 1))
                    if other not in visited:
                        visited.add(other)
                        nxt.append(other)
        frontier = nxt

    # Bonus : projets seedés qui touchent les thèmes voulus via porte_sur
    project_scores: dict[str, int] = {}
    for rel, left, right, score in edges:
        if rel == "construit":
            project_scores[right] = project_scores.get(right, 0) + score
        if rel == "porte_sur" and right in want_themes:
            project_scores[left] = project_scores.get(left, 0) + score

    # Ordonner : projets matchés d'abord, puis autres arcs
    def edge_key(e: tuple[str, str, str, int]) -> tuple:
        rel, left, right, score = e
        proj_boost = 0
        if rel == "construit":
            proj_boost = project_scores.get(right, 0)
        elif left in project_scores:
            proj_boost = project_scores.get(left, 0)
        return (-(score + proj_boost), rel, left, right)

    edges.sort(key=edge_key)

    lines: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rel, left, right, score in edges:
        content = f"{left} —{rel}→ {right} (vérifié par le graphe)"
        key = content.casefold()
        if key in seen:
            continue
        seen.add(key)
        lines.append(
            {
                "content": content,
                "source": "graphe",
                "provenance": "walk_profile",
                "score": float(score),
            }
        )
        if len(lines) >= limit:
            break
    return lines


def recall_lines(
    user_id: str,
    message: str,
    *,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Lignes injectables recall / chitchat, ordonnées par pertinence."""
    tokens = _expand_tokens(_tokens(message))
    if not tokens:
        return []
    try:
        g = get_graph(user_id)
    except Exception:
        return []

    lines: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(content: str, *, rank: int, provenance: str = "graphe") -> None:
        key = content.casefold()
        if key in seen or not content:
            return
        seen.add(key)
        lines.append(
            {
                "content": content,
                "source": "graphe",
                "provenance": provenance,
                "rank": rank,
            }
        )

    # 0. Parcours profil si ancre personne / offre détectée
    for row in walk_profile_for_message(user_id, message, limit=max(4, limit // 2)):
        add(row["content"], rank=0, provenance="walk_profile")

    # 1. Pairs nommées (capitale_de, joue_de, …)
    for rel, left, right in sorted(g.get("pairs") or set()):
        if _PRODUCT_REL_RE.fullmatch(rel or ""):
            continue
        if _is_noise_symbol(left) or _is_noise_symbol(right):
            continue
        if not _hit((left, right, rel), tokens):
            continue
        if rel == "capitale_de":
            add(f"{left} est la capitale de {right}", rank=0)
        elif rel.startswith("joue"):
            add(f"{left} joue de {right}", rank=0)
        else:
            add(f"{left} —{rel}→ {right}", rank=1)

    # 2. Instances directes (pas le bruit code)
    for el, s in sorted(g.get("instances") or set()):
        if _is_noise_symbol(el) or _is_noise_symbol(s):
            continue
        if "×" in s:  # instances dérivées produit
            continue
        if not _hit((el, s), tokens):
            continue
        add(f"{el} est un(e) {s}", rank=2)

    # 3. Subsets utiles (filtre noise)
    for child, parent in sorted(g.get("subsets") or set()):
        if _is_noise_symbol(child) or _is_noise_symbol(parent):
            continue
        if not _hit((child, parent), tokens):
            continue
        add(f"{child} ⊆ {parent}", rank=3)

    # 4. Règles si condition/conclusion dans tokens
    for cond, concl, exc in sorted(g.get("rules") or set()):
        if _is_noise_symbol(cond) or _is_noise_symbol(concl):
            continue
        if not _hit((cond, concl), tokens):
            continue
        extra = f" (sauf {exc})" if exc else ""
        add(f"si {cond} alors {concl}{extra}", rank=2)

    # 5. Négations
    for kind, left, right in sorted(g.get("negatives") or set()):
        if not _hit((left, right), tokens):
            continue
        add(f"{left} n'est pas {right}", rank=2)

    lines.sort(key=lambda x: (x.get("rank", 9), x["content"]))
    out = []
    for row in lines[:limit]:
        clean = {k: v for k, v in row.items() if k != "rank"}
        out.append(clean)
    return out


def mail_entity_hints(
    user_id: str,
    *,
    from_addr: str = "",
    subject: str = "",
    snippet: str = "",
) -> dict[str, Any]:
    """Indices graphe pour un mail (expéditeur / sujet).

    Retourne :
      utile_boost / promo_boost (float),
      reasons (list[str]),
      entities (list[str]),
      lines (list[str]) pour fact_blobs.
    """
    blob = f"{from_addr}\n{subject}\n{snippet}"
    tokens = _tokens(blob)
    # local-part email
    m = re.search(r"([\w.+-]+)@", from_addr or "")
    if m:
        tokens |= _tokens(m.group(1).replace(".", " ").replace("_", " "))
    # domaine
    m2 = re.search(r"@([\w.-]+)", from_addr or "")
    domain = (m2.group(1).casefold() if m2 else "") or ""
    if domain:
        tokens.add(norm_symbol(domain.split(".")[0]))

    out: dict[str, Any] = {
        "utile_boost": 0.0,
        "promo_boost": 0.0,
        "reasons": [],
        "entities": [],
        "lines": [],
    }
    if not tokens:
        return out

    try:
        g = get_graph(user_id)
    except Exception:
        return out

    entities: set[str] = set()
    # Matcher l'élément (domaine / nom), pas le nom d'ensemble dans le sujet
    # (« prise de contact » ne doit pas booster tous les ∈ contact).
    for el, s in g.get("instances") or set():
        if _is_noise_symbol(el) or _is_noise_symbol(s):
            continue
        el_n = norm_symbol(el)
        if el_n not in tokens:
            continue
        entities.add(el_n)
        set_n = norm_symbol(s)
        line = f"{el} ∈ {s}"
        out["lines"].append(line)
        if set_n in _UTILE_SETS or any(u in set_n for u in ("client", "contact", "humain", "utile")):
            out["utile_boost"] += 0.35
            out["reasons"].append(f"graphe: {el} est {s}")
        if set_n in _PROMO_SETS or any(u in set_n for u in ("promo", "spam", "newsletter")):
            out["promo_boost"] += 0.35
            out["reasons"].append(f"graphe: {el} marqué {s}")

    for rel, left, right in g.get("pairs") or set():
        if _PRODUCT_REL_RE.fullmatch(rel or ""):
            continue
        if not _hit((left, right), tokens):
            continue
        entities.add(norm_symbol(left))
        entities.add(norm_symbol(right))
        out["lines"].append(f"{left} —{rel}→ {right}")
        # partenaire / client via relation nommée
        if any(k in (rel or "") for k in ("client", "partenaire", "travaille", "emploie")):
            out["utile_boost"] += 0.4
            out["reasons"].append(f"graphe: relation {rel}({left},{right})")

    out["utile_boost"] = min(0.6, out["utile_boost"])
    out["promo_boost"] = min(0.6, out["promo_boost"])
    out["entities"] = sorted(entities)[:12]
    out["lines"] = out["lines"][:12]
    return out
