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

- Docker + Docker Compose (recommandé pour la stack de données)
- Optionnel : Podman + paquet `podman-compose` (voir note Podman ci-dessous)
- Python 3.12+
- Node.js 20+
- [Ollama](https://ollama.com) en local (hors Compose)
- (optionnel IDE) [Podman](https://podman.io) rootless pour `make ide-image`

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

Les commandes se lancent depuis la **racine du dépôt** (`sindia/` — là où se
trouvent `Makefile` et `docker-compose.yml`) :

```bash
cd sindia           # racine du dépôt S.I.N.D.I.A. (pas un sous-dossier)
make setup          # venv + deps Python + npm + .env depuis .env.example
make up             # Postgres, Qdrant, Neo4j, Redis (bind 127.0.0.1)
```

`make env` ne crée `backend/.env` **que s'il est absent** : secrets aléatoires pour
`AUTH_BOOTSTRAP_PASSWORD`, `REDIS_PASSWORD` et `QDRANT_API_KEY`. Un `.env`
existant n'est jamais écrasé (volumes / mots de passe Postgres·Neo4j inchangés).

### Podman et volumes

Par défaut, `make` préfère **Docker** (`ENGINE` / `COMPOSE` auto-détectés ;
surcharge : `ENGINE=podman` ou `COMPOSE="podman compose"`). Les volumes Docker
**ne sont pas visibles** par Podman : aucune migration — la stack de données
reste sur Docker. L'IDE sandbox utilise Podman **indépendamment** de la stack
Compose. Pour `podman compose`, installe le paquet `podman-compose`
(Debian/Ubuntu : `sudo apt install podman-compose`). Diagnostic :
`make stack-status`.

Personnalise ensuite `backend/.env` (et `frontend/.env.local` si besoin) :

| Variable | Rôle |
|----------|------|
| `DEFAULT_USER_ID` | Partition mémoire / médias |
| `OWNER_DISPLAY_NAME` | Vocatif persona |
| `AUTH_BOOTSTRAP_*` | Compte initial si auth activée |
| `VITE_DEFAULT_USER_ID` | Même id côté UI (`frontend/.env.local`) |
| `SINDIA_BIND_ADDR` | Bind ports Docker (défaut `127.0.0.1`) |
| `REDIS_PASSWORD` | Si défini : `requirepass` Redis + clients |
| `QDRANT_API_KEY` | Si défini : API key Qdrant + client |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | Compose Postgres (défaut `sindia` / `sindia`) |
| `NEO4J_PASSWORD` | Compose Neo4j (défaut `sindia`) |
| `SINDIA_ALLOW_INSECURE` | Contournement explicite de la garde démarrage |

Les valeurs avec espaces dans `.env` doivent être **entre guillemets**.  
Les `.env` locaux, `data/`, tokens et `mcp_servers.json` sont gitignorés.

### Sécurité locale (bind + secrets)

- Ports Compose publiés sur **`127.0.0.1`** par défaut (`SINDIA_BIND_ADDR`).
- API / Vite : **`127.0.0.1`** par défaut. Opt-in LAN : `make backend SINDIA_BIND_LAN=1`
  (ou `HOST=0.0.0.0`).
- Hors loopback (`SINDIA_BIND_ADDR` / `SINDIA_HOST`) : `AUTH_ENABLED=0`, bootstrap
  `change-me-now`, ou mots de passe Postgres/Neo4j/Redis par défaut → démarrage
  refusé (sauf `SINDIA_ALLOW_INSECURE=1`).
- **`.env` déjà présent** : `make bootstrap-env` ne l'écrase pas. Faire tourner
  les mots de passe (`POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, `REDIS_PASSWORD`,
  `AUTH_BOOTSTRAP_PASSWORD`) si l'install date d'avant le durcissement — un volume
  Docker conserve l'ancien secret tant qu'on ne le change pas côté service.
- Redis / Qdrant : auth **uniquement** si la variable correspondante est posée
  (install existante sans secret continue de fonctionner).

Activer Redis / Qdrant auth sur une install déjà en place :

```bash
# 1. Générer et ajouter dans backend/.env
# REDIS_PASSWORD=$(openssl rand -hex 16)
# QDRANT_API_KEY=$(openssl rand -hex 24)
# REDIS_URL=redis://:${REDIS_PASSWORD}@127.0.0.1:6380/0

# 2. Recréer les services concernés (garde les volumes)
make down
make up
```

### Après un pull

Après un `git pull`, vérifie les nouvelles clés d'environnement sans toucher aux
valeurs secrètes :

```bash
make env-diff   # noms des clés de backend/.env.example absentes de backend/.env
```

Recopie manuellement les clés manquantes depuis `backend/.env.example` vers
`backend/.env` (ne jamais committer `.env`). Points d'attention récents :

- `HITL_AUTO_ACCEPT=0` et `WORLD_PREDICT_ACTIVE=0` — **défauts changés** ; les
  installs existantes doivent les fixer explicitement à `0` si encore à `1`
- `SELF_IMPROVE_*` — kill switch et budgets d'auto-amélioration (défaut off)
- `IDE_*` — bac à sable IDE (désactivé par défaut)
- `PLAN_NEXT_AUTO_REMEMBER` — mémorisation auto des plans
- `LEVEL2_ENABLED` a été **retiré** — ne plus l'ajouter

---

## Lancer

```bash
make backend        # API  → http://127.0.0.1:8000
make frontend       # UI   → http://127.0.0.1:5175
# ou tout d’un coup (stack déjà up) :
make help           # liste des cibles
```

| Service | Port | Bind défaut |
|---------|------|-------------|
| API | `8000` | `127.0.0.1` |
| Frontend | `5175` | `127.0.0.1` |
| Postgres | `5433` | `127.0.0.1` |
| Qdrant | `6335` | `127.0.0.1` |
| Neo4j | `7474` / `7687` | `127.0.0.1` |
| Redis | `6380` | `127.0.0.1` |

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
cd backend && PYTHONPATH=. ../.venv/bin/python scripts/seed_graph.py
# si seed_profile.local.py existe → profil local ; sinon démo publique
```

---

## Mobile (Expo)

App Expo **SDK 58** (`mobile/`, versionné dans le dépôt).

L'iPhone joignant l'API sur le LAN exige un bind explicite + auth réelle :

```bash
# 1. Auth active + mot de passe ≠ change-me-now dans backend/.env
# 2. API exposée sur le LAN
make backend SINDIA_BIND_LAN=1

# 3. Puis mobile
make mobile-env   # détecte l’IPv4 LAN → EXPO_PUBLIC_API_BASE dans mobile/.env
make mobile       # mobile-env puis expo start --lan
```

| Cible | `EXPO_PUBLIC_API_BASE` |
|-------|------------------------|
| Téléphone réel (même Wi‑Fi) | `http://<IP-LAN>:8000` via `make mobile-env` |
| Émulateur Android | `http://10.0.2.2:8000` (alias localhost du PC) |

Auth : `EXPO_PUBLIC_AUTH_USER` / `EXPO_PUBLIC_AUTH_PASSWORD` (et `EXPO_PUBLIC_DEFAULT_USER_ID`) dans `mobile/.env` — voir `mobile/.env.example`. Sur le LAN, l'API n'écoute `0.0.0.0` qu'après `make backend SINDIA_BIND_LAN=1`.

L'app native n'envoie pas d'`Origin` : le CORS ne s'applique pas. Expo web
(`expo start` puis w, origine `http://localhost:8081`) en est sujet et a
besoin de `BACKEND_CORS_DEV=1`.

---

## IDE sandbox (image locale)

Bac à sable code via Podman (`IDE_ENABLED`, `IDE_BACKEND=podman|auto`). L'image
`sindia-ide-base` est **construite en local seulement** (aucun push registre) :

```bash
# Base Debian bookworm-slim épinglée par digest (voir backend/ide/image/Containerfile)
podman pull docker.io/library/debian:bookworm-slim   # une fois, si absente
make ide-image          # tag sindia-ide-base:0.1.0 (+ :latest), plafond 2,5 Go
make ide-image-check    # pytest spec + contrôle taille sans rebuild
```

Dans `backend/.env` : `IDE_IMAGE=localhost/sindia-ide-base:0.1.0` (voir `.env.example`).
Les `podman run` IDE passent `--pull=never` ; les short-names non qualifiés sont refusés.
Spec : `backend/ide/ide.spec.json`. Toolchains rust/go/java : hors périmètre de cette base.

---

## Documentation

S.I.N.D.I.A est aujourd'hui **cliente** MCP (`backend/tools/mcp_client.py`, routes `/mcp/servers`).
La note [docs/mcp.md](docs/mcp.md) décrit un **serveur** MCP encore à construire : JARVIS, FRIDAY, EDITH, Ultron et Vision pourraient lui **apprendre** des choses (contexte filtré, leçons en attente validées par Moïse). Ils n'agissent ni à sa place, ni par son intermédiaire.
