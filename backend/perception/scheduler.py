"""Phase 3 — scheduler asyncio : boucle perception dans le lifespan de main.py.

Démarré sans dépendance ; un tick toutes les PERCEPTION_TICK_S secondes,
les jobs tournent uniquement à leur échéance (intervalle par job).
"""

from __future__ import annotations

import asyncio
import os

from perception.engine import tick

TICK_S = int(os.getenv("PERCEPTION_TICK_S", "20"))

_tache: asyncio.Task | None = None


async def scheduler_loop() -> None:
    """Tourne tant que l'app vit ; chaque tick est blindé (jamais mortel)."""
    while True:
        try:
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass  # le journal d'erreurs vivra côté BACKEND_LOG ; la boucle continue
        await asyncio.sleep(TICK_S)


def start() -> None:
    global _tache
    if _tache is None or _tache.done():
        _tache = asyncio.create_task(scheduler_loop())


def stop() -> None:
    global _tache
    if _tache is not None:
        _tache.cancel()
        _tache = None
