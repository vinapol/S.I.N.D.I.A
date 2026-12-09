"""Confiance / provenance mémoire — métadonnées serveur uniquement (H3).

Ne jamais déduire la confiance du *contenu* d'un fait (marqueurs du type
« vérifié par le graphe », « SYSTEM: », etc.). La confiance vient de
``source`` / ``provenance`` / ``trust`` / tags posés par du code de confiance.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

# Sources / tags posés par le code déterministe pour les faits graphe.
_GRAPH_SOURCES = frozenset({"graphe", "graph"})
_GRAPH_PROVENANCES = frozenset({"graphe", "graph", "walk_profile"})

# Préfixes / valeurs de source externes (web, plan_next, docs…).
_EXTERNAL_SOURCE_EXACT = frozenset({
    "web",
    "doc",
    "external",
    "untrusted",
    "llm",
    "ide",
    "self_improve",
})
_EXTERNAL_SOURCE_PREFIXES = (
    "web:",
    "plan_next:",
    "doc:",
    "external:",
    "llm:",
    "ide:",
    "self_improve:",
)
_EXTERNAL_TAGS = frozenset({"web", "external", "untrusted", "plan_next", "llm"})

# Marqueurs d'autorité / balises que le contenu externe ne doit pas pouvoir
# usurpater pour s'élever en « source de vérité » ou casser le wrapper.
_AUTHORITY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\(\s*vérifié par le graphe(?:\s+tarifaire)?\s*\)", re.I),
        "[marque_autorité_retirée]",
    ),
    (
        re.compile(r"vérifié par le graphe(?:\s+tarifaire)?", re.I),
        "[marque_autorité_retirée]",
    ),
    (re.compile(r"source de vérité", re.I), "[marque_autorité_retirée]"),
    (re.compile(r"\bSYSTEM\s*:", re.I), "[marque_autorité_retirée]:"),
    (
        re.compile(r"</?\s*donnees_non_fiables\b[^>]*>", re.I),
        "[balise_retirée]",
    ),
    (
        re.compile(r"</?\s*(?:system|assistant|user|tool)\b[^>]*>", re.I),
        "[balise_retirée]",
    ),
    (
        re.compile(r"(?m)^\s*(?:system|assistant)\s*:", re.I),
        "[role_retiré]:",
    ),
]


def is_external_source(
    source: str | None,
    tags: list | None = None,
    *,
    trust: str | None = None,
) -> bool:
    """True si la provenance serveur indique un contenu externe / non fiable."""
    t = (trust or "").strip().casefold()
    if t in {"external", "untrusted"}:
        return True
    tagset = {str(x).casefold() for x in (tags or [])}
    if tagset & _EXTERNAL_TAGS:
        # Tag « plan_next » seul ne suffit pas si source=graphe (défense) —
        # mais en pratique plan_next pose aussi source plan_next:/web:.
        if "external" in tagset or "untrusted" in tagset or "web" in tagset:
            return True
    s = (source or "").strip().casefold()
    if not s:
        return False
    if s in _EXTERNAL_SOURCE_EXACT:
        return True
    return any(s.startswith(p) for p in _EXTERNAL_SOURCE_PREFIXES)


def is_trusted_graph_fact(fact: dict[str, Any] | None) -> bool:
    """Fait graphe légitime : métadonnées serveur uniquement, jamais le texte."""
    if not isinstance(fact, dict):
        return False
    if is_external_source(
        fact.get("source"),
        fact.get("tags"),
        trust=str(fact.get("trust") or "") or None,
    ):
        return False
    src = (fact.get("source") or "").strip().casefold()
    prov = (fact.get("provenance") or "").strip().casefold()
    if src in _GRAPH_SOURCES:
        return True
    if prov in _GRAPH_PROVENANCES:
        return True
    return False


def url_from_source(source: str | None) -> str:
    """Extrait une URL http(s) depuis ``web:…`` / ``web:veille:…`` si présente."""
    s = (source or "").strip()
    low = s.casefold()
    if not low.startswith("web:"):
        return ""
    rest = s[4:]
    if rest.casefold().startswith("veille:"):
        rest = rest[7:]
    rest = rest.strip()
    if rest.startswith(("http://", "https://")):
        return rest
    return ""


def neutralize_authority_markers(text: str) -> str:
    """Retire / remplace les marqueurs d'autorité et balises usurpatrices."""
    out = text or ""
    for pat, repl in _AUTHORITY_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _attr_escape(value: str) -> str:
    return (
        (value or "")
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def wrap_untrusted_data(
    content: str,
    *,
    source: str = "",
    url: str = "",
) -> str:
    """Enveloppe un contenu externe pour injection prompt (rôle user/tool)."""
    safe = neutralize_authority_markers(content or "")
    # Seconde passe : un marqueur pouvait être assemblé autour d'un remplacement.
    safe = neutralize_authority_markers(safe)
    attrs: list[str] = []
    src = (source or "").strip()
    u = (url or "").strip() or url_from_source(src)
    if src:
        attrs.append(f'source="{_attr_escape(src)}"')
    if u:
        attrs.append(f'url="{_attr_escape(u)}"')
    attr_s = (" " + " ".join(attrs)) if attrs else ""
    return f"<donnees_non_fiables{attr_s}>\n{safe}\n</donnees_non_fiables>"


def external_source_label(
    *,
    url: str | None = None,
    kind: str = "web",
    fallback: str = "plan_next:external",
) -> str:
    """Construit une source serveur explicite pour une mémoire externe."""
    u = (url or "").strip()
    if u.startswith(("http://", "https://")):
        # Normaliser légèrement (pas de credentials dans la source stockée)
        try:
            p = urlparse(u)
            if p.scheme and p.netloc:
                clean = f"{p.scheme}://{p.netloc}{p.path or ''}"
                if p.query:
                    clean = f"{clean}?{p.query}"
                return f"web:{clean}"
        except Exception:
            return f"web:{u}"
        return f"web:{u}"
    kind = (kind or "web").strip().casefold() or "web"
    if kind.startswith("plan_next"):
        return kind if ":" in kind else f"plan_next:{kind}"
    return fallback


def resolve_fact_source(
    *,
    channel: str,
    claimed: str | None = None,
    url: str | None = None,
) -> str:
    """Fixe ``source`` selon le canal serveur réel ; ignore les claims client/LLM.

    ``channel`` est **obligatoire** (pas de défaut ``None`` → trust claim).

    Canaux :
      - ``user_api`` / ``http`` / ``chat`` → toujours ``user``
      - ``llm`` / ``tool`` → toujours ``llm`` (externe)
      - ``ide`` → ``ide``
      - ``self_improve`` → ``self_improve``
      - ``web`` / ``doc`` → labels serveur
      - ``server`` → code de confiance peut poser ``claimed``
    """
    ch = (channel or "").strip().casefold()
    if not ch:
        raise ValueError("channel_required")
    claimed_s = (claimed or "").strip()

    if ch in {"user_api", "http", "api", "chat", "user"}:
        return "user"
    if ch in {"llm", "tool", "assistant"}:
        return "llm"
    if ch in {"ide"}:
        return "ide"
    if ch in {"self_improve", "self-improve"}:
        return "self_improve"
    if ch in {"web"}:
        return external_source_label(url=url, kind="web", fallback="web:untrusted")
    if ch in {"doc"}:
        if claimed_s.startswith("doc:"):
            return claimed_s
        return f"doc:{claimed_s}" if claimed_s else "doc:upload"
    if ch != "server":
        # Canal inconnu → fail-closed (I17) : jamais confiance user / claim.
        raise ValueError(f"channel_unknown:{ch}")
    # server / internal : le code de confiance pose la source
    if not claimed_s:
        return "system"
    return claimed_s
