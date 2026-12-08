"""IP client réelle derrière un proxy de confiance (F13)."""

from __future__ import annotations

import ipaddress
import os
from typing import Any


def _trusted_proxies() -> set[str]:
    raw = (os.getenv("AUTH_TRUSTED_PROXIES") or "127.0.0.1,::1").strip()
    out: set[str] = set()
    for part in raw.split(","):
        p = part.strip()
        if p:
            out.add(p)
    return out


def _is_trusted(peer: str) -> bool:
    trusted = _trusted_proxies()
    if peer in trusted:
        return True
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    for entry in trusted:
        try:
            if "/" in entry:
                if ip in ipaddress.ip_network(entry, strict=False):
                    return True
            elif ip == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def _parse_xff_hops(xff: str) -> list[str]:
    hops: list[str] = []
    for part in (xff or "").split(","):
        cand = part.strip()
        if not cand:
            continue
        try:
            ipaddress.ip_address(cand)
        except ValueError:
            continue
        hops.append(cand)
    return hops


def client_ip_from_request(request: Any) -> str:
    """IP pour rate-limit : X-Forwarded-For seulement si le pair est de confiance.

    Ne jamais prendre la valeur la plus à gauche (contrôlée par le client).
    On prend le hop le plus à droite ajouté par le reverse proxy de confiance,
    en ignorant les proxies de confiance déjà présents dans la chaîne.
    """
    peer = ""
    try:
        if request is not None and getattr(request, "client", None) is not None:
            peer = (request.client.host or "").strip()
    except Exception:
        peer = ""
    peer = peer or "unknown"

    if peer != "unknown" and _is_trusted(peer):
        try:
            xff = request.headers.get("x-forwarded-for") or request.headers.get(
                "X-Forwarded-For"
            )
        except Exception:
            xff = None
        hops = _parse_xff_hops(xff or "")
        # Parcours droite → gauche : saute les hops encore de confiance
        # (chaîne de proxies), garde le premier non-trusté = client vu
        # par le proxy de bord.
        for hop in reversed(hops):
            if not _is_trusted(hop):
                return hop
        if hops:
            return hops[-1]
    return peer
