# SINDIA — Plan d'intégration « world model » (v1, nov 2026)

Cible : noyau vérifiable — état symbolique + perception + langage + mains.
Ordre retenu : temps → sources/conflits → perception → causalité → stockage graphe.
Discuté et validé par Moïse le 21/11/2026. Exécution en cours.

## Vision caméra × graphe (notes 27/11/2026)
Pour MVP-2 / temps réel : 3 cadences (edge track → scène → backend)
+ phases 2.0→2.4 (obs → symboles → track → priors → boucle fermée).
Vision légère → faits + `media_uri` (pas d'images dans le graphe) → `infer_all`.
Détail figé : [`docs/plan-vision-graph.md`](docs/plan-vision-graph.md).

## Vision — où on en est réellement (22/11/2026)
Pour l'instant on ne construit que les FONDEMENTS, pas encore un world model :
faits datés et audités, révision de croyances, déduction symbolique prouvée,
boucle perception/causalité avec verdicts. C'est le squelette sur lequel un
vrai world model peut pousser, mais il faudra du temps pour l'améliorer.

La marche suivante, après Phases 6-7, n'est PAS plus de règles écrites à la
main : c'est que les règles viennent des mesures — apprendre les transitions
observées (fréquences, durées, « cpu monte ~10 min après tel job »), les
proposer comme candidates causales et les faire accepter par l'humain, sur le
même schéma que les candidates de relations (Phase 2bis) étendu à la
causalité. Un world model apprend la dynamique ; les Phases actuelles bâtissent
l'état interne vérifiable qui la rendra auditable. Rester patient et incrémental :
rien de ce qui précède ne sera jeté, chaque couche est réutilisable telle quelle.

Pour mémo, l'échelle actuelle du déterminisme conversationnel : 35 intents
pattern-matching codés (MEMBER, REMEMBER, RECALL, ASSERT_*, DEDUCE, TRANCHER,
JOURNAL_CAUSAL, outils fichiers/web/agenda/mail…) routés de façon déterministe
dans `parse_guard` + `dispatch` — pas de LLM dans le chemin ; tout le reste
part au LLM. C'est voulu à ce stade : le routage explicite garantit des chemins
testables et audités ; l'élargissement se fera en ajoutant des intents
pattern-matching (Phase 6), pas en remplaçant le LLM.

## Phase 0 — Sémantique commune (½ session, avant tout code)
Décisions figées avant écrire :
- Fait = assertion universelle (pas de date de mort par défaut).
- Événement = observation datée, un point dans le temps.
- Règle = condition → conclusion, avec confiance ajustable.
- Prédiction = règle dont l'issue est encore indéterminée + due date.
- Source = {type: user|doc|web|mcp|capteur|inference, id, créabilité}.
- Écrit direct déterministe pour tout ce qui vient des capteurs (jamais le parsing LLM).

## Phase 1 — Faits datés (validité + provenance + confiance)
**Base :** facts + relations (instance/subset/pair) dans Postgres.
- schema.sql : colonnes `valid_from`, `valid_until`, `source`, `confiance`
  (déjà datés `created_at` ? vérifier ; conserve compat colonnes existantes).
- Couche mémoire : les lectures filtrent par la fenêtre « maintenant » ;
  `GET /memory/facts?include_expired=1` pour l'historique.
- Extraction de dates : "hier", "ce matin", "le 12 mars" → parse_guard
  (déterministe) + ISO normalisé pour le LLM ; par défaut valid_from=now.
- Refacto des tools (dette 3) JUSTE APRÈS : le nouveau format déclaré une fois.
**Critère fin :** « note que dauphin mange poisson hier » crée un fait daté,
visible avec sa source ; un fait daté passé n'apparaît plus par défaut.

## Phase 2 — Conflits et révision de croyances — FAIT (21/11/2026)
Implémenté :
- Migration 0002 + schema.sql : table `sources` (source, confiance 0-1,
  dernière vue) et colonne `facts.conflit`.
- `memory/conflicts.py` : signature déterministe (sujet, verbe, objet,
  polarité) via lexique fermé + copule ; conflit si polarité opposée sur le
  même triplet ou même copule avec objet différent ; `detect_and_mark` à
  l'écriture (les deux coexistent), `filter_winners` à la lecture (recall),
  `resolve_fact` pour trancher (perdant rétracté valid_until=now, confiance
  de sa source −0.05 bornée [0,1]).
- API : GET /memory/facts?conflit=true ; POST /memory/facts/resolve.
- UI : badge « conflit » + bouton « Trancher » sur FactRow (FactRowView).
- Tests : tests/test_conflits.py (18) ; suite complète 207 passed.
- Tranchage conversationnel (22/11) : « garde X » / « c'est vrai, X » /
  « c'est faux, X » / « je corrige : X » → intent TRANCHER → tool
  `resolve_conflict` (100 % déterministe : repérage par mots communs, puis
  `resolve_fact`). Le badge/bouton de l'onglet Mémoire reste disponible.
**Critère fin :** vérifié en live — « les dauphins sont des mammifères »
après « les dauphins sont des poissons » met les deux en conflit, l'inférence
(recall) ne lit que le gagnant, le trancher rétracte le perdant et abaisse
la confiance de sa source ; l'historique reste consultable.

## Phase 2 bis — Auto-alimentation du graphe avec validation humaine — FAIT (21/11/2026)
- Migration 0003 + schema.sql : table `relation_candidates`
  (kind subset|instance|pair, gauche, rel, droite, statut, fact_id, source).
- `memory/relations_candidates.py` : extraction déterministe des faits
  positifs via la signature de Phase 2 (« les X sont Y » → subset,
  « le X est un Y » → instance, « X mange Y » → pair) ; proposition en file
  pending (doublons dédoublonnés) ; `decide_candidate` : accept → écrit via
  le store existant (add_subset/add_instance/add_pair), reject → archivé.
- API : GET /memory/candidates?statut, POST /memory/candidates/{id}/accept|reject.
- UI : section « À valider » au-dessus du graphe de relations (badge nb en
  attente, boutons Accepter/Rejeter).
- Vérifié en live : « les zebras sont des equides » → candidate pending →
  accept → subset zebra ⊆ equide écrit dans le graphe. (Faits de test supprimés.)
- Règle respectée : les négations ne génèrent pas de candidats (elles passent
  par assert_negative) ; aucune écriture graphe hors validation.
- Précision (22/11) : au chat, une copule énoncée (« les X sont des Y »,
  « le X est un Y ») passe par la MÉMOIRE (conflit + candidates) — jamais par
  une écriture graphe directe. Les tools assert_* restent les écrits
  déterministes réservés à l'API, aux chaînes et au fill_relations.

## Phase 3 — Perception (boucle capteurs) — FAIT (21/11/2026)
Implémenté :
- Migration 0004 + schema.sql : tables `perception_jobs` (unique par
  (user, capteur), intervalle_s ≥ 10, seuils JSONB, dernier_run) et
  `mesures` (métrique, valeur, unité, flag anomalie, TTL 7 j via
  PERCEPTION_TTL_JOURS) ; purge applicative à chaque relevé.
- `perception/engine.py` : `anomalies_de` (pur, seuils par défaut
  ram 90 / disk 95 / swap 90 / cpu 95), `enregistrer_mesures`,
  `anomalie_nouvelle` (bord montant évalué AVANT l'insertion du tour —
  anti-spam), `collect_machine` (mesure → journal → fait
  « anomalie machine : {métrique} = {valeur} (seuil S) » via
  `create_memory`, source `capteur:machine`, tags [perception, machine]),
  `upsert_job` / `delete_job` / `job_est_du` / `tick` / `journal`.
- `perception/scheduler.py` : boucle asyncio (tick 20 s, to_thread),
  démarre/arrête dans le lifespan de main.py.
- API : GET /perception (journal), POST /perception (upsert job),
  POST /perception/run (tick manuel), DELETE /perception/{job_id}.
- UI web : section « perception » du panneau Système distant — jobs
  (intervalle, dernier relevé, suppression), formulaire machine
  (intervalle + seuils ram/cpu), bouton « relever maintenant », 10
  dernières mesures avec anomalies en surbrillance (proxy Vite /perception).
- App mobile : migration Expo Router (tabs Chat / Système, `src/app/`,
  plugin expo-router + typedRoutes, entry `expo-router/entry`) ;
  onglet Chat repris de l'ancien App.tsx ; onglet Système = jauges
  machine + journal perception, formulaires et relevé manuel ;
  API client (`lib/client.ts`) : getSystem, /perception journal/run/upsert/delete.
  tsc --noEmit et expo lint verts. npx expo start --clear conseillé au
  premier lancement. Note : npm exige --legacy-peer-deps (react-dom 19.3.1
  veut react ^19.3.1, projet sur 19.3.0).
- Tests : tests/test_perception.py (9) ; suite complète 228 passed.
- Vérifié en live : job machine seuil cpu 5 % → run → anomalie détectée +
  fait capteur écrit et visible en mémoire ; tour suivant sans fait (bord
  montant) ; nettoyage des données de test ensuite.
- parse_guard (dette 1) : satisfaite par construction — les mesures
  capteur n'empruntent jamais le parsing LLM (écriture directe
  déterministe via create_memory).
