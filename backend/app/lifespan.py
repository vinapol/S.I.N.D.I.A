"""Lifespan FastAPI (schedulers, seeds)."""
from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager, contextmanager

from api._deps import *  # noqa: F403
from fastapi import FastAPI


@contextmanager
def _boot_phase(name: str):
    """Chronomètre un bloc du lifespan ; log `[boot] <name> X.X s`."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        print(f"[boot] {name} {time.perf_counter() - t0:.1f} s")


def _run_tool_index_and_workflows() -> None:
    """Boot index outils + workflows en fond (ne bloque pas le lifespan)."""
    from world.tool_index import set_boot_state

    had_error = False
    try:
        with _boot_phase("tool-index"):
            from world.tool_index import boot_tool_index

            ti = boot_tool_index()
            ix = ti.get("index") or {}
            print(
                f"[tool-index] native={ix.get('n_native')} mcp={ix.get('n_mcp')} "
                f"total={ix.get('n_total')} ok={ti.get('ok')}"
            )
    except Exception as exc:
        had_error = True
        print(f"[tool-index] boot impossible : {exc}")
    try:
        with _boot_phase("workflows"):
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
        had_error = True
        print(f"[workflows] boot impossible : {exc}")
    set_boot_state("error" if had_error else "ready")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with _boot_phase("auth-bootstrap"):
        try:
            from auth.users import bootstrap_users

            boot = bootstrap_users()
            if boot.get("created"):
                print(f"[auth] utilisateur bootstrap créé : {boot.get('user_id')}")
            elif boot.get("error"):
                print(f"[auth] {boot.get('error')}")
        except Exception as exc:
            print(f"[auth] bootstrap impossible : {exc}")
    # Personnalité SINDIA + écriture Moïse/JST (fond — ne bloque pas le boot)
    with _boot_phase("persona-graph-spawn"):
        def _seed_persona() -> None:
            try:
                from core.identity import DEFAULT_USER_ID
                from world.persona_graph import seed_persona_graph

                with _boot_phase("persona-graph"):
                    seeded = seed_persona_graph(DEFAULT_USER_ID)
                print(
                    f"[persona] seed ok={seeded.get('ok')} "
                    f"persons={seeded.get('persons')} "
                    f"counts={seeded.get('counts')}"
                )
                if seeded.get("errors"):
                    print(f"[persona] warnings: {seeded.get('errors')[:5]}")
            except Exception as exc:
                print(f"[persona] seed impossible : {exc}")

        threading.Thread(
            target=_seed_persona,
            name="sindia-persona-seed",
            daemon=True,
        ).start()
    # Phase 3 : boucle perception (jobs capteurs, anomalie → mémoire)
    with _boot_phase("perception-scheduler"):
        perception_scheduler.start()
    # Niveau 1 : boucle d'errance et d'exploration autonome de code
    with _boot_phase("exploration-scheduler"):
        exploration_scheduler.start()
    # Veille autonome : search seed + gate LLM (si WEB_SEARCH_SEED_AUTO)
    with _boot_phase("search-seed"):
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
    with _boot_phase("consolidation-scheduler"):
        consolidation_scheduler.start()
    # Digest matin / soir (thread optionnel si DIGEST_SCHEDULER=1)
    with _boot_phase("digest-scheduler"):
        try:
            from world.digest import start_scheduler as digest_start

            if digest_start():
                print("[digest] scheduler démarré")
        except Exception as exc:
            print(f"[digest] scheduler impossible : {exc}")
    # DecideNext — observe → 1 intention → AUTO_SAFE / HITL
    with _boot_phase("decide-scheduler"):
        try:
            from world.decision import start_scheduler as decide_start

            if decide_start():
                print("[decide] scheduler démarré")
        except Exception as exc:
            print(f"[decide] scheduler impossible : {exc}")
    # Auto-amélioration — cycle de fond (ENABLED=1 et SCHEDULER=1)
    with _boot_phase("self-improve-scheduler"):
        try:
            from self_improve.scheduler import start_scheduler as self_improve_start

            if self_improve_start():
                print("[self-improve] scheduler démarré")
        except Exception as exc:
            print(f"[self-improve] scheduler impossible : {exc}")
    # S0 : hot-reload tools/user désactivé — demandes via tool_request + PR
    # Phase 5 puissance : règles causales manuelles (pas de CAUSAL_LEARN)
    with _boot_phase("causal-manual-seed"):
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
    # Catalogue intents + taxonomie causale en fond (ne bloque pas /health)
    with _boot_phase("intent-graph-spawn"):
        def _seed_intent_and_taxonomy() -> None:
            try:
                import os as _os

                with _boot_phase("intent-graph"):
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
            try:
                with _boot_phase("graph-causal-taxonomy"):
                    from causality.graph_causal import seed_causal_taxonomy

                    tax = seed_causal_taxonomy()
                    print(
                        f"[graph-causal] taxonomy written={tax.get('written')} "
                        f"ok={tax.get('ok')}"
                    )
            except Exception as exc:
                print(f"[graph-causal] taxonomy impossible : {exc}")

        threading.Thread(
            target=_seed_intent_and_taxonomy,
            name="sindia-intent-seed",
            daemon=True,
        ).start()
    # Index unifié outils + workflows : tâche de fond (API répond tout de suite)
    with _boot_phase("tool-index-spawn"):
        from world.tool_index import set_boot_state

        set_boot_state("building")
        threading.Thread(
            target=_run_tool_index_and_workflows,
            name="sindia-tool-index-boot",
            daemon=True,
        ).start()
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
