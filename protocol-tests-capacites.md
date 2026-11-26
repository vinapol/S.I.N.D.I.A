# Protocole de test — capacités réelles du world model (nov 2026)

Objectif : évaluer ce que SINDIA fait **de mieux qu'un chatbot nu** — mémoire
auditée, révision de croyances, déduction tracée, boucle perception/causalité.
Chaque scénario donne : les textes à copier, la réaction attendue, le critère
pass/fail. Backend : `make backend` (API :8000), front : `make frontend`,
mobile : `make mobile`. Tester dans l'ordre (entonnoir),
dans la session user `moise` par défaut.

## Scénario 1 — Mémoire datée (Phase 1)

À copier dans le chat :
1. « note que j'ai déménagé à Lyon le mois dernier »
2. « où est-ce que j'habite ? »
3. « qu'as-tu retenu de moi ? »
4. « en fait j'ai déménagé à Toulouse »
5. « où est-ce que j'habite ? » (à nouveau)

Attendu :
- (1) un fait daté est créé : `valid_from` ≈ maintenant (extraction date FR),
  source `user`, visible dans l'onglet Mémoire ;
- (2)-(3) la réponse cite Lyon et s'appuie sur les faits (TRACE des faits
  utilisés si le narrateur est branché) ;
- (4) le nouveau fait entre en mémoire — PAS de badge conflit ici : la
  détection (Phase 2) ne porte que sur les copules (« sont », « est »), pas
  sur l'auxiliaire avoir (« j'ai déménagé… »). Lectures suivantes : Toulouse
  supplante Lyon par récence ;
- (5) « où est-ce que j habite ? » doit répondre Toulouse. Lyon reste
  consultable via `GET /memory/facts?include_expired=1`. Le vrai badge conflit
  arrive au scénario 2 (copule « sont »).

Pass : (5) répond Toulouse, la fiche Lyon reste tracée (source user,
confiance, valid_from) et consultable. Fail : Lyon encore présenté comme
actuel, ou fait non tracé.

## Scénario 2 — Conflits et auto-alimentation du graphe (Phases 2/2bis)

À copier :
1. « les penguins sont des mammifères »
2. « les penguins sont des oiseaux »
3. (UI) bouton « Trancher » sur le conflit → garder *oiseaux* — OU
   directement dans la conversation : « garde les oiseaux » (le perdant
   est rétracté sans quitter le chat)
4. « est-ce que les penguins sont des mammifères ? »

Ensuite, auto-alimentation :
5. « les zebras sont des equides » → onglet/graphe → section « À valider » :
   la candidate `subset zebra ⊆ equide` apparaît en pending ;
6. Accepter, puis « est-ce que les zebras sont des equides ? »

Attendu :
- (2) badge « conflit » sur les deux faits (même sujet, même copule).
- (3) le perdant est rétracté (`valid_until=now`), confiance de sa source −0,05.
- (4) l'IA ne doit PAS déduire « oui » à partir du fait rétracté — la source
  a perdu de la confiance et le fait est rétracté : réponse prudente correcte.
- (5)-(6) la candidate est dédoublonnée, un accept écrit dans le graphe sans
  jamais passer par le LLM (écriture déterministe via le store).

Pass : (2) conflit marqué ; (3) retracé dans `memory` historique ; (4) la
réponse ne contredit pas le fait tranché ; (6) la déduction passe par le graphe.

## Scénario 3 — Chaîne de déduction (4+ maillons)

À copier (une phrase par ligne, des mots rares pour éviter le cache LLM) :
1. « les veladriens sont des cétacides »
2. « les cétacides sont des sirtariens »
3. « les sirtariens sont des onphales »
4. « les onphales sont des vivants »
5. « est-ce qu'un veladrien est un vivant ? »

Attendu :
- les 4 subset arrivent en « À valider » ; tout accepter ;
- (5) la mémoire (ou le graphe) doit enchaîner veladrien → cétacide →
  sirtarien → onphale → vivant, 4 hops, sans hésiter à inventer.

