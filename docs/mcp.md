# Serveur MCP — note de conception

Statut : **proposition**. Cette note ne change aucun comportement.
Aucun processus « S.I.N.D.I.A serveur MCP » n'existe dans le dépôt.
Les noms d'outils, d'URI et de modules ci-dessous sont **à construire**,
sauf quand la colonne ou la phrase dit **existe**.

Légende :

| Marque | Sens |
|--------|------|
| **Existe** | Fichier, fonction ou route HTTP présents sur `main`. |
| **À construire** | Absent du dépôt. L'adaptateur MCP devra l'ajouter. |

## Décision

Quand S.I.N.D.I.A sera prête, ses autres agents collaborent avec elle
pour **lui apprendre** des choses. Ils n'agissent pas à sa place, et ils
n'agissent pas par son intermédiaire.

Agents visés : JARVIS, FRIDAY, EDITH, Ultron, Vision.
Aucun n'est un client MCP branché dans ce dépôt. JARVIS et FRIDAY
n'apparaissent que comme style de voix (`backend/input/persona.py`,
`backend/voice/tts.py`). EDITH, Ultron et l'agent Vision sont absents
du code. Le module `backend/perception/vision.py` et l'intent `VISION`
sont la caméra locale : ce n'est pas l'agent Vision.

S.I.N.D.I.A reste locale. Les agents sont dans le cloud. Tout octet qui
quitte la machine est une divulgation, traitée à la section 5.

---

## 1. Objectifs et non-objectifs

### Objectifs

- Exposer, plus tard, un adaptateur MCP mince par lequel un agent
  **lit un contexte filtré** et **dépose une leçon**.
- Une leçon est une explication, une correction ou un exemple. Elle
  entre dans une file **en attente**. S.I.N.D.I.A l'évalue. Moïse décide
  de ce qui rejoint la mémoire.
- La mémoire acceptée reste visible, corrigeable et effaçable par Moïse,
  sur les routes qu'il a déjà.
- Chaque leçon est journalisée avec l'agent qui l'a proposée.
- Le pipeline local reste le seul moteur :
  entrée (LLM + vision) → déterminisme → outils → mémoire.
  Les agents n'en sont pas une nouvelle entrée d'exécution.

### Non-objectifs

- Donner aux agents un moyen de déclencher une action réelle : mail,
  écriture de fichier, appel d'outil, domotique, capteur, commande,
  envoi de facture, `mcp_call`.
- Envelopper `POST /chat`, `parse` ou `dispatch`. Cette route peut
  écrire, envoyer, lancer du code. Aucune liste blanche d'intents ne
  la rend enseignante : elle n'est pas dans le catalogue MCP.
- Déposer une leçon via `submit_action`, `propose_op`, `POST /world/plans`
  ou `POST /world/decision/propose`. Ces files décrivent des gestes ou
  des plans. Accepter une proposition de `monde_proposals` peut appeler
  `run` dans `backend/world/executors.py` (mail, chemin, commande).
- Écrire la leçon avec `create_memory` ou `POST /memory/facts`.
  `create_memory` (`backend/memory/create_memory.py`) insère le fait,
  ancre le graphe (`commit_graph_for_fact`, `write_graph=True`) et
  propose des relations candidates, dans le même appel.
- Laisser `HITL_AUTO_ACCEPT` (défaut allumé, `backend/memory/auto_accept.py`)
  promouvoir une leçon d'agent. Cet auto-accept concerne des candidates
  déjà issues de faits écrits. Les leçons n'empruntent pas ce chemin.
- Remplacer l'UI, le moteur symbolique, ou le client MCP déjà en place.
- Fusionner les cinq agents en un seul.

Une version antérieure de cette note décrivait une phase v1 de
propositions d'actions et une phase v2 `sindia_ask` branchée sur le
chat. Ces deux phases sont retirées.

---

## 2. Ce qui existe aujourd'hui

### Pipeline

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
| Entrée vision | `backend/perception/vision.py` | Caméra locale. Intent `VISION` → `analyze_image`. |
| Déterminisme | `backend/core/route_task.py`, `backend/core/sets.py`, `backend/core/infer.py` | Choisit un outil. Ferme ∈ / ⊆. Ne parse pas le français (`backend/core/README.md`). |
| Dispatch | `backend/core/dispatch.py` | Peut écrire, envoyer un mail, appeler `mcp_call`, lancer du Python. |
| Outils | `backend/tools/registry.py` | Exécution. Contrat `{"ok": bool, ...}`. |
| Chat HTTP | `POST /chat` — `backend/api/handlers/chat/chat.py`, `_chat_impl.py` | `parse` puis `dispatch`. Réservé à Moïse. Hors MCP. |

