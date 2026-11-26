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


def _tokens(text: str) -> set[str]:
    toks = {norm_symbol(w) for w in re.split(r"\W+", text or "")}
    toks.discard("")
    # ignore ultra-courts FR
    return {t for t in toks if len(t) >= 3 or t in {"eu", "uk", "us"}}


def _hit(row: tuple | list, tokens: set[str]) -> bool:
    return any(norm_symbol(str(s)) in tokens for s in row if s)


def recall_lines(
    user_id: str,
    message: str,
    *,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Lignes injectables recall / chitchat, ordonnées par pertinence."""
    tokens = _tokens(message)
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
