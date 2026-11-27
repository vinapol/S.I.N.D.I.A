# Baseline fast_path — rapport sortie wrapper

Script : `backend/scripts/baseline_fast_path.py`

## Critère

≥ 70 % des intents quotidiens attendus passent par `fast_path` (sans parse LLM).

## Résultat (27/11)

- **35/35 = 100 %** sur intents attendus (PASS ≥70 %)
- Seul ambigu volontaire encore LLM : « explique-moi ton architecture »

## Corpus élargi (Phase A)

Ajouts métier : `GENERATE_INVOICE_PDF`, `DAY_STATUS`, `PROSPECT`, `VISION` (scène),
salutations → `CHITCHAT` déterministe.

Relancer :

```bash
cd sindia/backend && PYTHONPATH=. python -m scripts.baseline_fast_path
```


## Densité graphe

```bash
PYTHONPATH=. python -m scripts.seed_density_leads
```

Puis `common_sets(acme_sas, dupont_sarl)` → `lead_chaud` / `lead_b2b`.

## Couche E[U]

`GET /world/decision` · `POST /world/decision/propose` — top-1 injecté dans le briefing quotidien.
