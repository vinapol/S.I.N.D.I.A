"""WebSocket ` /perception/vision/stream ` — frames JPEG, ids stables (IoU).

Le flux ne passe pas par `observe` : aucune photo n’est écrite à chaque
image. L’inférence réutilise le backend vision (YOLO si disponible, sinon
Ollama). Les labels inventés par le stub de nom de fichier sont écartés.
"""

from __future__ import annotations

import asyncio
import base64

from fastapi import WebSocket, WebSocketDisconnect


async def perception_vision_stream(websocket: WebSocket):
    await websocket.accept()
    from auth.config import AUTH_ENABLED
    from core.identity import DEFAULT_USER_ID
    from perception.iou_tracker import IouTracker

    try:
        hello = await asyncio.wait_for(websocket.receive_json(), timeout=10)
    except Exception:
        await websocket.send_json({"ok": False, "error": "hello attendu"})
        await websocket.close(code=1008)
        return

    if not isinstance(hello, dict):
        hello = {}

    user_id = str(hello.get("user_id") or "").strip()
    if AUTH_ENABLED:
        from auth.tokens import verify_token

        token = str(hello.get("token") or "").strip()
        user = verify_token(token) if token else None
        if not user:
            await websocket.send_json(
                {
                    "ok": False,
                    "error": "non authentifié",
                    "auth_required": True,
                }
            )
            await websocket.close(code=4401)
            return
        user_id = str(user.get("user_id") or user_id)
    if not user_id:
        user_id = DEFAULT_USER_ID

    tracker = IouTracker()
    await websocket.send_json({"ok": True, "type": "ready", "user_id": user_id})

    while True:
        try:
            msg = await websocket.receive_json()
        except WebSocketDisconnect:
            return
        except Exception:
            await websocket.send_json({"ok": False, "error": "message illisible"})
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "bye":
            await websocket.close()
            return

        b64 = msg.get("jpeg_b64") or ""
        if not isinstance(b64, str) or not b64.strip():
            await websocket.send_json({"ok": False, "type": "error", "error": "jpeg_b64 requis"})
            continue
        if len(b64) > 3_000_000:
            await websocket.send_json(
                {"ok": False, "type": "error", "error": "frame trop lourde"}
            )
            continue
        try:
            raw = base64.b64decode(b64, validate=False)
        except Exception:
            await websocket.send_json(
                {"ok": False, "type": "error", "error": "jpeg illisible"}
            )
            continue
        if not raw:
            await websocket.send_json({"ok": False, "type": "error", "error": "frame vide"})
            continue

        session = str(msg.get("session") or "").strip() or None
        try:
            from perception import vision as vision_mod

            detected = await asyncio.to_thread(
                vision_mod.detect_frame,
                user_id,
                raw,
                session_key=session,
            )
        except Exception as exc:
            await websocket.send_json(
                {"ok": False, "type": "error", "error": f"détection: {exc}"}
            )
            continue

        tracked = tracker.update(list(detected.get("labels") or []))
        await websocket.send_json(
            {
                "ok": True,
                "type": "detections",
                "mode": detected.get("mode"),
                "warning": detected.get("warning"),
                "labels": tracked,
            }
        )
