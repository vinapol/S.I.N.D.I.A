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

Stockage MVP : Postgres (`relation_*`). Neo4j prévu plus tard.  
Code : `infer.py`, `infer_ops.py`, `infer_pairs.py`, `sets.py`.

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

Règle SINDIA : pour les constantes d’archi (`INTENTS`, `TOOLS`, `REQUIRED_ARGS`),
préférer **`frozenset`** (pas de mutation accidentelle).

Essayer :

```bash
cd sindia/backend
source ../.venv/bin/activate
PYTHONPATH=. python -c "
from determinism.sets import INTENTS, REQUIRED_ARGS, is_known_intent
print('REMEMBER ∈ I ?', is_known_intent('REMEMBER'))
print('required create_memory:', REQUIRED_ARGS['create_memory'])
print('⊆ check:', REQUIRED_ARGS['create_memory'] <= frozenset({'user_id','content','tags'}))
"
PYTHONPATH=. python -m determinism.infer   # Platon ∈ mortel
```

## Fichiers

| Fichier | Rôle |
|---------|------|
| `sets.py` | Ensembles \(I\), \(T\), `required`, mapping \(f\) |
| `route_task.py` | Routage intent → tool + check ⊆ |
| `infer.py` | Mini moteur ∈ / ⊆ (ex. Platon) |
