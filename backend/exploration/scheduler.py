"""Scheduler asyncio pour la boucle d'errance de code autonome.

Tourne dans le lifespan de FastAPI aux côtés du perception_scheduler.
Niveau 1 : cartographie structurelle (si active).
Niveau 2 : challenges code (si level2_active + LEVEL2_ENABLED).
"""

from __future__ import annotations

import asyncio
import os

from exploration import engine

DEFAULT_INTERVAL_S = int(os.getenv("EXPLORATION_INTERVAL_S", "30"))

_task: asyncio.Task | None = None


def _day_goal_wants_run() -> bool:
    try:
        from world.day_goal import get_day_goal

        return bool(get_day_goal().get("active"))
    except Exception:
        return False


async def exploration_loop() -> None:
    """Boucle d'exploration continue à cadence paramétrable."""
    while True:
        try:
            # DayGoal actif même si exploration s'est auto-éteinte (file vide)
            if not engine.is_active() and _day_goal_wants_run():
                try:
                    from world.day_goal import bind_exploration

                    await asyncio.to_thread(bind_exploration)
                except Exception:
                    pass

            if engine.is_active() or _day_goal_wants_run():
                # Seed search autonome (borné) avant de consommer la file
                try:
                    from exploration.search_seed import maybe_step

                    await asyncio.to_thread(maybe_step)
                except Exception:
                    pass
                # Priorité aux liens web pending, sinon fichiers locaux
                st = engine._load_state()
                web_pending = sum(
                    1
                    for e in (st.get("web_links") or [])
                    if e.get("statut") == "pending"
                )
                if web_pending:
                    await asyncio.to_thread(engine.step_web)
                elif engine.is_active():
                    await asyncio.to_thread(engine.step)
            if engine.is_level2_active():
                # subprocess isolé : un crash natif du LLM/runner ne tue pas l'API
                await asyncio.to_thread(engine.step_challenge_isolated)
            # Causalité d'assemblage A⊕B⇒C (snippets passed → recettes)
            try:
                from exploration import compose_causal as _compose

                if _compose.is_active():
                    await asyncio.to_thread(_compose.step_isolated)
            except Exception:
                pass
        except asyncio.CancelledError:
            raise
        except Exception:
            pass  # défensif : aucune erreur n'interrompt la boucle

        state = engine._load_state()
        interval = state.get("interval_s") or DEFAULT_INTERVAL_S
        await asyncio.sleep(max(5, interval))


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(exploration_loop())


def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None