**Critère fin :** vérifié (voir ci-dessus) ; la boucle automatique tourne
(schedule machine toutes les 5 min, défaut API si aucun job configuré).

## Phase 4 — Causalité (règles agenda, prédictions, vérification) — FAIT (22/11/2026)
**Base :** assert_rule, assert_tool_trigger (existant), phase 1 + 3.
Implémenté :
- Migration 0005 + schema.sql : tables `causal_rules` (déclencheur perceptif
  métrique/op/seuil/periodes, action evenement|tool|predire, confiance 0-1,
  anti_spam_s, dernier_declenchement), `predictions` (contenu, échéance,
  verification JSONB, verdict NULL → correcte|fausse|indeterminee),
  `action_queue` (pending|executed|rejected|erreur) et `tool_approvals`
  (auto-approval opt-in par tool, PK (user, tool)).
- `causality/clock.py` : Horloge injectable (HorlogeReelle, HorlogeFigée
  avançable pour les tests sans sleep).
- `causality/engine.py` : upsert_regle (validation déterministe des args via
  TOOL_SPECS), list/supprimer, `declenchee` (logique pure : métrique op seuil
  sur le relevé courant + N dernières mesures toutes en anomalie), evaluer
  (règles satisfaites → action ; prédictions échues → verdict ; anti-spam
  anti_spam_s), `_appliquer` (evenement → fait mémoire source
  « inference:regle » ; tool auto-safe → exécution immédiate, sinon file ;
  predire → prédiction avec échéance now + delai_s), verdicts → confiance
  +0,05 / −0,15 borné [0,1] (indéterminée : pas de changement),
  decider_action (confirm → exécution ; reject), approvals, journal.
