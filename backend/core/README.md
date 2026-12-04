# Déterminisme SINDIA — théorie des ensembles

Cette couche **ne lit pas le texte libre**. Elle travaille sur des **symboles**
produits par l’Input (LLM / vision), avec des règles **purement déterministes**.

## Deux jobs distincts

| Job | Question | Exemple |
|-----|----------|---------|
| **Routage** | Quel tool appeler ? | `REMEMBER` → `create_memory` |
| **Inférence** | Quelle vérité découle des relations ? | Platon ∈ mortel (par ⊆) |

Le routage sert le MVP mémoire. L’inférence est le vrai différenciateur SINDIA.

## Pourquoi pas du matching textuel ?

« note ça », « tu te souviens », « c’était quoi » sont flous.  
Si le déterminisme parse le français, il se trompe.  
Le LLM extrait un symbole (`intent ∈ I`) ; le déterminisme applique \(f(I)\).

```
texte user → Input LLM → (intent, payload)
                              ↓
                    déterminisme (ensembles)
                              ↓
                         tâche / déduction
```

## Routage (ensembles + fonction)

Ensembles finis :

- \(I\) = intents `{REMEMBER, RECALL, CHITCHAT}`
- \(T\) = tools `{create_memory, recall_memory}`
- \(A\) = args `{user_id, content, tags, query}`

Fonction totale :

\[
f : I \rightarrow T \cup \{\varnothing\}
\]

Précondition (inclusion) :

\[
\mathrm{required}(t) \subseteq \mathrm{provided}(\mathrm{payload})
\]

Sinon : pas d’appel tool, erreur structurée (auditable).

## Inférence (ensembles)

Relation \(\subseteq\) = ordre partiel **transitif**.

Exemple :

\[
\mathrm{humain} \subseteq \mathrm{mortel},\quad
\mathrm{Platon} \in \mathrm{humain}
\;\Rightarrow\;
\mathrm{Platon} \in \mathrm{mortel}
\]

Règles de base :

1. si \(A \subseteq B\) et \(B \subseteq C\) alors \(A \subseteq C\)
2. si \(x \in A\) et \(A \subseteq B\) alors \(x \in B\)

Opérations nommées \(C = A~\mathrm{op}~B\) :

3. **union** \(C = A \cup B\) : \(x \in A \lor x \in B \Rightarrow x \in C\)
4. **intersection** \(C = A \cap B\) : \(x \in A \land x \in B \Rightarrow x \in C\)
5. **différence** \(C = A \setminus B\) : \(x \in A \land x \notin B \Rightarrow x \in C\) (monde clos sur les ∈ connus)
6. **produit** \(C = A \times B\) : \(a \in A \land b \in B \Rightarrow (a,b) \in C\)

Relations binaires :

7. déclaration \(R \subseteq A \times B\)
8. paire \((a,b) \in R\) ⇒ \(a \in A\), \(b \in B\), \((a,b) \in A \times B\)

Stockage : Postgres (`relation_*`) ou Neo4j (`RELATIONS_BACKEND=neo4j`).
Le moteur par défaut est Python (`infer_all`). `INFER_BACKEND=clingo` compile
le même graphe vers un programme ASP (clingo) : même clôture, plus des règles
à variables et des contraintes d'intégrité. Voir `MODELE_SYMBOLIQUE_ASP.md`.

Un atome à la fois ∈ et ∉ (y compris par inclusion) est une contradiction :
l'écriture `assert_*` la refuse, la lecture la laisse dans `inconsistencies`.
Un cycle ⊆ est une équivalence (`equivalences`, A ≡ B), pas une erreur.
La négation explicite reste prioritaire dans les ensembles dérivés, comme
une exception. Le graphe et `DigitalState` se projettent dans `world/monde.py`.

Code : `infer.py`, `infer_close.py`, `infer_ops.py`, `infer_pairs.py`,
`infer_rules.py`, `asp_backend.py`, `inconsistencies.py`, `sets.py`.

## Ensembles en Python (bases)

```python
# Création
A = {"a", "b", "c"}          # set mutable
B = frozenset({"b", "c"})    # immuable → constantes SINDIA / clés de dict

# ∈ appartenance
"a" in A                     # True

# ⊆ inclusion (opérateur <=)
frozenset({"b"}) <= A        # True  → {"b"} ⊆ A
REQUIRED <= PROVIDED         # check args avant d’appeler un tool

# Opérations
A | B    # union
A & B    # intersection
A - B    # différence
A ^ B    # différence symétrique

# Boucle / taille
len(A)
for x in A:
    ...
```

Règle SINDIA : pour les constantes d’archi (`INTENTS`, `TOOLS`),
préférer **`frozenset`** (pas de mutation accidentelle). Le contrat des
arguments est `TOOL_SPECS` (`req` / `opt`).

Essayer :

```bash
cd backend
PYTHONPATH=. python -c "
from core.sets import INTENTS, TOOL_SPECS
from core.infer import infer_all
print('REMEMBER' in INTENTS)
print(TOOL_SPECS['create_memory']['req'])
print(infer_all({('humain','mortel')}, {('platon','humain')})['instances'])
"
```

## Fichiers

| Fichier | Rôle |
|---------|------|
| `sets.py` | Ensembles \(I\), \(T\), `required`, mapping \(f\) |
| `route_task.py` | Routage intent → tool + check ⊆ |
| `infer.py` | Moteur ∈ / ⊆ / opérations / règles (`infer_all`) |
| `asp_backend.py` | Même clôture via clingo + règles à variables |
| `inconsistencies.py` | Contradictions ∈/∉, ⊆/⊄, et équivalences ⊆ |
| `write_guard.py` | Refus d'une écriture contradictoire |
| `MODELE_SYMBOLIQUE_ASP.md` | Note de conception : ASP, actions, monde unique |
