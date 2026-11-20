# Plus tard — couche décision pragmatique

Date : 2026-11-20

## Intention

SINDIA = IA **pragmatique** : décider sous contrainte, pas seulement chatter.

## Deux couches (complémentaires)

1. **Ensembles / relations** (déjà en cours)  
   Filtre le *légal / typé / cohérent* : ⊆ ∈ ∪ ∩ ∖ × et \(R \subseteq A \times B\).  
   → espace des coups autorisés.

2. **Stat / espérance** (à brancher plus tard)  
   Parmi les options valides, choisir via \(\mathbb{E}[U]\), Bayes, risque, seuils.  
   → choix du coup.

Sans (1) on optimise n’importe quoi. Sans (2) on sait que \(x \in A\) mais on n’agit pas.

## MVP stats (quand on y touche)

- Utilité claire + données minimales avant modèle lourd.
- Heuristique / espérance simple d’abord.
- Pattern : graphe filtre → score/\(\mathbb{E}\) range → seuil décide.

## Exemple cible

Parmi les leads ∈ `chaud ∩ B2B`, contacter celui qui max \(\mathbb{E}[\text{close}]\).