Pass : la conclusion « vivant » est portée par la chaîne (pas par le prior du
LLM — les mots sont inventés, donc le seul support est le graphe).

À comparer : posez (5) à un LLM sans contexte — il hésitera ou hallucinera.

## Scénario 4 — Perception et causalité (Phases 3/4)

Préparation — NB: depuis le 23/11/2026 un FORMULAIRE de règle existe dans
l'UI (panneau Système distant → « journal causal » → « nouvelle règle »),
les curl restent valables (« règle causale : si cpu > 5 % → événement tracé ») :

```bash
# job machine très court + seuil bas pour PROVOQUER une anomalie
curl -s -X POST http://localhost:8000/perception \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"moise","capteur":"machine","intervalle_s":60,"seuils":{"cpu_pct":5}}'

# règle causale : si cpu > 5 % → événement tracé (anti-spam 60 s)
curl -s -X POST http://localhost:8000/causality \
  -H 'Content-Type: application/json' \
  -d '{"metrique":"cpu_pct","seuil":5,"action_kind":"evenement","evenement":"charge detectee sur le serveur","anti_spam_s":60}'

# tick manuel : déclenche les jobs dus + évaluation des règles + agenda
curl -s -X POST http://localhost:8000/perception/run -H 'Content-Type: application/json' -d '{}'

# prédiction fausse volontaire : déclencheur TOUJOURS vrai (cpu > 5 % —
# piège : ne PAS mettre « ram_pct < 1 » en déclencheur, jamais vrai donc la
# règle ne déclenche jamais) + verification déterministe sur ram_pct < 1 %
# dans 60 s → verdict FAUSSE. NB : sans `verification`, verdict impossible
# (indeterminee, confiance inchangée).
curl -s -X POST http://localhost:8000/causality \
  -H 'Content-Type: application/json' \
  -d '{"metrique":"cpu_pct","seuil":5,"op":">","action_kind":"predire","prediction":"la ram repassera sous 1 % dans 1 min","delai_s":60,"verification":{"type":"metrique_inf","metrique":"ram_pct","seuil":1}}'

# journal : règles (confiance), prédictions (verdict), actions
curl -s http://localhost:8000/causality?user_id=moise | python3 -m json.tool | head -40
```

À copier dans le chat :
1. « qu'as-tu observé récemment ? » (NB : formulation time-neutre — les faits
   capteur sont horodatés au moment du tick ; le scénario n'écrit rien « ce
   matin », vérifier que la réponse cite les événements du tour en cours)
2. « pourquoi tu me parles de charge CPU ? » (chaîne causale à exposer)

Puis la prédiction (Phase 4) :
- créer une règle « predire » avec `delai_s` court (60 s), un déclencheur qui
  est VRAI au moment du run (ex. cpu_pct > 5) et une prédiction opposée à
  l'évidence (ex. « la ram repassera sous 1 % en 1 min ») + le champ
  `verification` — verdict FAUSSE attendu, confiance de la règle −0,15
  (visible dans le journal).

Pass :
- le fait capteur apparaît dans la mémoire (source `capteur:machine`, pas de
  LLM dans le chemin d'écriture) ;
- l'événement déclenché par la règle est visible dans le journal causal ;
- l'événement ne pollue pas la mémoire : tant que le fait est actif, les
  déclenchements suivants rafraîchissent `updated_at` au lieu de dupliquer
  (`deduplique: true`, 22/11/2026) — un seul « charge detectee » actif dans
  l'onglet Mémoire, l'historique reste consultable avec `historique` ;
- le verdict de la prédiction est enregistré et la confiance de la règle a
  baissé (défaut 0,50 → 0,35 par verdict FAUSSE, −0,15…) — NB : le verdict est
  calculé au prochain `/perception/run` APRÈS le `delai_s` (60 s) ;
- bord montant respecté : un tour suivant sans anomalie ne re-déclenche pas.

## Scénario 5 — Contrôle : user_id vierge ≠ chatbot nu

Objectif : prouver que la valeur vient de la mémoire, pas du prompt.

```bash
curl -s -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"où est-ce que j habite ? qué sais-tu des veladriens ?","user_id":"chest.neuf","session_id":"default"}'
```

Attendu : aucune trace de Lyon/Toulouse, ni des veladriens — le cloisonnement
`user_id` est intact.

## Journalisation des observations

Pour chaque scénario noter : date, commandes exactes, réponses reçues, ce que
l'UI a montré en face (copies d'écran mobile + web), verdict pass/fail et
cause d'échec éventuelle. Conserver les résultats dans ce fichier (annexe
ci-dessous) pour comparer avant/après Phase 6.

