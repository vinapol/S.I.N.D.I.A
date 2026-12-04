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
| `create_memory` | REMEMBER | Postgres (+ Qdrant, best-effort) |
| `recall_memory` | RECALL | Postgres + Qdrant |
| `deduce_membership` | DEDUCE | `core/infer.py` (clingo si `INFER_BACKEND`) ; persistance Postgres ou Neo4j |
| `search_facts` | RECALL (RAG) | Qdrant |
| `run_python` | RUN_PYTHON | sandbox subprocess + whitelist stdlib |
| `analyze_image` | VISION | `perception/vision.py` (Ollama `LLM_MODEL_VISION` / remote / stub) |

## Modèles spécialisés

Les tools *peuvent* appeler un modèle via `input/models.py`  
(`get_model("code")`, `get_model("vision")`, …) sans toucher au routage.
