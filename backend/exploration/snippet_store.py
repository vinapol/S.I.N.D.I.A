"""Persistance des snippets de code validés par exécution (Niveau 2).

Stocke dans la table `code_snippets` (migration 0010) :
- les snippets ayant passé leurs assertions (verdict='passed')
- les traces d'échec pour analyse (verdict='failed')

Les snippets validés sont également indexés dans le RAG (Qdrant) via
`upsert_fact` pour être retrouvables lors des sessions de chat.
"""

from __future__ import annotations

from typing import Any


def _row_get(row: Any, key: str | int, default: Any = None) -> Any:
    """Accès compatible dict_row (prod) et tuple/FakeCursor (tests)."""
    if row is None:
        return default
    if isinstance(row, dict):
        return row.get(key if isinstance(key, str) else list(row.keys())[key], default)
    try:
        return row[key]
    except Exception:
        return default


def save_snippet(
    *,
    user_id: str,
    sujet: str,
    description: str,
    code: str,
    verdict: str,
    erreur: str | None = None,
    tentatives: int = 1,
    langage: str = "python",
    source: str = "exploration:level2",
) -> dict[str, Any]:
    """Enregistre un snippet dans la base SQL.

    Si verdict == 'passed', ajoute aussi le snippet au RAG (Qdrant) via
    upsert_fact pour le rendre retrouvable lors des conversations.

    Returns:
        {"ok": bool, "id": str | None, "error": str | None}
    """
    if verdict not in ("passed", "failed", "skipped"):
        return {"ok": False, "id": None, "error": f"verdict invalide : {verdict!r}"}

    snippet_id: str | None = None
    try:
        from db import get_connection
        conn = get_connection()
        try:
            row = conn.execute(
                """
                INSERT INTO code_snippets
                    (user_id, langage, sujet, description, code, verdict,
                     erreur, tentatives, source)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id::text AS id
                """,
                (user_id, langage, sujet, description, code, verdict,
                 erreur, tentatives, source),
            ).fetchone()
            conn.commit()
            snippet_id = _row_get(row, "id")
            if snippet_id is None:
                snippet_id = _row_get(row, 0)
            if snippet_id is not None:
                snippet_id = str(snippet_id)
        finally:
            conn.close()
    except Exception as exc:
        return {"ok": False, "id": None, "error": str(exc)}

    # Indexation RAG uniquement pour les snippets validés
    if verdict == "passed" and snippet_id:
        try:
            from memory.create_memory import create_memory  # noqa: PLC0415
            fact_content = (
                f"[Snippet validé] Sujet : {sujet}. "
                f"Description : {description} "
                f"Code (Python) : {code[:400]}"
            )
            create_memory(
                content=fact_content,
                tags=["code", "snippet", sujet],
                user_id=user_id,
                source=source,
                confiance=0.95,
            )
        except Exception:
            pass  # RAG non critique ; le SQL est déjà persisté

    return {"ok": True, "id": snippet_id, "error": None}