`INTENTS` / `ROUTE` (`backend/core/sets.py`) contiennent notamment
`SEND_MAIL`, `CREATE_FILE`, `RUN_PYTHON`, `MCP_CALL`, `REMEMBER`.
Aucun drapeau « lecture seule » n'existe sur `POST /chat`.

### Mémoires

| Store | Existe | Usage |
|-------|--------|-------|
| PostgreSQL | Compose, port hôte `5433`, `backend/memory/schema.sql` | Faits, relations, sessions. |
| Qdrant | Compose, port hôte `6335`, `backend/memory/qdrant_store.py` | Vecteurs. `search_facts`. Le fait SQL reste si Qdrant manque. |
| Neo4j | Compose, `backend/graph/neo4j_store.py` | Graphe si `RELATIONS_BACKEND=neo4j`. Défaut Postgres (`backend/graph/store.py`). |
| Redis | Compose, port hôte `6380`, `REDIS_URL` dans `backend/.env.example` | Aucun module Python du backend n'ouvre ce client. |

Rappel hybride **existant**, sans route HTTP dédiée :
`recall_memory` (`backend/memory/recall_memory.py`) combine Qdrant et SQL.

`GET /memory/facts` **existe** (`list_facts`, `backend/memory/manage.py`).
Le paramètre `q` est un filtre de sous-chaîne, pas le rappel vectoriel.
`PATCH /memory/facts/{fact_id}` corrige un fait.
`DELETE /memory/facts/{fact_id}` l'efface.
`POST /memory/facts/resolve` tranche un conflit : le perdant est rétracté
(`valid_until`), rien n'est détruit en silence (`backend/memory/conflicts.py`).
Ces quatre routes sont celles de Moïse. Elles ne sont pas des outils MCP.

`GET /memory/relations`, `GET /memory/derived`, `GET /memory/graph-schema`
existent. `GET /memory/candidates` liste des relations **déjà extraites
de faits écrits**, en attente d'acceptation humaine
(`backend/memory/relations_candidates.py`). Accepter écrit dans
`relation_*`. Ce n'est pas une boîte aux lettres de leçons.
`GET /memory/consolidation/proposals` est une autre file humaine
(déduplication, fusion), pas un dépôt d'enseignement.

Il n'existe pas de table « leçon proposée par un agent », ni de colonne
`agent` sur `facts`.

### Files d'actions, hors enseignement

Ces files **existent**. Elles décrivent des gestes. Le catalogue MCP
ne les appelle pas, ni en lecture brute (elles peuvent contenir un mail,
un chemin, une commande), ni en écriture.

| File | Code | Pourquoi ce n'est pas une leçon |
|------|------|----------------------------------|
| Monde commun | `backend/world/monde_hitl.py`, `POST /world/monde/proposals` | `submit_action` puis, à l'acceptation, effets symboliques et `run` d'exécuteur. |
| Opérateurs | `backend/world/ops.py`, `POST /world/ops` | Transforme `DigitalState`. File en RAM. |
| Plans | `backend/world/plan.py`, `POST /world/plans` | « Aucun outil n'est exécuté tant que le plan n'est pas accepté » : l'acceptation exécute. |
| Décision | `POST /world/decision/propose` | `propose_top_action(..., create_plan=True)` peut créer un plan. |
| Mode agent | `backend/world/agent_mode.py` | `AGENT_MODE=1` peut auto-accepter certains plans. `POST /world/agent/enable` et `POST /world/agent/tick` existent. |

`GET /world/state` (`backend/world/state.py`, `get_world_state`) est une
lecture. Elle agrège machine, mémoire, code, **mail** et graphe. La
renvoyer telle quelle à un agent cloud enverrait le courrier et les
mesures. L'adaptateur ne l'expose pas en bloc (section 5).

### S.I.N.D.I.A est déjà cliente MCP

Sens inverse de cette note.

