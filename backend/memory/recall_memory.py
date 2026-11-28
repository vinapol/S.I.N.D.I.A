"""Recall hybride : RAG (Qdrant) + boost mots-clés, fallback SQL ILIKE."""

from __future__ import annotations

import re

from db import get_connection
from memory.conflicts import filter_winners
from memory.events import journal_events
from memory.qdrant_store import search_facts
from core.identity import DEFAULT_USER_ID


def _evenements_rescents(user_id: str, limit: int = 20) -> list[dict]:
    """Événements du user (Phase 8) habillés en lignes recall-friendlies.

    Les événements capteur vivent sous sindia-system → jamais ici : le
    cloisonnement du recall personnel est conservé. Les événements de règles
    causales (source inference:regle) restent visibles, comme ils l'étaient
    du temps où ils étaient écrits en `facts`."""
    try:
        out = journal_events(user_id=user_id, limit=limit)
    except Exception:
        return []
    if not out.get("ok"):
        return []
    return [
        {
            "id": e.get("id"),
            "content": e.get("contenu"),
            "user_id": user_id,
            "source": e.get("source") or "evenement",
            "confiance": 0.9,
            "tags": e.get("tags") or [],
            "valid_until": None,
            "created_at": e.get("created_at"),
            "updated_at": None,
            "evenement": True,
        }
        for e in out.get("data") or []
        if e.get("contenu")
    ]


_STOP_FR = {
    "quel",
    "quelle",
    "quels",
    "quelles",
    "est",
    "sont",
    "mon",
    "ma",
    "mes",
    "ton",
    "ta",
    "tes",
    "son",
    "sa",
    "ses",
    "comment",
    "quoi",
    "donc",
    "pour",
    "avec",
    "dans",
    "plus",
    "tout",
    "tous",
    "une",
    "des",
    "les",
    "qui",
    "que",
}


def _sql_recall(
    user_id: str,
    tags: list[str] | None,
    query: str | None,
) -> list[dict]:
    conn = get_connection()
    sql = (
        "SELECT id, content, tags, created_at, updated_at, user_id, "
        "source, confiance FROM facts WHERE user_id = %s "
        "AND valid_from <= CURRENT_TIMESTAMP "
        "AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)"
    )
    params: list = [user_id]
    if tags:
        sql += " AND tags && %s"
        params.append(tags)
    if query:
        tokens = [
            t
            for t in re.split(r"\W+", query.casefold())
            if len(t) > 2 and t not in _STOP_FR
        ]
        # Identité : forcer le rappel des tags dédiés
        identity = any(
            t in {"nom", "appelle", "prenom", "prénom", "identite", "identité"}
            for t in tokens
        ) or bool(re.search(r"(?i)\b(nom|appelle|pr[eé]nom|identit)", query or ""))
        if identity:
            sql += " AND (tags && %s OR content ILIKE %s OR content ILIKE %s OR content ILIKE %s)"
            params.extend(
                (
                    ["identité", "nom", "prénom"],
                    "%appelle%",
                    "%prénom%",
                    "%identité%",
                )
            )
        elif tokens:
            clauses = " OR ".join(["content ILIKE %s"] * len(tokens[:6]))
            sql += f" AND ({clauses})"
            params.extend(f"%{t}%" for t in tokens[:6])
        else:
            sql += " AND content ILIKE %s"
            params.append(f"%{query}%")
    sql += " ORDER BY created_at DESC LIMIT 50"
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _rerank(rows: list[dict], query: str) -> list[dict]:
    q = (query or "").casefold()
    tokens = [t for t in re.split(r"\W+", q) if len(t) > 2]

    identity_q = any(
        t in q for t in ("nom", "appelle", "prénom", "prenom", "identité", "identite")
    )

    def key(row: dict) -> float:
        content = (row.get("content") or "").casefold()
        source = str(row.get("source") or "").casefold()
        tags = {str(t).casefold() for t in (row.get("tags") or [])}
        score = float(row.get("score") or 0.0)
        score += sum(0.12 for t in tokens if t in content)
        # indices forts pour identité / sport
        if identity_q and (
            "identité" in content
            or "identite" in content
            or "on m'appelle" in content
            or "je m'appelle" in content
            or "1er prénom" in content
            or "2ème prénom" in content
            or "2eme prenom" in content
            or tags.intersection({"identité", "identite", "nom", "prénom", "prenom"})
            or "techer" in content
        ):
            score += 0.55
            if source in {"user", "sql"} or source.startswith("user"):
                score += 0.25
        elif identity_q and (
            source.startswith("code:") or source.startswith("exploration")
        ):
            # Évite « Appelle Ollama… » qui vole le top sur « comment je m'appelle »
            score -= 0.4
        if "sport" in q and any(
            w in content for w in ("sport", "basket", "foot", "yoga", "tennis")
        ):
            score += 0.25
        # Boost projet actif (faits tagués project:<id>)
        try:
            from session.projects import get_active_project

            proj = get_active_project(str(row.get("user_id") or DEFAULT_USER_ID))
            if proj and f"project:{proj['id']}" in tags:
                score += 0.35
        except Exception:
            pass
        if "snippet" in tags or source == "exploration:level2":
            if any(t in q for t in ("code", "fonction", "snippet", "montre")):
                score += 0.2
        # Offres / tarifs (faits web FR+EN du site)
        if any(t in q for t in ("offre", "offres", "propose", "tarif", "devis", "wordpress")):
            if source.startswith("web:") or any(
                w in content
                for w in (
                    "wordpress",
                    "€",
                    "euro",
                    "devis",
                    "personnalis",
                    "custom site",
                    "priced",
                    "sites wordpress",
                )
            ):
                score += 0.55
            # Bruit canal (offres Codeur / pubs) ≠ tes offres site
            if source.startswith("channel:") or content.startswith(("[mail]", "[slack]")):
                score -= 0.45
        return score

    return sorted(rows, key=key, reverse=True)