def list_snippets(
    *,
    user_id: str,
    sujet: str | None = None,
    verdict: str | None = "passed",
    limit: int = 50,
) -> dict[str, Any]:
    """Liste les snippets persistés, filtrés optionnellement par sujet et verdict.

    Returns:
        {"ok": bool, "snippets": list[dict], "error": str | None}
    """
    try:
        from db import get_connection
        conn = get_connection()
        try:
            conditions = ["user_id = %s"]
            params: list[Any] = [user_id]
            if sujet:
                conditions.append("sujet = %s")
                params.append(sujet)
            if verdict:
                conditions.append("verdict = %s")
                params.append(verdict)
            where = " AND ".join(conditions)
            params.append(limit)
            rows = conn.execute(
                f"""
                SELECT id::text AS id, langage, sujet, description, code, verdict,
                       erreur, tentatives, source, created_at
                FROM code_snippets
                WHERE {where}
                ORDER BY created_at DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
        finally:
            conn.close()

        snippets = []
        for r in rows:
            if isinstance(r, dict):
                created = r.get("created_at")
                snippets.append(
                    {
                        "id": str(r.get("id")),
                        "langage": r.get("langage"),
                        "sujet": r.get("sujet"),
                        "description": r.get("description"),
                        "code": r.get("code"),
                        "verdict": r.get("verdict"),
                        "erreur": r.get("erreur"),
                        "tentatives": r.get("tentatives"),
                        "source": r.get("source"),
                        "created_at": created.isoformat() if created and hasattr(created, "isoformat") else created,
                    }
                )
            else:
                snippets.append(
                    {
                        "id": r[0],
                        "langage": r[1],
                        "sujet": r[2],
                        "description": r[3],
                        "code": r[4],
                        "verdict": r[5],
                        "erreur": r[6],
                        "tentatives": r[7],
                        "source": r[8],
                        "created_at": r[9].isoformat() if r[9] else None,
                    }
                )
        return {"ok": True, "snippets": snippets, "error": None}
    except Exception as exc:
        return {"ok": False, "snippets": [], "error": str(exc)}


def find_matching_snippets(
    user_id: str,
    query: str,
    *,
    limit: int = 3,
    min_score: int = 2,
) -> list[dict[str, Any]]:
    """Retrouve des snippets *passed* pertinents pour une question en langage naturel.

    Score déterministe : recouvrement de tokens (query ∩ description/sujet/code).
    """
    import re

    q = (query or "").casefold()
    # Mots vides / génériques : ne doivent pas départager les snippets
    stop = {
        "montre", "donner", "donne", "affiche", "code", "fonction", "python",
        "snippet", "comment", "pour", "dans", "avec", "une", "des", "les",
        "mon", "ton", "que", "qui", "quoi", "valid", "valide", "ecris", "écris",
    }
    tokens = {
        t for t in re.split(r"\W+", q) if len(t) > 2 and t not in stop
    }
    if not tokens:
        return []

    # Indices utiles : noms de fonctions demandés explicitement
    def_names = set(re.findall(r"\b([a-z_][a-z0-9_]{2,})\b", q)) - stop

    listed = list_snippets(user_id=user_id, verdict="passed", limit=100)
    if not listed.get("ok"):
        return []

    scored: list[tuple[int, dict[str, Any]]] = []
    for snip in listed.get("snippets") or []:
        if snip.get("sujet") == "debug":
            continue
        desc = str(snip.get("description") or "").casefold()
        sujet = str(snip.get("sujet") or "").casefold()
        code = str(snip.get("code") or "")
        desc_words = set(re.split(r"\W+", desc))
        code_words = set(re.split(r"\W+", code.casefold()))

        # Description pèse plus que le corps du code (évite les faux positifs)
        score = 3 * len(tokens & desc_words) + len(tokens & code_words)
        if sujet and sujet in tokens:
            score += 2

        # Bonus fort : nom de fonction explicitement demandé
        for name in def_names:
            if re.search(rf"\bdef\s+{re.escape(name)}\b", code):
                score += 5
            if name in desc_words:
                score += 2

        # Bonus phrases clés
        if "occurrence" in q and "occurrence" in desc:
            score += 4
        if "aplat" in q and "aplat" in desc:
            score += 4
        if "premier" in q and "premier" in desc:
            score += 4
        if ("inverser" in q or "inverse" in q) and "invers" in desc:
            score += 4
        if ("extraire" in q or "entiers" in q) and (
            "extraire" in desc or "entier" in desc or "nombres" in desc
        ):
            score += 5
        elif "nombres" in tokens and "nombres" in desc:
            score += 4
        if ("mot" in tokens or "mots" in tokens) and re.search(r"\bmots?\b", desc):
            score += 4
        if ("tri" in q or "trier" in q or "trie" in q) and "tri" in desc:
            score += 4

        if score >= min_score:
            scored.append((score, snip))

    scored.sort(key=lambda x: (-x[0], x[1].get("created_at") or ""))
    return [s for _, s in scored[:limit]]


def backfill_facts(user_id: str = "moise") -> dict[str, Any]:
    """Indexe en mémoire (faits + RAG) les snippets passed pas encore sourcés."""
    listed = list_snippets(user_id=user_id, verdict="passed", limit=200)
    if not listed.get("ok"):
        return {"ok": False, "error": listed.get("error"), "added": 0}

    added = 0
    for snip in listed.get("snippets") or []:
        if snip.get("sujet") == "debug":
            continue
        try:
            from memory.create_memory import create_memory

            fact_content = (
                f"[Snippet validé] Sujet : {snip.get('sujet')}. "
                f"Description : {snip.get('description')} "
                f"Code (Python) : {(snip.get('code') or '')[:400]}"
            )
            res = create_memory(
                content=fact_content,
                tags=["code", "snippet", str(snip.get("sujet") or "code")],
                user_id=user_id,
                source="exploration:level2",
                confiance=0.95,
            )
            if res.get("ok"):
                added += 1
        except Exception:
            continue
    return {"ok": True, "added": added}


def get_challenge_stats(user_id: str) -> dict[str, Any]:
    """Retourne les statistiques par verdict pour un utilisateur."""
    try:
        from db import get_connection
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT verdict, COUNT(*) AS n FROM code_snippets
                WHERE user_id = %s
                GROUP BY verdict
                """,
                (user_id,),
            ).fetchall()
        finally:
            conn.close()
        stats: dict[str, int] = {}
        for r in rows:
            if isinstance(r, dict):
                stats[str(r["verdict"])] = int(r["n"] if "n" in r else r.get("count", 0))
            else:
                stats[str(r[0])] = int(r[1])
        return {
            "ok": True,
            "passed": stats.get("passed", 0),
            "failed": stats.get("failed", 0),
            "skipped": stats.get("skipped", 0),
        }
    except Exception as exc:
        return {"ok": False, "passed": 0, "failed": 0, "skipped": 0, "error": str(exc)}
