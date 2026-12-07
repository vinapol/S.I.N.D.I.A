"""Lifespan FastAPI (schedulers, seeds)."""
from __future__ import annotations

from contextlib import asynccontextmanager

from api._deps import *  # noqa: F403
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from auth.users import bootstrap_users

        boot = bootstrap_users()
        if boot.get("created"):
            print(f"[auth] utilisateur bootstrap créé : {boot.get('user_id')}")
        elif boot.get("error"):
            print(f"[auth] {boot.get('error')}")
    except Exception as exc:
        print(f"[auth] bootstrap impossible : {exc}")
    # Phase 3 : boucle perception (jobs capteurs, anomalie → mémoire)
    perception_scheduler.start()
    # Niveau 1 : boucle d'errance et d'exploration autonome de code
    exploration_scheduler.start()
    # Veille autonome : search seed + gate LLM (si WEB_SEARCH_SEED_AUTO)
    try:
        from exploration.search_seed import bootstrap_auto

        boot_seed = bootstrap_auto()
        if boot_seed.get("started") or boot_seed.get("veille"):
            print(
                f"[exploration] search_seed auto "
                f"started={boot_seed.get('started')} "
                f"veille={bool(boot_seed.get('veille'))}"
            )
    except Exception as exc:
        print(f"[exploration] search_seed bootstrap impossible : {exc}")
    # Phase 10 : consolidation (« sommeil »)
    consolidation_scheduler.start()
    # Digest matin / soir (thread optionnel si DIGEST_SCHEDULER=1)
    try:
        from world.digest import start_scheduler as digest_start

        if digest_start():
            print("[digest] scheduler démarré")
    except Exception as exc:
        print(f"[digest] scheduler impossible : {exc}")
    # DecideNext — observe → 1 intention → AUTO_SAFE / HITL
    try:
        from world.decision import start_scheduler as decide_start

        if decide_start():
            print("[decide] scheduler démarré")
    except Exception as exc:
        print(f"[decide] scheduler impossible : {exc}")
    # Auto-amélioration — cycle de fond (ENABLED=1 et SCHEDULER=1)
    try:
        from self_improve.scheduler import start_scheduler as self_improve_start

        if self_improve_start():
            print("[self-improve] scheduler démarré")
    except Exception as exc:
        print(f"[self-improve] scheduler impossible : {exc}")
    # S0 : hot-reload tools/user désactivé — demandes via tool_request + PR
    # Phase 5 puissance : règles causales manuelles (pas de CAUSAL_LEARN)
    try:
        import os as _os

        if _os.getenv("CAUSAL_MANUAL_SEED", "1").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            from causality.manual_rules import seed_manual_rules

            seeded = seed_manual_rules()
            print(
                f"[causal] manual seed created={seeded.get('created')} "
                f"skipped={seeded.get('skipped')} errors={seeded.get('errors')}"
            )
    except Exception as exc:
        print(f"[causal] manual seed impossible : {exc}")
    # Catalogue intents → outils dans le graphe de relations
    try:
        import os as _os

        if _os.getenv("INTENT_GRAPH_SEED", "1").strip().lower() not in {
            "",
            "0",
            "false",
            "no",
            "off",
        }:
            from world.intent_graph import seed_intent_tool_graph

            ig = seed_intent_tool_graph()
            cache = ig.get("cache") or {}
            print(
                f"[intent-graph] intents={ig.get('intents')} "
                f"tools={ig.get('tools')} routes={ig.get('routes')} "
                f"cache={cache.get('size')} "
                f"ok={ig.get('ok')} errors={ig.get('error_count', 0)}"
            )
        else:
            from world.intent_graph import refresh_route_cache

            cache = refresh_route_cache()
            print(
                f"[intent-graph] route cache size={cache.get('size')} "
                f"ok={cache.get('ok')}"
            )
    except Exception as exc:
        print(f"[intent-graph] seed/cache impossible : {exc}")
    # Taxonomie causale : application / equivalence ⊆ relation
    try:
        from causality.graph_causal import seed_causal_taxonomy

        tax = seed_causal_taxonomy()
        print(
            f"[graph-causal] taxonomy written={tax.get('written')} "
            f"ok={tax.get('ok')}"
        )
    except Exception as exc:
        print(f"[graph-causal] taxonomy impossible : {exc}")
    # Index unifié outils natifs + MCP (standalone, hors workflow)
    try:
        from world.tool_index import boot_tool_index

        ti = boot_tool_index()
        ix = ti.get("index") or {}
        print(
            f"[tool-index] native={ix.get('n_native')} mcp={ix.get('n_mcp')} "
            f"total={ix.get('n_total')} ok={ti.get('ok')}"
        )
    except Exception as exc:
        print(f"[tool-index] boot impossible : {exc}")
    # Workflows explorés → chaque étape liée à une action réelle
    try:
        import os as _os

        if _os.getenv("WORKFLOW_GRAPH_SEED", "1").strip().lower() not in {
            "",
            "0",
            "false",
            "no",
            "off",
        }:
            from world.workflow_graph import boot_workflows

            wb = boot_workflows()
            ex = wb.get("explored") or {}
            print(
                f"[workflows] proposals={ex.get('count')} "
                f"mcp={ex.get('n_mcp')} ok={wb.get('ok')}"
            )
    except Exception as exc:
        print(f"[workflows] boot impossible : {exc}")
    yield
    try:
        from world.digest import stop_scheduler as digest_stop

        digest_stop()
    except Exception:
        pass
    try:
        from world.decision import stop_scheduler as decide_stop

        decide_stop()
    except Exception:
        pass
    try:
        from self_improve.scheduler import stop_scheduler as self_improve_stop

        self_improve_stop()
    except Exception:
        pass
    consolidation_scheduler.stop()
    exploration_scheduler.stop()
    perception_scheduler.stop()
