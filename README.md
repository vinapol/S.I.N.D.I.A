# S.I.N.D.I.A.

**Symbolique Inference Network Deterministic Intelligence Assistant**

**Langues :** [Français](#français) · [English](#english)

---

<a id="français"></a>

## Français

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

### Prérequis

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

### Installation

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

#### Podman et volumes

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

#### Sécurité locale (bind + secrets)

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

#### Après un pull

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

### Lancer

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

### Mobile (Expo)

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

### IDE sandbox (image locale)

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

### Documentation

S.I.N.D.I.A est aujourd'hui **cliente** MCP (`backend/tools/mcp_client.py`, routes `/mcp/servers`).
La note [docs/mcp.md](docs/mcp.md) décrit un **serveur** MCP encore à construire : JARVIS, FRIDAY, EDITH, Ultron et Vision pourraient lui **apprendre** des choses (contexte filtré, leçons en attente validées par Moïse). Ils n'agissent ni à sa place, ni par son intermédiaire.

---

<a id="english"></a>

## English

Local assistant: the LLM understands, a **deterministic** layer (sets / relations) routes and deduces, **tools** execute, **memory** anchors (SQL, RAG, Neo4j).

> Hub: [Chatbot Architectures Showcase](https://github.com/vinapol/chatbot-architectures-showcase)

```
Input (LLM + vision)
        ↓
Determinism (sets · relations · routing)
        ↓
Tools (code · compute · PDF · …)
        ↓
Memory (Postgres · RAG · media · Neo4j)
```

---

### Prerequisites

- Docker + Docker Compose (recommended for the data stack)
- Optional: Podman + `podman-compose` package (see Podman note below)
- Python 3.12+
- Node.js 20+
- [Ollama](https://ollama.com) running locally (outside Compose)
- (optional IDE) rootless [Podman](https://podman.io) for `make ide-image`

Useful models:

```bash
ollama pull qwen2.5:3b
ollama pull qwen2.5-coder:7b
ollama pull nomic-embed-text
# optional vision
ollama pull moondream
```

---

### Installation

Run commands from the **repository root** (`sindia/` — where `Makefile` and
`docker-compose.yml` live):

```bash
cd sindia           # S.I.N.D.I.A. repo root (not a subdirectory)
make setup          # venv + Python deps + npm + .env from .env.example
make up             # Postgres, Qdrant, Neo4j, Redis (bind 127.0.0.1)
```

`make env` creates `backend/.env` **only if it is missing**: random secrets for
`AUTH_BOOTSTRAP_PASSWORD`, `REDIS_PASSWORD`, and `QDRANT_API_KEY`. An existing
`.env` is never overwritten (Postgres·Neo4j volumes / passwords stay as-is).

#### Podman and volumes

By default, `make` prefers **Docker** (`ENGINE` / `COMPOSE` auto-detected;
override: `ENGINE=podman` or `COMPOSE="podman compose"`). Docker volumes are
**not visible** to Podman: no migration — keep the data stack on Docker. The IDE
sandbox uses Podman **independently** of the Compose stack. For `podman compose`,
install the `podman-compose` package (Debian/Ubuntu: `sudo apt install podman-compose`).
Diagnostics: `make stack-status`.

Then customize `backend/.env` (and `frontend/.env.local` if needed):

| Variable | Role |
|----------|------|
| `DEFAULT_USER_ID` | Memory / media partition |
| `OWNER_DISPLAY_NAME` | Persona vocative |
| `AUTH_BOOTSTRAP_*` | Initial account when auth is enabled |
| `VITE_DEFAULT_USER_ID` | Same id on the UI (`frontend/.env.local`) |
| `SINDIA_BIND_ADDR` | Docker port bind (default `127.0.0.1`) |
| `REDIS_PASSWORD` | If set: Redis `requirepass` + clients |
| `QDRANT_API_KEY` | If set: Qdrant API key + client |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | Compose Postgres (default `sindia` / `sindia`) |
| `NEO4J_PASSWORD` | Compose Neo4j (default `sindia`) |
| `SINDIA_ALLOW_INSECURE` | Explicit bypass of the startup guard |

Values with spaces in `.env` must be **quoted**.  
Local `.env` files, `data/`, tokens, and `mcp_servers.json` are gitignored.

#### Local security (bind + secrets)

- Compose ports published on **`127.0.0.1`** by default (`SINDIA_BIND_ADDR`).
- API / Vite: **`127.0.0.1`** by default. LAN opt-in: `make backend SINDIA_BIND_LAN=1`
  (or `HOST=0.0.0.0`).
- Off loopback (`SINDIA_BIND_ADDR` / `SINDIA_HOST`): `AUTH_ENABLED=0`, bootstrap
  `change-me-now`, or default Postgres/Neo4j/Redis passwords → startup refused
  (unless `SINDIA_ALLOW_INSECURE=1`).
- **Existing `.env`**: `make bootstrap-env` does not overwrite it. Rotate passwords
  (`POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, `REDIS_PASSWORD`,
  `AUTH_BOOTSTRAP_PASSWORD`) if the install predates hardening — a Docker volume
  keeps the old secret until you change it on the service side.
- Redis / Qdrant: auth **only** when the matching variable is set
  (existing installs without a secret keep working).

Enable Redis / Qdrant auth on an existing install:

```bash
# 1. Generate and add to backend/.env
# REDIS_PASSWORD=$(openssl rand -hex 16)
# QDRANT_API_KEY=$(openssl rand -hex 24)
# REDIS_URL=redis://:${REDIS_PASSWORD}@127.0.0.1:6380/0

# 2. Recreate the related services (keeps volumes)
make down
make up
```

#### After a pull

After `git pull`, check for new environment keys without touching secret values:

```bash
make env-diff   # key names in backend/.env.example missing from backend/.env
```

Copy missing keys manually from `backend/.env.example` into `backend/.env`
(never commit `.env`). Recent notes:

- `HITL_AUTO_ACCEPT=0` and `WORLD_PREDICT_ACTIVE=0` — **defaults changed**; existing
  installs must set them explicitly to `0` if still at `1`
- `SELF_IMPROVE_*` — kill switch and self-improve budgets (off by default)
- `IDE_*` — IDE sandbox (disabled by default)
- `PLAN_NEXT_AUTO_REMEMBER` — auto-remember plans
- `LEVEL2_ENABLED` was **removed** — do not add it back

---

### Run

```bash
make backend        # API  → http://127.0.0.1:8000
make frontend       # UI   → http://127.0.0.1:5175
# or explore targets (stack already up):
make help           # list of targets
```

| Service | Port | Default bind |
|---------|------|--------------|
| API | `8000` | `127.0.0.1` |
| Frontend | `5175` | `127.0.0.1` |
| Postgres | `5433` | `127.0.0.1` |
| Qdrant | `6335` | `127.0.0.1` |
| Neo4j | `7474` / `7687` | `127.0.0.1` |
| Redis | `6380` | `127.0.0.1` |

Browsers with credentials are allowed only for Vite on port `5175`
(`localhost` and `127.0.0.1`) and Tauri 2 origins
(`tauri://localhost`, `http://tauri.localhost`, `https://tauri.localhost`).
A frontend on `5176`, or Expo web (`http://localhost:8081`), requires
`BACKEND_CORS_DEV=1` (or `true`) in `backend/.env`, then an API restart.
Details and extra origins: `backend/.env.example` (`BACKEND_CORS_ORIGINS`).

Symbolic engine: Python by default (`INFER_BACKEND=python`). `clingo`
reproduces the same closure and accepts rules with variables. Details:
`backend/core/MODELE_SYMBOLIQUE_ASP.md`.

Graph / memory seed (optional, generic ontology):

```bash
cd backend && PYTHONPATH=. ../.venv/bin/python scripts/seed_graph.py
# if seed_profile.local.py exists → local profile; else public demo
```

---

### Mobile (Expo)

Expo app **SDK 58** (`mobile/`, versioned in the repo).

An iPhone reaching the API on the LAN needs an explicit bind + real auth:

```bash
# 1. Auth on + password ≠ change-me-now in backend/.env
# 2. API exposed on the LAN
make backend SINDIA_BIND_LAN=1

# 3. Then mobile
make mobile-env   # detect LAN IPv4 → EXPO_PUBLIC_API_BASE in mobile/.env
make mobile       # mobile-env then expo start --lan
```

| Target | `EXPO_PUBLIC_API_BASE` |
|--------|------------------------|
| Real phone (same Wi‑Fi) | `http://<LAN-IP>:8000` via `make mobile-env` |
| Android emulator | `http://10.0.2.2:8000` (host localhost alias) |

Auth: `EXPO_PUBLIC_AUTH_USER` / `EXPO_PUBLIC_AUTH_PASSWORD` (and `EXPO_PUBLIC_DEFAULT_USER_ID`) in `mobile/.env` — see `mobile/.env.example`. On the LAN, the API listens on `0.0.0.0` only after `make backend SINDIA_BIND_LAN=1`.

The native app does not send an `Origin`: CORS does not apply. Expo web
(`expo start` then w, origin `http://localhost:8081`) does, and needs
`BACKEND_CORS_DEV=1`.

---

### IDE sandbox (local image)

Code sandbox via Podman (`IDE_ENABLED`, `IDE_BACKEND=podman|auto`). The
`sindia-ide-base` image is **built locally only** (no registry push):

```bash
# Debian bookworm-slim base pinned by digest (see backend/ide/image/Containerfile)
podman pull docker.io/library/debian:bookworm-slim   # once, if missing
make ide-image          # tag sindia-ide-base:0.1.0 (+ :latest), 2.5 GiB cap
make ide-image-check    # pytest spec + size check without rebuild
```

In `backend/.env`: `IDE_IMAGE=localhost/sindia-ide-base:0.1.0` (see `.env.example`).
IDE `podman run` uses `--pull=never`; unqualified short-names are rejected.
Spec: `backend/ide/ide.spec.json`. rust/go/java toolchains: out of scope for this base.

---

### Documentation

S.I.N.D.I.A is currently an MCP **client** (`backend/tools/mcp_client.py`, `/mcp/servers` routes).
The note [docs/mcp.md](docs/mcp.md) describes an MCP **server** still to build: JARVIS, FRIDAY, EDITH, Ultron, and Vision could **teach** it things (filtered context, pending lessons validated by Moïse). They neither act in its place nor through it.
