# Rapport tests SINDIA — 2026-11-20

## Résultat

**24/24 passed** (`pytest tests/` ≈ 5 min, dont parse LLM).

| Suite | Contenu | Résultat |
|-------|---------|----------|
| `test_infer` | ⊆ transitif, ∪∩∖, ×, R ⊆ A×B | 3/3 |
| `test_route` | intents ↔ tools, args manquants | 4/4 |
| `test_tools_smoke` | assert→deduce Postgres | 1/1 |
| `test_parse_guard` | REMEMBER / instance / pluriels | 4/4 |
| `test_parse_smoke` | 12 phrases → intents | 12/12 |
| E2E `/chat` | chats⊆mammifères + Félix∈chat → Félix∈mammifère | OK `belongs=True` |

## Bugs trouvés et corrigés

1. Parse `note que…` → parfois `RECALL` → garde-fou REMEMBER.
2. `Félix est un chat` → element/set inversés + `chats`/`mammifères` pluriel → regex + `norm_symbol` singulier FR.

## Relancer

```bash
cd sindia/backend && source ../.venv/bin/activate && set -a && source .env && set +a
PYTHONPATH=. pytest tests/ -v
```