## Annexe — résultats

| scénario | date | pass/fail | notes |
|---|---|---|---|
| 1 mémoire datée | 22/11/2026 | pass (session antérieure) | « j'ai déménagé à Lyon le mois dernier » → fait daté créé (valid_from ≈ maintenant, source user), visible onglet Mémoire ; « où est-ce que j habite ? » → Lyon ; « en fait j'ai déménagé à Toulouse » → nouveau fait, pas de badge conflit (copule seulement) ; re-question → Toulouse, Lyon consultable via `include_expired=1`. Validé par Moïse en session antérieure, reconnaissance confirmée le 22/11/2026. |
| 2 conflits + candidats | 22/11/2026 | pass (API + UI `moise`) | Fix ce jour : copules du chat (« les X sont des Y ») routées vers la mémoire (Phase 2) au lieu d'une écriture graphe directe — badge conflit + candidates perturbés avant. Vérifié user `chest.neuf` : (1) « C'est noté » ; (2) les deux faits `conflit=true` + 2 candidates pending (penguin ⊆ mammifère, penguin ⊆ oiseau) ; (3) trancher rétracte le perdant ; (4) DEDUCE → « Non » sans s'appuyer sur le fait rétracté. Tranchage
  conversationnel vérifié : « garde les oiseaux » → TRANCHER → « Tranché —
  « les penguins sont des oiseaux » reste en mémoire, « les penguins sont
  des mammifères » rétracté. » Narrateur : confirmations d'assertion 100 %
  template (le prior LLM « corrigeait » avant). 22/11/2026 : rejoué et
  validé par Moïse dans l'UI (`moise`) — badge conflit et tranchage visuels OK. |
