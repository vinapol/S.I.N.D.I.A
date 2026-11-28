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
├── docs/
│   ├── plan-puissance-deterministe.md   # plan local RAM + phases 0–5
│   ├── plan-vision-graph.md
│   └── handoff-*.md
├── backend/
│   ├── main.py                 # orchestrateur / API
│   ├── input/                  # parse_guard, Ollama XOR chat/code, narration
│   ├── core/                   # identity, ensembles, plan_next, dispatch…
│   ├── tools/                  # registry + notify, PDF, Google…
│   ├── memory/                 # SQL, RAG (nomic), consolidation, purge
│   ├── perception/             # capteurs machine/agenda/mail + toasts
│   ├── causality/              # règles + seed manuel (Phase 5)
│   ├── graph/                  # Neo4j (relations)
│   ├── world/                  # graph_feed, mail_learn, plans HITL
│   ├── session/                # chat, mail_triage, code editor, projects
│   ├── exploration/            # N1/N2 (souvent off en RAM basse)
│   ├── scripts/                # baseline, seed_example_profile, lanceur…
│   └── …
├── frontend/                   # UI + .env.example (VITE_DEFAULT_USER_ID)
└── …
```


## Personnaliser SINDIA (profil local)

Le dépôt Git est **normalisé** : aucun nom, e-mail ni tenant personnel en dur.
Les `.env` locaux sont gitignorés (`.env`, `.env.local`, etc.) — un `git push`
ne publie donc **pas** ton profil ni tes secrets.

| Couche | Défaut clone / GitHub | Ta machine |
|--------|----------------------|------------|
| Code + `.env.example` | `DEFAULT_USER_ID=default`, persona « utilisateur » | ton `.env` |
| Mémoire / médias | partition `default/` | ex. `data/media/…/moise/` si tu configures `moise` |
| Factures | champs émetteur **vides** sans env | `INVOICE_ISSUER_*` dans `.env` |

### 1. Backend

```bash
cd backend
cp .env.example .env
```

Renseigne au minimum :

```env
# Partition mémoire, médias, sessions (chemins data/.../{user_id}/)
DEFAULT_USER_ID=alice

# Vocatif persona (prompts SINDIA — tutoiement)
OWNER_DISPLAY_NAME=Alice
# Optionnel : identité longue dans le prompt système
OWNER_FULL_NAME=Alice Martin

# Compte bootstrap (si AUTH_ENABLED=1)
AUTH_BOOTSTRAP_USER=alice
AUTH_BOOTSTRAP_PASSWORD=change-me-now

