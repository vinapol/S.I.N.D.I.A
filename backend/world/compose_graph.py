"""Remonte code_compose_recipes → graphe A ∪ B ⇒ C ×poids."""

from __future__ import annotations

from typing import Any

from core.relations_store import bump_compose, list_compose, norm_symbol
from world.code_syntax import dominant_pair, extract_tags, seed_syntax_alphabet

DELTA_SUCCESS = 0.15
DELTA_ERROR = -0.25


_HYP_STOP = frozenset(
    {
        "1",
        "2",
        "3",
        "hypothese",
        "hypothesis",
        "composition",
        "compose",
        "la",
        "le",
        "les",
        "de",
        "des",
        "du",
        "une",
        "un",
        "et",
        "en",
        "avec",
        "pour",
        "qui",
        "que",
        "prend",
        "puis",
        "dans",
        "sur",
        "par",
        "a⊕b",
        "aob",
        "c",
    }
)


def _hypothesis_symbol(hypothesis: str, glue_tags: list[str]) -> str:
    """Symbole C compact (≤4 tokens utiles), pas l'hypothèse entière."""
    import re

    raw = (hypothesis or "").strip()
    # enlever préfixe "1) Hypothèse C :"
    raw = re.sub(
        r"^\s*\d+\)\s*", "", raw, flags=re.I
    )
    raw = re.sub(
        r"^(hypoth[eè]se\s*c\s*[:\-–]?\s*)", "", raw, flags=re.I
    )
    toks = [
        t
        for t in re.split(r"[^A-Za-z0-9⊕]+", raw)
        if len(t) >= 3 and norm_symbol(t) not in _HYP_STOP
    ]
    parts = [norm_symbol(t) for t in toks[:4]]
    parts = [p for p in parts if p and p not in _HYP_STOP]
    if parts:
        return "_".join(parts)[:80]
    if glue_tags:
        return glue_tags[0]
    return "composition"


def rule_from_codes(
    *,
    code_a: str = "",
    code_b: str = "",
    glue: str = "",
    hypothesis: str = "",
    langage: str = "python",
) -> dict[str, Any] | None:
    """Déduit (A, B, C) depuis syntaxe des briques / glue."""
    tags_a = extract_tags(code_a, langage=langage)
    tags_b = extract_tags(code_b, langage=langage)
    tags_g = extract_tags(glue, langage=langage)

    pair = dominant_pair(tags_a + tags_b)
    if not pair:
        pair = dominant_pair(tags_g)
    if not pair:
        # dernier recours : un tag de chaque côté si possible
        if tags_a and tags_b and tags_a[0] != tags_b[0]:
            pair = (tags_a[0], tags_b[0])
        else:
            return None

    left, right = pair
    result = _hypothesis_symbol(hypothesis, tags_g or tags_a or tags_b)
    if result in (left, right):
        result = norm_symbol(f"{result}_compose")
    return {
        "left_el": left,
        "right_el": right,
        "result": result,
        "tags_a": tags_a,
        "tags_b": tags_b,
        "tags_glue": tags_g,
    }


def learn_recipe(
    user_id: str,
    *,
    ok: bool,
    code_a: str = "",
    code_b: str = "",
    glue: str = "",
    hypothesis: str = "",
    langage: str = "python",
    recipe_id: str | None = None,
    occurrences: int = 1,
) -> dict[str, Any]:
    """Bump positif (accept) ou négatif (échec) sur la règle déduite."""
    rule = rule_from_codes(
        code_a=code_a,
        code_b=code_b,
        glue=glue,
        hypothesis=hypothesis,
        langage=langage,
    )
    if not rule:
        return {"ok": False, "error": "pas assez de tags syntaxe", "rule": None}

    occ = max(1, int(occurrences or 1))
    if ok:
        delta = DELTA_SUCCESS * min(occ, 5)
    else:
        delta = DELTA_ERROR

    out = bump_compose(
        user_id,
        rule["left_el"],
        rule["right_el"],
        rule["result"],
        delta,
        recipe_id=recipe_id,
        source="learn:compose",
    )
    return {**out, "rule": rule, "delta": delta}


def sync_recipes_to_graph(user_id: str, *, limit: int = 200) -> dict[str, Any]:
    """Backfill des recettes accepted → COMPOSE."""
    seed = seed_syntax_alphabet(user_id, langages=("python", "typescript"))
    from exploration.compose_causal import ensure_schema, list_recipes
    from exploration.snippet_store import list_snippets

    ensure_schema()
    recipes = list_recipes(user_id, statut="accepted", limit=limit).get("data") or []
    bank = list_snippets(user_id=user_id, verdict="passed", limit=200).get("snippets") or []
    by_id = {str(s.get("id")): s for s in bank}

    synced = 0
    skipped = 0
    errors: list[str] = []
    for r in recipes:
        a = by_id.get(str(r.get("snippet_a") or ""))
        b = by_id.get(str(r.get("snippet_b") or ""))
        # glue peut être absent de list_recipes — recharger si besoin
        glue = ""
        hyp = r.get("hypothesis") or ""
        lang = r.get("langage") or "python"
        try:
            from db import get_connection

            conn = get_connection()
            try:
                row = conn.execute(
                    """
                    SELECT glue_code, hypothesis, langage, occurrences
                    FROM code_compose_recipes WHERE id = %s::uuid AND user_id = %s
                    """,
                    (r.get("id"), user_id),
                ).fetchone()
            finally:
                conn.close()
            if row:
                glue = row["glue_code"] if isinstance(row, dict) else row[0]
                hyp = (row["hypothesis"] if isinstance(row, dict) else row[1]) or hyp
                lang = (row["langage"] if isinstance(row, dict) else row[2]) or lang
                occ = int(
                    (row["occurrences"] if isinstance(row, dict) else row[3]) or 1
                )
            else:
                occ = int(r.get("occurrences") or 1)
        except Exception as e:
            errors.append(str(e))
            occ = int(r.get("occurrences") or 1)

        out = learn_recipe(
            user_id,
            ok=True,
            code_a=(a or {}).get("code") or "",
            code_b=(b or {}).get("code") or "",
            glue=glue or "",
            hypothesis=hyp,
            langage=lang,
            recipe_id=str(r.get("id") or "") or None,
            occurrences=occ,
        )
        if out.get("ok"):
            synced += 1
        else:
            skipped += 1
            if out.get("error"):
                errors.append(str(out["error"]))

    return {
        "ok": True,
        "seed": seed,
        "recipes": len(recipes),
        "synced": synced,
        "skipped": skipped,
        "composes": len(list_compose(user_id, limit=500)),
        "errors": errors[:8],
    }


def prior_compose_lines(
    user_id: str, message: str = "", *, limit: int = 4
) -> list[str]:
    """Lignes injectables dans code_prior."""
    from world.code_syntax import extract_tags

    tags = extract_tags(message or "", langage="python", limit=8)
    # aussi tokens message comme symboles faibles
    from core.relations_store import top_compose_for

    words = [w for w in (message or "").replace("/", " ").split() if len(w) > 2][:8]
    rows = top_compose_for(user_id, tags + words, limit=limit)
    lines = []
    for r in rows:
        p = float(r.get("poids") or 1.0)
        lines.append(
            f"- {r['left_el']} ∪ {r['right_el']} ⇒ {r['result']} ×{p:.2f}"
        )
    return lines
