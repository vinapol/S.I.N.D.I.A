"""Client Redis — URL + mot de passe optionnels depuis l'environnement.

Sans REDIS_PASSWORD ni mot de passe dans REDIS_URL : connexion ouverte
(compatible install existante). Dès que REDIS_PASSWORD est posé, Compose
active --requirepass et les clients doivent l'utiliser.
"""

from __future__ import annotations

import os
from functools import lru_cache
from urllib.parse import quote, urlparse, urlunparse


def resolve_redis_url(
    url: str | None = None,
    password: str | None = None,
) -> str:
    """Construit l'URL Redis en injectant REDIS_PASSWORD si besoin.

    - Si ``password`` (ou env) est vide : renvoie l'URL telle quelle.
    - Si l'URL porte déjà un mot de passe : inchangée.
    - Sinon : injecte ``:password@`` dans netloc.
    """
    raw = (url if url is not None else os.getenv("REDIS_URL") or "redis://127.0.0.1:6380/0").strip()
    pw = (password if password is not None else os.getenv("REDIS_PASSWORD") or "").strip()
    if not pw:
        return raw
    parsed = urlparse(raw)
    if parsed.password:
        return raw
    user = parsed.username or ""
    host = parsed.hostname or "127.0.0.1"
    port = f":{parsed.port}" if parsed.port else ""
    auth = f"{user}:{quote(pw, safe='')}" if user else f":{quote(pw, safe='')}"
    netloc = f"{auth}@{host}{port}"
    return urlunparse(
        (parsed.scheme or "redis", netloc, parsed.path or "/0", "", parsed.query, "")
    )


def redis_connection_kwargs(
    url: str | None = None,
    password: str | None = None,
) -> dict:
    """Kwargs pour ``redis.from_url`` / ``Redis.from_url``."""
    return {"url": resolve_redis_url(url=url, password=password)}


@lru_cache(maxsize=1)
def get_redis():
    """Client Redis singleton (import paresseux du paquet ``redis``)."""
    try:
        import redis
    except ImportError as exc:
        raise ImportError(
            "Le paquet « redis » n'est pas installé — "
            "pip install redis, ou utiliser resolve_redis_url()."
        ) from exc
    return redis.from_url(resolve_redis_url(), decode_responses=True)
