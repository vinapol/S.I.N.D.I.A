# Mémoire SINDIA

## SQL — `schema.sql`

Postgres **SINDIA** (compose dédié) :

`postgresql://sindia:sindia@127.0.0.1:5433/sindia`

Le schéma initial est appliqué au **premier** `docker compose up` (initdb).
Les évolutions suivantes sont dans `memory/migrations/`.

### Contrat tool `create_memory`

Entrée : texte (+ tags optionnels), `user_id`.  
Sortie : fait persisté avec `id`. Une écriture qui contredit un fait vivant
ne supprime rien : les deux sont marqués `conflit` (tranchage HITL).

Colonnes utiles :
- `facts.id`, `facts.content`, `facts.tags`, `facts.user_id`
- `facts.valid_from` / `facts.valid_until` (rétractation)
- `facts.source`, `facts.confiance`, `facts.conflit`

### RAG

Qdrant (`memory/qdrant_store.py`), embeddings Ollama. L'index est best-effort :
le fait SQL reste si Qdrant est absent. Le routage `RECALL` appelle
`recall_memory` (SQL + recherche vectorielle).
