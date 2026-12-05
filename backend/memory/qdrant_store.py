"""Index vectoriel des faits SINDIA (Qdrant)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from dotenv import load_dotenv
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from memory.embeddings import embed_document, embed_query, embedding_dim

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

COLLECTION = os.getenv("QDRANT_COLLECTION", "sindia_facts")


@lru_cache(maxsize=1)
def get_qdrant() -> QdrantClient:
    # api_key uniquement si QDRANT_API_KEY est défini (sinon auth off côté serveur).
    api_key = (os.getenv("QDRANT_API_KEY") or "").strip() or None
    return QdrantClient(
        url=os.getenv("QDRANT_URL", "http://127.0.0.1:6335"),
        api_key=api_key,
        check_compatibility=False,
    )


def ensure_collection() -> None:
    """Crée la collection ; la recrée si la dim du modèle a changé."""
    client = get_qdrant()
    dim = embedding_dim()
    names = {c.name for c in client.get_collections().collections}
    if COLLECTION in names:
        info = client.get_collection(COLLECTION)
        vectors = info.config.params.vectors
        current = getattr(vectors, "size", None) if vectors is not None else None
        if current == dim:
            return
        client.delete_collection(COLLECTION)
    client.create_collection(
        collection_name=COLLECTION,
        vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
    )


def upsert_fact(
    fact_id: str | UUID,
    content: str,
    user_id: str,
    tags: list[str] | None = None,
) -> None:
    ensure_collection()
    vector = embed_document(content)
    point_id = str(fact_id)
    get_qdrant().upsert(
        collection_name=COLLECTION,
        points=[
            qm.PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "user_id": user_id,
                    "content": content,
                    "tags": tags or [],
                },
            )
        ],
    )


def delete_fact(fact_id: str | UUID) -> None:
    try:
        ensure_collection()
        get_qdrant().delete(
            collection_name=COLLECTION,
            points_selector=qm.PointIdsList(points=[str(fact_id)]),
        )
    except Exception:
        pass


def search_facts(
    query: str,
    user_id: str,
    *,
    limit: int = 8,
    score_threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """Recherche sémantique filtrée par user_id."""
    ensure_collection()
    vector = embed_query(query)
    response = get_qdrant().query_points(
        collection_name=COLLECTION,
        query=vector,
        query_filter=qm.Filter(
            must=[
                qm.FieldCondition(
                    key="user_id",
                    match=qm.MatchValue(value=user_id),
                )
            ]
        ),
        limit=limit,
        score_threshold=score_threshold,
        with_payload=True,
    )
    rows: list[dict[str, Any]] = []
    for h in response.points:
        payload = h.payload or {}
        rows.append(
            {
                "id": str(h.id),
                "content": payload.get("content", ""),
                "tags": payload.get("tags") or [],
                "user_id": payload.get("user_id"),
                "score": h.score,
                "source": "rag",
            }
        )
    return rows