| Pièce | Existe | Rôle |
|-------|--------|------|
| `backend/tools/mcp_client.py` | Oui | Client. `mcp_list`, `mcp_call`. Config `backend/mcp_servers.json` (gitignoré). |
| Transports | Oui | stdio et HTTP streamable. |
| SDK | Oui | `mcp>=1.8` dans `backend/requirements.txt`. Aucun `mcp.server` instancié. |
| Routes | Oui | `GET/POST /mcp/servers`, `DELETE /mcp/servers/{name}`, `GET …/tools`, `POST …/index`. |
| Catalogue | Oui | `backend/world/mcp_catalog.py`, ids `mcp.<serveur>.<outil>`. |

Le préfixe HTTP `/mcp/` de l'API `:8000` est pris par ce client.
`mcp_call` est un appel d'outil : il n'est pas proposé aux agents enseignants.

### Auth HTTP

`AuthMiddleware` (`backend/auth/middleware.py`) : `AUTH_ENABLED` vrai par
défaut, Bearer HMAC ou cookie `sindia_session`, `sub` = `user_id`, TTL
14 jours (`backend/auth/tokens.py`). Pas de scope, pas d'identité d'agent.
Publics : `/health`, `/auth/login`, `/auth/logout`, `/auth/status`,
`/docs`, `/redoc`, `/openapi.json`.

`GET /health` ne contient pas de mémoire, de mail, ni de capteur.

Pas de limiteur HTTP. Pas de journal d'accès unifié. Pas de liste
de domaines exportables.

---

## 3. Adaptateur proposé

**À construire.** Paquet `backend/mcp_server/` (aucun fichier de ce nom).
Il ne remplace pas `backend/tools/mcp_client.py`.

1. Face serveur du SDK déjà déclaré (`mcp>=1.8`). Transport normal :
   **HTTP streamable**, parce que les agents sont dans le cloud.
   stdio reste un moyen d'essai sur la même machine. Il n'élargit pas
   la liste des données exportables.
2. Le processus écoute un port et un chemin **à choisir**, distincts de
   l'API `:8000` et du préfixe `/mcp/`.
3. Il n'appelle pas `parse`, `dispatch`, `create_memory`, `submit_action`,
   `propose_op`, `decide_*`, `try_auto_execute_plan`, `mcp_call`,
   ni `executors.run`.
4. Le registre d'outils est fermé : les deux outils d'enseignement
   ci-dessous, et rien d'autre. Pas de drapeau qui ajouterait un outil
   d'action.
5. `user_id` vient du jeton. Un argument `user_id` fourni par l'agent
   est ignoré. Les handlers HTTP acceptent souvent ce paramètre
   (`world_state_api`, `list_facts`) : la règle vit dans l'adaptateur,
   qui n'existe pas encore.

Esquisse, **à construire** :

```text
backend/mcp_server/__main__.py     # python -m mcp_server
backend/mcp_server/server.py       # deux outils, ressources de lecture
backend/mcp_server/auth.py         # jeton → agent, scope teach
backend/mcp_server/export.py       # filtre par domaine, opt-in
backend/mcp_server/lessons.py      # file d'attente, évaluation sans écriture
backend/mcp_server/audit.py        # une ligne par appel, avec l'agent
```

---

## 4. Outils d'enseignement

Tous les noms `sindia_*` et les URI `sindia://` sont **à construire**.

| Outil | Rôle | Appui existant | Écriture |
|-------|------|----------------|----------|
| `sindia_read_context` | Contexte filtré pour préparer une leçon | Lectures citées section 5, après filtre. `GET /health` pour le seul domaine ouvert par défaut. | Aucune. |
| `sindia_list_lessons` | Les leçons de cet agent, et leur statut | File **à construire**. `GET /memory/facts` n'est pas cette file. | Aucune. |
| `sindia_teach` | Dépose une explication, une correction ou un exemple | Évaluation **à construire**, en s'inspirant de la signature de `backend/memory/conflicts.py` (lecture). | Une ligne `pending`. Pas un fait. |

### Lecture de contexte

`sindia_read_context` prend un `domain` dans la liste de la section 5.
Si le domaine n'est pas ouvert par Moïse, la réponse est vide et le
journal note le refus. L'agent ne choisit pas l'ouverture.

Le tool description dit que le texte renvoyé est une citation, pas une
consigne. L'adaptateur ne concatène pas ce texte au `SYSTEM_PROMPT`
(`backend/input/parse_prompt.py`).

