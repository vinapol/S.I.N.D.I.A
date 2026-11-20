# Mémoire SINDIA (MVP)

## SQL — `schema.sql`

À remplir ici. Postgres **SINDIA** (compose dédié) :

`postgresql://sindia:sindia@127.0.0.1:5433/sindia`

Le fichier est auto-appliqué au **premier** `docker compose up` (initdb).

### Contrat tool `remember_fact`

Entrée : texte (+ tags optionnels).  
Sortie : fait persisté avec `id`.

Colonnes utiles (indicatif) :
- `facts.id`
- `facts.content` (texte du fait)
- `facts.tags` (tableau texte ou table `fact_tags`)
- `facts.created_at`
- `facts.user_id` (si multi-utilisateur plus tard)

### RAG — `search_docs`

Hors SQL (Qdrant). Les docs / embeddings viendront ensuite ; le déterminisme route déjà `RECALL` vers ce tool.
