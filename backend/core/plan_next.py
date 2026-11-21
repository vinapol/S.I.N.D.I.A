"""Planification déterministe : le résultat d'un tool déduit l'outil suivant.

Aucun LLM ici : rules pures sur les résultats tools. Chaque règle renvoie
une liste d'étapes (tool + args partiels) ; dispatch les exécute en s'arrêtant
dès qu'un outil est déjà passé (pas de boucles) et avec un budget d'étapes.
"""

from __future__ import annotations

import re

# URLs impropres à une lecture de page (binaires, agrégateurs, images…)
_JUNK_URL_RE = re.compile(
    r"\.(pdf|jpe?g|png|gif|svg|webp|zip|gz|mp[34]|webm)(\?|$)|"
    r"(youtube\.com|youtu\.be|twitter\.com|x\.com|facebook\.com|instagram\.com|tiktok\.com)/",
    re.I,
)


def _readable_urls(result: dict, limit: int) -> list[str]:
    urls: list[str] = []
    for row in result.get("data") or []:
        url = (row.get("url") or "").strip() if isinstance(row, dict) else ""
        if not url.startswith(("http://", "https://")):
            continue
        if _JUNK_URL_RE.search(url):
            continue
        if url not in urls:
            urls.append(url)
        if len(urls) >= limit:
            break
    return urls


def plan_next(task: str, result: dict) -> list[dict]:
    """Résultat d'un tool → étapes suivantes déduites (↑ = déterministe).

    Règle 1 — une déduction sans réponse (belongs=False, monde clos) envoie
    d'abord chercher un fait stocké parlant des mêmes symboles : mieux vaut
    « je ne sais pas, mais voici ce que je sais de Napoléon » qu'un « Non » sec.

    Règle 2 — une recherche web aboutie déclenche la lecture des 3 premières
    pages lisibles (les snippets seuls ne suffisent pas à répondre).
    """
    if task in {"deduce_membership", "deduce_pair"}:
        if result.get("ok") and not result.get("belongs"):
            element = result.get("element") or result.get("left_el") or ""
            target = result.get("set_name") or result.get("rel_name") or ""
            if element and target:
                return [
                    {
                        "task": "recall_memory",
                        "args": {"query": f"{element} {target}"},
                    }
                ]

    if task == "web_search" and result.get("ok"):
        return [
            {"task": "read_page", "args": {"url": url}}
            for url in _readable_urls(result, 3)
        ]

    return []
