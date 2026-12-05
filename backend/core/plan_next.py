"""Planification déterministe : le résultat d'un tool déduit l'outil suivant.

Aucun LLM ici : rules pures sur les résultats tools. Chaque rule renvoie
une liste d'étapes (tool + args partiels) ; dispatch les exécute en s'arrêtant
dès qu'un outil est déjà passé (pas de boucles) et avec un budget d'étapes.
"""

from __future__ import annotations

import os
import re

# URLs impropres à une lecture de page (images, vidéo, réseaux).
# Les PDF passent : read_page les extrait avec pypdf.
_JUNK_URL_RE = re.compile(
    r"\.(jpe?g|png|gif|svg|webp|zip|gz|mp[34]|webm)(\?|$)|"
    r"(youtube\.com|youtu\.be|twitter\.com|x\.com|facebook\.com|instagram\.com|tiktok\.com)/",
    re.I,
)


def _auto_remember_enabled() -> bool:
    # Défaut 0 (H3) : mémoriser une page web sans HITL ouvre une injection
    # indirecte persistante. Activer explicitement via PLAN_NEXT_AUTO_REMEMBER=1.
    return os.getenv("PLAN_NEXT_AUTO_REMEMBER", "0").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
        "",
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


def _pdf_digest(result: dict, *, max_chars: int = 900) -> str | None:
    """Résumé court d'une facture / OCR pour create_memory."""
    from memory.trust import neutralize_authority_markers

    rows = [r for r in (result.get("data") or []) if isinstance(r, dict)]
    parts: list[str] = []
    if rows:
        r0 = rows[0]
        for key in (
            "title",
            "vendor",
            "invoice_number",
            "amount",
            "date",
            "text",
            "content",
            "excerpt",
        ):
            val = r0.get(key)
            if val is None or val == "":
                continue
            parts.append(f"{key}: {val}" if key != "text" else str(val))
    if not parts:
        err = result.get("error")
        if err:
            return None
        # fallback : champs top-level
        for key in ("title", "vendor", "amount", "text", "content"):
            if result.get(key):
                parts.append(str(result[key]))
    if not parts:
        return None
    text = " | ".join(str(p) for p in parts)
    text = " ".join(text.split())
    if len(text) < 40:
        return None
    return neutralize_authority_markers(text[:max_chars])


def _page_digest_from_result(
    result: dict, *, max_chars: int = 900
) -> tuple[str, str] | None:
    """Retourne ``(digest_neutralisé, url)`` ou None si trop court."""
    from memory.trust import neutralize_authority_markers

    rows = [r for r in (result.get("data") or []) if isinstance(r, dict)]
    if not rows:
        return None
    r0 = rows[0]
    title = (r0.get("title") or "").strip()
    text = (r0.get("text") or "").strip()
    url = (r0.get("url") or "").strip()
    if len(text) < 80:
        return None
    head = f"{title} — " if title else ""
    body = f"{head}{text}"
    if url:
        body = f"{body} (source: {url})"
    digest = neutralize_authority_markers(" ".join(body.split())[:max_chars])
    return digest, url


def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().lower() in {"1", "true", "yes", "oui", "on"}


def _chain_send_to(result: dict, args: dict | None) -> str:
    args = args or {}
    for key in ("auto_send_to", "to"):
        for src in (result, args):
            val = (src.get(key) or "").strip() if isinstance(src, dict) else ""
            if val and "@" in val:
                return val
    return ""


def plan_next(task: str, result: dict, args: dict | None = None) -> list[dict]:
    """Résultat d'un tool → étapes suivantes déduites (↑ = déterministe).

    Règle 1 — déduction sans réponse → recall_memory sur les symboles.
    Règle 2 — web_search OK → lecture des 2 premières pages lisibles.
    Règle 3 — page / PDF / OCR OK → create_memory court (si PLAN_NEXT_AUTO_REMEMBER).
    Règle 4 — facture multi-instructions : generate → finalize → send (flags args).
    """
    args = args or {}

    # —— Chaîne facture (prioritaire sur create_memory) ——
    if task == "generate_invoice_pdf" and result.get("ok"):
        num = (result.get("invoice_number") or "").strip()
        auto_fin = _truthy(result.get("auto_finalize")) or _truthy(
            args.get("auto_finalize")
        )
        send_to = _chain_send_to(result, args)
        if auto_fin and num.upper().startswith("BR-") and result.get("draft"):
            step_args: dict = {"invoice_number": num}
            if send_to:
                step_args["auto_send_to"] = send_to
                step_args["to"] = send_to
            return [{"task": "finalize_invoice_draft", "args": step_args}]
        # Pas de finalisation demandée mais envoi → envoyer le BR tel quel
        if send_to and num:
            return [
                {
                    "task": "send_invoice",
                    "args": {"invoice_number": num, "to": send_to},
                }
            ]

    if task == "finalize_invoice_draft" and result.get("ok"):
        num = (result.get("invoice_number") or "").strip()
        send_to = _chain_send_to(result, args)
        if send_to and num:
            return [
                {
                    "task": "send_invoice",
                    "args": {"invoice_number": num, "to": send_to},
                }
            ]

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
        # 0 par défaut : read_page ×2 + narrate LLM = timeouts CPU fréquents
        try:
            n_pages = int(os.getenv("WEB_SEARCH_READ_PAGES", "0") or "0")
        except ValueError:
            n_pages = 0
        n_pages = max(0, min(n_pages, 2))
        if n_pages <= 0:
            return []
        return [
            {
                "task": "read_page",
                "args": {"url": url, "max_chars": 4000},
            }
            for url in _readable_urls(result, n_pages)
        ]

    if task == "read_page" and result.get("ok") and _auto_remember_enabled():
        from memory.trust import external_source_label

        digested = _page_digest_from_result(result)
        if digested:
            digest, url = digested
            return [
                {
                    "task": "create_memory",
                    "args": {
                        "content": digest,
                        "tags": ["plan_next", "web", "external"],
                        "source": external_source_label(
                            url=url, fallback="plan_next:read_page"
                        ),
                        "confiance": 0.7,
                    },
                }
            ]

    if task in {"read_pdf_invoice", "ocr_pdf"} and result.get("ok") and _auto_remember_enabled():
        digest = _pdf_digest(result)
        if digest:
            tag = "pdf" if task == "read_pdf_invoice" else "ocr"
            return [
                {
                    "task": "create_memory",
                    "args": {
                        "content": digest,
                        "tags": ["plan_next", tag, "external"],
                        "source": f"plan_next:{task}",
                        "confiance": 0.75,
                    },
                }
            ]

    if task == "generate_invoice_pdf" and result.get("ok") and _auto_remember_enabled():
        from memory.trust import neutralize_authority_markers

        num = result.get("invoice_number") or "?"
        client = result.get("client") or "client"
        ttc = result.get("total_ttc")
        uri = result.get("media_uri") or ""
        digest = f"Facture {num} pour {client}"
        if ttc is not None:
            digest += f" — {ttc} € TTC"
        if uri:
            digest += f" ({uri})"
        digest = neutralize_authority_markers(digest)
        return [
            {
                "task": "create_memory",
                "args": {
                    "content": digest,
                    "tags": ["plan_next", "facture", "invoice", "external"],
                    "source": "plan_next:generate_invoice_pdf",
                    "confiance": 0.85,
                },
            }
        ]

    return []
