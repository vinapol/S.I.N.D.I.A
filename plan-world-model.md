# SINDIA — Plan d'intégration « world model » (v1, nov 2026)

Cible : noyau vérifiable — état symbolique + perception + langage + mains.
Ordre retenu : temps → sources/conflits → perception → causalité → stockage graphe.
Discuté et validé par Moïse le 21/11/2026. Exécution en cours.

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

## Phase 2 — Conflits et révision de croyances
- Table sources (id, type, confiance 0-1, dernière vue).
- À l'écriture : détection de contradiction (même entité/propriété opposé ou
  négation explicite existante) → les deux faits coexistent, flag conflit.
- Lecture : le « gagnant » = plus récent × confiance source ; l'inférence
  (deduce, infer) se limite au gagnant, le conflit reste consultable.
- UI Mémoire : badge conflit + « trancher » (choix manuel > auto).
- `POST /memory/facts/resolve` ; trancher ajuste la confiance de la source.
**Critère fin :** « les dauphins sont des poissons » après « poissons ≠ mammifères »
ne casse rien : conflit listé, l'inférence utilise le gagnant, on peut trancher.

## Phase 3 — Perception (boucle capteurs)
**Base :** /system, tools MCP, documents, web_read.
- Scheduler : tâche asyncio lancée dans le lifespan de main.py (pas de nouvelle
  dépendance) ; jobs configurables en table (intervalle, capteur, activé).
- Capteur v1 « machine » : toutes les N min → mesuré brut dans table ` Mesures`
  (TS), événement en mémoire UNIQUEMENT sur anomalie (seuils déclaratifs :
  ram>90 %, disque>95 %, etc.).
- Une erreur perendue/répétée → événement « anomalie X n répétée » → agenda.
- parse_guard devient obligatoire ici : tout message en provenance
  système = routage déterministe pré-LLM (latence 0, fiabilité 1).
- UI : panneau Système distant → journal « activité récente » ; API
  GET/POST/DELETE /perception (lister, configurer, déclencher manuellement).
**Critère fin :** sans question posée, SINDIA sait « que sait-il de sa machine
depuis une heure » et c'est écrit dans sa mémoire, daté, sans intervention.

## Phase 4 — Causalité (règles agenda, prédictions, vérification)
**Base :** assert_rule, assert_tool_trigger (existant), phase 1 + 3.
- assert_rule étendu : conditions temporelles (sur événement E, métrique P
  pendant N périodes, après date D).
- Table prédictions : (règle, contenu prédit, échéance, verdict NULL).
- À chaque perception : évaluation de l'agenda → déclenche action (tool) ou
  vérifie une prédiction échue → verdict, confiance règle ±≤ ±0,05/-0,15 borné.
- Sécurité : tools à effet sortant (mail_send, mcp_call…) → require_confirmation
  par défaut (UI : file d'actions à valider) ; auto-approval opt-in par tool.
- Horloge injectable (Clock) pour tester sans sleep réel.
**Critère fin :** une règle émise « si RAM > 90 % → créer événement » se
déclenche seule en cas d'anomalie, et une prédiction fausse fait baisser
la confiance de sa règle, visibles toutes deux dans le journal.

## Phase 5 — Stockage graphe (Neo4j) — après la boucle qui tourne
- relations_store vers Neo4j en gardant l'abstraction core/relations_* intacte
  (le déterminisme ne connaît jamais Neo4j, déjà posé comme contrainte).
- Transitivités longues (≥ 3 hops) et chaînes causales = requêtes Cypher ;
  infer.py redevient un cache.
- Benchmark A/B Postgres vs Neo4j sur la suite de dérives avant de basculer.

## Phase 6 — Boucle exposée (langage + UI)
- Narration : « j'ai observé…, j'avais prédit…, vérifié/contraires », traces.
- Outils question : « qu'as-tu observé depuis hier ? », « pourquoi X ? »
  (chaîne causal consultable faits → règles → perception).
- Panneau « Journal » front : perceptions, prédictions, verdicts, actions.

## Transverses et non-goals
- parse_guard (dette 1) : prendre à Phase 3 au plus tard.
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
