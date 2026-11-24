# SINDIA — Exploration autonome de code : état & feuille de route
*Rédigé le 24/11/2026 à 01:17*

---

## Niveau 1 — Errance cartographique (FAIT, 24/11/2026)

### Ce qui est en place

**Extracteur structurel déterministe** (`backend/exploration/code_extractor.py`) :
- **Python** via l'AST standard (zéro LLM, zéro hallucination) :
  - Héritage de classes → relation `subset` (ex. `Mammifere ⊆ Animal`)
  - Méthodes & fonctions → paire `définit_méthode` / `définit_fonction`
  - Imports → paire `importe`
  - Docstrings → phrases découpées par `split_sentences` → faits sourcés
- **TypeScript / JavaScript** via regex syntaxiques :
  - `extends` → relation `subset`
  - `import ... from` → paire `importe`
  - Commentaires JSDoc → faits documentaires
- **Markdown / docs** : phrases déclaratives → faits sourcés

**Moteur d'errance** (`backend/exploration/engine.py`) :
- Découverte automatique des fichiers (`.py`, `.ts`, `.tsx`, `.js`, `.jsx`, `.md`)
  dans les dossiers configurés (`backend/`, `frontend/src/` par défaut)
- Dossiers ignorés : `.git`, `.venv`, `node_modules`, `__pycache__`, `dist`
- État persistant dans `backend/data/exploration_state.json` :
  - Liste des fichiers déjà explorés
  - Compteurs : `facts_total`, `candidates_total`
  - Journal des 50 dernières explorations avec timestamps
- Chaque step : faits → `create_memory` (SQL + Qdrant RAG), relations → `relation_candidates` statut `pending`
- **Aucune écriture directe dans le graphe Neo4j** : tout passe par la file « À valider »

**Scheduler nocturne** (`backend/exploration/scheduler.py`) :
- Boucle asyncio intégrée au lifespan FastAPI (aux côtés de la boucle perception)
- Cadence par défaut : 30 s (env `EXPLORATION_INTERVAL_S`)
- Actif uniquement si `active=True` dans le fichier d'état (flag Start/Stop)

**API** (5 endpoints dans `backend/main.py`) :
- `GET /exploration` → statut + progression
- `POST /exploration/start` → démarre la boucle
- `POST /exploration/stop` → met en pause
- `POST /exploration/step` → explore 1 fichier immédiatement
- `POST /exploration/reset` → vide la mémoire d'exploration

**UI Web** (`frontend/src/components/ExplorationPanel/ExplorationPanel.tsx`) :
- Composant intégré dans le panneau Système (section dépliable)
- Jauges : fichiers explorés / total, faits créés, candidates en attente
- Boutons : Démarrer / Mettre en pause / Explorer 1 fichier / Réinitialiser
- Historique des 5 dernières découvertes (nom de fichier, +N faits, +N candidates)
- Poll toutes les 5 secondes

**Tests** : `backend/tests/test_code_exploration.py` — 7 tests (extracteur Python,
extracteur TS, découverte fichiers, moteur step, cycle complet, endpoints API).
Tous verts. Suite déterministe globale : 251 passed.

---

## Pour lancer cette nuit

```bash
# 1. Démarrer l'environnement (si pas déjà lancé)
make dev

# 2. Démarrer l'errance via l'API (ou le bouton UI dans le panneau Système)
curl -X POST http://localhost:8000/exploration/start

# 3. Vérifier la progression en temps réel
curl http://localhost:8000/exploration

# 4. Au réveil : valider les candidates depuis l'onglet Relations → « À valider »
```

**Cadence estimée (30 s/fichier) :**
- ~120 fichiers dans `backend/` + `frontend/src/`
- Durée totale de la première passe complète : ~60 min
- Elle recommence ensuite uniquement si on `reset` (aucune réécriture des fichiers déjà explorés)

---

## Niveau 2 — Exploration active par exécution (À faire)

### Concept
Niveau 1 = SINDIA **lit** du code et en extrait des structures.  
Niveau 2 = SINDIA **écrit** du code, **l'exécute** et **ne garde en mémoire que ce qui marche**.

C'est la boucle « Hypothèse → Test → Verdict → Mémoire » appliquée au code,
identique au cycle de verdicts de la causalité (Phase 4), mais sur des programmes.

---

### Architecture cible

#### A. Gestionnaire d'exercices de code (`backend/exploration/code_challenges.py`)
- Une file d'exercices configurable : petits problèmes Python avec une fonction
  signature + un ensemble de cas de test (`assert ...`).