- Hook : `perception/engine.tick()` évalue l'agenda causal après chaque
  collecte (import paresseux, défensif : une panne du module n'arrête pas
  la perception). Le déclencheur « N périodes » lit les mesures flaguées
  anomalie (bord montant de Phase 3).
- assert_rule étendu : avec metrique + seuil + action (predire | evenement |
  tool_action) → règle causale ; sinon règle d'ensemble legacy inchangée.
  TOOL_SPECS mis à jour (opt : metrique, op, seuil, periodes, evenement,
  tool_action, predire, delai_min).
- API : GET /causality (journal : règles + prédictions + actions),
  GET /causality/actions (file pending), POST /causality (nouvelle règle),
  DELETE /causality/{id}, POST /causality/actions/{id}/confirm|reject,
  POST /causality/approvals (opt-in par tool).
- Front : section « actions à valider (règles causales) » du panneau Système
  distant — composant ActionQueue (poll 5 s, confirmer/rejeter) ;
  proxy Vite /causality.
- Tests : tests/test_causalite.py (28, FakeConn de séquence + HorlogeFigée,
  sans DB ni LLM) ; suite déterministe 150 passed. Le hook tick est testé
  (test_tick_branche_causalite).
- Vérifié en live (données de test nettoyées ensuite) :
  « ram_pct > 50 % → créer événement » : job capteur seuil ram 50 → tick →
  anomalie → fait « TEST E2E » écrit, source inference:regle, visible dans
  le journal causal. Prédiction « la RAM redescend sous 40 » émise à
  l'anomalie, jugée fausse à l'échéance (RAM restée à 88), confiance de la
  règle 0,5 → 0,35. Fix de dernier moment : l'échéance est bien
  now + delai_s (loupe initiale : prédiction née déjà échue).
**Critère fin :** vérifié en live (voir ci-dessus).

- Critère fin Phase 4 : vérifié en live ; parité mobile FAIT (22/11/2026) —
  onglet « Causalité » du drawer (app/src/app/causalite.tsx) : file d'actions
  « À valider » (typing + rejeter, poll 5 s, pull-to-refresh) + journal
  règles (confiance) et prédictions (verdict) ; client.ts : getCausalJournal,
  getPendingActions, decideAction ; composants ActionRow/RuleRow/PredictionRow
  (un dossier + .styles.ts chacun). tsc + expo lint verts.

## Phase 5 — Stockage graphe (Neo4j) — FAIT (22/11/2026), bascule en attente de décision
Implémenté :
- Neo4j 6.4.1 : container réparé (mot de passe ≥ 8 car. : `neo4j/sindia2026`,
  corrigé dans docker-compose.yml + README), driver `neo4j` ajouté aux
  requirements + .env (`RELATIONS_BACKEND=postgres|neo4j` par défaut postgres,
  NEO4J_URI/USER/PASSWORD).
- `graph/neo4j_store.py` : miroir complet de l'abstraction relations (add_*/get_*/
  list/delete), modèle `(:Symbole {user_id, nom})` + arêtes SUBSET/INSTANCE/
  PAIR{rel}, SetOp/Decl/Negatif/Trigger, règles = arêtes REGLE. Requêtes Cypher
  longues : `chemins_transitifs` (SUBSET|INSTANCE*), `chaines_causales`
  (REGLE*1..), `membres_derivees` (fermeture ∈ en Cypher), `nettoyer_user`.
- Branchement par env : chaque point d'entrée de persistance
  (relations_store, relations_ops, relations_graph, relations_manage) commence
  par `if vers_neo4j(): …neo4j_store…` sinon code Postgres inchangé. La couche
  déterministe (infer.py et al.) ne connaît jamais Neo4j — abstraction intacte.
- **Bench A/B** (`bench_relations.py [N]`) : même graphe écrit des deux côtés,
  comparaison fermeture ∈ + transitifs ≥ 3 hops (assert cohérence PG == Neo4j ;
  purge bench préalable pour éviter les résidus de runs tués). Résultats :
  - n=120 : écriture 1,41 s vs 0,70 s ; fermeture ∈ 0,08 s vs 0,09 s.
  - n=400 : écriture 4,36 s vs 2,18 s ; fermeture ∈ **2,81 s vs 0,11 s (~25×)** ;
    transitifs ≥ 3 hops 0,00 s (BFS couples) vs 0,66 s (Cypher chemins réels).
- Fix au passage : `core/infer_close.py` — `close_subsets`/`close_instances`
  re-scalaient toute la fermeture à chaque passe (O³ implicite : >60 s en
  non-terminaison apparente sur chaîne 121) ; réécrites en BFS par nœud,
  sémantique identique, 15 tests d'inférence verts.
