# SINDIA — Vision × graphe (notes, 27/11/2026)

Décisions de design pour **MVP-2** (caméra / vision temps réel).
Le cœur déterministe ne change pas : vision = perception → **symboles** → `infer_all`.

## Rôles

| Couche | Fait | Ne fait pas |
|--------|------|-------------|
| Modèle vision (léger) | pixels → labels / boxes / crops | raisonnement métier |
| Graphe (∈, ⊆, pairs, règles) | priors, fermetures, conflits, mémoire d’instance | scan de pixels |
| Médias (volume / URI) | preuve visuelle, debug, HITL, re-ID | citoyens du graphe |

## Principes figés

1. **Pas d’images brutes dans le graphe.**  
   Seulement des **liens** (`media_uri`, hash) + métadonnées sur une *observation*.

2. **Descriptions = faits symboliques, pas de prose.**  
   Bon : `objet_17 ∈ tasse`, `objet_17 ∈ bleu`, `(objet_17, table_3) ∈ sur`.  
   Mauvais : caption libre « une jolie tasse bleue sur la table… » (peu exploitable par `infer_all`).

3. **Le graphe accélère la décision, pas le CNN.**  
   Priors contextuels, cascade hiérarchique (`objet → contenant → tasse`), rejet anticipé (`not_instance`), réutilisation d’instances déjà assertées.

4. **Vision légère + graphe fort.**  
   Grâce au filtre top-down (candidats restreints), un modèle nano / quantisé / ONNX suffit souvent mieux qu’un gros modèle seul pour un assistant contextualisé.

5. **Embeddings (optionnel) à côté, pas dans les arêtes déterministes.**  
   Store vectoriel séparé (`embedding_id`) pour soft-match ; pas d’arêtes `similaire_à` qui polluent le déterminisme.

## Architecture temps réel — 3 cadences (figé)

Pas de VLM sur chaque frame. La caméra est un **capteur** de plus (comme CPU/mail),
avec une couche track locale.

```
caméra ──fps──► detect+track (device)
                    │
                    ▼  seulement si nouveau / doute / tick lent
              crop → vision légère → symboles
                    │
                    ▼
              graphe scène + infer_all
                    │
                    ▼
         priors pour la frame suivante
```

| Cadence | Où | Fréquence cible | Rôle |
|---------|-----|-----------------|------|
| **A — Edge** | mobile (Expo) | ~15–30 fps | detect + track ; boxes, label grossier, `track_id` ; **pas de raisonnement** |
| **B — Scène** | mobile (mémoire courte) | ~2–5 Hz | `track_id` → `objet_N` ; si stable → update spatial seulement ; si nouveauté/doute → crop |
| **C — SINDIA** | backend | événementiel | faits + `media_uri` → candidates/assert → `infer_all` → priors / HITL / narrate |

### Accélérations attendues

- **Cold start** : vision paie le coût une fois.
- **Frames suivantes** : matching symbolique + tracking > re-classification complète.
- **Changement de scène** : invalider / dater les observations (`valid_until`), pas tout le graphe de classes.

### Anti-patterns (refusés)

- Streamer la vidéo brute au serveur en continu.
- Captionner chaque frame en prose.
- Gros VLM / modèle lourd en boucle temps réel.

## Schéma d’ancrage (esquisse)

Ne pas fusionner classe et observation :

- **Classe / taxonomie** — `tasse ⊆ vaisselle` (stable, partagé).
- **Instance** — `objet_17 ∈ tasse` (suivi dans la scène).
- **Observation** — `obs_42` → `media_uri`, `embedding_id?`, `source: capteur:camera`, `confiance`, liens vers les faits assertés à cet instant.

Les candidates HITL existantes (`relation_candidates`) restent le garde-fou avant écriture « dure » quand la vision est incertaine.

## Phases MVP-2

Ordre incrémental — chaque phase livrable et testable sans la suivante.

### MVP-2.0 — Capteur caméra → observation

