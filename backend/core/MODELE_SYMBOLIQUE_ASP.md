# Couche ASP et suite du modèle du monde symbolique

S.I.N.D.I.A. sépare aujourd'hui trois choses : le LLM traduit le texte en
symboles, un cœur déterministe (`core/infer.py`, `infer_all`) calcule ce qui
en découle, et un humain valide avant toute écriture. À côté, `DigitalState`
(`world/digital_state.py`) est un état versionné du monde numérique
(mesures, mails, agenda), le simulateur (`world/simulate.py`) projette des
hypothèses sur ces mesures, et le planificateur (`world/plan.py`) choisit
un scénario par expressions régulières.

Cette note décrit la couche ASP ajoutée maintenant, et les deux pas qui
restent ouverts : un modèle d'action, puis un seul monde pour le graphe et
`DigitalState`. Rien de ces deux pas n'est implémenté.

## Ce que fait la couche ASP

`INFER_BACKEND=python` (défaut) laisse `infer_all` inchangé. `clingo` (ou
`backend="clingo"`) compile le graphe en programme ASP et lit le modèle
stable. Les clés rendues sont les mêmes : `subsets`, `instances`, `pairs`,
`neg_instances`, `neg_subsets`, `inconsistencies`.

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

### Incohérences déjà détectées sans clingo

Deux comportements du moteur Python sont confirmés et maintenant visibles :

- un cycle ⊆ (`A ⊆ B ⊆ A`, ou `A ⊆ A`) était accepté, clôture réflexive
  comprise, sans erreur ;
- un atome à la fois dérivé et nié (`x ∈ S` et `x ∉ S`) était retiré de
  `instances` sans trace.

La clôture ne change pas : la négation explicite l'emporte dans les
ensembles dérivés, pour ne pas casser les exceptions. Le conflit est dans
`inconsistencies` (`subset_cycle`, `subset_contradiction`,
`membership_contradiction`) et remonte dans `derive_graph` /
`deduce_membership`. `derive_graph` et la déduction ne tranchent pas.

## Prochaine étape — modèle d'action

Aujourd'hui une « action » est soit un opérateur de slot sur `DigitalState`
(`world/ops.py` : set / delta / clamp, file HITL), soit un scénario choisi
par regex dans `world/plan.py` (organisation, mail, prospection, code). Le
simulateur applique une hypothèse sur une métrique et regarde quelles règles
causales partiraient. Aucun des trois ne dit : *cette action est possible
si tels atomes sont vrais, et elle ajoute / retire tels atomes*.

La forme visée, non codée ici :

- une action a un nom, des préconditions (littéraux `in` / `link` / slots) et
  des effets (ajout, retrait) ;
- le même programme ASP peut héberger `holds(F, T)` et `occurs(A, T)` —
  préconditions à `T`, effets à `T+1` — ou rester un solveur appelé à côté
  de `infer_all` tant que le backend Python est le défaut ;
- toute action qui écrit (mémoire, mail, graphe) reste `pending` jusqu'au
  HITL, comme les opérateurs de `world/ops.py` ;
- les scénarios regex deviennent des macros qui *proposent* une action, pas
  la définition de ce qui est possible.

On ne remplace pas `world/plan.py` dans cette étape : le jour où les actions
existent, le planificateur consulte leurs préconditions au lieu d'un tableau
de motifs.

## Prochaine étape — un seul monde

Le graphe symbolique (qui est un oiseau, qui est parent de qui) et
`DigitalState` (cpu, mails en attente, heure) ne se voient pas. Un même
symbole peut vivre dans Postgres, dans Neo4j, et n'apparaître dans `s_t`
que comme un compteur (`graph.pairs`, `memoire.faits_sample_n`).

Piste, là aussi sans code pour l'instant :

- traiter les slots comme des symboles datés (`cpu_pct ∈ mesure` à l'instant
  `t`, valeur portée par le slot, pas par une appartenance) ;
- une fonction de projection lit `DigitalState` et produit des faits ASP
  éphémères, sans les écrire dans le graphe ;
- l'inverse : une incohérence ou une appartenance dérivée peut *proposer*
  un slot ou un fait, toujours en file HITL ;
- Neo4j reste un stockage du graphe, pas un second moteur. La clôture reste
  `infer_all` / clingo, une seule sémantique.

Tant que cette projection n'existe pas, un what-if sur la RAM et une
déduction « Socrate ∈ mortel » sont deux mondes. Les réunir est le but du
modèle du monde symbolique ; la couche ASP est le langage commun prévu pour
les faits, les règles et, plus tard, les actions.

## Questions ouvertes

- Faut-il bloquer l'écriture d'un cycle ou d'une contradiction dès
  `assert_*`, ou seulement les montrer comme maintenant et laisser le
  tranchage humain ?
- Les déclarations de relations sont un `set` Python (ordre non stable).
  clingo les trie. Si plusieurs déclarations s'alimentent entre elles, les
  deux backends peuvent diverger. Faut-il fixer l'ordre aussi côté Python ?
- Le horizon déroulé (16 pas d'opérations, 25 pas de règles) suffit aux
  jeux de tests. Un graphe profond devra-t-il un vrai point fixe, quitte à
  s'éloigner de l'accumulation actuelle de la différence ?
- Les actions futures parlent-elles au graphe, aux slots, ou aux deux dès
  la première version ?
