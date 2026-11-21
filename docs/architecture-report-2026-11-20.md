# Rapport architecture SINDIA — fonctions, rôles, pipeline

Date : 2026-11-20 · Portée : `sindia/backend` (+ point d'entrée frontend) · Objectif : base pour intégrer un synthétiseur de voix (TTS) et brancher proprement un moteur déterministe externe.

---

## 1. Vue d'ensemble

**SINDIA** = *Symbolic Inference Network Deterministic Intelligence Assistant*.

Le principe : le LLM ne « connaît » rien et ne décide rien de fiable. Il ne sert qu'aux frontières du système :

| Couche | Rôle | LLM ? | Déterministe ? |
|---|---|---|---|
| **Input** (`input/`) | texte libre → `{intent, payload}` JSON | oui (temp 0) | garde-fous regex ensuite |
| **Décision** (`core/route_task.py`, `core/sets.py`) | intent → tool + validation des arguments | non | **oui, totale** |
| **Moteur** (`core/infer*.py`) | inférences ⊆, ∈, ∪ ∩ ∖ ×, R ⊆ A×B | non | **oui, pure** |
| **Tools** (`tools/`, `core/dispatch.py`) | exécution (Postgres, Qdrant, web, docs) | non (sauf extraction) | oui |
| **Mémoire** (`memory/`) | faits SQL + RAG Qdrant hybride | non (embeddings Ollama) | oui |
| **Sortie** (`input/narrate.py`, `input/chitchat.py`) | JSON résultat → phrase naturelle | oui (temp 0.5/0.6) | non |

Flux global :

```
POST /chat
  → parse()            LLM texte → intent+payload        (input/parse.py)
  → correct_intent()   garde-fous regex FR               (input/parse_guard.py)
  → dispatch()
      → route_task()   intent → tool, args validés       (core/route_task.py)
      → chitchat()     si task=None                      (input/chitchat.py)
      → _run_tool()    tool depuis registry              (tools/registry.py)
          → narrate()  JSON résultat → phrase naturelle  (input/narrate.py)
  → append_turn()      historique en base                (session/history.py)
  → { ok, intent, payload, result:{... reply} }          ← LE champ à vocaliser
```

---

## 2. Orchestrateur — `main.py`

FastAPI, CORS ouvert sur `localhost:5175/5176` (frontend Vite).

| Endpoint | Méthode | Rôle |
|---|---|---|
| `/health` | GET | état + liste des couches |
| `/chat` | POST | **pipeline principal** (voir §3) |
| `/sessions` (+`/{id}`) | GET/POST/DELETE | conversations (Postgres) |
| `/documents` (+`/upload`, `/{id}`, `/{id}/file`) | CRUD | documents disque + métadonnées |
| `/memory/facts` (+`/{id}`) | CRUD | faits texte (table `facts`) |
| `/memory/relations/{subset,instance,set_op,decl,pair}` | POST/DELETE | écriture directe dans le graphe symbolique, contournant le LLM |

### Le contrat de réponse `/chat` (essentiel pour le TTS)

```json
{
  "ok": true,
  "intent": "DEDUCE",
  "payload": { "element": "felix", "set_name": "mammifère", ... },
  "session_id": "...",
  "result": {
    "ok": true,
    "belongs": true,
    "derived_sets": [...],
    "reply": "Oui, Félix est bien un mammifère."   ← texte à synthétiser
  }
}
```

- `result.reply` = la **seule** chaîne destinée à l'utilisateur (produite par `narrate` ou `chitchat`).
- Le reste de `result` = données brutes déterministes (jamais à lire à voix haute).
- Le frontend lit déjà exactement ça : `frontend/src/api/chat.ts` → `formatAssistant(data)` renvoie `result.reply` en priorité.
- ⚠️ En cas d'échec tool/routage, `reply` peut contenir une erreur technique brute (`str(result.get("error") or e)` dans `narrate`, `dispatch` → `"routage refusé"`). À filtrer avant vocalisation.

---

## 3. Pipeline détaillé — `core/dispatch.py` + `input/parse.py`

### 3.1 `parse(message, user_id)` — `input/parse.py`

1. Appelle le LLM (`client_for("parse")`, temp 0) avec `SYSTEM_PROMPT` (`input/parse_prompt.py`) qui impose un **JSON unique** : `intent` ∈ 15 intents, `payload` avec un schéma fixe (champs inutilisés à `null`).
2. `_extract_json` : tolère les blocs ```` ```json ````.
3. Rejette tout intent hors `core.sets.INTENTS`.
4. **`correct_intent()`** (`input/parse_guard.py`) — garde-fous déterministes post-LLM :
   - `note que… / retiens que…` mal classé RECALL/CHITCHAT → force `REMEMBER` (+ extraction du `content`) ;
   - `tu te souviens… / c'était quoi…` mal classé REMEMBER → force `RECALL` ;
   - `cherche…` → `SEARCH_WEB`, `remplis le graphe…` → `FILL_RELATIONS` ;
   - regex `«X est un Y»`, `«les X sont des Y»`, `«est-ce que X est Y ?»` qui **recalculent** `element/set_name` et `child/parent` directement depuis le message (corrige les confusions du LLM) ;
   - `singularize()` : naïf FR (chat**s** → chat, mais garde `us/is/ss/ois`).
5. **`_normalize_payload()`** : recopie les alias (`child→element`, `name→rel_name`, …) quand le LLM a mélangé les champs.
6. Force `payload.user_id` (le LLM ne le choisi jamais).

### 3.2 `dispatch(intent, payload, message, history)` — `core/dispatch.py`

1. Si `intent == CHITCHAT` mais que le message matche `_PERSONAL_RECALL` (« mon nom », « c'est quoi je… », « tu te souviens ») → reclassé `RECALL` avec `query=message`.
2. `route_task()` — table de routage **déclarative** (`core/route_task.py` + `core/sets.py`) :
   - intent inconnu → `{ok: false, "Unknown intent"}` ;
   - `ROUTE[intent]` donne le nom du tool (`CHITCHAT → None`) ;
   - `REQUEST_TYPES[tool] ⊆ provided_args(payload)` sinon → `{ok: false, "Missing arguments: {...}}"`. C'est la validation d'arguments : frozenset des clés non-nulles du payload.
3. `task is None` (CHITCHAT pur) → `chitchat()` : LLM (temp 0.6, personnalité de `input/persona.py`), messages = persona + user_id + **top 5 faits mémoire** (`recall_memory(user_id, query=message)`) + historique de session.
4. Sinon `_run_tool()` :
   - `get_tool(task)` depuis `tools/registry.py` (`TOOL_FUNCS`) ;
   - `prepare_args(task, args)` (`core/replies.py`) — normalise les kwargs pour chaque tool (aucun **inconnu** ne passe en vrac) ;
   - appelle le tool ;
   - cas `recall_memory` : si résultat vide avec query → relance sans query (recall large) ;
   - `narrate(...)` produit `reply` et le fusionne dans le résultat.

---

## 4. Le moteur déterministe — `core/`

C'est le cœur à préserver : **aucun LLM, aucune I/O réseau**. Toutes les fonctions sont pures, sur des sets de tuples de chaînes (symboles déjà normalisés `casefold` + singulier par `norm_symbol`).

### 4.1 `core/infer.py` — point d'entrée unique

```python
infer_all(subsets, instances, set_ops, decls, pairs) -> {
    "subsets":   set[(child, parent)],          # fermeture ⊆
    "instances": set[(element, set_name)],      # ∈ dérivées
    "pairs":     set[(rel, a, b)],              # paires dérivées
}
```

Pipeline interne, dans l'ordre (fixe) :

1. `close_subsets` (`infer_close.py`) — transitivité : `A ⊆ B ∧ B ⊆ C ⇒ A ⊆ C` (point fixe).
2. `close_instances` — propagation par inclusion : `x ∈ A ∧ A ⊆ B ⇒ x ∈ B` (point fixe).
3. `apply_set_ops` (`infer_ops.py`) — sur le **monde clos** des ∈ connues :
   - `C = A ∪ B` → x∈C si x∈A ou x∈B ; `∩` → x∈A et x∈B ; `∖` → x∈A et x∉B (monde clos : « ∉B » = absent des ∈ connues) ; `×` → (a,b)∈C comme élément encodé `(a,b)`.
4. re-`close_instances` (les nouvelles ∈ issues des ops se propagent par ⊆).
5. `derive_pairs` (`infer_pairs.py`) :
   - éléments dont le nom parse `(a,b)` dans un résultat de produit → paires `(result, a, b)` ;
   - pour chaque déclaration `R ⊆ A × B` : les paires `(R,a,b)` produisent aussi `(a,b) ∈ A×B`, `a ∈ A`, `b ∈ B`.
6. re-`apply_set_ops` + re-`close_instances` (fixe global).

`infer(subsets, instances, ...)` : compat, ne renvoie que `["instances"]`.

### 4.2 Support

| Fichier | Rôle |
|---|---|
| `core/infer_symbols.py` | encodage canonique des paires : `pair_symbol(a,b) → "(a,b)"`, `parse_pair()` inverse, glyphe des ops (`∪ ∩ ∖ ×`) |
| `core/relations_store.py` | SQL : `add_subset` (child ⊆ parent), `add_instance` (x ∈ set) — INSERT ON CONFLICT DO NOTHING ; `norm_symbol` (strip + casefold + singulier FR naïf) ; `get_graph` charge le graphe complet |
| `core/relations_graph.py` | `get_full_graph(user_id)` : les 5 tables → 5 sets de tuples, format direct de `infer_all` |
| `core/relations_ops.py` | `add_set_op` (result = left op right), `add_relation_decl` (R ⊆ A×B), `add_pair` ((a,b) ∈ R) |
| `core/sets.py` | **source de vérité du branchement** : `INTENTS`, `TOOLS`, `ROUTE` (intent→tool), `REQUEST_TYPES` (tool→args requis), helpers `is_known_intent`, `provided_args` |
| `core/route_task.py` | validation déclarative : `REQUEST_TYPES[tool] ⊆ provided_args(payload)` |
| `core/replies.py` | `prepare_args` : mapping tool → kwargs exacts |

**Conséquence pour ton moteur déterministe** : la « vraie » interface est

```
get_graph(user_id)  →  {subsets, instances, set_ops, decls, pairs}  →  infer_all(...)
```

Pour brancher un moteur externe/alternatif, il suffit de lui passer ces 5 sets (ou de remplacer `infer_all` dans `tools/inference_tools.py` — seuls `deduce_membership` et `deduce_pair` l'appellent). Les tools `deduce_*` interrogent l'appartenance via `(element, set_name) in derived["instances"]` et renvoient aussi `derived_sets`, `subsets`, `pairs` pour l'explication.

---

## 5. Tools — `tools/registry.py`

14 tools enregistrés dans `TOOL_FUNCS`. Pour en ajouter un (procédure documentée en tête de `registry.py`) :
1. implémenter la fonction (renvoie toujours `{ok: bool, ...}`) ;
2. l'ajouter à `TOOL_FUNCS` ;
3. déclarer intent + `ROUTE` + `REQUEST_TYPES` dans `core/sets.py` ;
4. étendre `SYSTEM_PROMPT` de `input/parse_prompt.py`.

| Tool | Source | Rôle |
|---|---|---|
| `assert_subset` / `assert_instance` | `tools/inference_tools.py` | persiste ⊆ / ∈ (Postgres, symboles normalisés) |
| `assert_set_op` / `assert_relation` / `assert_pair` | idem | persiste `C = A op B`, `R ⊆ A×B`, `(a,b) ∈ R` |
| `deduce_membership` / `deduce_pair` | idem | charge le graphe → `infer_all` → appartenance + explication |
| `create_memory` | `memory/create_memory.py` | INSERT `facts` (SQL) + upsert Qdrant (best-effort, `rag_warning` si embed failed) |
| `recall_memory` | `memory/recall_memory.py` | hybride : RAG Qdrant (seuil 0.4) ∪ SQL ILIKE, fusion par id, re-ranking par boosts mots-clés (`_rerank`) ; fallback SQL pur si Qdrant down (avec `rag_warning`) |
| `read_document` / `list_documents` / `save_document_text` | `tools/document_tools.py` | documents (fichiers sur disque + table `documents`) |
| `web_search` | `tools/web_search.py` | DuckDuckGo (`ddgs`), max 10 résultats |
| `fill_relations` | `tools/fill_relations.py` | texte ou résultats web → `extract_relations_json` (LLM, `tools/fill_relations_extract.py`) → persiste dans le graphe ; retourne `extracted` + `stored` |

Mémoire embeddings : `memory/embeddings.py` appelle Ollama `/api/embeddings` (racine déduite de `LLM_BASE_URL` en retirant `/v1`), modèle `EMBEDDING_MODEL`.

---

## 6. Persistance — `db.py`, `memory/schema.sql`, `session/`

- `db.get_connection()` : psycopg3, `DATABASE_URL`, lignes en `dict_row`. Chaque module ouvre/ferme sa connexion (pas de pool).
- Tables : `facts`, `relation_subsets`, `relation_instances`, `relation_set_ops`, `relation_decls`, `relation_pairs`, `documents`, `conversations`.
- Sessions (`session/store.py`) : `conversations.turns` en JSONB ; `session/history.py` ajoute les tours (user + assistant) avec l'intent, titre auto = premier message user (60 car.), limite `CHAT_HISTORY_MAX_TURNS` (défaut 40 ; `.env` = 20).

---

## 7. Modèles LLM — `input/models.py`

- `MODEL_ENV` : rôle → variable env (`parse`, `chitchat`, `code`, `math`, `vision` → `LLM_MODEL_*`, fallback `LLM_MODEL`).
- `client_for(role)` → `(OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY), model)` — compatible Ollama (mode OpenAI).
- Températures imposées par couche : parse **0** (symboles), narrate **0.5**, chitchat **0.6**.

---

## 8. Intégration du synthétiseur de voix (TTS)

### Où se branche la voix

Le texte à synthétiser existe déjà : **`result.reply`** de `/chat` (produit par `narrate` pour les tools, `chitchat` pour la conversation). Ne jamais vocaliser le reste du résultat.

### Option A — côté frontend (recommandée pour démarrer)

Point d'injection unique : `frontend/src/api/chat.ts` → `formatAssistant()` déjà appelé par `hooks/chatSendHelpers.ts:42` (`push(setMessages, "assistant", formatAssistant(data), ...)`).

```ts
// hooks/chatSendHelpers.ts, après le push(...)
speak(formatAssistant(data));
```

- Local et gratuit : `window.speechSynthesis` (Web Speech API) — aucun backend requis.
- Serveur de TTS : même appel, mais `fetch("POST /tts")` côté backend avec le texte.

### Option B — endpoint backend `/tts`

Ajouter un module `voice/tts.py` symétrique de `input/models.py` :

```
voice/tts.py      : speak(text) -> dict {ok, audio (chemin/bytes) , error}
main.py           : @app.post("/tts")  { text } → audio (StreamingResponse / FileResponse)
.env              : TTS_BASE_URL, TTS_MODEL (piPiper, Coqui, XtTS… tout serveur HTTP)
```

Puis dans `/chat`, après `dispatch`, si tu veux le son en un seul aller-retour : appeler le TTS et ajouter `result["audio_url"]` à la réponse. Le frontend le met dans la bulle (comme `documents/{id}/file`, qui renvoie déjà du `FileResponse` — même gabarit à reprendre).

### Recommandations concrètes

1. **Nouvelle couche `voice/`**, à côté de `input/` : ne touche ni `core/` (déterminisme) ni `memory/`.
2. **Garde-fou avant synthèse** : ne vocaliser `result.reply` que si `result.ok == true` ; sinon remplacer par une phrase neutre (« Je n'ai pas réussi à vérifier ça. »). Aujourd'hui `narrate` renvoie `str(error)` brut en dernier recours — à filtrer.
3. **Latence** : le chemin CHITCHAT fait déjà 2 appels LLM (parse + chitchat) et les tools 2 aussi (parse + narrate). Un TTS serveur ajoute son temps : privilégier un modèle de TTS rapide (Piper ~temps réel CPU) et envisager plus tard de streamer (le narrate → TTS en mode streaming reste une évolution, pas pour une V1).
4. **Config** : suivre le pattern existant — variables `TTS_*` dans `.env`, lecture dans `voice/tts.py`, rien en dur.
5. **Purge franglais/technique** : `narrate` interdit déjà les symboles ∈ ⊆ dans sa phrase ; ne passe jamais le JSON `result` au TTS.

### Branchement d'un moteur déterministe externe

- L'appel à modifier est isolé : `tools/inference_tools.py` (`deduce_membership`, `deduce_pair`), fonctions qui chargent `get_graph(user_id)` puis appellent `infer_all`.
- Pour un moteur externe : expose une interface `infer_all(subsets, instances, set_ops, decls, pairs) -> {subsets, instances, pairs}` (contrat ci-dessus, sets de tuples de str) et remplace l'import — `route_task`, `dispatch`, `narrate`, la mémoire et les tests restent inchangés.
- Les tests `tests/test_infer.py` (3/3 : transitivité, ops ensemblistes, R ⊆ A×B) valident le contrat d'entrée/sortie : ils doivent rester verts après branchement.

---

## 9. Tests existants (filet de sécurité)

| Fichier | Couvre |
|---|---|
| `tests/test_infer.py` | moteur pur `infer_all` (⊆ transitif, ∪∩∖×, R ⊆ A×B) |
| `tests/test_route.py` | intents ↔ tools ↔ args requis (`route_task`) |
| `tests/test_parse_guard.py` | garde-fous REMEMBER/instance/pluriels |
| `tests/test_parse_smoke.py` | 12 phrases → intents attendus |
| `tests/test_tools_smoke.py`, `test_work_tools.py` | assert→deduce Postgres, tools travaux |

Relancer après toute modification (extrait du rapport du 20/11) :

```bash
cd sindia/backend && source ../.venv/bin/activate && set -a && source .env && set +a
PYTHONPATH=. pytest tests/ -v
```
