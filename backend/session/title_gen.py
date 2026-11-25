"""Titre de conversation — LLM court à partir du 1er message user."""

from __future__ import annotations

import re
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import urlparse

_MAX_LEN = 72
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
_META_TAIL_RE = re.compile(
    r"(?i)\b("
    r"tu\s+peux(?:\s+en)?(?:\s+[ée]crire)?(?:\s+un)?\??|"
    r"peux[- ]tu.*|s'il\s+te\s+pla[îi]t|"
    r"merci|stp|please"
    r")\b.*$"
)

_SYSTEM = (
    "Tu inventes un titre court de conversation en français "
    "(3 à 7 mots), fidèle au premier message de l'utilisateur. "
    "Pas de guillemets, pas de ponctuation finale, pas de préfixe "
    "(ni « Titre : »), JAMAIS d'URL ni d'adresse e-mail. "
    "Exemples : « explore …/site-offre et mémorise » → « Mémoriser offres site » ; "
    "« mail de prospection site à x@y.com » → « Prospection site web ». "
    "Réponds uniquement par le titre."
)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="conv-title")


def submit_title(message: str) -> Future[str]:
    return _POOL.submit(generate_conversation_title, message)


def _url_label(url: str) -> str:
    try:
        p = urlparse(url)
        host = (p.netloc or "").removeprefix("www.")
        path = (p.path or "").strip("/")
        slug = path.split("/")[-1] if path else ""
        if slug and slug not in {"", "index.html", "index"}:
            slug = slug.replace("-", " ").replace("_", " ")
            if host:
                return f"{slug} ({host})"[:40]
            return slug[:40]
        return host[:40] or "lien web"
    except Exception:
        return "lien web"


def _strip_noise(text: str) -> str:
    t = (text or "").strip()
    t = _META_TAIL_RE.sub("", t).strip(" ,;—-?")
    t = re.sub(r"\s+", " ", t)
    return t


def fallback_title(message: str) -> str:
    """Titre déterministe : parse l'intention, sans coller l'URL brute."""
    raw = (message or "").strip()
    if not raw:
        return "Nouvelle conversation"

    line = raw.split("\n", 1)[0].strip()
    line = re.sub(r"\s+", " ", line)
    urls = _URL_RE.findall(line)
    without_urls = _URL_RE.sub(" ", line)
    without_urls = _strip_noise(without_urls)
    low = without_urls.casefold()

    # Errance web / mémorisation
    if re.search(r"(?i)\b(explore|errance|parcours|visite)\b", low) or (
        urls and re.search(r"(?i)\bm[eé]moris", low)
    ):
        label = _url_label(urls[0]) if urls else "page web"
        if re.search(r"(?i)\bm[eé]moris", low):
            title = f"Mémoriser {label}"
        else:
            title = f"Explorer {label}"
        return title[:_MAX_LEN]

    # Mail / prospection
    if re.search(r"(?i)\b(mail|e-?mail|courriel|prospection|relance)\b", low):
        if re.search(r"(?i)\bsite|wordpress|personnalis|offre", low):
            return "Prospection site web"
        if re.search(r"(?i)\brelance", low):
            return "Relance mail"
        return "Brouillon mail"

    # Mémoire / offres
    if re.search(r"(?i)\b(offre|offres|quelles?\s+offres)\b", low):
        return "Offres de sites"
    if re.search(r"(?i)\b(m[eé]moire|retenu|souviens)\b", low):
        return "Rappel mémoire"

    # Tri mail
    if re.search(r"(?i)\btri(?:er|e)?\s+(?:mes\s+)?mails?", low):
        return "Tri des mails"

    # Repli : texte sans URL, tronqué
    base = without_urls or (f"Lien {_url_label(urls[0])}" if urls else "")
    base = _strip_noise(base)
    if not base:
        return "Nouvelle conversation"
    if len(base) > _MAX_LEN:
        base = base[: _MAX_LEN - 1].rstrip() + "…"
    return base


def _clean(raw: str) -> str:
    t = (raw or "").strip().split("\n", 1)[0].strip()
    t = t.strip("«»\"'“”‘’").strip()
    t = re.sub(r"^(titre\s*[:\-–—]\s*)", "", t, flags=re.I).strip()
    t = _URL_RE.sub("", t)
    t = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;—-")
    if not t:
        return ""
    if len(t) > _MAX_LEN:
        t = t[: _MAX_LEN - 1].rstrip() + "…"
    return t


def generate_conversation_title(message: str) -> str:
    """Titre IA ; repli texte si LLM indispo / vide / colle une URL."""
    fb = fallback_title(message)
    text = (message or "").strip()
    if not text:
        return fb
    try:
        from input.models import client_for

        client, model = client_for("chitchat")
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": text[:800]},
            ],
            max_tokens=32,
            temperature=0.4,
            timeout=12.0,
        )
        choice = (resp.choices or [None])[0]
        content = (choice.message.content if choice and choice.message else "") or ""
        cleaned = _clean(content)
        # Rejeter un titre qui ressemble encore au dump brut / URL
        if not cleaned or _URL_RE.search(cleaned) or "@" in cleaned:
            return fb
        if cleaned.casefold() == text.casefold()[: len(cleaned)]:
            return fb
        return cleaned
    except Exception:
        return fb