- Permission caméra + capture frame / crop (Expo `mobile/`).
- Upload crop vers volume `sindia_media` → `media_uri`.
- API observation minimale : créer `obs_*` avec `source: capteur:camera`, confiance, uri.
- **Critère :** une photo prise sur le téléphone apparaît comme observation liée à un uri, sans raisonnement vision avancé.

### MVP-2.1 — Vision légère → faits symboliques

- Tool `analyze_image` (ou équivalent device) : crop → labels / boxes bornés.
- Mapping déterministe vers `assert_instance` / `assert_pair` (ou file `relation_candidates` si doute).
- Pas de caption prose dans le graphe.
- **Critère :** « photo d’une tasse sur une table » → `objet_N ∈ tasse`, `(objet_N, table_M) ∈ sur` (HITL si conf basse).

### MVP-2.2 — Track device + cache scène

- Detect+track on-device (cadence A) ; association `track_id` ↔ `objet_N` (cadence B).
- Reclassif seulement si nouveau track, score instable, ou tick lent.
- Update spatial / présence sans rappeler la vision lourde.
- **Critère :** objet suivi 5 s sans re-upload de crop à chaque frame ; disparition → `valid_until` sur l’obs active.

### MVP-2.3 — Priors graphe → vision bornée

- Backend expose un **sous-ensemble de candidats** selon contexte de scène (`cuisine`, lieux, ∈/⊆ connus).
- Le modèle léger ne score que ce sous-ensemble (ou prior fort).
- Fermetures `infer_all` + conflits branchés comme pour le chat.
- **Critère :** même crop en contexte « bureau » vs « cuisine » produit des candidats différents ; rejet si `not_instance`.

### MVP-2.4 — Temps réel assisté (boucle fermée)

- Priors de 2.3 renvoyés au device pour cadrer la cadence B.
- Alertes / narration (« la tasse a bougé ») via le même chemin perception/causalité.
- Embeddings optionnels (Qdrant) pour re-ID soft — hors arêtes déterministes.
- **Critère :** démo mobile bout-en-bout : caméra → objets stables dans le graphe → question chat « qu’est-ce qu’il y a sur la table ? » répond depuis le graphe.

## Choix 2.1 (27/11)

- Backend `VISION_BACKEND=auto` : `VISION_ANALYZE_URL` → Ollama **`moondream`** (`LLM_MODEL_VISION`) → stub nom de fichier.
- Labels bornés (lexique FR/EN) → `assert_instance` si conf haute, sinon `relation_candidates` HITL.
- Pas de caption prose dans le graphe.

## Tranche 2.3-lite (27/11) — ancrage media

Livré sans tracking fps ni boucle fermée :

1. `obs_id` + `media_uri` sur `relation_instances` / Neo4j `INSTANCE` (+ nœud élément).
2. Accept HITL vision → `add_instance(..., media_uri=, obs_id=)` (colonnes candidates + tags `media:`/`obs:`).
3. `scene_priors` enrichi : classes de contexte + **instances assertées** (element/set/media) + tracks.

## Tranche 2.2 + 2.4 (27/11 suite) — boucle fermée lite

1. `track_needs_reanalyze` — le device ne reclassifie que si track nouveau / score bas / tick lent.
2. `scene_inventory` + `GET /perception/vision/scene` — réponse chat « qu’est-ce qu’il y a sur la table ? » depuis graphe/tracks (fast_path `VISION`).
3. Mobile Vision : priors + inventaire scène ; skip analyze si track stable.

## Hors scope tant que la phase n’est pas ouverte

- Poids ONNX on-device (trancher en 2.2).
- Codec / streaming vidéo serveur.
- Avatar 3D qui « regarde » la scène (plus tard ; consommera le graphe de scène, pas les frames).

## Lien produit

- MVP-2 : [`../README.md`](../README.md) (caméra + même déterminisme).
- Fondations world model : [`../plan-world-model.md`](../plan-world-model.md).
- Volume médias déjà prévu : `sindia_media` dans `docker-compose.yml`.
- Tool vision (roadmap) : [`../backend/tools/README.md`](../backend/tools/README.md).
