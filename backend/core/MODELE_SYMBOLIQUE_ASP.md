# Couche ASP et suite du modèle du monde symbolique

S.I.N.D.I.A. sépare aujourd'hui trois choses : le LLM traduit le texte en
symboles, un cœur déterministe (`core/infer.py`, `infer_all`) calcule ce qui
en découle, et un humain valide avant toute écriture. À côté, `DigitalState`
(`world/digital_state.py`) est un état versionné du monde numérique
(mesures, mails, agenda), le simulateur (`world/simulate.py`) projette des
hypothèses sur ces mesures, et le planificateur (`world/plan.py`) choisit
un scénario par expressions régulières.

Cette note décrit la couche ASP, le monde commun qui projette le graphe et
`DigitalState`, et ce qui reste ouvert (temps, planificateur, matériel).

## Ce que fait la couche ASP

`INFER_BACKEND=python` (défaut) laisse `infer_all` inchangé. `clingo` (ou
`backend="clingo"`) compile le graphe en programme ASP et lit le modèle
stable. Les clés rendues sont les mêmes : `subsets`, `instances`, `pairs`,
`neg_instances`, `neg_subsets`, `inconsistencies`, `equivalences`.
Les déclarations de relations sont triées des deux côtés (`sorted`), pour
que le chaînage entre déclarations soit le même.

Le programme rejoue le pipeline Python en strates, pour ne pas « corriger »
en silence des choix déjà testés :

1. clôture transitive de ⊆, puis retrait des arêtes explicitement niées ;
2. propagation de ∈ le long de ⊆ ;
3. opérations ∪ ∩ ∖ ×, en plusieurs pas (la différence regarde l'instantané
   du pas précédent et n'enlève jamais un élément déjà ajouté) ;
4. règles si-alors, dont l'exception est jugée sur la base *avant* les
   règles ;
5. paires et déclarations `R ⊆ A × B` ;
6. filtre final : un ∈ nié ou un couple qui coïncide avec un ⊆ nié sort de
   l'ensemble dérivé.

Les exceptions (« les oiseaux volent, pas les pingouins », ou `∉` qui bloque
une conclusion jamais affirmée) sont de la négation par défaut : la règle
ne produit pas l'atome. Ce n'est pas une contradiction.

Les bornes (`OPS_STEPS`, `RULE_STEPS` dans `core/asp_backend.py`) suivent le
plafond déjà présent dans `apply_rules` (25). Une chaîne plus profonde que
ces pas peut diverger du point fixe Python. Les fixtures de parité
(`tests/test_asp_parity.py`) couvrent inclusions, opérations, produit,
relations, règles, exceptions et contradictions.

### Règles à variables

Le moteur Python n'a que des règles ground : `x ∈ A ⇒ x ∈ B`, sauf exception.
Le backend clingo accepte en plus des clauses ASP, sur trois prédicats :

| Prédicat | Lecture |
|----------|---------|
| `in(X, S)` | X ∈ S, *avant* le filtre des négations |
| `subset(A, B)` | A ⊆ B après clôture, arêtes niées retirées |
| `link(R, A, B)` | (A, B) ∈ R |

Exemple, transitivité d'une relation :

```
link("parent",X,Z) :- link("parent",X,Y), link("parent",Y,Z).
```

`#script`, `#include` et les fonctions externes `@` sont refusés. Sur le
backend Python, ces clauses ne s'appliquent pas : le résultat porte une
incohérence `asp_required` au lieu de les ignorer sans rien dire.

### Contraintes d'intégrité

Une contrainte `:- … .` est réécrite en `violated(c) :- … .`. Le programme
reste satisfiable, et `inconsistencies` reçoit `{"kind": "integrity", …}`.
On signale le conflit, on ne jette pas le modèle : c'est le même geste que
le tranchage des faits en mémoire (les deux croyances coexistent, un humain
décide).

### Écritures, contradictions, équivalences

Décision retenue : à l'écriture (`assert_*`, et les `add_*` qu'ils appellent),
une contradiction **nouvelle** est refusée. Le dict renvoyé est explicite
(`ok: false`, `refused: true`, `error` en français, `contradictions`) pour
que le HITL l'affiche. Rien n'est persisté.

Est impossible : un atome à la fois affirmé ou dérivé et nié.

- `x ∈ S` et `x ∉ S`, y compris si `x ∈ S` arrive par inclusion
  (`x ∈ A` et `A ⊆ S`) ;
