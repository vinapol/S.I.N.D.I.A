"""Proxy HTTP(S) à liste blanche pour la phase d'installation IDE.

Réseau réel (podman, choix B) : ``--network pasta`` + variables de proxy
vers ce filtre. Ce n'est **pas** une isolation kernel : seul le trafic
qui honore ``HTTP(S)_PROXY`` est inspecté. Aucune redirection hors liste
ne doit être suivie — chaque ``Location`` doit repasser par
``is_url_allowed``.

Refuse : IP littérales, 127/8, RFC1918, link-local, host.containers.internal.
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from ide import config

# Hôtes officiels des gestionnaires (pip / npm / cargo / go / apt).
DEFAULT_ALLOWLIST: frozenset[str] = frozenset(
    {
        "pypi.org",
        "files.pythonhosted.org",
        "registry.npmjs.org",
        "crates.io",
        "static.crates.io",
        "proxy.golang.org",
        "sum.golang.org",
        "deb.debian.org",
        "security.debian.org",
    }
)

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "host.containers.internal",
        "localhost",
        "localhost.localdomain",
    }
)

_IPV4_RE = re.compile(
    r"^(?:\d{1,3}\.){3}\d{1,3}$"
)


def effective_allowlist() -> frozenset[str]:
    """DEFAULT ∪ ``IDE_INSTALL_ALLOWLIST`` (hôtes supplémentaires configurables)."""
    extra = getattr(config, "IDE_INSTALL_ALLOWLIST", ()) or ()
    cleaned = {str(h).strip().lower().rstrip(".") for h in extra if str(h).strip()}
    return DEFAULT_ALLOWLIST | cleaned


def is_url_allowed(url: str) -> bool:
    """True si l'URL HTTP(S) pointe vers un hôte de la liste blanche.

    Les redirections hors liste doivent être rejetées en rappelant cette
    fonction sur chaque URL de la chaîne (ne jamais suivre aveuglément).
    """
    raw = (url or "").strip()
    if not raw:
        return False

    # Schéma obligatoire http/https — refuse file:, git+, etc.
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        # Accepte aussi une URL sans schéma si c'est clairement un host/path ?
        # Non : fail-closed — seulement http(s).
        return False

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False

    if host in _BLOCKED_HOSTNAMES:
        return False

    if _is_literal_or_private_ip(host):
        return False

    allow = effective_allowlist()
    if host in allow:
        return True
    # Sous-domaine exact d'un hôte listé (ex. cdn.example.com si example.com listé)
    # — volontairement NON autorisé : seuls les hôtes exacts.
    return False


# Phase ``npm ci`` : uniquement le registre npm (pas pypi, crates, debian…).
NPM_CI_ALLOWLIST: frozenset[str] = frozenset({"registry.npmjs.org"})


def is_npm_ci_url_allowed(url: str) -> bool:
    """True seulement pour https://registry.npmjs.org/… (pas d'autre hôte)."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or _is_literal_or_private_ip(host):
        return False
    return host in NPM_CI_ALLOWLIST


def is_redirect_chain_allowed(urls: list[str]) -> bool:
    """Chaque hop (URL initiale + Locations) doit être autorisé."""
    if not urls:
        return False
    return all(is_url_allowed(u) for u in urls)


def _is_literal_or_private_ip(host: str) -> bool:
    """Refuse IP littérale, loopback, RFC1918, link-local, unspecified."""
    # Bracket IPv6 déjà retiré par urlparse.hostname
    candidate = host
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]

    # Hostname qui ressemble à une IPv4 même si mal formée
    looks_ipv4 = bool(_IPV4_RE.match(candidate))

    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        # Pas une IP — mais refuse aussi les formes "127.0.0.1.evil.com" ? non, DNS.
        return False

    if ip.is_loopback or ip.is_private or ip.is_link_local:
        return True
    if ip.is_unspecified or ip.is_reserved or ip.is_multicast:
        return True
    # Toute IP littérale (publique ou non) est refusée — seuls des noms DNS allowlistés.
    if looks_ipv4 or isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        return True
    return False