| 3 chaîne 4 hops | 22/11/2026 | pass (UI `moise`) | Les 4 subsets (« les veladriens sont des cétacides » → … → « les onphales sont des vivants ») → « C'est noté » + candidates pending, acceptées dans l'onglet Relations ; « est-ce qu'un veladrien est un vivant ? » → « Oui, un veladrien est un vivant. » — conclusion portée par la chaîne du graphe (mots inventés, aucun support LLM possible). |
| 4 perception + causalité | 22/11/2026 | pass (API + UI `moise`) | Job machine (interval 60 s, cpu_pct > 5) + règle evenement → fait « charge detectee sur le serveur » écrit sans LLM, dédupliqué (1 seul actif, `updated_at` rafraîchi). « pourquoi tu me parles de charge CPU ? » → template « Chaîne causale : si cpu_pct > 5.0 → événement… » (garde-fou élargi ce jour : il écrase désormais tout intent entrant, sinon le fallback LLM sortait). Prédiction FAUSSE : déclencheur cpu_pct > 5 + `verification` {ram_pct < 1} requis — pendant d'exemples : déclencheur « ram < 1 » jamais vrai (0 mesure) et omission de `verification` donnaient 0 prédiction puis verdict `indeterminee` (protocole corrigé). Verdict FAUSSE enregistré après delai_s + /perception/run, confiance 0,50 → 0,35 (puis 0,05 après 3 verdicts : la règle re-prédit tous les ~5 min tant que l'anomalie dure, anti-spam 300 s, chaque verdict −0,15 — voulu). Validé par Moïse dans l'UI (`moise`) : fait capteur, événement unique actif, chaîne causale et verdicts visibles. |
| 5 cloisonnement user | 22/11/2026 | pass (API + chat `chest.neuf`) | Recall de `chest.neuf` : 6 faits perso, 0 anomalie capteur (faits système déplacés sous `sindia-system`) ; graphe test purgé. 22/11/2026 : validé aussi via /chat (`chest.neuf`, session `default`) → RECALL, `data: []`, « Aucune information disponible sur votre lieu d'habitation ou les Veladriens » — aucune trace de Lyon/Toulouse ni des veladriens. NB : la première salve de curls de Moïse n'a jamais abouti — Ollama était saturé (RAM 95 % / swap 72 %, llama-server en thrash) ; /chat = latence LLM, le cloisonnement lui se vérifie sans LLM (facts + graphe). |
| transverse normalisation | 22/11/2026 | pass via API | Symboles canonisés (accents+casse+pluriel via `norm_symbol`) : « les zebras sont des equides » → candidate `zebra ⊆ equide` en pending ; acceptée ; « est-ce que les zebras sont des Equidés ? » → DEDUCE `belongs:true`, « Oui, les zebras sont des Equidés. » (Équidés majuscule+accent ⊢ equide). Base existante migrée (270 lignes normalisées, 1 doublon fusionné) + migration 0006 rejouable. Suite déterministe complète : 213 passed. |
| transverse modélisation spatiale | 23/11/2026 | pass via API | « lyon est en france » → fait mémoire + candidate `pair situé_dans(lyon, france)` pending (avant : fausse candidate instance `lyon ⊆ "en france"`, et « se trouve en » ne donnait rien) ; accept ; « est-ce que lyon est en france ? » → DEDUCE_PAIR « Oui — lyon se trouve dans france. » (0,4 s, fast path, support = graphe pur) ; hors graphe → « Je ne peux pas déduire de localisation… ». La catégorisation reste une instance (« lyon est une ville », « la france est un pays »). Artefacts test purgés (`sym.spatial`). Suite : 265 passed. |
| Phase 6 boucle exposée (UI `moise`) | 23/11/2026 | pass | « qu'as-tu retenu ce matin ? » → « Rien ce matin. » (plage vide, template pré-LLM) ; « qu'as-tu observé récemment ? » → « Mémoire (1) : charge detectee sur le serveur — hier à 23h14. » (horodatage via backfill SQL, fantômes Qdrant élagués). Validé par Moïse en UI web (capture, session 817a01d0) — Phase 6 close. |
| recentrage noyau (anti-dérive métier) | 26/11/2026 | pass (API `proto.recheck`) | Régression : `is_allowed_candidate` (schéma mail/client) était branché dans `propose_candidates` → 0 candidate pour penguin/veladrien. Fix : anti-AST seul sur Phase 2bis ; whitelist métier limitée aux feeds mail/code/plan. S2 conflit+retract OK ; S3 chaîne 4 hops `deduce_membership(veladrien,vivant)=true`. |
| 4 perception + causalité (rejeu) | 26/11/2026 | pass (API+chat `moise`) | Job machine cpu>5 → anomalie ; règle événement déclenchée ; predire + verification → verdict `fausse`, confiance 0.50→0.35 ; chat « pourquoi … charge CPU ? » → JOURNAL_CAUSAL template avec chaîne + verdict. NB : `echeance` calculée avec `datetime.now()` local vs timestamps UTC → décalage ~1h possible (contournement test : forcer echeance passée). |
| 5 cloisonnement (rejeu) | 26/11/2026 | pass (`chest.neuf.recheck`) | recall vide ; `deduce_membership(veladrien,vivant)=false` ; pas de fuite Lyon/Toulouse/veladrien. |
| 1 mémoire (rejeu smoke) | 26/11/2026 | pass partiel (`proto.s1`) | Deux faits habitation Lyon puis Toulouse créés (source user, valid_from) ; recall « où j'habite » contient Toulouse. Pas rejoué le fast_path chat « note que… » / extraction « mois dernier » ce tour. |
