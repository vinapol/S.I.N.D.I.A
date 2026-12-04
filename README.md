# S.I.N.D.I.A.

**Symbolique Inference Network Deterministic Intelligence Assistant**

Assistant local : le LLM comprend, une couche **déterministe** (ensembles / relations) route et déduit, les **tools** exécutent, la **mémoire** ancre (SQL, RAG, Neo4j).

> Hub : [Chatbot Architectures Showcase](https://github.com/vinapol/chatbot-architectures-showcase)

```
Input (LLM + vision)
        ↓
Déterminisme (ensembles · relations · routage)
        ↓
Tools (code · calcul · PDF · …)
        ↓
Mémoire (Postgres · RAG · médias · Neo4j)
```

---

## Prérequis

- Docker + Docker Compose
- Python 3.12+
- Node.js 20+
- [Ollama](https://ollama.com) en local (hors Compose)

Modèles utiles :

```bash
ollama pull qwen2.5:3b
ollama pull qwen2.5-coder:7b
ollama pull nomic-embed-text
# optionnel vision
ollama pull moondream
```

---

## Installation

```bash
cd sindia
make setup          # venv + deps Python + npm + .env depuis .env.example
make up             # Postgres, Qdrant, Neo4j, Redis
```

Personnalise ensuite `backend/.env` (et `frontend/.env.local` si besoin) :

| Variable | Rôle |
|----------|------|
| `DEFAULT_USER_ID` | Partition mémoire / médias |
| `OWNER_DISPLAY_NAME` | Vocatif persona |
| `AUTH_BOOTSTRAP_*` | Compte initial si auth activée |
| `VITE_DEFAULT_USER_ID` | Même id côté UI (`frontend/.env.local`) |

Les valeurs avec espaces dans `.env` doivent être **entre guillemets**.  
Les `.env` locaux, `data/`, tokens et `mcp_servers.json` sont gitignorés.

---

## Lancer

```bash
make backend        # API  → http://127.0.0.1:8000
make frontend       # UI   → http://127.0.0.1:5175
# ou tout d’un coup (stack déjà up) :
make help           # liste des cibles
```

| Service | Port |
|---------|------|
| API | `8000` |
| Frontend | `5175` |
| Postgres | `5433` |
| Qdrant | `6335` |
| Neo4j | `7474` / `7687` |
| Redis | `6380` |

Moteur symbolique : Python par défaut (`INFER_BACKEND=python`). `clingo`
reproduit la même clôture et accepte des règles à variables. Détail :
`backend/core/MODELE_SYMBOLIQUE_ASP.md`.

Seed graphe / mémoire (optionnel, ontologie générique) :

```bash
cd backend && PYTHONPATH=. python scripts/seed_graph.py
# si seed_profile.local.py existe → profil local ; sinon démo publique
```
