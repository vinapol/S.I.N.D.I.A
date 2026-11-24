"""Phase 10 — scheduler asyncio pour la consolidation (« sommeil »).

Tourne uniquement si `active=True` dans consolidation_state.json.
"""

from __future__ import annotations

import asyncio

from memory import consolidation

_tache: asyncio.Task | None = None


async def scheduler_loop() -> None:
    while True:
        try:
            st = consolidation.status()
            interval = max(30, int(st.get("interval_s") or 300))
            if st.get("active"):
                await asyncio.to_thread(consolidation.step)
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(60)


def start() -> None:
    global _tache
    if _tache is None or _tache.done():
        _tache = asyncio.create_task(scheduler_loop())


def stop() -> None:
    global _tache
    if _tache is not None:
        _tache.cancel()
        _tache = None
