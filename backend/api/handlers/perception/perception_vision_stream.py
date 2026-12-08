"""WebSocket `/perception/vision/stream` — frames JPEG, ids stables (IoU).

Le flux ne passe pas par `observe` : aucune photo n’est écrite à chaque
image. L’inférence réutilise le backend vision (YOLO si disponible, sinon
Ollama) sans DeepSORT : les ids viennent de l’IoU de cette connexion.

Pendant qu’une frame est en cours, seule la dernière arrivée est gardée.
Les autres sont jetées (pas de file qui grandit pendant un moondream lent).
"""

from __future__ import annotations

import asyncio
import base64

from fastapi import WebSocket, WebSocketDisconnect

_DETECT_ERROR = "détection indisponible"


async def perception_vision_stream(websocket: WebSocket):
    await websocket.accept()
    from auth.config import AUTH_ENABLED
    from core.identity import DEFAULT_USER_ID
    from perception.iou_tracker import IouTracker

    try:
        hello = await asyncio.wait_for(websocket.receive_json(), timeout=10)
    except WebSocketDisconnect:
        return
    except Exception:
        try:
            await websocket.send_json({"ok": False, "error": "hello attendu"})
            await websocket.close(code=1008)
        except Exception:
            return
        return

    if not isinstance(hello, dict):
        hello = {}

    # Identité = claim jeton uniquement (jamais hello.user_id sous auth).
    user_id = ""
    if AUTH_ENABLED:
        from auth.tokens import verify_token

        token = str(hello.get("token") or "").strip()
        user = verify_token(token) if token else None
        if not user:
            try:
                await websocket.send_json(
                    {
                        "ok": False,
                        "error": "non authentifié",
                        "auth_required": True,
                    }
                )
                await websocket.close(code=4401)
            except Exception:
                return
            return
        user_id = str(user.get("user_id") or "").strip()
        if not user_id:
            try:
                await websocket.send_json(
                    {
                        "ok": False,
                        "error": "non authentifié",
                        "auth_required": True,
                    }
                )
                await websocket.close(code=4401)
            except Exception:
                return
            return
    else:
        user_id = str(hello.get("user_id") or "").strip() or DEFAULT_USER_ID

    tracker = IouTracker()
    try:
        await websocket.send_json({"ok": True, "type": "ready", "user_id": user_id})
    except Exception:
        return

    latest: bytes | None = None
    wakeup = asyncio.Event()
    stop = asyncio.Event()

    async def reader() -> None:
        nonlocal latest
        try:
            while not stop.is_set():
                try:
                    msg = await websocket.receive_json()
                except WebSocketDisconnect:
                    return
                except Exception:
                    try:
                        await websocket.send_json(
                            {"ok": False, "type": "error", "error": "message illisible"}
                        )
                    except Exception:
                        return
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("type") == "bye":
                    try:
                        await websocket.close()
                    except Exception:
                        pass
                    return

                b64 = msg.get("jpeg_b64") or ""
                if not isinstance(b64, str) or not b64.strip():
                    try:
                        await websocket.send_json(
                            {"ok": False, "type": "error", "error": "jpeg_b64 requis"}
                        )
                    except Exception:
                        return
                    continue
                if len(b64) > 3_000_000:
                    try:
                        await websocket.send_json(
                            {"ok": False, "type": "error", "error": "frame trop lourde"}
                        )
                    except Exception:
                        return
                    continue
                try:
                    raw = base64.b64decode(b64, validate=True)
                except Exception:
                    try:
                        await websocket.send_json(
                            {"ok": False, "type": "error", "error": "jpeg illisible"}
                        )
                    except Exception:
                        return
                    continue
                if not raw:
                    try:
                        await websocket.send_json(
                            {"ok": False, "type": "error", "error": "frame vide"}
                        )
                    except Exception:
                        return
                    continue
                # Une seule case : la frame précédente non encore prise est jetée.
                latest = raw
                wakeup.set()
        finally:
            stop.set()
            wakeup.set()

    async def worker() -> None:
        nonlocal latest
        from perception import vision as vision_mod

        while not stop.is_set():
            await wakeup.wait()
            wakeup.clear()
            raw = latest
            latest = None
            if raw is None or stop.is_set():
                continue
            try:
                detected = await asyncio.to_thread(
                    vision_mod.detect_frame,
                    user_id,
                    raw,
                )
            except Exception:
                try:
                    await websocket.send_json(
                        {"ok": False, "type": "error", "error": _DETECT_ERROR}
                    )
                except Exception:
                    return
                continue
            tracked = tracker.update(list(detected.get("labels") or []))
            try:
                await websocket.send_json(
                    {
                        "ok": True,
                        "type": "detections",
                        "mode": detected.get("mode"),
                        "warning": detected.get("warning"),
                        "labels": tracked,
                    }
                )
            except Exception:
                return

    reader_task = asyncio.create_task(reader())
    try:
        await worker()
    finally:
        stop.set()
        wakeup.set()
        reader_task.cancel()
        try:
            await reader_task
        except (asyncio.CancelledError, Exception):
            pass
