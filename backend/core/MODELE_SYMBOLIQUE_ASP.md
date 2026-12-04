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
  `equivalences` porte `{"sets": ["a", "b"]}`, soit A ≡ B. Une boucle
  `A ⊆ A` est l'équivalence triviale à un seul ensemble. La clôture est
  inchangée.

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

## Actions — version minimale

`Action` porte un nom, des préconditions et des effets (`add` / `delete`)
sur n'importe quel domaine. `imagine(monde, action)` :

- refuse si une précondition manque (`hitl: not_applicable`) ;
- refuse si les effets créeraient une contradiction (`refused: true`) ;
- sinon rend un successeur dont la partie symbolique est re-close par
  `infer_all` ;
- `written` est toujours faux. Rien n'est enfilé dans `world/ops.py`, rien
  n'est écrit en base. Le HITL est le statut `pending`.

Le planificateur regex (`world/plan.py`) et les opérateurs de slots
(`world/ops.py`) restent en place. Ils ne consultent pas encore ce modèle.

## Ce qui reste

- Indexer les atomes par le temps (`holds(F, t)`, `occurs(A, t)`) et le
  faire porter par clingo, pas seulement par un successeur en mémoire.
- Faire proposer au planificateur une `Action` au lieu d'un scénario regex,
  et n'écrire qu'après acceptation HITL (file du même genre que `world/ops`).
- Relier un vrai flux capteur au domaine `physical` (le projecteur est prêt,
  la source ne l'est pas).
- Le horizon ASP (16 pas d'opérations, 25 pas de règles) suffit aux jeux de
  tests. Un graphe plus profond devra peut-être un vrai point fixe, quitte
  à s'éloigner de l'accumulation actuelle de la différence.

## Questions ouvertes

- Une équivalence `A ≡ B` doit-elle être réécrite en un seul symbole, ou
  rester deux noms liés ?
- Les effets numériques (`cpu` passe de 90 à 95) ont une égalité exacte.
  Faut-il des préconditions par seuil (`cpu > 90`) dans la version suivante ?
- `assemble_live` relit les deux stockages à chaque appel. Faut-il un cache
  d'instantané, ou le monde reste-t-il une vue pure ?
