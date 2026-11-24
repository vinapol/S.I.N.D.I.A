# Handoff session — SINDIA Phase 9 + Neo4j (état au 23/11 soir)

Repo : `/home/vinapol/Documents/Chatbot repo/chatbot-architectures-showcase/sindia`
Dernier commit connu : `fb763e6 phase 7 et 8` (+ commits Phase 7/8/Causal learning ensuite — vérifier `git log`).
⚠️ Travail de cette session NON commité : rename Neo4j + tests (voir §1).

## 1. FAIT cette session (non committé)

### Bascule Neo4j (déjà résumé avant)
- `backend/.env` : `RELATIONS_BACKEND=neo4j` (ligne ~22).
- Migration PG → Neo4j : `backend/graph/migrate_pg_to_neo4j.py`, run `--user moise` : 110/110 ok.
- Vérifié live : `get_full_graph('moise')` identique via Neo4j (57 subsets, 35 instances, 4 pairs, 2 decls, 3 set_ops, 5 rules, 3 negatives, 1 trigger).
- PG conservé tel quel (backup). Les autres user_id = résidus de tests.

### rename_symbol Neo4j (FAIT ce soir, testé)
- `backend/graph/neo4j_store.py` : nouvelle section « renommage » (avant « requêtes Cypher longues ») :
  - `rename_symbol(user_id, ancien, nouveau)` + classe `_Collision` + `_rename_tx` (transaction via `session.execute_write`, base "neo4j").
  - Sémantique miroir PG : collisions (Symbole nom=nouveau existe, SetOp.result, Decl.name, PAIR dupliqué mêmes extrémités) → `_Collision` → tout annulé ; 0 remplacement → « absent du graphe » ; ancien==nouveau → « identiques » ; retour `{"ok": True, "data": {ancien, nouveau, changements:{table.col: n}}}` avec les clés PG (_REL_SYMBOL_COLS) pour compat UI.
  - Ne touche ni Negatif ni Trigger (miroir PG) ; les arêtes REGLE suivent le nœud renommé automatiquement.
  - Piège corrigé : `session(database="neo4j")` PAS `database_=` (réservé à execute_query).
- `backend/memory/relations_manage.py` : le stub « non supporté » remplacé par le routage vers `graph.neo4j_store.rename_symbol`.
- `backend/tests/test_relations_rename.py` : fixture autouse `_branche_pg` (setenv RELATIONS_BACKEND=postgres) pour tester la branche PG avec FakeConn malgré le .env.
- `backend/tests/test_graph_neo4j.py` : 4 nouveaux tests (rename maj graphe, collision symbole, collision paire mêmes extrémités, identique/absent). Noms de test choisis pour survivre à norm_symbol (singulier FR naïf) : `equidae`, `bovide`, `croquette`.
- **Suite complète : 369 passed, 0 failed** (64 s). Commande : `cd backend && PYTHONPATH=. ../.venv/bin/python -m pytest tests/ -q --ignore=tests/test_parse_smoke.py`.

## 2. PHASE 9 — Sources externes auditées : EN COURS

Plan (plan-world-model.md ~ligne 348) : ingestion documents/web → faits sourcés (source `doc:…`/`web:…`) + candidates relations en pending ; confiance par type de source réutilisant la table `sources`. Critère fin : « un document lu ajoute des faits sourcés + candidates ; le tranchage dégrade la confiance de la source, pas l'humain ».

### Où j'en suis exactement (en pleine lecture du code, rien écrit pour la Phase 9)
1. Lu `memory/conflicts.py` : `signature()`, `ensure_source(conn, source)` (table sources : source, derniere_vue — PAS de colonne confiance trouvée dans ce que j'ai lu ; il faudra vérifier le schéma dans `memory/schema.sql` / `migrations/0002_conflits.sql` avant d'écrire `confiance_de_source`).
   ⚠️ `resolve_fact` abaisse la confiance de la source (−0.05) : vérifier OÙ cette confiance est stockée (colonne sources.confiance ? ailleurs ?).
