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

Le navigateur n'est autorisé avec credentials que pour Vite sur le port
`5175` (`localhost` et `127.0.0.1`) et les origines Tauri 2
(`tauri://localhost`, `http://tauri.localhost`, `https://tauri.localhost`).
Un frontend lancé sur `5176`, ou Expo web (`http://localhost:8081`), exige
`BACKEND_CORS_DEV=1` (ou `true`) dans `backend/.env`, puis un redémarrage
de l'API. Détail et origines supplémentaires : `backend/.env.example`
(`BACKEND_CORS_ORIGINS`).

Moteur symbolique : Python par défaut (`INFER_BACKEND=python`). `clingo`
reproduit la même clôture et accepte des règles à variables. Détail :
`backend/core/MODELE_SYMBOLIQUE_ASP.md`.

Seed graphe / mémoire (optionnel, ontologie générique) :

```bash
cd backend && PYTHONPATH=. python scripts/seed_graph.py
# si seed_profile.local.py existe → profil local ; sinon démo publique
```

---

## Mobile (Expo)

App Expo **SDK 58** (`mobile/`, dossier gitignoré).

```bash
make mobile-env   # détecte l’IPv4 LAN → EXPO_PUBLIC_API_BASE dans mobile/.env
make mobile       # mobile-env puis expo start --lan
```

| Cible | `EXPO_PUBLIC_API_BASE` |
|-------|------------------------|
| Téléphone réel (même Wi‑Fi) | `http://<IP-LAN>:8000` via `make mobile-env` |
| Émulateur Android | `http://10.0.2.2:8000` (alias localhost du PC) |

Auth : `EXPO_PUBLIC_AUTH_USER` / `EXPO_PUBLIC_AUTH_PASSWORD` (et `EXPO_PUBLIC_DEFAULT_USER_ID`) dans `mobile/.env` — voir `mobile/.env.example`. Backend joignable en `0.0.0.0:8000` pour le LAN.

L'app native n'envoie pas d'`Origin` : le CORS ne s'applique pas. Expo web
(`expo start` puis w, origine `http://localhost:8081`) en est sujet et a
besoin de `BACKEND_CORS_DEV=1`.

---

## Documentation

S.I.N.D.I.A est aujourd'hui **cliente** MCP (`backend/tools/mcp_client.py`, routes `/mcp/servers`).
La note [docs/mcp.md](docs/mcp.md) décrit un **serveur** MCP encore à construire : JARVIS, FRIDAY, EDITH, Ultron et Vision pourraient lui **apprendre** des choses (contexte filtré, leçons en attente validées par Moïse). Ils n'agissent ni à sa place, ni par son intermédiaire.