# Facturation PDF (sinon émetteur vide → warnings à la génération)
INVOICE_ISSUER_NAME=Alice Martin
INVOICE_ISSUER_EMAIL=alice@example.com
INVOICE_ISSUER_ADDRESS=
INVOICE_ISSUER_SIREN=
INVOICE_ISSUER_SIRET=
INVOICE_ISSUER_TVA=
INVOICE_ISSUER_FORME=
```

Redémarre le backend après toute modification.

### 2. Frontend (web)

```bash
cd frontend
cp .env.example .env.local
# édite VITE_DEFAULT_USER_ID (= backend DEFAULT_USER_ID)
# optionnel : VITE_PROJECT_PROVENANCE=mon-projet  (filtre Mémoire)
```

Sans `.env.local`, l’UI tombe sur `default` (aligné sur le clone).
Redémarre Vite (`make frontend` / `npm run dev`).

### 3. Seed graphe / mémoire (optionnel)

```bash
cd backend && PYTHONPATH=. python scripts/seed_moise_graph.py
```

- Si `scripts/seed_profile.local.py` existe (**gitignoré**) → ton profil perso
- Sinon → `seed_example_profile.py` (exemple public)

Créer ton seed local :

```bash
cp backend/scripts/seed_example_profile.py backend/scripts/seed_profile.local.py
# édite les faits, puis relance seed_moise_graph.py
```

### Fichiers perso : ce qui part / ce qui reste

| Reste en local (gitignore) | Publié sur GitHub |
|----------------------------|-------------------|
| `backend/.env`, `frontend/.env.local` | `*.env.example` (valeurs neutres) |
| `backend/data/` (médias, factures, tokens, états) | schéma / migrations sans contenu |
| `credentials.json`, `google_token.json`, `auth_secret.txt` | — |
| `mcp_servers.json` (serveurs branchés), `tool_requests/*` | `mcp_servers.json.example` (stdio démo) |
| `scripts/seed_profile.local.py` | `seed_example_profile.py` + lanceur |

Les tests peuvent encore utiliser la chaîne `"moise"` comme **fixture** (pas tes données).
Les docs historiques (`protocol-tests-*.md`, handoffs) peuvent citer des sessions passées.

### Checklist « machine perso vs clone propre »

- [ ] `backend/.env` présent et **non** commit
- [ ] `DEFAULT_USER_ID` = même valeur backend + `VITE_DEFAULT_USER_ID`
- [ ] `OWNER_DISPLAY_NAME` cohérent avec la persona voulue
- [ ] `AUTH_BOOTSTRAP_USER` aligné si auth activée
- [ ] Factures : `INVOICE_ISSUER_*` si tu génères des PDF
- [ ] Frontend : `VITE_PROJECT_PROVENANCE` si tu filtres un projet (ex. `moise.pro`)
- [ ] Seed perso dans `seed_profile.local.py` (pas dans le lanceur public)
- [ ] `mcp_servers.json` local **non** commit (serveurs branchés restent chez toi)
- [ ] Vérifier `git status` : aucun `.env` / `*.local.py` / secret listé avant push

## Puissance déterministe (local, RAM basse)

Plan : [`docs/plan-puissance-deterministe.md`](docs/plan-puissance-deterministe.md) — **phases 0→5 faites**.

| Brique | Réglage type |
|--------|----------------|
| Chat | `qwen2.5:3b` @ `LLM_NUM_CTX=2048` |
| Code | `qwen2.5-coder:7b` **XOR** en RAM (`ensure_mode`) |
| Embeddings | `nomic-embed-text` @ `EMBEDDING_NUM_CTX=512` |
| Exploration lourde | `LEVEL2_ENABLED=0`, `CODE_LEARN_ACTIVE=0` |
| Causalité auto | `CAUSAL_LEARN_ACTIVE=0` |
| Causalité manuelle | `CAUSAL_MANUAL_SEED=1` (RAM→toast, mails→plan, agenda→rappel) |
| Sommeil | `CONSOLIDATION_AUTO_START=1`, intervalle 900 s + purge L2/loop |
| Mails | `MAIL_TRIAGE_ACTIVE=1`, `MAIL_GRAPH_FEED=1` (utiles → graphe/HITL) |

```bash
# Baseline fast-path
cd backend && PYTHONPATH=. python scripts/baseline_fast_path.py

# Seed profil d’exemple → Neo4j + mémoire (voir « Personnaliser SINDIA »)
PYTHONPATH=. python scripts/seed_moise_graph.py

# Règles causales manuelles (idempotent)
curl -X POST http://127.0.0.1:8000/causality/manual/seed
```

## MVP

**Objectif :** une **fonctionnalité bout-en-bout** qui traverse toutes les couches, sans avatar 3D ni TTS.

### Découpage pragmatique

| Phase | Interface | Ce qu’on prouve |
|-------|-----------|-----------------|
| **MVP-1** | Messagerie **texte** (web) | Pipeline complet : Input LLM → Déterminisme → 1 tool → Mémoire |
| **MVP-2** | Vision (caméra / observe) | Labels → asserts / candidates HITL sur le même déterminisme |

**MVP-1** (chat / mémoire / causalité) est en place. **MVP-2** démarre :

- Identité avatar unifiée — [`docs/design-tokens.md`](docs/design-tokens.md)
- Capture → `POST /perception/vision/observe`
- Analyse vision légère (`moondream` via Ollama) → labels → asserts / candidates HITL ; tracks + priors scène

Notes design vision × graphe :
[`docs/plan-vision-graph.md`](docs/plan-vision-graph.md).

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
print(parse('pourquoi tu me parles de charge CPU ?', user_id='default'))"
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

### Consolidation « sommeil » (Phase 10 / plan puissance Phase 4)

- **Job déterministe** : `backend/memory/consolidation.py` propose des dédup
  de faits et des fusions de symboles (file HITL `consolidation_proposals`),
  verse des généralisations dans `relation_candidates`, et érode lentement
  la confiance des règles causales jamais vérifiées (soft-off, pas de DELETE).
- **Purge bruit** : chaque `step` peut supprimer `loop:*` / `exploration:level2`
  (`CONSOLIDATION_PURGE=1`) — les dédup exacts restent HITL.
- **Cadence idle** : `CONSOLIDATION_AUTO_START=1`, `CONSOLIDATION_INTERVAL_S=900`.
- **Pilotage** : `GET/POST /memory/consolidation` (+ proposals accept/reject)
  et panneau Système → Consolidation.

### Triage mail & graphe (plan puissance Phase 3)

- Heuristique pub/utile sans LLM (`session/mail_triage.py`) : factures / banque
  passent ; abo / confirm-email restent bruit.
- Utiles → candidates / instances via `world/graph_feed.py` (`MAIL_GRAPH_FEED=1`).
- UI : panneau Tri mail ; API `/assist/mail/triage/*`.

### Règles causales manuelles (plan puissance Phase 5)

- Catalogue `causality/manual_rules.py` (pas d’apprentissage auto).
- Capteurs `agenda` + métrique `mail_utile_pending` ; tools `desktop_notify`,
  `ensure_world_plan`.
- API : `GET /causality/manual`, `POST /causality/manual/seed`.

### Objectifs quotidiens + veille marché

- Pack HITL une fois/jour (`DAILY_OBJECTIVES_ACTIVE=1`) au tick `heure_bureau` :
  mails utiles, agenda, **+ 1** objectif self-improve
  (candidates / consolidation / graphe, rotation J+0..2).
- Veille marché (`VEILLE_MARCHE_ACTIVE=1`) : seeds
  `data/veille_marche.json` (éditer pour ton marché) →
  errance web bornée (`WEB_WANDER_DAILY_MAX=5`). Faits + `relation_candidates`
  avec source `web:veille:…` — **jamais d’auto-HITL** ; revue manuelle.
- API : `GET/POST /assist/daily/*`, `POST /assist/veille/apply`.
- **Briefing proactif** (`BRIEFING_ACTIVE=1`) : au seed du pack (et à la fin
  du plafond veille) → toast bureau + TTS local (`BRIEFING_TTS=1`) + alerte UI
  + injection une fois dans le prochain CHITCHAT. `POST /assist/briefing/announce`.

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

### Suite recommandée (après puissance 0–5)

1. **Relancer** stack + smoke (triage, toast RAM, consolidation, seed causal).
2. **Rejouer la baseline** — viser ≥70 % intents quotidiens en `fast_path`.
3. **Densifier le graphe** — mails utiles réels → 5+ entités déductibles (`common_sets`).
4. **Profil** — `seed_profile.local.py` (ou exemple) via `scripts/seed_moise_graph.py` après reset Neo4j.
5. **Errance N2** — seulement si RAM dispo (`LEVEL2_ENABLED=1`) ; sinon laisser off.
Checklist tools : [`backend/tools/README.md`](backend/tools/README.md).  
Modèles : `input/models.py` + `LLM_MODEL_*` / `CODER_MODEL` dans `.env`.  
Détail errance : [`docs/handoff-exploration.md`](docs/handoff-exploration.md).  
Plan local : [`docs/plan-puissance-deterministe.md`](docs/plan-puissance-deterministe.md).

## Outils

Les tools sont enregistrés dans `backend/tools/registry.py` (TOOL_FUNCS + TOOL_META),
routés via `backend/core/sets.py` (INTENTS → ROUTE → REQUEST_TYPES) et parsés par
`backend/input/parse_prompt.py`. Beaucoup de narrations « données » sont générées en
code pur (`backend/input/narrate.py`) pour éviter l'hallucination.

Les éventuels serveurs MCP branchés vivent uniquement dans
`backend/mcp_servers.json` (**local, non versionné**) — hors périmètre de ce README.

## Statut

🧭 MVP chat + mémoire + graphe HITL + perception/causalité + monde « et si… ».  
⚡ **Puissance déterministe 0–5** : fast-path FR, `plan_next` safe, triage mail →
graphe, consolidation idle + purge, règles manuelles (toast / plan / agenda).  
💻 **Code** : éditeur modal XOR chat/coder ; N1/N2/N3 dispo (N2 souvent off RAM).  
Neo4j relations acté ; profil local via env (voir **Personnaliser SINDIA**).  

Protocole [`protocol-tests-capacites.md`](protocol-tests-capacites.md).  
Monde : [`plan-world-model.md`](plan-world-model.md).  
Local : [`docs/plan-puissance-deterministe.md`](docs/plan-puissance-deterministe.md).  
Vision × graphe (MVP-2) : [`docs/plan-vision-graph.md`](docs/plan-vision-graph.md).  
Facturation / e-invoicing FR : [`docs/plan-facturation.md`](docs/plan-facturation.md).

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

### Secrets & fichiers locaux (`.gitignore`)

Ignorés : `.env`, `.env.local`, `backend/data/`, tokens Google, `mcp_servers.json`,
`tool_requests/{fulfilled,pending,rejected}/*` (sauf `.gitkeep`), venv,
`node_modules`, états runtime. Toujours committer les `*.env.example`.
Profil perso = env local uniquement (section **Personnaliser SINDIA**).