- `A ⊆ B` et `A ⊄ B`.

N'est pas impossible :

- une exception. « Les oiseaux volent, pas les pingouins » : la règle ne
  produit pas `pingouin ∈ vole`. L'écriture de la négation, ou de
  l'appartenance à `oiseau`, est acceptée ;
- un cycle ⊆. `A ⊆ B ⊆ A` reste accepté. Ce n'est plus une incohérence :
  `equivalences` porte `{"sets": ["a", "b"]}`, soit A ≡ B. Les deux noms
  restent des identifiants distincts (l'étoile du matin et Vénus). Après
  la clôture, `apply_name_equivalence` recopie les faits de l'un sur
  l'autre — appartenances, paires, négations — sans les fusionner. Une
  boucle `A ⊆ A` est la classe triviale `["a"]` et ne recopie rien. Les
  deux moteurs passent par cette étape dans `infer_all`.

Les contradictions déjà en base continuent d'apparaître dans
`inconsistencies` à la lecture (`membership_contradiction`,
`subset_contradiction`). L'écriture ne les aggrave pas si elle n'en crée
pas de nouvelle.

## Monde commun

`world/monde.py` ne remplace ni le graphe ni `DigitalState`. Il les
**projette** dans un même instantané d'atomes :

| Domaine | Source | Atomes |
|---------|--------|--------|
| `symbolic` | clôture `infer_all` | `in`, `subset`, `link`, `not_in`, `not_subset`, `equiv` |
| `digital` | slots de `DigitalState` | `slot(id) = valeur` (slot non observé omis) |
| `physical` | observations déjà normalisées | `entity`, `pose`, `contact`, `sensor` |

`assemble(graph=…, digital=…, physical=…)` ne lit ni la base ni un capteur.
`assemble_live(user_id)` est l'appel explicite qui charge le graphe et
`build_digital_state`. Les deux stockages restent la source de leurs
domaines ; le monde commun est une vue, recalculée.

### Point d'extension physique

Aucun matériel n'est branché. Une observation est un dict
`{pred, args, valeur}`. Les prédicats prévus sont `entity`, `pose`,
`contact`, `sensor` ; un autre prédicat est quand même projeté, pour ne pas
fermer le vocabulaire avant d'avoir le robot.

Un quatrième domaine (banc de test, jumeau, …) s'ajoute sans toucher au
cœur :

```python
register_domain("lab", projecteur)  # projecteur(source) -> list[Atom]
assemble(..., extra={"lab": source})
```

`symbolic`, `digital` et `physical` sont réservés. Neo4j reste un stockage
du graphe, pas un second moteur.

## Préconditions numériques

Un atome de précondition peut porter `cmp` : `eq`, `ne`, `gt`, `ge`, `lt`,
`le`, ou `range` (bornes inclusives, `value` et `high`). Exemple : batterie
`> 20`. `Monde.holds` l'évalue en Python. `holds_number_clingo` pose le même
test dans un programme clingo (valeurs en millièmes). Les deux doivent
répondre pareil (`tests/test_compare.py`).

## Actions et file HITL

`Action` porte un nom, des préconditions et des effets (`add` / `delete`)
sur n'importe quel domaine. `imagine` reste pur : il ne persiste rien.

`submit_action` (`world/monde_hitl.py`) appelle `imagine`. Si c'est
possible, la proposition est `pending`. Sinon elle n'entre pas dans la file.

- `GET /world/monde/proposals` liste l'attente ;
- `POST /world/monde/proposals` imagine et enfile ;
- `POST /world/monde/proposals/{id}/accept` rejoue les effets symboliques
  par `add_instance` / `add_subset` / `add_pair` / `add_negative` (et les
  retraits correspondants). Le garde-fou de contradiction est rappelé sur
  le graphe courant : s'il refuse, la proposition reste `pending` et rien
  de nouveau n'est censé avoir été écrit (le pré-contrôle a lieu avant) ;
- `POST .../reject` archive sans écriture.

Le frontend interroge cette liste toutes les 4 secondes. S'il y a une
proposition, un dialogue modal bloque l'écran (`MondeProposalModal`) :
préconditions, effets, boutons Approuver et Refuser. On ne le ferme pas
en cliquant à côté.

Le planificateur (`propose_plan`) tente d'abord une `Action` via
`action_for_goal` et `submit_action`. Si le but ne se traduit pas, le
scénario regex est enregistré comme avant. Rien n'est appliqué sans
Approuver dans le popup.

CPU, RAM et batterie restent des lectures (`DigitalState`, sysmon). Elles
peuvent servir de contexte. Elles ne sont pas des effets : `reduire_cpu`,
`reduire_ram` et `verifier_batterie` ne sont plus des actions.

La file est la table `monde_proposals` (migration `0028`, colonnes
d'exécution `0029`, aussi dans `schema.sql`). Sans Postgres, elle reste en
mémoire. Avec Postgres, une proposition `pending` survit au redémarrage.

## Exécuteurs

`world/executors.py` est un registre (`preview` / `run` / `observe`,
`register_executor` pour la suite, y compris le domaine physique).
`run` n'est appelé qu'après Approuver. Le popup liste le geste exact.
Ensuite on relit l'état réel et on le compare aux atomes `add`. Le monde
retient l'observation. Le résultat (`success` / `partial` / `failed` /
`model_only`) s'affiche dans le popup.

Les effets sont des gestes dont SINDIA est la cause. Une métrique machine
n'en est pas un.

| Action | Geste réel | Observation | Sinon |
|--------|------------|-------------|--------|
| `ajouter_fait` / `corriger_fait` | `assert_instance`, `assert_subset` ou `assert_negative` (refus si contradiction) | le fait est dans le graphe ; une appartenance porte la source `hitl:owner` | — |
| `verifier_fait` | `web_search`, puis `assert_instance` avec `media_uri=web:<url>` | le fait est là avec cette source | sans URL : `model_only`, rien n'est écrit |
| `classer_mails` | `set_guess` sur les messages listés | `guess:` relu | liste vide : `model_only` |
| `archiver_mails` | `mail_archive` sur les ids listés | `INBOX` absent (`mail_state`) | pas d'envoi ; retour en boîte par `mail_modify` |
| `etiqueter_mails` | `mail_mark_utile` ou `mail_modify` | le nom du label est relu | le message reste en boîte |
| `creer_note` | fichier sous `data/notes` | chemin, sha256 et taille | hors de ce dossier : refus |
| `deplacer_fichier` | `shutil.move` entre deux chemins de `data/notes` | le fichier d'arrivée a le même empreinte | pas de suppression séparée ; destination déjà là : refus |
| `resumer_document` | extrait déterministe (taille + premières lignes), écrit à côté | empreinte du résumé | pas d'appel à un modèle |
| `creer_rappel` | `agenda_create` si Google est déjà configuré | l'événement est relu dans `agenda_list` | sinon `model_only` |
| `explorer_code` | `exploration.engine.start()` | `status().active` | `stop()` pour revenir en arrière |
| `lancer_tests` | `pytest` sur un fichier `test_*.py` du dépôt | le rapport `data/reports` contient `passed` et `failed` | pas d'autre commande |

## Ce qui reste

- Indexer les atomes par le temps (`holds(F, t)`, `occurs(A, t)`).
- Relier un vrai flux capteur au domaine `physical`.
- Le horizon ASP (16 pas d'opérations, 25 pas de règles) suffit aux jeux de
  tests. Un graphe plus profond devra peut-être un vrai point fixe.

## Questions ouvertes

- La recopie d'équivalence a lieu après la clôture. Faut-il relancer les
  règles sur les noms copiés, au-delà de la recopie des conclusions déjà
  obtenues ?
- `assemble_live` relit les deux stockages à chaque appel. Le monde
  reste-t-il une vue pure ?
- Un slot approuvé dans le popup met à jour le cache `DigitalState` seulement
  si le cache est déjà là. Faut-il une table durable pour ces décisions ?
- `action_for_goal` couvre faits, mails, notes, agenda, exploration et
  pytest. Faut-il y ajouter le reste des scénarios regex (rédiger un mail,
  prospection) ?
- Le déplacement retire le chemin source parce que c'est un renommage.
  Faut-il une action inverse déjà enfilée, plutôt que le chemin inverse
  décrit dans le popup ?
- `creer_rappel` ne sait pas retirer l'événement. Faut-il l'assumer tant
  que l'API Google du dépôt n'a pas de suppression ?
- `verifier_fait` attache la première URL renvoyée. Faut-il exiger plusieurs
  sources concordantes ?
- Le résumé de document est un extrait, pas une synthèse de modèle. Faut-il
  le laisser ainsi pour que l'empreinte reste déterministe ?
- `data/notes` est le seul dossier de rangement. Faut-il y ajouter le projet
  de code actif ?