- Tests : tests/test_graph_neo4j.py (7, intégration Neo4j live, skip si
  container absent : parité écriture/lecture, deletes, idempotence MERGE,
  chemins 3 hops, chaînes causales, fermeture Cypher == fermeture Python).
  Suite déterministe : 197 passed (hors fichiers dépendance externe :
  parse_smoke/google_tools/mcp/tts/read_page).
- Vérifié en live : A/B cohérent sur les trois tailles (n=30/120/400).
**En attente de décision :** bascule `RELATIONS_BACKEND=neo4j` par défaut non
faite — Postgres tient jusqu'à ~400 nœuds, Neo4j gagne nettement sur la
fermeture ∈ au-delà (~25× à n=400) et permet requêtes de chemins + chaînes
causales natives. À trancher avec Moïse (« nous aviserons après »).

## Phase 6 — Boucle exposée (langage + UI) — FAIT (23/11/2026)
- Chemin déterministe pré-LLM : FAIT (23/11/2026) — `fast_path` dans
  input/parse_guard.py, branché dans `parse()` : messages reconnus à 100 %
  par pattern (copules, questions déductives, note que, tranchage,
  pourquoi+parler, quantificateurs, calcul, déclencheurs) → (intent, payload)
  sans AUCUN appel LLM ; filtre muet → LLM comme avant. Regex partagées avec
  le garde post-LLM (aucune divergence possible). Mesuré : 0,01-0,64 ms côté
  parse ; /chat « pourquoi tu me parles de charge CPU ? » = 0,155 s bout-en-bout.
  +10 tests (tests/test_fast_path.py) — parité sémantique avec correct_intent.
- Narration horodatée du recall : FAIT (23/11/2026) — `recall_memory` narré en
  template sans LLM (`_recall_reply` dans input/narrate.py) : plage demandée
  (« ce matin », « hier », « depuis X », « aujourd'hui ») filtrée côté code,
  plage vide → « Rien ce matin. » (au lieu de répondre avec des faits hors
  plage), items horodatés (« il y a 10 min », « hier à 09h12 », « le 20/11 à »).
  « ce matin » = borne 12 h après midi, ouvert avant. +15 tests
  (tests/test_narrate_recall.py). Recalage live (23/11) : les hits RAG
  Qdrant ne portent aucun horodatage → backfill SQL (`_backfill_horodatage`)
  dans recall_memory, qui égrène aussi les fantômes Qdrant de faits rétractés
  (avant : « charge detectee » ×8 à « date inconnue » après tranchage) ;
  dispatch : questions à plage = recall flou (`_recall_broad`).
- Dettes de tranchage closes (23/11/2026) : (a) « je corrige : … » /
  « c'est faux, … » SANS conflit en attente → enregistre quand même l'énoncé
  nettoyé comme fait (narration « Enregistré : … » ; « garde X » et
  « annule/rétracte X » n'affirment rien, conservés en échec d'attente) ;
  (b) `resolve_fact` rejette désormais les candidates pending du perdant
  dans « À valider » (plus de candidate orpheline après tranchage).
- Outils question : « qu'as-tu observé depuis hier ? », « pourquoi X ? »
  (chaîne causal consultable faits → règles → perception). Le dispatch traite
  les questions à plage comme recall flou (`_recall_broad`, filtration par
  plage à la narration, pas par tokens de query). +2 tests.
- Panneau « Journal » front : FAIT (23/11/2026) — `CausalJournal` dans le
  panneau Système distant : règles (déclencheur → action, confiance %,
  suppression), prédictions (échéance, verdict coloré correcte/fausse/
  indéterminée), + FORMULAIRE de création de règle (métrique/op/seuil →
  événement, prédiction ± vérification déterministe, ou lancement d'outil) —
  plus besoin de curl. Poll 10 s, tsc OK, POST/DELETE /causality testés.
- Onglet « Éléments » dans la view Relations (23/11/2026) : liste des
  symboles du graphe (5 tables), recherche sans accents, clic → correction
  d'orthographe PAR PARTOUT (endpoint PATCH /memory/relations/symbol,
  `rename_symbol` — norm_symbol comme toute écriture, collision d'unicité =
  tout annulé, déterministe sans LLM) + liste des relations du symbole avec
  changement de type (subset ↔ instance ↔ pair, create-puis-delete pour ne
  rien perdre). +4 tests (tests/test_relations_rename.py), suite 255.
  Pairs par nom de relation (23/11/2026) : choisir un symbole qui est un NOM
  de relation liste chaque pair qui l'utilise (plus de « 0 relations » pour un
  ensemble au sens R ⊆ A × B). Formulaire « (a,b) ∈ R » avec R en SELECT des
  relations existantes seulement (decls + rel déjà écrits, miroir FR de
  norm_symbol) — plus de nom libre ; si aucune relation n'existe, message
  « déclare d'abord R ⊆ A × B ».
