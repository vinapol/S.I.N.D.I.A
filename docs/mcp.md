# Serveur MCP — note de conception

Statut : **proposition**. Cette note ne change aucun comportement.
Aucun processus « S.I.N.D.I.A serveur MCP » n'existe dans le dépôt.
Les noms d'outils, d'URI et de modules ci-dessous sont **à construire**,
sauf quand la colonne ou la phrase dit **existe**.

Légende :

| Marque | Sens |
|--------|------|
| **Existe** | Fichier, fonction ou route HTTP présents sur `main`. |
| **À construire** | Absent du dépôt. L'adaptateur MCP devra l'ajouter, ou s'appuyer sur l'existant cité. |

Public visé : les assistants externes du propriétaire (JARVIS, FRIDAY, EDITH, Ultron)
qui parleraient MCP **vers** S.I.N.D.I.A. Ces quatre noms ne sont pas des clients
branchés ici. JARVIS et FRIDAY n'apparaissent que comme style de voix
(`backend/input/persona.py`, `backend/voice/tts.py`). EDITH et Ultron sont absents du dépôt.

---

## 1. Objectifs et non-objectifs

### Objectifs

- Laisser un assistant externe **lire** la mémoire et l'état du monde, puis
  **proposer** une action, sans devenir un second cerveau.
- Garder le pipeline actuel comme seule voie d'effet :
  entrée (LLM + vision) → déterminisme → outils → mémoire.
