"""Tool VISION — délègue à perception.vision (analyse ou inventaire scène)."""

from __future__ import annotations

from typing import Any
from core.identity import DEFAULT_USER_ID


def analyze_image(
    user_id: str = DEFAULT_USER_ID,
    path: str | None = None,
    obs_id: str | None = None,
    media_uri: str | None = None,
    filename: str | None = None,
    propose: bool = True,
    action: str | None = None,
    query: str | None = None,
    **_extra,
) -> dict[str, Any]:
    del _extra
    act = (action or "").strip().casefold()
    has_media = bool(path or obs_id or media_uri or filename)
    # Inventaire graphe/tracks (MVP-2.4) — pas de VLM
    if act in {"scene_inventory", "inventory", "scene"} or not has_media:
        from perception.vision import scene_inventory

        return scene_inventory(user_id, query=query)

    from perception.vision import analyze_image as _analyze

    return _analyze(
        user_id,
        path=path,
        obs_id=obs_id,
        media_uri=media_uri,
        filename=filename,
        propose=propose,
    )
