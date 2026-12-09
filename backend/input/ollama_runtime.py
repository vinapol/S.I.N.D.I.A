"""Un seul GROS modèle Ollama résident à la fois (instruct XOR coder).

Les embeddings (petit modèle) peuvent coexister — on ne les unload jamais ici.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Literal

import httpx

Mode = Literal["chat", "code"]


def ollama_root(base_url: str | None = None) -> str:
    base = (base_url or os.getenv("LLM_BASE_URL") or "http://127.0.0.1:11434/v1").rstrip(
        "/"
    )
    if base.endswith("/v1"):
        base = base[:-3]
    return base or "http://127.0.0.1:11434"

_lock = threading.Lock()
_current_mode: Mode = "chat"


def chat_model() -> str:
    return (os.getenv("LLM_MODEL") or "qwen2.5:3b").strip()


def code_model() -> str:
    return (
        os.getenv("LLM_MODEL_CODE")
        or os.getenv("CODER_MODEL")
        or "qwen2.5-coder:7b"
    ).strip()


def _llm_keep_alive() -> str:
    return (os.getenv("LLM_KEEP_ALIVE") or "5m").strip() or "5m"


def _llm_num_ctx() -> int:
    raw = (os.getenv("LLM_NUM_CTX") or "2048").strip()
    try:
        return max(512, min(int(raw), 8192))
    except ValueError:
        return 2048


def embedding_model() -> str:
    return (os.getenv("EMBEDDING_MODEL") or "nomic-embed-text").strip()


def big_models() -> set[str]:
    return {m for m in (chat_model(), code_model()) if m}


def model_for_mode(mode: Mode) -> str:
    return code_model() if mode == "code" else chat_model()


def mode_for_role(role: str) -> Mode:
    if (role or "").strip().casefold() in {"code", "coder"}:
        return "code"
    return "chat"


def current_mode() -> Mode:
    return _current_mode


def llm_provider() -> str:
    from input.llm_provider import llm_provider as _p

    return _p()


def is_remote_provider(
    user_id: str | None = None,
    *,
    project_id: str | None = None,
) -> bool:
    from input.llm_provider import is_remote_provider as _r

    return _r(user_id, project_id=project_id)


def configured_as_remote() -> bool:
    """True si ``LLM_PROVIDER`` est distant (indépendant du projet sensible)."""
    return llm_provider() == "openai_compat"


def list_loaded(base_url: str | None = None) -> list[dict[str, Any]]:
    """Modèles actuellement en RAM (Ollama /api/ps). No-op si provider distant."""
    if configured_as_remote():
        return []
    root = ollama_root(base_url)
    try:
        with httpx.Client(timeout=8.0) as client:
            r = client.get(f"{root}/api/ps")
            r.raise_for_status()
            data = r.json() or {}
    except Exception:
        return []
    models = data.get("models") or []
    out: list[dict[str, Any]] = []
    for m in models:
        name = m.get("name") or m.get("model") or ""
        if name:
            out.append(
                {
                    "name": name,
                    "size": m.get("size"),
                    "size_vram": m.get("size_vram"),
                }
            )
    return out


def _base_name(tag: str) -> str:
    """qwen2.5:7b-instruct et qwen2.5:7b-instruct:latest → même famille."""
    t = (tag or "").strip()
    if t.endswith(":latest"):
        t = t[: -len(":latest")]
    return t


def _same_model(a: str, b: str) -> bool:
    return _base_name(a) == _base_name(b) or a == b or a.startswith(b + ":") or b.startswith(
        a + ":"
    )


def unload(model: str, base_url: str | None = None) -> dict[str, Any]:
    """Libère un modèle (keep_alive=0). No-op si provider distant."""
    if configured_as_remote():
        return {"ok": True, "unloaded": model, "skipped": "remote_provider"}
    root = ollama_root(base_url)
    try:
        with httpx.Client(timeout=60.0) as client:
            r = client.post(
                f"{root}/api/generate",
                json={"model": model, "prompt": "", "keep_alive": 0},
            )
            # 404 = déjà absent — OK
            if r.status_code not in (200, 404):
                r.raise_for_status()
        return {"ok": True, "unloaded": model}
    except Exception as e:
        return {"ok": False, "unloaded": model, "error": str(e)}


def ensure_mode(
    mode: Mode,
    *,
    base_url: str | None = None,
    warm: bool = False,
) -> dict[str, Any]:
    """Charge le modèle du mode ; décharge l'autre s'il est différent (pas l'embedding).

    No-op (hors suivi du mode courant) si ``LLM_PROVIDER=openai_compat``.
    """
    global _current_mode
    target = model_for_mode(mode)
    if configured_as_remote():
        with _lock:
            _current_mode = mode
        return {
            "ok": True,
            "mode": mode,
            "active_model": target,
            "provider": llm_provider(),
            "unloaded": [],
            "loaded": [],
            "errors": [],
            "skipped": "remote_provider",
        }
    emb = embedding_model()
    big = big_models()
    same_chat_code = _same_model(chat_model(), code_model())
    loaded = list_loaded(base_url)
    unloaded: list[str] = []
    errors: list[str] = []

    with _lock:
        # Un seul tag pour chat+code → rien à basculer / unload
        if not same_chat_code:
            for entry in loaded:
                name = entry.get("name") or ""
                if not name:
                    continue
                if _same_model(name, emb):
                    continue
                is_big = any(_same_model(name, b) for b in big)
                if not is_big:
                    continue
                if _same_model(name, target):
                    continue
                res = unload(name, base_url=base_url)
                if res.get("ok"):
                    unloaded.append(name)
                else:
                    errors.append(str(res.get("error") or name))

        if warm:
            try:
                with httpx.Client(timeout=120.0) as client:
                    client.post(
                        f"{ollama_root(base_url)}/api/generate",
                        json={
                            "model": target,
                            "prompt": "ok",
                            "keep_alive": _llm_keep_alive(),
                            "options": {
                                "num_predict": 1,
                                "num_ctx": _llm_num_ctx(),
                            },
                        },
                    )
            except Exception as e:
                errors.append(f"warm: {e}")

        _current_mode = mode

    return {
        "ok": not errors,
        "mode": mode,
        "active_model": target,
        "unloaded": unloaded,
        "loaded": list_loaded(base_url),
        "errors": errors,
    }


def runtime_status(base_url: str | None = None) -> dict[str, Any]:
    provider = llm_provider()
    return {
        "ok": True,
        "provider": provider,
        "remote": provider == "openai_compat",
        "mode": _current_mode,
        "active_model": model_for_mode(_current_mode),
        "chat_model": chat_model(),
        "code_model": code_model(),
        "embedding_model": embedding_model(),
        "vision_model": (os.getenv("LLM_MODEL_VISION") or "moondream:latest").strip(),
        "loaded": list_loaded(base_url),
    }