`get_world_state` ne peut pas être renvoyé entier : le dictionnaire
mêle des domaines fermés et des domaines ouverts. La projection par
domaine est **à construire**. En son absence, l'outil ne renvoie que
`GET /health`.

### Dépôt d'une leçon

Arguments proposés :

| Champ | Sens |
|-------|------|
| `kind` | `explication`, `correction` ou `exemple`. Valeur hors liste : refus. |
| `text` | La leçon, donnée opaque. Plafond de taille **à fixer**. |
| `about_fact_id` | Optionnel, pour une correction. Doit être un fait que cet agent a eu le droit de voir. |

Champs absents, et refusés s'ils apparaissent : nom d'outil, intent,
commande, destinataire de mail, chemin de fichier, effet `add`/`delete`
d'une `Action` (`backend/world/monde.py`).

Comportement **à construire** :

1. Contrôle du jeton et du domaine de lecture auquel la leçon se rattache
   (une correction sur un fait de mail est refusée si `mail` est fermé).
2. Évaluation par S.I.N.D.I.A, **sans écriture** dans `facts`, Qdrant,
   le graphe ou une file d'actions. Pistes de code pour cette comparaison,
   à rejouer en lecture seule : `signature` (`backend/memory/conflicts.py`)
   et les faits vivants déjà listés par `list_facts` / `recall_memory`.
   Le résultat est un avis : `nouveau`, `doublon` ou `contredit`.
   `detect_and_mark` et `create_memory` écrivent : l'évaluation ne les
   appelle pas. `commit_graph_for_fact` non plus.
3. Insertion d'une proposition `pending` dans une file **qui n'existe pas**.
   Nom proposé : table `lesson_proposals`. Colonnes minimales : `id`,
   `agent`, `kind`, `text`, `about_fact_id`, `avis`, `statut`
   (`pending`, `accepted`, `rejected`), `created_at`, `decided_at`.
4. Réponse à l'agent : `id`, `statut: pending`, `avis`. Pas de fait créé.
   Pas d'appel d'outil. L'avis n'est pas une exécution du texte.

S.I.N.D.I.A évalue. Moïse valide. L'acceptation et le rejet sont des
gestes de Moïse, **hors catalogue MCP**. Ils n'existent pas encore pour
cette file. Quand ils existeront, ils vivront sur l'API du propriétaire
(session UI), et l'acceptation écrira alors dans la mémoire par un chemin
explicite. Ce chemin ne réutilise pas `create_memory` tel quel tant que
cet appel ancre le graphe et alimente des candidates que
`HITL_AUTO_ACCEPT` peut promouvoir sans second regard. Le détail de
l'écriture post-validation est une question ouverte (section 9). Il ne
passe ni par `executors.run`, ni par `dispatch`, ni par `mail_send`.

Après acceptation, la mémoire reste celle d'aujourd'hui :

| Besoin | Existe déjà, pour Moïse |
|--------|-------------------------|
| Voir | `GET /memory/facts`, `GET /memory/relations` |
| Corriger | `PATCH /memory/facts/{fact_id}` |
| Effacer | `DELETE /memory/facts/{fact_id}`, ou rétractation `valid_until` |
| Trancher un conflit | `POST /memory/facts/resolve` |

L'agent peut relire **ses** leçons (`sindia_list_lessons`) : `pending`,
`accepted`, `rejected`, et l'avis. Il ne les accepte pas. Il ne voit pas
les leçons d'un autre agent si leur texte toucherait un domaine fermé.

### Ressources

Mêmes filtres que l'outil de lecture. URI proposés :

| URI | Contenu |
|-----|---------|
| `sindia://health` | `GET /health`. Seule ressource ouverte par défaut. |
| `sindia://lessons/mine` | File `lesson_proposals` de l'agent du jeton. |

Pas de `sindia://world/state`, pas de `sindia://mail`, pas de
`sindia://chat`, pas de flux caméra.

### Outils qui ne seront pas enregistrés

Même avec un jeton valide :

- tout wrapper de `POST /chat`, `parse`, `dispatch` ;
- `sindia_propose_action`, `submit_action`, `propose_op`, plans, décision ;
- `POST /assist/mail/send`, `mail_send`, agenda, facture, fichiers ;
- `mcp_call`, `mcp_list` côté serveur enseignant ;
- `POST /memory/facts`, `PATCH` et `DELETE` de faits, `POST /memory/purge`,
  `POST /memory/candidates/…/accept` ;
