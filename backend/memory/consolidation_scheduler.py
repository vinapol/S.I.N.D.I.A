"""Phase 10 — scheduler asyncio pour la consolidation (« sommeil »).

Tourne uniquement si `active=True` dans consolidation_state.json.
`CONSOLIDATION_AUTO_START=1` active la boucle au boot (cadence idle).
"""

from __future__ import annotations

import asyncio

from memory import consolidation

_tache: asyncio.Task | None = None
_bootstrapped = False


def _maybe_auto_start() -> None:
    global _bootstrapped
    if _bootstrapped:
        return
    _bootstrapped = True
    if not consolidation.AUTO_START:
        return
    st = consolidation.status()
    if st.get("active"):
        return
    consolidation.start(
        user_id=consolidation.DEFAULT_USER,
        interval_s=consolidation.INTERVAL_S,
    )


async def scheduler_loop() -> None:
    _maybe_auto_start()
    while True:
        try:
            st = consolidation.status()
            interval = max(30, int(st.get("interval_s") or consolidation.INTERVAL_S))
            if st.get("active"):
                await asyncio.to_thread(consolidation.step)
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(60)


def start() -> None:
    global _tache
    _maybe_auto_start()
    if _tache is None or _tache.done():
        _tache = asyncio.create_task(scheduler_loop())


def stop() -> None:
    global _tache
    if _tache is not None:
        _tache.cancel()
        _tache = None