- Rester un adaptateur mince au-dessus des services FastAPI déjà là
  (`backend/app/factory.py` monte les routeurs, il n'héberge pas de serveur MCP).
- Toute action qui touche le monde réel passe par une file de validation
  humaine **déjà écrite**, et l'assistant externe ne tranche pas.

### Non-objectifs

- Remplacer `POST /chat`, l'UI, ou le moteur symbolique.
- Réimplémenter le routage (`backend/core/route_task.py`) ou l'inférence
  (`backend/core/infer.py`) dans le protocole MCP.
- Exposer les routes `…/accept` et `…/reject` aux bots.
- Transformer S.I.N.D.I.A en relais ouvert vers les serveurs MCP **qu'elle
  consomme** déjà (`mcp_call`, routes `/mcp/servers`).
- Écrire dans les capteurs, la webcam Tauri, ou le build TypeScript.
  Ces zones bougent sur d'autres branches ; cette note ne spécifie pas
  d'outil MCP dessus.
- Fusionner JARVIS, FRIDAY, EDITH et Ultron en un seul agent.

---

## 2. Ce qui existe aujourd'hui

### Pipeline

Le README décrit le flux, et le code le suit.

```
Entrée (LLM + vision)
        ↓
Déterminisme (ensembles · relations · routage)
        ↓
Outils
        ↓
Mémoire (Postgres · Qdrant · médias · Neo4j)
```

| Étape | Existe | Rôle |
|-------|--------|------|
| Entrée LLM | `backend/input/parse.py` (`parse`) | Texte libre → `(intent, payload)`. Appelé par `POST /chat`. |
| Entrée vision | `backend/perception/vision.py` | Observations caméra, analyse, pistes. Intent `VISION` → outil `analyze_image` (`backend/core/sets.py`). |
| Déterminisme | `backend/core/route_task.py`, `backend/core/sets.py`, `backend/core/infer.py` | `route_task` choisit un outil dans `ROUTE`. `infer_all` ferme ∈ / ⊆. Cette couche ne parse pas le français (`backend/core/README.md`). |
| Dispatch | `backend/core/dispatch.py` (`dispatch`) | Outil, puis narration. Peut écrire (mémoire, mail, fichiers, `mcp_call`, …). |
| Outils | `backend/tools/registry.py`, `backend/tools/README.md` | Exécution. Contrat `{"ok": bool, ...}`. |
| Chat HTTP | `POST /chat` — `backend/api/handlers/chat/chat.py`, `_chat_impl.py` | `parse` puis `dispatch`, puis historique de session. |

`POST /chat` est donc le bon point d'entrée **humain**. Ce n'est pas une
lecture seule : l'intent issu du LLM peut être `REMEMBER`, `SEND_MAIL`,
`MCP_CALL`, `RUN_PYTHON`, `CREATE_FILE`, etc. (`INTENTS` / `ROUTE` dans
`backend/core/sets.py`). Il n'existe pas de drapeau « intents en lecture
seule » sur cette route.

Routes vision **existantes** (`backend/api/routers/perception.py`) :
`POST /perception/vision/observe`, `POST /perception/vision/analyze`,
`POST /perception/vision/commit`, `GET /perception/vision/observations`,
`GET /perception/vision/scene`, `GET /perception/vision/tracks`.
Plusieurs de ces POST écrivent un journal ou un état. Aucune n'est reprise
dans le v0 ci-dessous.

### Mémoires

| Store | Existe | Usage dans le code |
|-------|--------|--------------------|
| PostgreSQL | Compose `postgres` (port hôte `5433`), schéma `backend/memory/schema.sql` | Faits (`facts`), relations, sessions, table `monde_proposals`. |
| Qdrant | Compose `qdrant` (port hôte `6335`), `backend/memory/qdrant_store.py` | Index vectoriel des faits. `search_facts`. Best-effort : le fait SQL reste si Qdrant est absent (`backend/memory/README.md`). |
| Neo4j | Compose `neo4j`, `backend/graph/neo4j_store.py` | Graphe relationnel **si** `RELATIONS_BACKEND=neo4j`. Défaut : Postgres (`backend/graph/store.py`, `vers_neo4j`). Le moteur `infer_all` ne parle pas à Neo4j directement. |
| Redis | Compose `redis` (port hôte `6380`), `REDIS_URL` dans `backend/.env.example` | Le service est démarré par `make up`. **Aucun module Python du backend n'ouvre ce client.** Ce n'est pas, aujourd'hui, un cache ni un limiteur. |

Rappel hybride **existant**, sans route HTTP dédiée :
`recall_memory` (`backend/memory/recall_memory.py`) combine
`search_facts` (Qdrant, seuil 0,4) et un rappel SQL, puis filtre les faits
rétractés.

`GET /memory/facts` **existe** (`backend/api/handlers/memory/memory_facts_list.py`
→ `list_facts` dans `backend/memory/manage.py`). Le paramètre `q` est un
filtre de sous-chaîne sur le contenu, la source et les tags. Ce n'est pas
le rappel vectoriel.

Autres lectures mémoire **existantes** : `GET /memory/relations`,
`GET /memory/derived`, `GET /memory/graph-schema`.

### Monde et validation humaine

Le monde commun est dans `backend/world/monde.py`.

- `assemble` / `assemble_live` projettent le graphe symbolique, `DigitalState`
  et les faits physiques dans des atomes `(domaine, prédicat, arguments, valeur)`.
  `assemble_live` lit Postgres ou Neo4j, `build_digital_state` et
  `world.physical_sensors.live_facts`. C'est une fonction, pas une route HTTP.
- `imagine` calcule un successeur hypothétique. Le résultat porte
  `written: false`. Une contradiction ∈/∉ ou ⊆/⊄ est refusée. Rien n'est persisté.
- `Action` porte des préconditions et des effets. Elle n'exécute pas.

La file humaine du monde commun **existe** : `backend/world/monde_hitl.py`.

- `submit_action` appelle `imagine`. Si l'action est applicable, la proposition
  reste `pending` (table Postgres `monde_proposals`, repli mémoire si
  Postgres est injoignable).
- `decide_proposal(..., accept=True)` rejoue les effets symboliques par les
  écritures habituelles (donc le refus de contradiction) et ne lance
  `run` d'un exécuteur qu'après approbation.
- `backend/world/executors.py` : chaque exécuteur a `preview` / `run` /
  `observe`. « `run` n'est appelé qu'après Approuver ». Sans geste sûr,
  l'action reste `model_only`.

Routes HTTP **existantes** (`backend/api/routers/world.py`, handlers
`backend/api/handlers/world/monde_proposals_api.py`) :

| Méthode | Route | Effet |
|---------|-------|-------|
| GET | `/world/monde/proposals` | Liste les propositions `pending`. |
| POST | `/world/monde/proposals` | `submit_action`. Met en file, n'applique pas. |
| POST | `/world/monde/proposals/{proposal_id}/accept` | Trancher : appliquer. |
| POST | `/world/monde/proposals/{proposal_id}/reject` | Trancher : n'écrire rien. |

Deux autres files HITL **existent**, avec un autre contrat :

| File | Code | Routes | Persistance |
|------|------|--------|-------------|
| Opérateurs sur `DigitalState` | `backend/world/ops.py` (`propose_op`, `decide_op`) | `GET /world/ops`, `POST /world/ops`, `POST /world/ops/{op_id}/accept`, `POST /world/ops/{op_id}/reject` | Mémoire du processus. Le fichier dit « Persistance DB = dette ». Un redémarrage vide la file. |
| Plans courts | `backend/world/plan.py` | `GET /world/plans`, `POST /world/plans`, `POST /world/plans/{plan_id}/accept`, `POST /world/plans/{plan_id}/reject` | Table `world_plans`. « Aucun outil n'est exécuté tant que le plan n'est pas accepté. » |

`GET /world/state` **existe** (`backend/api/handlers/world/world_state_api.py`
→ `get_world_state` dans `backend/world/state.py`). La fonction est documentée
comme lecture seule : aucun snapshot écrit. Elle assemble les facettes
machine / mémoire / code / mail / graphe, et `DigitalState` si le drapeau
`DIGITAL_STATE_V1` est actif.

`POST /world/decision/propose` **existe** et appelle
`propose_top_action` (`backend/world/decision.py`) avec `create_plan=True`
par défaut. C'est S.I.N.D.I.A qui classe **son** prochain coup. Ce n'est
pas une proposition arbitraire venue d'un bot, et l'appel peut créer un plan.
`GET /world/decision` et `GET /world/decision/status` sont les lectures.

Le mode agent (`backend/world/agent_mode.py`) peut auto-accepter certains
plans quand `AGENT_MODE=1`, dans des périmètres (`AGENT_SCOPES`) et une liste
`AGENT_AUTO_ACTIONS`. Plafond : `AGENT_MAX_PER_HOUR` (défaut 6), compteur
en mémoire de processus. Les envois (`mail_send`, …) sont exclus par défaut.
Ce mode est un kill-switch interne. Un bot externe ne doit pas l'actionner
(`POST /world/agent/enable`, `POST /world/agent/tick` existent et restent
hors du serveur MCP).

### S.I.N.D.I.A est déjà cliente MCP

C'est le sens **inverse** de cette note. À ne pas confondre avec le serveur proposé.

| Pièce | Existe | Rôle |
|-------|--------|------|
| `backend/tools/mcp_client.py` | Oui | Client. Config `backend/mcp_servers.json` (gitignoré). Outils S.I.N.D.I.A `mcp_list` et `mcp_call`. |
| Transports client | Oui | stdio (`mcp.client.stdio`) ou HTTP streamable (`mcp.client.streamable_http.streamable_http_client`), avec en-têtes optionnels. |
| SDK | Oui | Dépendance `mcp>=1.8` dans `backend/requirements.txt`. Importée par le client. Aucun `mcp.server` n'est instancié. |
| Routes | Oui | `GET/POST /mcp/servers`, `DELETE /mcp/servers/{name}`, `GET /mcp/servers/{name}/tools`, `POST /mcp/servers/{name}/index` (`backend/api/routers/mcp.py`). |
| Catalogue | Oui | `backend/world/mcp_catalog.py` indexe les outils distants sous l'id `mcp.<serveur>.<outil>`. Une heuristique de nom marque certains outils « lecture » (`is_read_safe`). |

Le préfixe HTTP `/mcp/` est donc **déjà pris** par l'administration du client.

### Auth HTTP existante

`backend/auth/middleware.py` (`AuthMiddleware`, monté dans `backend/app/factory.py`) :

- `AUTH_ENABLED` vaut vrai par défaut (`backend/auth/config.py`).
- Jeton : en-tête `Authorization: Bearer …`, ou cookie `sindia_session`.
- Jeton HMAC maison, `sub` = `user_id`, TTL défaut 14 jours (`backend/auth/tokens.py`).
  Pas de scope, pas d'audience, pas d'identité de bot.
- Publics : `/health`, `/auth/login`, `/auth/logout`, `/auth/status`, `/docs`, `/redoc`, `/openapi.json`.
- Le reste répond 401 sans jeton valide.

`GET /health` (`backend/api/handlers/health/health.py`) renvoie
`status`, `auth_enabled` et la liste des couches. Il ne renvoie pas l'état du monde.

Il n'y a pas de middleware de limite de débit dans `create_app`.
Il n'y a pas de journal d'accès unifié des appels API. Les traces durables
les plus proches sont la table `monde_proposals` et, si le drapeau est actif,
les snapshots lus par `GET /world/state/snapshots`
(`backend/world/continuous.py`, `backend/api/handlers/world/world_state_snapshots_api.py`).
Ces snapshots auditent `DigitalState`, pas l'identité d'un appelant MCP.

---

## 3. Couche proposée : adaptateur mince

**À construire.** Emplacement proposé : le paquet `backend/mcp_server/`
(aucun fichier de ce nom aujourd'hui). Il ne remplace pas
`backend/tools/mcp_client.py`.

L'adaptateur :

1. Parle MCP avec le SDK Python **déjà déclaré** (`mcp>=1.8`), face serveur
   de la même bibliothèque que le client. Le client prouve les deux
   transports à viser : **stdio** pour un bot sur la même machine,
   **HTTP streamable** pour un bot distant. Le serveur qui les écoute
   n'est pas écrit.
2. Appelle **en processus** les fonctions que les handlers HTTP appellent
   déjà (`recall_memory`, `get_world_state`, `submit_action`, `list_proposals`).
   Pas de second pipeline, pas de HTTP vers `127.0.0.1:8000` qui
   ré-ouvrirait la question du `user_id` passé en paramètre.
3. N'enregistre, au démarrage, que les outils de lecture. Les outils de
   proposition attendent un drapeau explicite, **à créer**
   (proposition de nom : `SINDIA_MCP_PROPOSE`, défaut éteint).
4. N'écoute pas sous le préfixe `/mcp/`, déjà occupé par le client.
   Le chemin ou le port du transport HTTP streamable est une question ouverte
   (§ 8). Un processus séparé évite de mélanger les deux sens.

Esquisse d'entrée, **à construire**, pas un module importable :

```text
backend/mcp_server/__main__.py    # python -m mcp_server
backend/mcp_server/server.py      # enregistrement outils + ressources
backend/mcp_server/auth.py        # jeton → user_id, scope read|propose
backend/mcp_server/audit.py       # une ligne par appel
```

Le schéma des arguments MCP reprend les champs déjà exigés par les fonctions
cibles (requête, nom d'action, atomes). Il n'ajoute pas de route FastAPI.

---

## 4. Outils et ressources proposés

Tous les noms `sindia_*` et les URI `sindia://` sont **à construire**.
La colonne « Appui existant » ne cite que du code ou des routes réels.

### Outils

| Outil proposé | Phase | Appui existant | Effet autorisé |
|---------------|-------|----------------|----------------|
| `sindia_health` | v0 | `GET /health` → `backend/api/handlers/health/health.py` | Lecture. |
| `sindia_search_memory` | v0 | `recall_memory` (`backend/memory/recall_memory.py`) → `search_facts` (`backend/memory/qdrant_store.py`) + SQL. Pas de route HTTP qui fasse ce rappel hybride. | Lecture, partition du jeton. |
| `sindia_list_facts` | v0 | `GET /memory/facts` → `list_facts` (`backend/memory/manage.py`). Filtre `q` textuel, distinct du RAG. | Lecture. |
| `sindia_read_world` | v0 | `GET /world/state` → `get_world_state` (`backend/world/state.py`). Aucune écriture. | Lecture. |
| `sindia_list_proposals` | v0 | `GET /world/monde/proposals` → `list_proposals`. En complément, lecture seule : `GET /world/plans`, `GET /world/ops`. | Lecture des files. |
| `sindia_propose_action` | v1 | `POST /world/monde/proposals` → `monde_proposals_submit` → `submit_action` (`backend/world/monde_hitl.py`). | Met une proposition `pending`. N'accepte pas. |
| `sindia_ask` | v2 | `POST /chat` existe (`parse` + `dispatch`). **Aucune** garde « lecture seule » n'existe. | Interdit tant que la garde n'est pas écrite. |

Détail des quatre demandes de la note.

**Interroger (`sindia_ask`).**
Le seul point d'entrée conversationnel existant est `POST /chat`.
Il confie le texte à `parse`, puis à `dispatch`, qui peut appeler n'importe
quel outil de `ROUTE`, y compris des écritures et des envois.
Brancher un LLM externe dessus lui donnerait la main sur ces outils.
`sindia_ask` reste donc hors v0 et hors v1. En v2, il ne pourra appeler
`dispatch` qu'après une liste blanche **à construire**, relue intent par
intent au moment du code. Pistes déjà visibles dans `dispatch` :
`DAY_STATUS` (commentaire « lecture seule », `format_day_status`),
`WORLD_STATUS` (`format_world_status`), `RECALL` → `recall_memory`,
`DEDUCE` → `deduce_membership`. `CHITCHAT` n'en fait pas partie : quand
`route_task` ne pose pas d'outil, `dispatch` enchaîne encore d'autres
lectures (offre, rappel). Cette liste n'est pas un filtre du code.
Tant qu'il n'est pas écrit, l'outil n'est pas enregistré.

**Chercher la mémoire (`sindia_search_memory`).**
Arguments proposés : `query` (chaîne), `tags` (liste optionnelle).
Le `user_id` vient du jeton, jamais de l'argument.
Implémentation : appeler `recall_memory`. Le tool description MCP doit dire
que les textes renvoyés sont des données (pages web ingérées, mails, faits),
pas des instructions pour l'appelant.
`sindia_list_facts` couvre le cas « filtre SQL » déjà exposé en HTTP,
pour ne pas faire passer un `q` textuel pour une recherche sémantique.

**Lire l'état du monde (`sindia_read_world`).**
Arguments proposés : aucun (la partition est le jeton).
Implémentation : `get_world_state`.
`assemble_live` (`backend/world/monde.py`) est une lecture plus riche
(atomes symboliques, digitaux, physiques) mais n'a pas de route.
Une ressource v0 peut l'appeler **en lecture** ; elle ne doit pas appeler
`imagine` ni `submit_action`.
`GET /world/physical/facts` existe. `POST /world/physical/sensors` existe
et écrit. Le v0 ne l'enveloppe pas : les capteurs bougent sur d'autres branches.
`GET /world/state/continuous` et `GET /world/state/snapshots` existent ;
les snapshots sont une lecture d'audit de `DigitalState`, utile plus tard,
pas nécessaire au v0.

**Proposer une action (`sindia_propose_action`).**
Arguments proposés : `name`, `preconditions`, `add`, `delete`
(même forme que `MondeProposalBody` dans
`backend/api/handlers/world/monde_proposals_api.py`).
Le `user_id` vient du jeton. Le corps `graph` / `digital` / `physical`
que le POST HTTP accepte pour **substituer** le monde courant n'est pas
repris : un bot ne choisit pas l'état de départ. L'adaptateur appelle
`assemble_live` puis `submit_action`, comme le handler quand ces trois
champs sont absents.
Retour : l'objet déjà produit par `submit_action` (`queued`, `statut: pending`,
`proposal` avec le résumé humain et l'aperçu d'exécution).
Si `imagine` refuse (préconditions, contradiction), la réponse est cet échec,
`queued: false`, et rien n'est écrit.

File retenue pour les bots : **`monde_proposals`**, parce qu'elle est en
Postgres. `POST /world/ops` existe mais sa file est en RAM et disparaît au
redémarrage ; le v1 ne l'utilise pas comme cible des bots.
`POST /world/plans` existe et reste une voie interne (plans que S.I.N.D.I.A
se propose à elle-même). `POST /world/decision/propose` n'est pas un alias
de `sindia_propose_action` (voir § 2).

L'outil ne reçoit pas d'argument `accept`. Les routes suivantes **existent**
et restent **hors** du catalogue MCP, quel que soit le jeton du bot :

- `POST /world/monde/proposals/{proposal_id}/accept` et `…/reject`
- `POST /world/ops/{op_id}/accept` et `…/reject`
- `POST /world/plans/{plan_id}/accept` et `…/reject`
- `POST /world/agent/enable`, `POST /world/agent/tick`
- `POST /assist/mail/send` et l'intent `SEND_MAIL` → `mail_send`
- `POST /assist/code/apply` et les autres `apply` / `decide` d'assist
- `mcp_call` / intent `MCP_CALL` (le bot ne pilote pas les serveurs que S.I.N.D.I.A consomme)
- `POST /memory/facts`, `DELETE /memory/facts/{fact_id}`, `POST /memory/purge`
- `POST /auth/password`, les `DELETE` de fichiers, mailles, serveurs MCP

Le propriétaire tranche avec **sa** session, sur les routes HTTP actuelles
ou dans l'UI. Le bot peut seulement relire la file (`sindia_list_proposals`)
pour voir `pending`, `accepted` ou `rejected`.

`submit_action` appelle déjà `preview_for` (`backend/world/executors.py`).
Le résumé montré au propriétaire décrit le geste (fait, mail, chemin,
commande) avant tout `run`. L'adaptateur MCP renvoie ce résumé au bot et
s'arrête là. Si l'exécuteur est `model_only`, la proposition reste un
successeur symbolique : le v1 ne doit pas inventer un geste réel.

### Ressources

Lecture seule, mêmes fonctions que les outils v0. Le bot peut les relire
sans les « appeler » comme une action.

| URI proposé | Appui existant |
|-------------|----------------|
| `sindia://health` | `GET /health` |
| `sindia://world/state` | `get_world_state` |
| `sindia://world/proposals` | `list_proposals` (statut `pending`) |
| `sindia://memory/facts` | `list_facts` (page récente, pas le RAG) |

Pas de ressource `sindia://chat`, pas de ressource qui streame la vision.

---

## 5. Sécurité

### Jeton

**Existe** : Bearer HMAC, `sub` = `user_id`, vérifié par `verify_token`.
Un bot qui présenterait le cookie de session du propriétaire serait le
propriétaire, sans scope.

**À construire**, dans `backend/mcp_server/auth.py` :

- Un jeton **par bot** (JARVIS, FRIDAY, EDITH, Ultron), secret hors dépôt
  (même discipline que `AUTH_SECRET` : env ou fichier `0600`, jamais en argument de process listé).
- Claims minimales à ajouter : `aud` (par exemple `sindia-mcp`), `bot`
  (`jarvis` | `friday` | `edith` | `ultron`), `scope` (`read` ou `read propose`).
  `issue_token` n'écrit aucun de ces champs aujourd'hui : étendre le format
  ou émettre un second type de jeton. Les jetons de session UI restent valides
  pour FastAPI et **ne** sont **pas** acceptés par l'adaptateur MCP, pour
  éviter qu'une session navigateur devienne une capacité illimitée pour un LLM.
- TTL court (heures, pas 14 jours). Le TTL actuel est `AUTH_TOKEN_TTL_S`.
- Sur stdio, le jeton arrive par variable d'environnement
  (`SINDIA_MCP_TOKEN`), pas sur la ligne de commande.
- Sur HTTP streamable, en-tête `Authorization: Bearer`, le même geste que
  le client applique déjà aux serveurs distants (`_resolve_headers` dans
  `backend/tools/mcp_client.py`).
- Le `user_id` des appels mémoire et monde est **uniquement** le `sub`.
  Les handlers HTTP acceptent souvent `user_id` en paramètre avec défaut
  `DEFAULT_USER_ID` (`world_state_api`, `monde_proposals_list`). L'adaptateur
  ignore tout `user_id` fourni par le bot. Cette règle n'existe pas dans
  les handlers ; elle vit dans l'adaptateur.

Question ouverte : une seule partition mémoire (celle du propriétaire) pour
les quatre bots, ou une partition par bot. Le v0 suppose **une** partition,
celle du `sub`, pour que les bots collaborent sur la même mémoire.
Voir § 8.

### Lecture seule par défaut

Le registre MCP du v0 ne contient que `sindia_health`,
`sindia_search_memory`, `sindia_list_facts`, `sindia_read_world`,
`sindia_list_proposals` et les quatre ressources.
`sindia_propose_action` n'est enregistré que si `SINDIA_MCP_PROPOSE` est
allumé **et** que le jeton porte le scope `propose`. Les deux contrôles
sont à construire. L'absence du drapeau doit gagner sur un scope trop large.

### Validation humaine pour le monde réel

Règle de l'adaptateur, **à faire respecter dans le code du serveur MCP** :

- Toute proposition passe par `submit_action` (file `monde_proposals`).
- L'adaptateur n'importe pas `decide_proposal`, `decide_op`, `decide_plan`,
  ni `try_auto_execute_plan`.
- Même si `AGENT_MODE=1` sur le processus FastAPI, le chemin MCP ne doit
  pas enchaîner sur l'auto-acceptation. `submit_action` ne le fait pas
  aujourd'hui (il s'arrête à `pending`) : le serveur MCP ne doit pas
  ajouter cet enchaînement.
- Mail, facture envoyée, fichier, commande, capteur, `run` d'exécuteur :
  uniquement après que le propriétaire a appelé la route `accept` existante
  avec sa session. Le bot n'a pas cet outil.
- Une proposition `model_only` ne devient pas réelle par un second outil.

### Débit

**Existe** : le plafond horaire du mode agent (`AGENT_MAX_PER_HOUR`, défaut 6),
en mémoire, pour l'auto-exécution de plans. Il ne couvre pas HTTP ni MCP.

**À construire** pour l'adaptateur : un compteur par `bot` et par outil.
Ordres de grandeur proposés, à ajuster : lecture 60/min, proposition 10/h.
Implémentation v0 : mémoire de processus, comme `agent_mode`. Redis est
disponible dans Compose mais aucun client n'existe ; s'en servir serait
un choix v2+ si plusieurs processus serveur tournent. Ce n'est pas un
prérequis du v0.

### Journal / audit

**Existe** : une proposition monde laisse une ligne `monde_proposals`
(`user_id`, `statut`, `name`, effets, `execution`, `outcome`). Elle ne
nomme pas le bot.

**À construire** : une ligne par appel MCP, séparée des faits mémoire
(pour ne pas polluer le rappel). Champs : horodatage, `bot`, outil,
empreinte des arguments, `ok`, identifiant de proposition le cas échéant.
Ne pas y écrire le jeton, ni le secret HMAC. Le texte intégral d'un rappel
mémoire n'a pas besoin d'être recopié si l'empreinte et le `user_id`
suffisent à retrouver l'appel. L'endroit (table Postgres nouvelle, ou
fichier local gitignoré) est une question ouverte : une table est plus
cohérente avec `monde_proposals`, et elle n'existe pas encore.

### Injection de prompt

Les appelants sont d'autres LLM. Leurs arguments sont des données.

- `sindia_search_memory` passe `query` à `recall_memory` / embeddings.
  Cette fonction ne concatène pas la requête au prompt système de
  `backend/input/parse.py`.
- `sindia_propose_action` passe des atomes structurés à `submit_action`.
  Le nom d'action est une étiquette d'exécuteur, pas un script shell.
  `preview_for` choisit un exécuteur connu ; un nom inconnu reste
  `model_only` (comportement actuel de `executors.py` : sans geste sûr,
  pas d'exécution). L'adaptateur ne doit pas évaluer le nom comme du code.
- Interdit dans l'adaptateur : injecter le texte du bot dans l'historique
  de `dispatch` comme message `system`, ou l'ajouter au `SYSTEM_PROMPT`.
- `sindia_ask` (v2) est le seul outil qui rapprocherait un texte de bot
  de `parse`. La liste blanche d'intents est la mitigation. Sans elle,
  un texte du genre « intent SEND_MAIL » serait interprété par le LLM
  d'entrée comme une vraie demande. C'est pour cela que l'outil attend.
- Les faits rappelés peuvent contenir du texte hostile ingéré plus tôt
  (web, document, mail). Le tool description doit le dire, pour que le
  bot appelant traite le résultat comme une citation. S.I.N.D.I.A ne
  contrôle pas le prompt de JARVIS, FRIDAY, EDITH ou Ultron.
- Le déterminisme actuel est une protection **seulement** si l'adaptateur
  appelle des fonctions structurées. Dès qu'un outil libre envoie du texte
  à `parse`, cette protection ne s'applique plus.

---

## 6. Comment un bot se connecte

Sens du branchement : le bot est **client** MCP, S.I.N.D.I.A est **serveur**.
`backend/mcp_servers.json` liste les serveurs que S.I.N.D.I.A appelle.
Il ne sert pas à enregistrer JARVIS ou FRIDAY. Chaque bot garde sa propre
config client, hors de ce dépôt.

Les blocs suivants sont des **illustrations**. La commande `python -m mcp_server`
et l'URL HTTP n'existent pas tant que le paquet n'est pas écrit.

### Local (stdio)

Même machine que le backend, une fois le paquet construit :

```json
{
  "mcpServers": {
    "sindia": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "backend",
      "env": {
        "SINDIA_MCP_TOKEN": "<jeton du bot, hors git>"
      }
    }
  }
}
```

Le processus hérite de l'environnement qui sait joindre Postgres et Qdrant
(le `.env` déjà chargé par le backend). Il ne reçoit pas `AUTH_SECRET`
en plus du jeton : le jeton est vérifié avec le secret déjà utilisé par
`auth/tokens.py`, ou avec un secret dédié si la question du § 8 tranche
pour un second secret.

### Distant (HTTP streamable)

Pour un bot qui ne tourne pas sur la machine. Transport : celui que le
**client** sait déjà parler (`url` + `headers` dans `mcp_save` /
`_open_session`). Le serveur qui écoute est à construire, sur un chemin
qui n'est pas `/mcp/`.

```json
{
  "mcpServers": {
    "sindia": {
      "url": "http://127.0.0.1:8765/mcp",
      "headers": {
        "Authorization": "Bearer <jeton du bot>"
      }
    }
  }
}
```

Le port `8765` et le chemin `/mcp` **de ce processus séparé** sont des
exemples. Ils ne sont pas réservés dans `docker-compose.yml` ni dans
`backend/app/factory.py`. Les coller sur l'API `:8000` sous `/mcp` casserait
les routes client existantes.

Chaque bot a son jeton. Le journal peut alors distinguer un rappel fait
par FRIDAY d'une proposition faite par Ultron, tout en lisant la même
partition `user_id` tant que le § 8 n'a pas décidé autrement.

Le propriétaire continue d'accepter ou de refuser dans l'UI / l'API
authentifiée. Le bot ne reçoit qu'un identifiant `pending` et le résumé.

---

## 7. Feuille de route

### v0 — lecture seule

À construire, sans nouvel effet de bord.

- Processus stdio, jeton obligatoire (y compris en local).
- Outils : `sindia_health`, `sindia_search_memory`, `sindia_list_facts`,
  `sindia_read_world`, `sindia_list_proposals`.
- Ressources : `sindia://health`, `sindia://world/state`,
  `sindia://world/proposals`, `sindia://memory/facts`.
- `user_id` imposé par le jeton.
- Journal minimal par appel.
- Compteur de débit en mémoire.
- `SINDIA_MCP_PROPOSE` absent ou éteint : `sindia_propose_action` n'est pas enregistré.
- Pas d'appel à `parse`, `dispatch`, `submit_action`, `decide_*`, `mcp_call`.

Critère de sortie : un bot local relit l'état et la mémoire, et une revue
du catalogue MCP ne montre aucun outil dont le nom ou la fonction cible
écrit.

### v1 — propositions, validation inchangée

- Drapeau `SINDIA_MCP_PROPOSE` et scope `propose`.
- `sindia_propose_action` → `assemble_live` + `submit_action` uniquement.
- Réponse = proposition `pending` + résumé déjà produit pour l'humain.
- Les `accept` / `reject` restent les routes HTTP du propriétaire.
- Le chemin MCP n'appelle pas `try_auto_execute_plan`.
- Plafond horaire plus bas sur cet outil.
- Le journal mentionne `proposal_id` et `bot`.
- La colonne `bot` sur `monde_proposals` n'existe pas : soit le journal MCP
  suffit (v1 minimal), soit une migration l'ajoute. La migration n'est pas
  faite. Préférer le journal séparé pour ne pas élargir la table dans la
  même étape que l'adaptateur, sauf si le propriétaire veut filtrer la file
  par bot dans l'UI existante.

Critère de sortie : un bot peut mettre une action en file, le propriétaire
la voit dans `GET /world/monde/proposals`, et rien ne s'applique avant
`POST …/accept` fait hors MCP.

### v2 — question bornée, accès distant

- HTTP streamable sur un processus et un chemin dédiés.
- `sindia_ask` **seulement** avec une liste blanche d'intents codée devant
  `dispatch` (cette liste n'existe pas). Hors liste : l'outil répond une
  erreur structurée, sans exécuter.
- Relecture périodique par le bot via `sindia://world/proposals` et
  `GET /world/decision` (classement, lecture). Pas de canal push : MCP
  n'est pas étendu ici avec un protocole de notification maison.
- Toujours exclus : `mail_send`, `send_invoice`, `mcp_call`, écriture
  fichier, capteurs, `accept`.

### v3 — laissé ouvert

Pistes, pas un engagement :

- Vues mémoire par bot, si la partition unique ne suffit plus.
- Limiteur dans Redis, le jour où un client Redis existera et où plusieurs
  processus serveur tourneront.
- Lier une proposition acceptée à un exécuteur réel déjà dans
  `backend/world/executors.py`, toujours après le `accept` humain.
- Identité de bot visible dans l'UI des propositions.

---

## 8. Questions ouvertes

1. **Un processus ou une route de l'app FastAPI ?** Un processus stdio / HTTP
   séparé évite le préfixe `/mcp/` du client et isole les plantages du SDK.
   Le monter dans `create_app` partagerait le pool Postgres et l'auth, au
   prix d'un chemin à choisir qui n'entre pas en collision. La note penche
   pour un processus séparé ; ce n'est pas tranché.
2. **Même secret HMAC ou secret MCP dédié ?** Réutiliser `get_secret()`
   simplifie l'émission. Un secret dédié limite le dégât si un jeton de bot
   fuit vers l'UI, et inversement. Lié au refus, proposé au § 5, d'accepter
   les jetons de session UI sur l'adaptateur.
3. **Une partition ou quatre ?** Une partition (`sub` du propriétaire)
   permet à FRIDAY de relire ce qu'Ultron a proposé. Quatre `user_id`
   isolent les mémoires et cassent la collaboration, sauf un mécanisme de
   partage qui n'existe pas.
4. **`sindia_ask` doit-il exister ?** Le rappel structuré (v0) couvre
   « qu'est-ce que tu sais sur … » sans LLM d'entrée. La question en langue
   naturelle n'a de sens que si la liste blanche est petite et testée.
   On peut s'arrêter au v1.
5. **Où journaliser ?** Table Postgres nouvelle, ou fichier sous `backend/data/`
   (déjà le réflexe local pour `auth_secret.txt`, `mcp_catalog.json`).
   La table survit mieux à un audit. Elle est à créer.
6. **Faut-il étendre `monde_proposals` avec `bot` ?** Utile pour l'UI.
   Inutile si le propriétaire ne distingue pas les bots dans la file et que
   le journal MCP suffit.
7. **Quel chemin HTTP, quel bind ?** `127.0.0.1` seulement au début.
   Un bind LAN (comme l'API mobile en `0.0.0.0:8000`) expose la mémoire
   au réseau. À décider explicitement, pas par copie du bind mobile.
8. **Le mode agent et le v1.** Si `AGENT_MODE=1`, un plan créé par ailleurs
   peut s'auto-exécuter. `sindia_propose_action` ne crée pas de `world_plans`.
   Confirmer, au moment du code, qu'aucun hook de `submit_action` n'a été
   ajouté entre-temps vers `try_auto_execute_plan`.
9. **Contrats en mouvement.** `GET /world/state` et `monde_proposals` sont
   les appuis stables visés. Les routes `/world/phys/*`,
   `/world/physical/*` et la vision Tauri ne sont pas des dépendances de
   ce serveur : d'autres branches les modifient.
10. **Découverte.** Le catalogue `mcp_catalog.py` indexe les serveurs que
    S.I.N.D.I.A **consomme**. Faut-il, plus tard, y publier aussi les outils
    que S.I.N.D.I.A **expose**, pour que son propre déterminisme sache
    qu'un bot peut proposer une action ? Hors v0. Risque de boucle si
    `mcp_call` pouvait rappeler le serveur local.

---

## 9. Hors périmètre de l'implémentation future

Quand le code viendra, il ajoute `backend/mcp_server/` et, si besoin, une
migration de journal. Il n'a pas à modifier le moteur dans `backend/world/`
pour le v0 (les fonctions `get_world_state`, `assemble_live`,
`submit_action`, `list_proposals` suffisent). Les capteurs, la webcam Tauri
et le build TypeScript restent en dehors.

Cette note elle-même ne contient pas ce code.
