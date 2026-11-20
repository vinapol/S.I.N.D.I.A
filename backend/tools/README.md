# Tools SINDIA

Couche **exécution**. Pas de parsing de texte libre ici.

## Ajouter un tool (checklist)

1. **Code** — fonction pure-ish qui retourne `{"ok": bool, ...}`  
   (souvent sous `memory/` ou `tools/<nom>.py`)
2. **Registry** — `TOOL_FUNCS["mon_tool"] = mon_tool` dans `registry.py`
3. **Ensembles** — dans `core/sets.py` :
   - ajouter le nom dans `TOOLS`
   - `REQUIRED_ARGS["mon_tool"] = frozenset({...})`
   - `ROUTE["MON_INTENT"] = "mon_tool"`
   - `INTENTS` += `"MON_INTENT"`
4. **Input** — enseigner le symbole au LLM dans `input/parse.py`
5. **Réponse lisible** — formater `reply` dans `core/dispatch.py` (ou helper dédié)

## Outils prévus (roadmap)

| Tool | Intent | Backend |
|------|--------|---------|
| `create_memory` | REMEMBER | Postgres |
| `recall_memory` | RECALL | Postgres (+ RAG plus tard) |
| `infer_membership` | INFER | `core/infer.py` → Neo4j plus tard |
| `search_docs` | SEARCH | Qdrant |
| `run_code` | CODE | modèle / sandbox |
| `analyze_image` | VISION | modèle vision |

## Modèles spécialisés

Les tools *peuvent* appeler un modèle via `input/models.py`  
(`get_model("code")`, `get_model("vision")`, …) sans toucher au routage.