- Modélisation spatiale (23/11/2026) : FAIT — « lyon est en france » n'est NI
  un subset NI une instance : c'est une relation nommée (pair)
  `situé_dans(lyon, france)` ; la catégorisation (« lyon est une ville ») reste
  une instance. Extraction déterministe `spatial_pair` (input/parse_guard.py)
  partagée par les trois chemins : fast_path (pré-LLM), correct_intent
  (post-LLM) et `extract_candidates` (memory/relations_candidates.py — corrige
  la fausse candidate instance `lyon ⊆ "en france"`). Assertion → fait mémoire
  + candidate pair pending (À valider) ; question (« lyon est en france ? »)
  → DEDUCE_PAIR, réponse template sans LLM (« Oui — lyon se trouve dans
  france. » / « Je ne peux pas déduire de localisation de … »). « à » seul
  écarté (ambigu) ; négations et « où/qui … » écartés ; norm_symbol avale le
  « s » final → rel stockée « situe_dan ». +10 tests (tests/test_spatial_pair.py),
  suite 265. Live : candidate pending → accept → « Oui — lyon se trouve dans
  france. » (0,4 s, fast path), refus hors graphe pour lyon/allemagne.
## Feuille de route (proposée 23/11/2026 par Vibe, à valider par Moïse)

### Phase 7 — Candidates causales apprises des mesures (~1-2 sessions) — FAIT (23/11/2026)
Le world model apprend la dynamique : mêmes règles de Phase 2bis appliquées
à la causalité. TOUT en déterministe, le LLM hors du chemin.

Implémenté :
- Migration 0008 + schema.sql : table `causal_candidates` (paire
  antécédent/conséquent, seuils capteur, occurrences/occasions/taux,
  delai_moyen_s, fenetre_s, statut pending|accepted|rejected, rule_id,
  source `learn:mesures`).
- `causality/learn.py` : watcher déterministe sur `mesures` (Phase 3, déjà
  flaguées anomalie) — bords montants (passage normal → anomalie par
  métrique), appariement « premier bord de B dans (t, t + fenêtre] »,
  support = occasions confirmées, taux = confirmées/antécédents, délai
  moyen observé. Fenêtre d'analyse 12 h (CAUSAL_LEARN_HISTOIRE_H).
- Kill switches : CAUSAL_LEARN_ACTIVE (défaut on), MIN_SUPPORT (3),
  MIN_CONFIANCE (0.70), FENETRE_S (900), INTERVALLE_S anti-spam par
  intervalle (600 s, état de processus) ; anti-spam par signature : une
  paire (A, B) déjà en base — même rejetée ou acceptée — n'est JAMAIS
  re-proposée (barrage sur toute ligne existante du user).
- Accept → règle causale via `upsert_regle` (nouveau paramètre `confiance`,
  défaut DB inchangé) : action `predire` « B > seuil ~délai observé après
  anomalie de A », verification `metrique_sup` sur B, `delai_s` = délai
  observé, confiance initiale 0.30 — le cycle des verdicts de Phase 4
  l'affine ensuite (correcte +0,05 / fausse −0,15, borné). Reject →
  archivé, plus jamais reproposé.
