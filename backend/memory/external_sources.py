"""Phase 9 — Ingestion de sources externes auditées (documents / web).

Découpe les textes en phrases déterministes, crée les faits horodatés et sourcés
avec la confiance actuelle de la source (table `sources`), alimente la file
`relation_candidates` (« À valider ») et indexe dans le RAG sans écriture
directe non validée dans le graphe.
"""

from __future__ import annotations

import re

from db import get_connection
from memory.conflicts import confiance_de_source
from memory.create_memory import create_memory

_SENTENCE_SPLIT_RE = re.compile(r"(?:[\r\n]+|(?<=[.!?])\s+)")


def _norm_for_dedup(s: str) -> str:
    return (s or "").strip().rstrip(".!? ").lower()


def split_sentences(text: str) -> list[str]:
    """Découpe un texte en phrases nettoyées (regex sur . ! ? \n)."""
    raw_chunks = _SENTENCE_SPLIT_RE.split(text or "")
    sentences: list[str] = []
    for chunk in raw_chunks:
        c = chunk.strip().strip("-*• \t")
        # Ignorer les fragments trop courts ou sans lettres
        if len(c) >= 3 and any(ch.isalpha() for ch in c):
            sentences.append(c)
    return sentences


def ingest_text(
    user_id: str,
    texte: str,
    source: str = "doc",
    titre: str | None = None,
    tags: list[str] | None = None,
    max_faits: int = 200,
) -> dict:
    """Ingère un texte brut issu d'un document ou d'une page web.

    - Découpe en phrases déterministe.
    - Vérifie la confiance actuelle de la source (sources.confiance).
    - Déduplique contre les faits vivants existants.
    - Écrit via `create_memory` (faits sourcés + détection conflits + relations candidates).
    - Plafonne à `max_faits` assertions par ingestion.
    """
    clean_text = (texte or "").strip()
    if not clean_text:
        return {"ok": False, "error": "texte vide"}
    if not user_id:
        return {"ok": False, "error": "user_id requis"}
    source = (source or "doc").strip()

    sentences = split_sentences(clean_text)
    if not sentences:
        return {"ok": False, "error": "aucune phrase exploitable trouvée"}

    existing_contents: set[str] = set()
    confiance: float = 1.0

    conn = None
    try:
        conn = get_connection()
        confiance = confiance_de_source(conn, source)
        rows = conn.execute(
            """
            SELECT content FROM facts
            WHERE user_id = %s
              AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
            """,
            (user_id,),
        ).fetchall()
        for r in rows or []:
            c = r["content"] if isinstance(r, dict) or hasattr(r, "__getitem__") else r[0]
            if c:
                existing_contents.add(_norm_for_dedup(c))
    except Exception:
        # En environnement sans DB ouverte au préalable, confiance par défaut 1.0
        pass
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    base_tags = list(tags) if tags is not None else []
    if not base_tags:
        if source.startswith("doc:"):
            base_tags.append("doc")
        elif source.startswith("web:"):
            base_tags.append("web")
    if titre and titre not in base_tags:
        base_tags.append(titre)

    faits_crees: list[dict] = []
    candidates_creees: list[str] = []
    conflits_detectes: list[str] = []
    ignores = 0
    seen_in_batch: set[str] = set()

    from memory.trust import neutralize_authority_markers

    # Tag explicite non fiable pour les ingestions web/doc
    if "external" not in {t.casefold() for t in base_tags}:
        base_tags = list(base_tags) + ["external"]

    for s in sentences:
        if len(faits_crees) >= max_faits:
            break
        # Neutralisation avant dédup (marqueurs d'autorité ≠ contenu utile)
        s_clean = neutralize_authority_markers(s)
        norm = _norm_for_dedup(s_clean)
        if norm in existing_contents or norm in seen_in_batch:
            ignores += 1
            continue
        seen_in_batch.add(norm)

        res = create_memory(
            content=s_clean,
            tags=base_tags,
            user_id=user_id,
            source=source,
            confiance=confiance,
            channel="server",
        )
        if res.get("ok"):
            faits_crees.append(res.get("data") or {})
            if res.get("candidats"):
                candidates_creees.extend(res["candidats"])
            if res.get("conflits"):
                conflits_detectes.extend(res["conflits"])
            existing_contents.add(norm)
        else:
            ignores += 1

    return {
        "ok": True,
        "source": source,
        "confiance": confiance,
        "total_phrases": len(sentences),
        "faits": faits_crees,
        "faits_count": len(faits_crees),
        "candidates": candidates_creees,
        "candidates_count": len(candidates_creees),
        "conflits": conflits_detectes,
        "conflits_count": len(conflits_detectes),
        "ignores_count": ignores,
    }