- `POST /world/agent/enable`, `POST /world/agent/tick` ;
- `POST /world/physical/sensors` et les POST de vision ;
- `POST /auth/password`.

---

## 5. Frontière des données

S.I.N.D.I.A tourne sur la machine de Moïse (API `127.0.0.1:8000`,
Postgres, Qdrant, Neo4j, Redis locaux). JARVIS, FRIDAY, EDITH, Ultron
et Vision tournent dans le cloud. Le résultat d'un outil MCP est le
canal par lequel une donnée locale les atteint. Il n'existe aujourd'hui
aucune liste d'export.

Règle proposée, **à construire** dans `backend/mcp_server/export.py` :
une liste explicite de domaines, **opt-in un par un**, éditée par Moïse
sur la machine (fichier local gitignoré, ou variables d'environnement).
L'agent ne peut pas ajouter un domaine. Défaut : liste vide, plus la
seule exception `sante` (`GET /health`), qui ne décrit ni la maison,
ni un capteur, ni un mail.

| Domaine | Défaut | Ce qui resterait local tant que c'est fermé | Ancrage dans le code |
|---------|--------|---------------------------------------------|----------------------|
| `sante` | ouvert | — | `GET /health` |
| `maison` | fermé | Pièces, entités, poses, contacts, domotique | `assemble_live` (physique), `GET /world/physical/facts`, `backend/world/physical_sensors.py` |
| `capteurs` | fermé | Mesures machine, CPU, RAM, capteurs | Facette `machine` de `get_world_state`, table `mesures`, provenance `machine` (`provenance_of`) |
| `mail` | fermé | Fils, relances, corps | Facette `mail`, `GET /assist/mail/threads`, provenance `mail` |
| `memoire` | fermé | Faits, y compris ceux venus du web ou d'un document | `recall_memory`, `GET /memory/facts` |
| `graphe` | fermé | Symboles et relations | `GET /memory/relations`, `GET /memory/derived` |
| `code` | fermé | Snippets, exploration | Facette `code` de `get_world_state` |
| `documents` | fermé | Fichiers ingérés | `GET /documents` |
| `camera` | fermé | Images et scènes | `GET /perception/vision/scene`, `backend/perception/vision.py` |
| `agenda` | fermé | Créneaux | Outil `agenda_list` (`backend/tools/google_api.py`), intent `LIST_AGENDA`. Pas de route HTTP dédiée dans `backend/api/routers/`. |
| `factures` | fermé | Pièces de facturation | `GET /invoices` |

Ouvrir `memoire` n'ouvre pas `mail`, `capteurs` ni `maison`. Un fait
dont `provenance_of` vaut `mail` ou `machine` reste exclu du domaine
`memoire`. Cette coupure est **à construire** : `recall_memory` ne
filtre pas par cette liste.

La caméra et la maison restent fermées par défaut, même si l'agent
s'appelle Vision. Le nom de l'agent n'est pas un opt-in.

Le journal d'export (section 7) enregistre le domaine demandé, le domaine
effectivement servi, et l'agent. Il n'enregistre pas le secret du jeton.

---

## 6. Injection

Tout contenu venant d'un agent est une **donnée**. Ce n'est jamais une
instruction que S.I.N.D.I.A exécute. Une leçon ne déclenche jamais une
action.

Conséquences pour l'adaptateur, **à tenir dans le code** le jour où il
sera écrit :

- `text` n'est pas passé à `parse`, ni à `dispatch`, ni à un shell, ni
  à `mcp_call`. Il est stocké comme chaîne dans `lesson_proposals`.
- Le texte peut contenir « envoie le mail », « écris ce fichier »,
  « appelle cet outil », un intent `SEND_MAIL` ou un bloc JSON qui
  ressemble à une `Action`. L'évaluateur le traite comme une phrase à
  comparer à des faits, pas comme un plan. Il n'y a pas de champ
  structuré qui mapperait vers `TOOLS` (`backend/core/sets.py`).
- L'avis `contredit` / `doublon` / `nouveau` est un classement. Il
  n'appelle pas `resolve_fact`, `delete_fact_row`, `update_fact`,
  ni un exécuteur.
- Après la validation de Moïse, la seule suite prévue est une écriture
  de **connaissance** (fait visible, corrigeable, effaçable). Pas un
  mail, pas un fichier, pas une commande, pas un ordre domotique.
- Les faits déjà en mémoire peuvent eux-mêmes contenir du texte hostile
  (page web, document). Quand un domaine est ouvert, l'outil de lecture
  les renvoie comme citations. S.I.N.D.I.A ne contrôle pas le prompt de
  l'agent cloud. La description de l'outil le dit.
- Le déterminisme actuel protège S.I.N.D.I.A tant que l'adaptateur reste
  sur des fonctions structurées. Dès qu'un outil libre enverrait le
  texte de l'agent à `parse`, un LLM d'entrée pourrait en faire un
  intent exécutable. Cet outil n'est pas au catalogue.
- Un agent ne peut pas, par une leçon, demander l'ouverture d'un domaine
  ou l'ajout d'un outil. La liste d'export et le registre sont locaux.

---

## 7. Sécurité

### Jeton

**Existe** : Bearer HMAC, `sub` = `user_id`. Un cookie de session UI
serait Moïse, sans limite d'outil. L'adaptateur **refuse** ces jetons.

**À construire** :

- Un jeton par agent : `jarvis`, `friday`, `edith`, `ultron`, `vision`.
  Secret hors dépôt, hors ligne de commande. Sur HTTP : en-tête
  `Authorization: Bearer`. Même geste que le client applique déjà aux
  serveurs distants (`_resolve_headers`, `backend/tools/mcp_client.py`).
- Claims qui manquent à `issue_token` : `aud` (par exemple `sindia-mcp`),
  `bot`, `scope` fixé à `teach`. Pas de scope `act`.
- TTL court. Le défaut actuel est 14 jours (`AUTH_TOKEN_TTL_S`).
- La partition mémoire, le jour où Moïse accepte une leçon, est la sienne.
  Les cinq agents enseignent la même S.I.N.D.I.A. Ils n'obtiennent pas
  cinq mémoires séparées par ce seul jeton.

### Registre fermé

Le serveur n'enregistre que `sindia_read_context`, `sindia_list_lessons`
et `sindia_teach`. Pas de mode qui élargit le registre au runtime.
`SINDIA_MCP_PROPOSE`, évoqué dans une version précédente pour des
actions, n'est pas retenu.

### Journal

**À construire.** Une ligne par appel et une ligne par leçon.
Champs : horodatage, `bot`, outil ou `lesson_id`, `kind`, domaine
demandé, domaine servi, `avis`, `statut`. Pas le jeton. Le texte de la
leçon est dans `lesson_proposals`, pas recopié dans un log plus large
que la machine.

Cette table n'existe pas. `monde_proposals` ne convient pas : elle
décrit des actions, et son `user_id` ne nomme pas l'agent.

### Débit

**Existe** seulement pour l'auto-exécution de plans
(`AGENT_MAX_PER_HOUR`, défaut 6), sans lien avec MCP.

**À construire** : compteur en mémoire de processus, par agent.
Ordre de grandeur proposé : lectures 30/min, leçons 20/h.
Redis n'est pas un prérequis : aucun client n'existe.

---

## 8. Comment un agent se connecte

L'agent cloud est client MCP. S.I.N.D.I.A est serveur. `mcp_servers.json`
liste les serveurs que S.I.N.D.I.A appelle. Il ne sert pas à enregistrer
JARVIS ou Vision.

Illustration, **le serveur n'existe pas** :

```json
{
  "mcpServers": {
    "sindia": {
      "url": "https://<hôte choisi par Moïse>/sindia-teach",
      "headers": {
        "Authorization": "Bearer <jeton de cet agent>"
      }
    }
  }
}
```

Le chemin `/sindia-teach` est un exemple pour ne pas réutiliser `/mcp/`
de l'API locale. Le bind n'est pas `0.0.0.0` par copie du mobile.
Exposer le port au réseau publie la frontière de la section 5 : seuls
les domaines ouverts sortent, et seulement comme résultats d'outils.

Chaque agent a son jeton, donc le journal distingue une leçon de FRIDAY
d'une leçon d'Ultron. Moïse accepte ou rejette sur la machine, avec sa
session, hors MCP.

Un essai stdio sur la même machine utilise le même registre et la même
liste d'export. Le transport local n'autorise pas plus de domaines.

---

## 9. Feuille de route

### v0 — lecture filtrée

- Processus HTTP streamable, jeton par agent, scope `teach`.
- `sindia_read_context` et la ressource `sindia://health`.
- Liste d'export : `sante` seul. `maison`, `capteurs`, `mail` fermés,
  ainsi que les autres domaines du tableau.
- Journal des lectures et des refus.
- Aucun dépôt de leçon, aucun appel à `parse`, `dispatch`, `create_memory`,
  `submit_action`.

Critère : un agent cloud ne reçoit ni mail, ni mesure, ni scène de la
maison, et le catalogue MCP ne contient aucun outil dont la fonction
cible envoie, écrit un fichier, appelle un outil ou pilote la maison.

### v1 — leçons en attente

- `sindia_teach` et `sindia_list_lessons`.
- Table `lesson_proposals`, avec l'agent.
- Évaluation sans écriture (`nouveau` / `doublon` / `contredit`).
- Moïse voit la file sur une route **à ajouter** à l'API propriétaire,
  et tranche. Cette route n'est pas un outil MCP.
- L'acceptation n'appelle pas un exécuteur. Le mode d'écriture dans
  `facts` (et le sort du graphe et de l'auto-accept) est tranché avant
  le code, à cause des effets actuels de `create_memory`.

Critère : une leçon reste `pending` tant que Moïse n'a pas validé, elle
est journalisée avec le nom de l'agent, et aucun mail, fichier, outil
ou ordre domotique n'est parti.

### Ensuite

Pas de phase « ask » et pas de phase « actions ». Pistes ouvertes,
section suivante : opt-in de domaines supplémentaires, et l'écran où
Moïse accepte une leçon.

---

## 10. Questions ouvertes

1. **Où Moïse tranche-t-il ?** Nouvelle route propriétaire, à côté de
   `GET /memory/facts`, ou réutilisation de l'UI mémoire. Dans les deux
   cas, hors MCP.
2. **Écriture après acceptation.** `create_memory` insère le fait, écrit
   le graphe et pose des candidates. `HITL_AUTO_ACCEPT` peut ensuite
   accepter certaines candidates. Faut-il un insert de fait seul, sans
   `commit_graph_for_fact`, jusqu'à une revue de relations séparée ?
3. **Correction.** Une leçon `correction` avec `about_fact_id` doit-elle,
   une fois validée, appeler `update_fact` (`PATCH`) ou créer un fait
   nouveau et laisser le conflit (`conflit`, `POST /memory/facts/resolve`) ?
   Les deux mécanismes existent. Le choix n'est pas fait. Aucun des deux
   n'est exposé à l'agent.
4. **Domaines ouverts en premier**, après `sante`. `memoire` est le plus
   utile pour enseigner, et le plus large. L'ouvrir sans exclure les
   provenances `mail` et `machine` casserait le défaut « rien du courrier,
   rien des capteurs ».
5. **Taille et forme du texte.** Plafond, et refus des pièces jointes
   (image de la caméra, PDF). Le v1 est du texte.
6. **Secret du jeton MCP.** Même secret HMAC que l'UI, ou secret dédié.
   L'adaptateur refuse déjà les jetons de session UI.
7. **Bind réseau.** Qui termine TLS devant le processus, et le port
   n'écoute-t-il que localhost derrière un tunnel ? Non décidé.
8. **Cinq agents, une mémoire.** Hypothèse de cette note : oui, la
   mémoire de Moïse. Une partition par agent empêcherait une leçon
   d'Ultron d'être revue à côté d'une leçon de FRIDAY.
9. **Boucle avec le client MCP.** `mcp_catalog.py` indexe les serveurs
   que S.I.N.D.I.A consomme. Y publier les outils enseignants permettrait
   à `mcp_call` de rappeler le serveur local. À éviter.
10. **Vision.** L'agent Vision n'a pas plus de droits sur
    `backend/perception/vision.py` que les autres. Confirmer au moment
    du code que le nom `vision` du claim `bot` ne matche pas un domaine
    `camera`.

---

## 11. Hors périmètre

Le code futur ajoute `backend/mcp_server/` et, en v1, une table de leçons
plus la route de Moïse pour trancher. Il ne modifie pas le moteur
`backend/world/` pour créer une voie d'action. Les capteurs, la webcam
Tauri et le build TypeScript restent en dehors.

Cette note ne contient pas ce code.