2. Lu `memory/create_memory.py` (create_memory : INSERT facts + ensure_source + detect_and_mark + propose_candidates(phrase, source) + RAG upsert qdrant best-effort) → le RÉUTILISER pour l'ingestion (simple, cohérent ; perf OK en local).
3. Lu `memory/relations_candidates.py` : `extract_candidates` (dedans : spatial_pair AVANT signature ; questions → jamais de candidate ; négations → rien), `propose_candidates` (INSERT ... ON CONFLICT (user_id, kind, gauche, rel, droite, statut) DO NOTHING), `decide_candidate` (ligne 133) et `causality/learn.py:276` (compteurs Phase 8 sur candidates).
4. `input/parse_guard.py` : `spatial_pair(msg)` à la ligne ~161 (déjà compris, partagé fast_path/candidates).
5. `accept/decide` candidate PAS ENCORE lu en détail — vérifier que `decide_candidate` (relations_candidates.py:133) route bien l'écriture vers Neo4j via vers_neo4j() (le accept doit écrire dans le graphe actif ; c'est probablement via core/relations_ops qui route déjà).

### Reste à faire Phase 9 (dans l'ordre)
1. **`confiance_de_source(conn, source)`** dans `memory/conflicts.py` : SELECT confiance de la table `sources` (VÉRIFIER le schéma d'abord), défaut 1.0.
2. **`backend/memory/external_sources.py`** : `ingest_text(user_id, texte, source, titre=None, tags=None)` — découpage en phrases (regex sur . ! ? \n), pour chaque phrase → `create_memory(content=phrase, tags, user_id, source=doc:/web:…, confiance=confiance_de_source)` ; déduplication par (user_id, content) existant ; cap ~200 faits/ingestion ; retour {ok, faits créés, candidates créées, ignorés}.
3. **fill_relations rétroporté** : `backend/tools/fill_relations.py` `_persist` écrit directo add_subset/add_instance/add_pair/add_relation_decl → remplacer par INSERT relation_candidates (statut pending, fact_id NULL ok, source `web:url`), même style que propose_candidates. L'extraction LLM (fill_relations_extract, temperature 0) reste, seule la persistance change.
4. **API + UI** : endpoint ingestion texte (brancher sur POST /documents/upload via bouton, ou POST /memory/ingest) ; UI Relations = la liste « À valider » existe déjà ; badge source si facile.
5. **Tests** `tests/test_sources_externes.py` (factories connues : voir style de test_relations_rename pour FakeConn, test_graph_neo4j pour Neo4j réel) ; suite complète attendue > 369.
6. **Live** : upload doc texte → faits sourcés + candidates pending → accept → relation dans Neo4j.
7. **Plan + README** : Phase 9 FAIT + décision Neo4j notée en vivant dans plan-world-model.md ; README section sources externes.

## 3. Pièges / références
- Tests : `cd backend && PYTHONPATH=. ../.venv/bin/python -m pytest tests/ -q --ignore=tests/test_parse_smoke.py` (venv : `../.venv/bin/python` depuis backend/).
- Neo4j : container docker `sindia-neo4j-1` up, bolt 7687, neo4j/sindia2026 (NEO4J_* dans backend/.env). `nettoyer_user(user_id)` pour purge test ; user de test `test-neo4j` avec fixture `user_id` (setenv RELATIONS_BACKEND=neo4j) + autouse `nettoie`.
- Postgres : docker `sindia-postgres-1`, port 5433, `docker compose exec -T postgres psql -U sindia -d sindia`.
- norm_symbol : casefold + sans accents + singulier naïf (chats→chat, chevaux→cheval via « eaux » ; équidés→equide). Choisir les fixtures en conséquence.
- relation_candidates : UNIQUE (user_id, kind, gauche, rel, droite, statut).
- Ne pas toucher aux mesures réelles (~5250 lignes, user moise, scheduler machine actif).
- User (Moïse) veut lancer ce soir (prochaine séance) l'ingestion « sur un sujet » : chemin le plus court = upload doc → faits + candidates → valider.
- Discipline projet : TOUT déterministe, LLM hors du chemin (sauf extraction fill_relations déjà prévue) ; négations → pas de candidates ; écriture graphe = validation humaine pending → accept.
