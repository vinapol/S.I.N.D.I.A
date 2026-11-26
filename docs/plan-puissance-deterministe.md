# Plan — puissance déterministe Sindia

> Objectif : agir et déduire via `parse_guard` → tools → graphe → `plan_next`.
> Le chat `qwen2.5:3b` ne gère que l’ambigu ; le `qwen2.5-coder:7b` reste ponctuel (éditeur code).
> Mis à jour : 2026-11-26.

## Contexte RAM (déjà en place)

- Chat `qwen2.5:3b` (~2,1 Go @ `num_ctx=2048`) XOR code `qwen2.5-coder:7b`
- Embeddings `nomic-embed-text` (~300 Mo, `EMBEDDING_NUM_CTX=512`)
- `LEVEL2_ENABLED=0`, `CODE_LEARN_ACTIVE=0`, `COMPOSE_CAUSAL_ACTIVE=0`, `CAUSAL_LEARN_ACTIVE=0`

## Ordre d’exécution

```
Phase 0 → Phase 1 → Phase 2 → Phase 4 → Phase 3 (continue) → Phase 5
```

Hors scope volontaire : LEVEL2 / CODE_LEARN / COMPOSE_CAUSAL / CAUSAL_LEARN auto ; chat 7b ; strip code chat coder.

---

## Phase 0 — Baseline (½ j)

Mesurer avant/après.

- Corpus 20–30 prompts FR typiques (mail, agenda, rappel, calcul, météo, fichier, ⊆/∈, web).
- Logger : % `fast_path` vs parse LLM, tools touchés, latence, `ollama ps`.
- Succès global cible : **≥70 %** des intents quotidiens sans parse LLM.

Script : `backend/scripts/baseline_fast_path.py` (à maintenir avec le corpus).

## Phase 1 — Fast-path FR + triggers (1–2 j) — priorité

| Travail | Fichiers |
|---------|----------|
| Inventaire des trous (CHITCHAT / LLM) | `input/parse_guard.py`, logs dispatch |
| Patterns FR manquants | `parse_guard.py` |
| Triggers / seeds | `core/tool_triggers.py`, `world/tool_learn.py` |
| Tests | `backend/tests/test_*parse*` |

**Done when :** +15–20 phrases couvertes ; pas de régression tests existants.

## Phase 2 — Chaînes `plan_next` + tools safe (1–2 j)

| Travail | Fichiers |
|---------|----------|
| Chaînes actuelles | `core/plan_next.py`, `core/dispatch.py` |
| Élargir `AUTO_SAFE_TOOLS` (caps) | `core/tool_triggers.py` |
| Candidats : `read_page`, `ocr_pdf` / `read_pdf_invoice`, `list_files` | tools + registry |
| Patterns : web→page→mémoire ; PDF→fait | `plan_next.py` |

Safety : jamais `mail_send` / écriture destructive en auto ; budget chaînage inchangé.

## Phase 3 — Densité graphe via mail + HITL (continu)

- Triage mail sans LLM (`MAIL_TRIAGE_*` ON).
- Utiles → `assert_instance` / `assert_pair` / candidates HITL (`graph_feed`, `mail_learn`).
- Pas de corps mail brut en faits.

**Done when :** `common_sets` / déductions sur 5 entités réelles.

## Phase 4 — Consolidation « sommeil » (½–1 j)

- Activer boucle (`memory/consolidation.py` + scheduler) via `CONSOLIDATION_AUTO_START=1`.
- Cadence idle : `CONSOLIDATION_INTERVAL_S=900` (pas de concurrence chat).
- Purge bruit L2/loop/site-offre dans chaque `step` (`CONSOLIDATION_PURGE=1`, kinds `NOISE_KINDS`) — `exact_dedup` reste HITL.
- Step manuel (`POST /memory/consolidation/step`) puis scheduler idle.
- Env : `CONSOLIDATION_*` dans `backend/.env` (+ `.env.example`).

## Phase 5 — Règles causales manuelles (½ j)

Catalogue `causality/manual_rules.py` + seed idempotent (`CAUSAL_MANUAL_SEED=1`) :

| Clé | Déclencheur | Action |
|-----|-------------|--------|
| `ram_toast` | `ram_pct` > 85 | `desktop_notify` |
| `disk_toast` | `disk_pct` > 90 | `desktop_notify` |
| `mail_utile_plan` | `mail_utile_pending` > 0 | `ensure_world_plan` (HITL) |
| `agenda_rappel` | `agenda_soon_h` > 0 | `desktop_notify` |
| `agenda_jour_event` | `agenda_events_today` > 0 | événement journal |

Capteurs : `mail_utile_pending` (sindia), `agenda` (today / soon 2h).  
API : `GET/POST /causality/manual[/seed]`. **Pas** `CAUSAL_LEARN_ACTIVE=1`.

---

## Suivi

| Phase | Statut |
|-------|--------|
| 0 Baseline | fait (script + corpus) |
| 1 Fast-path + triggers | fait (patterns + tests, 100%) |
| 2 plan_next + safe tools | fait (web→pages→mémoire, pdf→mémoire, read_page/ocr safe) |
| 3 Graphe mail/HITL | fait (feed enrichi, auto-HITL, learn_pending→graphe, MAIL_GRAPH_FEED) |
| 4 Consolidation | fait (auto-start idle 900s + purge NOISE_KINDS dans step) |
| 5 Causalité manuelle | fait (5 règles + capteurs agenda/mail_utile + toast/plan) |