- Hook : `perception.engine.tick()` lance le watcher après chaque collecte
  avec les seuils du job fusionnés aux défauts (import défensif, une panne
  du module n'arrête pas la perception).
- API : GET /causality/candidates?statut, POST …/{id}/accept|reject.
- UI : section « candidates causales apprises » en tête de CausalJournal
  (badge nb, appris x/y taux %, fenêtre, accepter/rejeter, poll 10 s
  partagé avec le journal). tsc + lint verts.
- Tests : tests/test_causalite_apprentissage.py (22) — bords, appariement,
  support/taux/délai, insertion + barrage, anti-spam intervalle, kill
  switch, défensibilité, grève (accept → règle 0.30 / échec → candidate
  collée / reject), hook et seuils fusionnés au tick. Suite complète :
  353 passed.
- Critère de fin vérifié en live (TestClient + vraie DB, capteur
  `phase7-bench`, données nettoyées ensuite) : 3 corrélations provoquées
  (cpu→ram, cpu→swap, ram→swap, taux 0.75-1.0) → candidates pending ;
  accept cpu→ram → règle active confiance 0,30 ; anomalie cpu →
  prédiction « ram > 50 dans ~90 s » ; verdict FAUSSE → confiance 0,15 ;
  rejet cpu→swap → plus jamais re-proposée (ni la paire acceptée).
- Observation réelle (23/11) : seuils du job machine remis à des valeurs
  crédibles (cpu 60 %, ram 80 % — l'ancien cpu 5 des tests Phase 4
  aurait produit des correlations parasites) ; on laisse le watcher
  apprendre sur le réel, à relire dans « candidates causales apprises »
  (CausalJournal) au fil des sessions.

### Phase 8 — Temps propre et événements (~1 session) — FAIT (23/11/2026)
Le squelette temporel qui manque pour des verdicts fiables et testables.

Implémenté :
- `core/horloge.py` — « temps propre » : `maintenant()` renvoie SINDIA_NOW
  (ISO, si présent dans l'env) sinon l'heure réelle. Branché (imports
  paresseux, défensifs) sur : extraction de dates FR (input/dates_fr.py),
  narration du recall (`_recall_reply(question, result, now=None)`),
  backfill RAG de recall_memory, check de plage du dispatch et HorlogeReelle
  causale. Plus AUCUN monkeypatch de datetime dans les tests temporels :
  SINDIA_NOW remplace tout.
- Migration 0009 + schema.sql : table `events` (observations ponctuelles
  datées : id, user_id, contenu, source, métrique/valeur/unite/seuil,
  rule_id, tags, created_at ; index user+temps et source) et
  `mesures_rollups` (agrégats horaires : nb, vmin, vmax, vmoy,
  nb_anomalies, UNIQUE (user, métrique, bucket)). Appliquée en live.
- `memory/events.py` : `create_event` (conn partageable pour transaction
  unique avec l'appelant, best-effort — jamais d'exception vers l'appelant)
  et `journal_events` (n derniers d'un user, mappage ISO).
- Écrits migrés vers events : anomalies capteur (perception, source
  `capteur:machine`, métrique/valeur/seuil/unite renseignées) et actions
  `evenement` des règles causales (source `inference:regle`, rule_id).
  Dédoublonnage causal : anti-spam par (contenu, source, rule_id) récent
  dans la fenêtre anti_spam_s de la règle → `deduplique: True` sans
  réécriture (events = journal immuable, plus de UPDATE facts).
- Cloisonnement conservé : événements capteur sous `user_id=sindia-system`
  (jamais dans le recall perso) ; événements de règles causales du user
  réintégrés au recall (`_evenements_rescents` dans recall_memory, fusion
  avec les faits, champ `evenement: True`).
- TTL : `purge_mesures` fait le rollup horaire (date_trunc('hour'), NOT
  EXISTS sur le bucket, ON CONFLICT DO NOTHING) AVANT le DELETE au-delà
  de PERCEPTION_TTL_JOURS (7 j) — `mesures` plafonnée, la trace
  statistique survit.
- Tests : tests/test_temps_evenements.py (12) — scénario « il y a 2 h »
  via SINDIA_NOW (zéro monkeypatch datetime), env invalide ignorée,
  HorlogeReelle, narration « à 10h00 » / plage « hier » vide dite,
  create_event (conn partagée pas de commit, propre commit, contenu vide
  rejeté), journal_events, ordre rollup→delete de la purge, habillage
  recall, cloisonnement capteur. Adaptés test_perception et test_causalite
  au module events ; fixture de test_narrate_recall passée à SINDIA_NOW.
  Suite complète : 365 passed.
- Vérifié en live : tick → 5 mesures + anomalie cpu 60,9 (bord montant
  event 93c0b2ce écrit, ram/disk déjà en anomalie → pas de spam) ;
  événements visibles en base sous sindia-system uniquement ; rollup sur
  vieilles mesures factices (capteur bench isolé, 8 jours) → agrégats
  horaires corrects (nb/vmin/vmax/vmoy/anomalies), DELETE après, données
  nettoyées, mesures réelles (5 250) intactes ;
- **Critère fin :** vérifié (scénario « il y a 2 h » sans monkeypatch ;
  `mesures` plafonnée par rollup+purge).

### Phase 9 — Sources externes auditées & Décision Neo4j — FAIT (24/11/2026)
- **Bascule Neo4j actée** : `RELATIONS_BACKEND=neo4j` configuré dans `.env`.
  Migration complète PG → Neo4j (`backend/graph/migrate_pg_to_neo4j.py`, 110/110 ok
  pour user moise, vérifié en live avec graphe identique).
  Renommage de symboles Neo4j (`rename_symbol` dans `backend/graph/neo4j_store.py`) :
  transactionnel via `session.execute_write`, détection de collision sur Symboles,
  SetOp, Decl et PAIR (all-or-nothing, miroir de la sémantique PG), compatible avec
  les clés PG de l'UI. 4 tests live Neo4j + fixtures FakeConn isolées.
- **Confiance de source** : `confiance_de_source(conn, source)` dans
  `memory/conflicts.py` (table `sources`, confiance par défaut 1.0).
  Tranchage d'un conflit (`resolve_fact`) abaisse la confiance de la source
  du fait perdant (−0.05, bornée [0, 1]).
- **Ingestion texte déterministe** : `backend/memory/external_sources.py`
  expose `ingest_text(user_id, texte, source, titre, tags, max_faits=200)`.
  Découpage en phrases déterministe (`split_sentences` sur . ! ? \n), déduplication
  stricte (faits vivants en DB + intra-batch, normalisation de ponctuation),
  héritage de la confiance de la source, écriture via `create_memory` alimentant
  les faits sourcés, la détection de conflit, la file `relation_candidates`
  (statut `pending`) et l'index RAG.
- **Rétroportage de fill_relations** : `backend/tools/fill_relations.py` `_persist`
  n'écrit plus directement dans le graphe mais insère des candidates en statut
  `pending` dans `relation_candidates` (source `web:...`, fact_id NULL ok).
  L'intégrité du graphe reste 100 % sous validation humaine.
- **API & UI** :
  - `POST /memory/ingest` : ingestion directe de texte brut typé.
  - `POST /documents/{document_id}/ingest` : ingestion sur document stocké.
  - `POST /documents/upload` : paramètre `ingest: bool = True` (ingestion
    automatique des phrases et candidates pour tout doc textuel téléversé).
  - UI Web (`RelationsCandidates`) : affichage d'un badge de provenance
    sur chaque candidate dans la section « À valider » (`📄 doc:...`, `🌐 web:...`).
- **Tests** : `tests/test_sources_externes.py` (11 tests déterministes : découpage,
  confiance source, dégradation par tranchage, déduplication, plafond max_faits,
  rétroportage fill_relations, endpoints FastAPI). Suite déterministe : 244 passed.
- **Critère de fin :** vérifié — un document lu ajoute des faits sourcés et des
  candidates pending ; le tranchage dégrade la confiance de la source ; aucune
  relation n'entre dans le graphe actif sans validation humaine.

### Extension — Errance et exploration autonome de code (Niveau 1) — FAIT (24/11/2026)
- **Extracteur de code déterministe** : `backend/exploration/code_extractor.py` —
  analyseur syntaxique Python (AST natif, sans aucun LLM) extrayant l'arbre
  d'héritage de classes ($A \subseteq B$), les définitions de méthodes ($contient$),
  les dépendances d'imports ($importe$), et les docstrings découpées en faits.
  Extracteur regex syntaxique pour TypeScript/JavaScript (`extends`, `import`, JSDoc)
  et Markdown.
- **Moteur d'errance & état** : `backend/exploration/engine.py` — découverte
  automatique des fichiers éligibles (ignorant `.git`, `node_modules`, `.venv`),
  suivi d'état dans `backend/data/exploration_state.json`, insertion des faits
  sourcés (`source="code:chemin"`) et des candidates en file `pending`.
- **Scheduler de fond** : `backend/exploration/scheduler.py` — boucle asyncio
  intégrée au lifespan FastAPI (cadence réglable, par défaut 30 s).
- **API & UI** : endpoints `GET/POST /exploration` (status, start, stop, step, reset)
  et composant `ExplorationPanel` monté dans le panneau Système avec progression,
  compteurs et historique récent.
- **Tests** : `tests/test_code_exploration.py` (7 tests, tous verts).

### Phase 10 — Consolidation (« sommeil ») — FAIT (24/11/2026)
- Module `memory/consolidation.py` + scheduler `consolidation_scheduler.py`
  (lifespan FastAPI, actif seulement si flag `active` dans
  `data/consolidation_state.json`).
- Migration 0011 : table `consolidation_proposals` (kinds `dedup_retract`,
  `symbol_merge`, statut pending/accepted/rejected) — HITL strict.
- Un tour (`step`) : (1) doublons exacts de faits → propositions dédup ;
  (2) symboles graphe non canoniques vs `norm_symbol` → propositions merge ;
  (3) relations vues ≥ `CONSOLIDATION_MIN_SUPPORT` fois →
  `relation_candidates` source `consolidation:generalize:N` ;
  (4) règles causales actives sans verdict depuis `CONSOLIDATION_ERODE_DAYS`
  → érosion `confiance` (−delta), soft-désactivation sous floor (pas de DELETE).
- API : `GET/POST /memory/consolidation` (status, start, stop, step) +
  proposals accept/reject. UI : `ConsolidationPanel` dans le panneau Système.
- Tests : `tests/test_consolidation.py` (clés dédup, supports, HITL, start/stop).
- **Critère fin :** la boucle propose / érode sans gonfler la base ; seules
  les acceptations humaines rétractent des faits ou fusionnent des symboles.

### Priorité 0 — Voix JARVIS / FRIDAY — FAIT (24/11/2026)
- Kokoro local : profils `friday` (défaut, `ff_siwis` FR) et `jarvis`
  (`bm_george` EN, EQ plus sombre, tempo 0.98).
- `lang_code` déduit du préfixe de voix (`ff_` → `f`) ; nettoyage des fences
  markdown avant synthèse.
- `.env` / `.env.example` : `TTS_PROFILE=friday` ; banque d'écoute
  `python -m voice.bank_samples`.
- Multi-agent : hors scope volontaire sur machine locale.

### Phase 11 — Boucle prédiction + capteurs logiciels — FAIT (24/11/2026)
- Capteurs logiciels (`perception/sensors.py`) : `horloge`, `sindia`,
  `session`, `reseau`, `meteo` (kill-switch `METEO_SENSOR_ENABLED`).
- Bootstrap : `POST /perception/sensors/bootstrap` enregistre les jobs.
- Règles `predire` : seuil `PREDICTION_MIN_CONFIANCE` (défaut 0.30).
- Journal causal : `stats_regles` (taux de réussite) + UI CausalJournal.
- **Critère fin :** ≥ 3 familles de capteurs ; prédictions jugées ajustent
  la confiance ; UI expose les taux par règle.

### Phase 12 — Simulateur d'état (« que se passe-t-il si… ») — FAIT (24/11/2026)
- Module `world/simulate.py` : parse hypothèse FR (`et si le cpu dépasse 90`),
  charge mesures + règles en lecture seule, dry-run via `declenchee`, timeline
  + confiance agrégée, `persisted=False` toujours.
- Intent `SIMULATE` (fast_path + correct_intent + dispatch) → tool
  `world_simulate` ; API `POST /world/simulate` ; proxy Vite `/world`.
- Seuil `PREDICTION_MIN_CONFIANCE` respecté en simulation ; indices graphe
  optionnels.
- Tests : `tests/test_world_simulate.py`.
- **Critère fin :** « et si le CPU dépasse 90 % » → timeline sans polluer `facts`.

### Phase 13 — HITL progressif (confiance → auto-accept) — FAIT (24/11/2026)
- Migration 0012 : `relation_candidates.support` + `auto_accepted` ;
  `causal_candidates.auto_accepted`.
- `memory/auto_accept.py` : seuils env (`HITL_AUTO_ACCEPT`,
  `HITL_AUTO_MIN_SUPPORT=3`, `HITL_AUTO_MIN_SOURCE=0.85`,
  `HITL_AUTO_CAUSAL_MIN_OCC=5`, `HITL_AUTO_CAUSAL_MIN_TAUX=0.85`).
- Propose relations : ON CONFLICT pending → incrément `support` ;
  `consolidation:generalize:N` initialise le support à N.
- Hooks : `create_memory` + `causality.learn.observer` + balayage en fin
  de `consolidation.step` ; API `GET/POST /memory/auto-accept` (+ `/log`).
- UI : badge support `×N` sur « À valider ».
- Tests : `tests/test_auto_accept.py`.
- **Critère fin :** candidates redondantes (support/taux) entrent sans clic
  si source fiable et jamais rejetées ; kill switch off = 100 % manuel.

### Phase 14 — État unifié monde / machine / code — FAIT (24/11/2026)
- Module `world/state.py` : snapshot lecture seule (mesures système,
  faits annotés, snippets passed, exploration, graphe, règles causales).
- Provenances (`code` / `machine` / `web` / `user`…) +
  `context_lines_for_recall` injecté dans recall + chitchat.
- Narration recall structurée « Code : … · Machine : … · Mémoire : … ».
- API `GET /world/state` ; UI `WorldStatePanel` dans le panneau Système.
- Tests : `tests/test_world_state.py`.
- **Critère fin :** recall / état exposent clairement code et machine.

### Phase 15 — Contrefactuel et planification courte — FAIT (24/11/2026)
- Module `world/plan.py` + migration 0013 `world_plans` (HITL pending/
  accepted/rejected).
- Intent `PLANIFY` (« prépare un plan pour… ») ; scénarios machine / code /
  mixte ; 1–2 pas max ; simulation Phase 12 pour le volet machine.
- API `GET/POST /world/plans` + accept/reject ; UI `WorldPlansPanel`.
- Kill switch `WORLD_PLAN_ACTIVE` ; tests `tests/test_world_plan.py`.
- **Critère fin :** un but machine et un but code produisent un plan
  auditable, rien ne s'exécute sans acceptation.

### Avant tout cela
- COMMIT : tout ce lot (Phases 6 incluses, 265 tests, spatial, UI relations)
  est non commité — un seul commit propre sur demande de Moïse.
- Scénario 6 du protocole (boucle Phase 6 en UI, tête-à-tête avec le Journal).


- Normalisation canonique des symboles (22/11/2026) : toute écriture/lecture
  dans les tables relation_* passe par `norm_symbol` (core/relations_store.py)
  — sans accents (unicodedata NFD), en minuscules, avec pluriel naïf réduit
  (oiseaux→oiseau, equides→equide…). « équidé », « Equide » et « equide » sont
  le même symbole ; les questions déductives sont singularisées au même titre.
  Les textes libres (mémoire, conversations) gardent leurs accents : seuls les
  symboles du graphe sont canonisés. Migration 0006_normalisation.sql rejouable.
- Horodatage relations (22/11/2026) : `created_at` (migration 0007) sur les
  8 tables relation_* — trace l'acquisition, au niveau column DEFAULT donc
  zéro changement dans les stores. Les relations restent hors `facts` : la
  mémoire est la source des textes libres, le graphe est une source séparée
  déjà exposée au recall via `_graph_context` (source=graphe) — dupliquer
  créerait deux porteurs de vérité à concilier.
- Anti-pollution mémoire (22/11/2026) : un règle `evenement` ne duplique plus
  le fait tant qu'il reste actif — causality/engine rafraîchit `updated_at`
  (`deduplique: true`) au lieu de réécrire ; mêmes contenus rétractés en base.
- Cloisonnement faits capteur (22/11/2026) : les faits « anomalie machine »
  sont écrits sous `user_id=sindia-system` (env PERCEPTION_SYSTEM_USER_ID) —
  jamais dans la mémoire de l'utilisateur ; le recall personnel ne voit plus
  les anomalies (elles restent dans le journal `mesures` + onglet Système).
- parse_guard (dette 1) : FAIT (21/11/2026) — satisfaite par construction
  en Phase 3 (capteurs → écriture directe, zéro LLM) ; rappel : la dette 3
  (refacto tools) FAIT le 21/11/2026.
- Refacto tools (dette 3) : FAIT (21/11/2026) — `TOOL_SPECS` déclaratif dans
  core/sets.py (req/opt/int/bool/alias), `prepare_args` et `REQUEST_TYPES`
  dérivés ; route_task vérifie les alias. 189 tests verts.
- Phase 1 FAIT (21/11/2026) : valid_from/valid_until/source/confiance en DB
  (migration 0001), extraction dates FR (`input/dates_fr.py`, branchée dans
  parse_guard → REMEMBER), GET /memory/facts?include_expired.
- Hors scope v1 : apprentissage auto des poids (heuristique fixe d'abord),
  multimodal, multi-user réel (le user_id reste la clé de cloisonnement).
- Risques suivis : explosion des faits (TTL mesures, agrégation, index entité),
  parsing dates FR (parse_guard), actions auto dangereuses (confirmation), horloge (Clock injectable).
