# S.I.N.D.I.A.

**Symbolique Inference Network Deterministic Intelligence Assistant**

> Hub : [Chatbot Architectures Showcase](https://github.com/vinapol/chatbot-architectures-showcase)

---

## Architecture cible

```
                    ┌─────────────────────┐
                    │  Avatar 3D + Voix   │
                    │  (synthèse vocale)  │
                    └──────────┬──────────┘
                               │
┌──────────────────────────────▼──────────────────────────────┐
│                         SINDIA                               │
│                                                              │
│  INPUT                                                       │
│  ├─ LLM langage          (compréhension / dialogue)          │
│  └─ Modèle vision        (analyse d’environnement)           │
│                               │                              │
│                               ▼                              │
│  DÉTERMINISME  ★ cœur à développer                           │
│  └─ Modèle symbolique     relations d’ensembles               │
│     purement déterministe → redistribue les tâches           │
│                               │                              │
│                               ▼                              │
│  TOOLS                                                       │
│  ├─ Modèles spécialisés  Code · Math · Analyse d’image       │
│  └─ Outils natifs        Python / C++                        │
│                               │                              │
│                               ▼                              │
│  MÉMOIRE                                                     │
│  ├─ SQL                  faits structurés                    │
│  ├─ RAG                  docs / connaissance                 │
│  ├─ Médias               image · son · texte                 │
│  └─ Neo4j                contexte / relations long terme     │
└──────────────────────────────────────────────────────────────┘
```

### Couches

| Couche | Rôle | Notes |
|--------|------|--------|
| **Input** | LLM (langage) + vision (environnement) | Perception / compréhension, pas décision métier seule |
| **Déterminisme** | Ensembles + relations (∈, ⊆, R(a,b)) | Routage tools **et** déductions (ex. transitivité) — pas de matching textuel |
| **Tools** | Modèles spécialisés + Python/C++ | Exécution concrète (code, calcul, analyse image…) |
| **Mémoire** | SQL · RAG · médias · Neo4j | Court terme structuré + long terme relationnel |
| **Présence** | Avatar 3D + synthèse vocale | Interface produit (créée à part) |

### Lien avec le showcase

| Brique démo | Dans SINDIA |
|-------------|-------------|
| **01 RAG** | Mémoire RAG / citations |
| **02 Action SQL** | Tools + SQL contrôlés |
| ex-04 local | Tout tourne en local (Ollama, etc.) |
| ex-05 neuro-symbolic | Couche **déterminisme** (symbolique) |

---

## Structure repo

```
sindia/
├── README.md
├── backend/
│   ├── main.py                 # orchestrateur / API
│   ├── input/                  # LLM langage + vision, parse_guard, dates FR, narration
│   ├── core/                   # ensembles, route_task, infer, dispatch, horloge
│   ├── tools/                  # registry + exécuteurs (code, vision…)
│   ├── memory/                 # SQL, RAG, médias, Neo4j, events, migrations
│   ├── perception/             # boucle capteurs : engine + scheduler
│   ├── causality/              # règles causales, prédictions, apprentissage
│   ├── graph/                  # abstraction relations (postgres | neo4j)
│   ├── session/                # chat, assist mail/code, projects, git_remote
│   ├── exploration/            # N1 carto · N2 challenges/curriculum · runners
│   ├── mcp_servers.json        # MCP stdio + HTTP (ex. GitHub)
│   └── …
├── frontend/                   # UI chat + Sys (Errance, MCP, mémoire…)
└── …
```

## MVP

**Objectif :** une **fonctionnalité bout-en-bout** qui traverse toutes les couches, sans avatar 3D ni TTS.

### Cible idéale d’usage
**App mobile** — caméra + vision temps réel (environnement).  
C’est le meilleur fit produit pour la couche **Input vision**.

### Découpage pragmatique

| Phase | Interface | Ce qu’on prouve |
|-------|-----------|-----------------|
| **MVP-1** | Messagerie **texte** simple (web ou mobile chat) | Pipeline complet : Input LLM → Déterminisme → 1 tool → Mémoire |
| **MVP-2** | **App mobile** + caméra | Vision temps réel branchée sur le même déterminisme |

**On commence par MVP-1** pour valider le cœur (surtout le **déterminisme**), sans bloquer sur caméra / permissions / latence vidéo.  
L’API reste la même : MVP-2 = nouveau client (caméra), pas une autre archi.

### Rôle MVP-1 : **Mémoire perso**

SINDIA garde et retrouve ce que tu lui confies.

| Intention (symbole) | Tool | Store |
|---------------------|------|--------|
| `REMEMBER` | `create_memory` | Postgres `facts` |
| `RECALL` | `recall_memory` | SQL d’abord (+ RAG plus tard) |
| `CHITCHAT` | — | réponse LLM seule |

### Flux MVP-1

1. User envoie un message texte  
2. **Input** : LLM → `intent ∈ {REMEMBER, RECALL, CHITCHAT}` + payload  
3. **Déterminisme (routage)** : \(f(intent)\) + `required ⊆ provided` → task  
4. **Mémoire** : `create_memory` / `recall_memory`  
5. Réponse texte dans l’UI messagerie  

### Déterminisme : ensembles (pas du texte)

Deux jobs dans `backend/determinism/` :

1. **Routage** — `sets.py` + `route_task.py` : intents/tools comme `frozenset`, mapping \(f\), check ⊆  
2. **Inférence** — `infer.py` : si `humain ⊆ mortel` et `Platon ∈ humain` ⇒ `Platon ∈ mortel` (transitivité)

Le LLM ne doit **pas** être contourné par des `if "rappelle" in text` dans cette couche.

### Chemin déterministe pré-LLM (Phase 6)

`backend/input/parse_guard.py` expose `fast_path(message)` : les messages
reconnaissables à 100 % par pattern ancré (copules « les X sont des Y »,
questions déductives, « note que… », tranchage « garde / c'est faux »,
« pourquoi tu me parles de X ? », quantificateurs, calcul pur, déclencheurs)
produisent directement `(intent, payload)` **sans aucun appel LLM** — la
latence des questions codées ne dépend plus de l'inférence locale.

Contrat : si le filtre ne reconnaît rien, le parse LLM a la main comme avant
(`fast_path` → `None`). Les regex du fast-path réutilisent exactement celles
du garde-fou post-LLM (`correct_intent`), donc les deux chemins ne peuvent
pas diverger sur un même message.

```bash
cd backend && PYTHONPATH=. python -c "
from input.parse import parse
print(parse('pourquoi tu me parles de charge CPU ?', user_id='moise'))"
```

```bash
cd backend
source ../.venv/bin/activate
PYTHONPATH=. python -m determinism.infer    # démo Platon
```

Détails : [`backend/determinism/README.md`](backend/determinism/README.md)

### Narration horodatée du recall (Phase 6)

Le recall mémoire est narré en template (`_recall_reply`,
`backend/input/narrate.py`) — jamais par le LLM : plage temporelle demandée
(« ce matin », « hier », « depuis X ») filtrée en code, réponse « Rien ce
matin. » si la plage est vide (plus de faits hors-plage sortis par le LLM),
items horodatés (« il y a 10 min », « hier à 09h12 »). Le classement final des
règles et prédictions causales est visible dans le panneau Système distant →
« journal causal » (composant `CausalJournal`).

### Apprentissage causal (Phase 7)

Le watcher `backend/causality/learn.py` cherche dans les mesures (Phase 3)
les co-occurrences récurrentes « anomalie de A → anomalie de B dans une
fenêtre » (bords montants, support minimal, taux de confirmation, délai
moyen observé). Une paire confirmée devient une candidate causale en attente
(approuvée par l'humain, comme les candidates de relations de Phase 2bis) ;
`accept` crée une règle causale de confiance 0,30 que les verdicts de
Phase 4 affinent (+0,05 / −0,15). Anti-spam par signature : une paire déjà
proposée n'est jamais re-proposée. Kill switches dans `.env`
(`CAUSAL_LEARN_*`) ; API `GET /causality/candidates` +
`POST …/{id}/accept|reject` ; UI en tête du journal causal.

### Temps propre et événements (Phase 8)

- **Temps propre** : `backend/core/horloge.py` — « maintenant » substituable
  via `SINDIA_NOW` (ISO) dans l'env ; branché sur les dates FR, la narration
  du recall, le dispatch et l'horloge causale. Tests temporels
  déterministes, sans monkeypatch de datetime.
- **Événements** : table `events` (migration 0009) — observations
  ponctuelles datées (anomalies capteurs, événements déclenchés par règles
  causales, dédoublonnés par fenêtre anti-spam). Les capteurs écrivent sous
  `sindia-system` (jamais dans le recall personnel) ; les événements de
  règles du user remontent dans le recall.
- **Rollup** : la purge des mesures (`PERCEPTION_TTL_JOURS`, 7 j par
  défaut) agrège à l'heure dans `mesures_rollups` avant suppression —
  `mesures` plafonnée, la trace statistique survit.

### Sources externes auditées & Graphe Neo4j (Phase 9)

- **Ingestion texte déterministe** : `backend/memory/external_sources.py`
  découpe documents (`POST /documents/upload` avec `ingest=True`, ou
  `POST /documents/{id}/ingest`) et textes bruts (`POST /memory/ingest`)
  en phrases déterministes. Les faits sont stockés avec leur provenance
  (`source=doc:...` ou `web:...`) et la confiance actuelle de la source
  (table `sources`).
- **Garantie d'intégrité du graphe** : `backend/tools/fill_relations.py`
  n'écrit plus directement dans le graphe : toute relation extraite
  (subset, instance, pair) est versée dans la file `relation_candidates`
  en attente (`statut='pending'`). Rien n'entre dans le graphe sans accord
  humain dans la section « À valider » (affichant le badge de la source).
- **Tranchage et confiance** : trancher un conflit en faveur de l'utilisateur
  dégrade la confiance de la source concurrente perdante (−0.05). Les
  ingestions futures de cette même source héritent automatiquement de cette
  confiance réduite.
- **Bascule Neo4j active** : `RELATIONS_BACKEND=neo4j` activé par défaut,
  migration PostgreSQL → Neo4j effectuée, renommage de symboles
  transactionnel (`rename_symbol` dans `neo4j_store.py`) avec détection de
  collisions.

### Errance et code (Niveaux 1–3)

| Niveau | Rôle | Statut |
|--------|------|--------|
| **N1** | Cartographie structurelle du projet actif (faits + candidates) | Fait |
| **N2** | Challenges Python + TypeScript → sandbox → snippets `passed` + RAG | Fait (~118 challenges, plafond journalier) |
| **N3** | Assist code HITL multi-projets + assemblage de snippets + git GH/GL | Fait (local) ; remotes prêts |

- **N1** : `exploration/code_extractor.py` (AST Python, regex TS/JS) → faits
  tagués `project:<id>` sur le projet actif (`session/projects.py`).
- **N2** : packs `exploration/curriculum/*.json` → SQL `code_challenges` →
  générateur (`CODER_MODEL`) → `code_runner` (Python + Node/assert) →
  `snippet_store` + faits `exploration:level2`. Kill switch `LEVEL2_ENABLED=1`,
  plafonds `CODE_CHALLENGES_MAX` / `CODE_CHALLENGES_DAILY_MAX`.
- **Assemblage** : `session/code_compose.py` — plan → rappel snippets →
  proposition fichier HITL → « applique le patch » / « lance les tests » /
  « réessaie l'assemblage ». API : `POST /assist/code/compose`.
- **Projets** : `GET/POST /assist/projects`, activer un root local ; N1/N3
  s'y rattachent. GitHub/GitLab : `POST /assist/git/token|clone|pr` (HITL).
- **UI** : Sys → Errance (`ExplorationPanel`) — N1/N2, galerie snippets, projets.

### Consolidation « sommeil » (Phase 10)

- **Job déterministe** : `backend/memory/consolidation.py` propose des dédup
  de faits et des fusions de symboles (file HITL `consolidation_proposals`),
  verse des généralisations dans `relation_candidates`, et érode lentement
  la confiance des règles causales jamais vérifiées (soft-off, pas de DELETE).
- **Pilotage** : `GET/POST /memory/consolidation` (+ proposals accept/reject)
  et panneau Système → Consolidation.

### Voix JARVIS / FRIDAY (Priorité 0)

- Voix : `TTS_ENGINE=piper` (`fr_FR-siwis-medium` / `tom`) ; alt. `edge` | `kokoro`.
- Banque d'écoute : `cd backend && PYTHONPATH=. ../.venv/bin/python -m voice.bank_samples`.

### Capteurs logiciels & boucle prédiction (Phase 11)

- Capteurs `horloge`, `sindia`, `session`, `reseau` (+ `meteo` optionnel) :
  `POST /perception/sensors/bootstrap`.
- **Channels bureau** : `mail_inbox` (Gmail non lus) + `slack` (token `.env`)
  + `mail_replies` (fils suivis) → alertes `GET /perception/alerts`.
- Journal causal : taux de réussite par règle ; seuil `PREDICTION_MIN_CONFIANCE`.

### Simulateur « et si… » (Phase 12)

- `POST /world/simulate` ou chat : « et si le cpu dépasse 90 » — projection
  déterministe des règles actives, **sans écriture** en mémoire.
- Intent `SIMULATE` / tool `world_simulate`.

### Suite recommandée (après ce socle code)

1. **Finir N2** — laisser tourner les jours suivants (38 challenges restants / paliers ↑).
2. **Pack React réel** — hooks + composants + Vitest (au-delà des utils TS).
3. **Prouver l’assemblage** — 1–2 features SINDIA via « assemble… avec tes snippets » + tests.
4. **GitHub MCP** — `GITHUB_MCP_PAT` dans `.env`, sonde `GET /mcp/servers/github/tools`.
5. **Brancher un 2ᵉ repo** — `/assist/projects` ou `/assist/git/clone`, puis N1 + assist HITL.
6. **GitLab** — même flux (`/assist/git/…`, provider `gitlab`).

Checklist tools : [`backend/tools/README.md`](backend/tools/README.md).  
Modèles : `input/models.py` + `LLM_MODEL_*` / `CODER_MODEL` dans `.env`.  
Détail errance : [`docs/handoff-exploration.md`](docs/handoff-exploration.md).

## Outils & MCP

Les tools sont enregistrés dans `backend/tools/registry.py` (TOOL_FUNCS + TOOL_META),
routés via `backend/core/sets.py` (INTENTS → ROUTE → REQUEST_TYPES) et parsés par
`backend/input/parse_prompt.py`. Beaucoup de narrations « données » sont générées en
code pur (`backend/input/narrate.py`) pour éviter l'hallucination.

### MCP (Model Context Protocol)

Transports : **stdio** (commande locale) et **HTTP streamable** (`url` + `headers`).

| Élément | Rôle |
|---------|------|
| `backend/mcp_servers.json` | Config (`commande` **ou** `url`/`headers` avec `${ENV_VAR}`) |
| `backend/tools/mcp_client.py` | `mcp_list`, `mcp_call`, sonde, CRUD |
| `GET/POST/DELETE /mcp/servers` + `GET /mcp/servers/{name}/tools` | API |
| Panneau **MCP** (sidebar) | Ajout / retrait / sonde |

Exemples livrés : `fichiers` (stdio, borné au repo) ; `github`
(`https://api.githubcopilot.com/mcp/` + `Bearer ${GITHUB_MCP_PAT}`).

Chat : « quels sont mes serveurs MCP ? » → `MCP_LIST` ;
« via le serveur X, appelle l'outil Y… » → `MCP_CALL`.

## Statut

🧭 MVP chat + mémoire + graphe HITL + perception/causalité + monde « et si… ».
**Code** : N1/N2/N3 en place — banque de snippets prouvés (Python/TS),
multi-projets, assemblage HITL, MCP HTTP (GitHub). Neo4j relations acté.
Protocole [`protocol-tests-capacites.md`](protocol-tests-capacites.md) :
5/5 pass (22/11/2026). Feuille de route monde :
[`plan-world-model.md`](plan-world-model.md). Extensible via
`tools/registry.py` + `input/models.py`.

## Infra (`docker-compose.yml` dédié)

```bash
cd sindia
make up          # ou : docker compose up -d
make env         # copie .env.example → .env
make ps
make help        # liste des cibles
```

| Service | Port host | Credentials / URL |
|---------|-----------|-------------------|
| **Postgres** | `5433` | `sindia` / `sindia`, DB `sindia` |
| **Qdrant** | `6335` | `http://127.0.0.1:6335` |
| **Neo4j** | `7474` / `7687` | `neo4j` / `sindia2026` |
| **Redis** | `6380` | `redis://127.0.0.1:6380/0` |
| **Médias** | volume `sindia_media` | fichiers image / son / docs |

`backend/memory/schema.sql` est monté dans `docker-entrypoint-initdb.d` (appliqué **une fois**, au premier create du volume Postgres).  
Si tu modifies le schéma après coup : `psql` manuel ou reset volume (`docker compose down -v` — destructif).

Copier la config :

```bash
cp backend/.env.example backend/.env
```

Ollama reste **hors** Compose (installé sur la machine / Mac Mini).