def _backfill_horodatage(rows: list[dict]) -> None:
    """Complète created_at/updated_at/source/confiance des faits venus du RAG
    depuis la base SQL (autoritative) — in-place, best-effort. Les faits
    rétractés en SQL (« fantômes » Qdrant jamais purgés) sont élagués."""
    ids = [r.get("id") for r in rows if r.get("id")]
    if not ids:
        return
    conn = get_connection()
    try:
        ts = conn.execute(
            """
            SELECT id, created_at, updated_at, source, confiance, valid_until
            FROM facts WHERE id = ANY(%s)
            """,
            (ids,),
        ).fetchall()
    finally:
        conn.close()
    ts_by_id = {str(t["id"]): t for t in ts or []}
    from core.horloge import maintenant

    reference = maintenant()
    for r in list(rows):
        t = ts_by_id.get(str(r.get("id")))
        if t is None or (
            t["valid_until"] is not None and t["valid_until"] <= reference
        ):
            # rétracté/expiré (ou disparu de SQL) → pas vivant, on ne le garde pas
            rows.remove(r)
            continue
        for k in ("created_at", "updated_at", "source", "confiance"):
            cur = r.get(k)
            # Qdrant pose souvent source=rag : écraser par la source SQL réelle
            if not cur or (
                k == "source"
                and str(cur).casefold() in {"rag", "sql", "qdrant"}
            ):
                r[k] = t[k]


def recall_memory(
    user_id: str,
    tags: list[str] | None = None,
    query: str | None = None,
) -> dict:
    rag_error = None

    if query:
        try:
            rag_hits = search_facts(query, user_id=user_id, score_threshold=0.4)
            if tags:
                tagset = set(tags)
                rag_hits = [
                    h
                    for h in rag_hits
                    if tagset.intersection(h.get("tags") or [])
                ]

            # Fusionne d'éventuels hits SQL exacts (mots-clés)
            try:
                sql_hits = _sql_recall(user_id, tags, query)
            except Exception:
                sql_hits = []

            by_id: dict[str, dict] = {}
            for h in rag_hits:
                by_id[str(h.get("id"))] = h
            for h in sql_hits:
                hid = str(h.get("id"))
                if hid not in by_id:
                    h = dict(h)
                    h["score"] = h.get("score", 0.55)
                    # garder la vraie source (web:/code:/…) pour la provenance
                    h.setdefault("via", "sql")
                    by_id[hid] = h

            # Le payload Qdrant ne porte pas d'horodatage : sans backfill,
            # les faits RAG sortent « date inconnue » et la narration à plage
            # (Phase 6) ne peut pas les classer. La base SQL est autoritative.
            fusion = list(by_id.values())
            try:
                _backfill_horodatage(fusion)
            except Exception:
                pass
            # Phase 8 : les événements du user restent recallables (après le
            # backfill, sinon leur id non-fact les ferait élaguer)
            fusion += _evenements_rescents(user_id)

            merged = _rerank(list(fusion), query)
            merged = filter_winners(merged)
            # Phase 14 — contexte machine/code + provenances
            try:
                from world.state import context_lines_for_recall, group_by_provenance

                merged = list(merged) + context_lines_for_recall(user_id, query)
                by_prov = group_by_provenance(merged)
            except Exception:
                by_prov = {}
            if merged:
                return {
                    "ok": True,
                    "data": merged,
                    "mode": "rag",
                    "by_provenance": {k: len(v) for k, v in by_prov.items()},
                }
        except Exception as e:
            rag_error = str(e)

    try:
        rows = filter_winners(
            _sql_recall(user_id, tags, query) + _evenements_rescents(user_id)
        )
        try:
            from world.state import context_lines_for_recall, group_by_provenance

            rows = list(rows) + context_lines_for_recall(user_id, query)
            by_prov = group_by_provenance(rows)
        except Exception:
            by_prov = {}
        out: dict = {
            "ok": True,
            "data": rows,
            "mode": "sql",
            "by_provenance": {k: len(v) for k, v in by_prov.items()},
        }
        if rag_error:
            out["rag_warning"] = rag_error
        return out
    except Exception as e:
        return {"ok": False, "error": str(e)}