- Exercices initiaux proposés : tri d'une liste, Fibonacci, palindrome, parsing
  de dates FR, extraction de relations d'un texte...
- Chaque exercice a un niveau de difficulté, un sujet et un statut
  (`pending`, `passed`, `failed`, `skipped`).

#### B. Générateur de code (`backend/exploration/code_generator.py`)
- Appel LLM local (`qwen2.5-coder:7b` recommandé) avec le prompt :
  > "Écris une fonction Python qui [description]. Elle doit passer ces assertions : [cas de test]."
- Extraction du bloc de code Python de la réponse (regex sur ```python...```).
- Résultat : un snippet de code candidat, jamais exécuté encore.

#### C. Exécuteur en sandbox (`backend/exploration/code_runner.py`)
- Exécution du snippet dans un subprocess Python isolé :
  ```python
  subprocess.run(
      [sys.executable, "-c", snippet + "\n" + test_assertions],
      timeout=5,
      capture_output=True,
  )
  ```
- **Verdict déterministe** : exit code 0 → SUCCÈS, sinon → ÉCHEC.
- Délai maximum : 5 secondes (anti-boucle infinie).
- Pas de réseau, pas d'accès disque dans le snippet (sandbox).

#### D. Mémoire des snippets validés (`backend/exploration/snippet_store.py`)
- Table SQL `code_snippets` (à créer en migration 0010) :
  - `id UUID`, `user_id`, `langage`, `sujet`, `description`, `code TEXT`,
    `verdict` (passed/failed), `source` (exploration:level2), `created_at`
- À chaque SUCCÈS : le snippet est stocké comme outil réutilisable.
- À chaque ÉCHEC : l'erreur est tracée mais le snippet n'est pas gardé.
- Le recall de SINDIA peut ensuite retrouver les snippets validés par sujet.

#### E. Boucle d'amélioration (retry)
- Si le premier snippet échoue, SINDIA peut réessayer jusqu'à N fois
  en injectant le message d'erreur dans le prompt suivant :
  > "Ta fonction échoue avec : [stderr]. Corrige-la."
- Après N échecs (ex. 3), l'exercice est marqué `skipped` et mis de côté.

---

### API cible (Niveau 2)

```
GET  /exploration/snippets           # liste les snippets validés
POST /exploration/challenges/start   # démarre la boucle d'exercices
POST /exploration/challenges/step    # résout 1 exercice immédiatement
GET  /exploration/challenges         # statut + file d'exercices
POST /exploration/challenges/{id}/retry  # relance manuellement un exercice
```

---

### Contraintes & garde-fous
- **Modèle requis** : `qwen2.5-coder:7b` recommandé pour les snippets de code
  (meilleure fiabilité que `qwen2.5:7b-instruct` sur les fonctions Python).
- **Kill switch** : flag `LEVEL2_ENABLED=1` dans `.env` (désactivé par défaut).
- **Plafond nocturne** : max 50 exercices par nuit (env `CODE_CHALLENGES_MAX`).
- **Sandbox stricte** : le subprocess n'a pas d'accès aux imports externes
  non standard ; les modules autorisés sont listés explicitement.
- **Pas de modification de fichiers SINDIA** : les snippets validés vont
  uniquement dans la table `code_snippets`, jamais dans le codebase lui-même
  (ça, c'est le Niveau 3).

---

### Critère de fin (Niveau 2)
> SINDIA reçoit la description d'une fonction, génère du code, l'exécute,
> et stocke en mémoire le snippet qui a passé les tests — sans intervention humaine.
> Le lendemain matin, on peut lui demander « montre-moi comment tu tris une liste »
> et elle répond avec le code qu'elle a **prouvé par l'exécution**, pas halluciné.

---

## Vue d'ensemble des niveaux

| Niveau | Nom | Statut | LLM requis | Écriture graphe | Intervention humaine |
|--------|-----|--------|-----------|-----------------|---------------------|
| 1 | Cartographie structurelle | **FAIT** | Non | Via `pending` | Validation candidates |
| 2 | Exécution & rétention | **FAIT** (curriculum SQL Python+TS, ~118 challenges) | Oui (coder) | Non | Kill switch + plafond journalier |
| 3 | Assist code multi-projets HITL + git GH/GL | **FAIT** (local HITL ; remotes prêts) | Oui | Via projet actif | Validation humaine |
