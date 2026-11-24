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
│   ├── session/                # historique de chat court terme
│   └── …
├── frontend/                   # UI + avatar 3D + voix (plus tard)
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

### Errance et exploration de code (Niveau 1)

- **Extraction structurelle déterministe** : `backend/exploration/code_extractor.py`
  analyse les fichiers de code (Python via l'AST standard, TypeScript/JavaScript
  via regex syntaxiques, Markdown/docs) pour extraire sans hallucination :
  héritages de classes ($A \subseteq B$), méthodes et fonctions, dépendances de
  modules (`importe`), et docstrings comme faits structurés.
- **Boucle autonome** : `backend/exploration/engine.py` et `scheduler.py`
  parcourent automatiquement les répertoires configurés en tâche de fond
  (cadence réglable, par défaut 30 s). Les faits sont indexés dans le RAG
  et les relations candidates sont versées en attente dans « À valider ».
- **Contrôle et pilotage** : API `GET/POST /exploration` (start, stop, step,
  reset) et composant `ExplorationPanel` intégré au panneau Système.

### Suite (tools & modèles)

Checklist pour chaque nouveau tool : [`backend/tools/README.md`](backend/tools/README.md).  
Modèles par rôle : `input/models.py` + `LLM_MODEL_*` dans `.env`.

Ordre suggéré : `infer` → Redis sessions → RAG → tools code/vision → multi-modèles Ollama.

Hors MVP-1 : avatar 3D, voix, Neo4j multi-hop, C++.

## Outils & MCP

Les tools sont enregistrés dans `backend/tools/registry.py` (TOOL_FUNCS + TOOL_META),
routés via `backend/core/sets.py` (INTENTS → ROUTE → REQUEST_TYPES) et parsés par
`backend/input/parse_prompt.py`. Beaucoup de narrations « données » sont générées en
code pur (`backend/input/narrate.py`) pour éviter l'hallucination.

### MCP (Model Context Protocol)

SINDIA peut appeler des serveurs MCP locaux (transport stdio, process éphémère par appel) :

| Élément | Rôle |
|---------|------|
| `backend/mcp_servers.json` | Config des serveurs (clé = nom, `commande` = ligne de lancement, `env`, `timeout`) |
| `backend/tools/mcp_client.py` | Passerelle : `mcp_list`, `mcp_call`, sonde, CRUD de config |
| `GET/POST/DELETE /mcp/servers` + `GET /mcp/servers/{name}/tools` | API de gestion |
| Panneau **MCP** de la sidebar | Ajout/retrait/sonde des serveurs depuis l'interface (modal ancrée) |

Dans le chat : « quels sont mes serveurs MCP ? » → `MCP_LIST` ;
« via le serveur X, appelle l'outil Y avec … » → `MCP_CALL`.

Le transport HTTP/SSE n'est pas supporté (serveurs locaux uniquement) et le serveur
`fichiers` fourni en exemple est borné au dossier du projet.

## Statut

🧭 MVP chat : parse (fast-path déterministe pré-LLM + LLM) → déterminisme →
mémoire datée + graphe relationnel (ensembles, catégorisations et relations
nommées — ex. « lyon est en france » → pair `situé_dans(lyon, france)`,
validation humaine dans « À valider ») + chitchat (persona + historique).
Perception/causalité : jobs capteurs, règles causales, prédictions avec
verdicts (journal `GET /causality`), candidates causales apprises des
mesures avec validation humaine (`/causality/candidates`), temps propre
(`SINDIA_NOW`), événements et rollup des mesures (`mesures_rollups`).
Protocole de validation [`protocol-tests-capacites.md`](protocol-tests-capacites.md) :
5/5 pass (22/11/2026). Feuille de route :
[`plan-world-model.md`](plan-world-model.md) (Phases 0-8 faites et
vérifiées en live — 365 tests ; restent : Phase 9 sources externes
auditées, Phase 10 consolidation, décision bascule Neo4j). Extensible via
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
