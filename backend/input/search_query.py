"""Reformulation d'une query web (phrase naturelle → mots-clés moteur).

Nettoyage déterministe avant et après le passage LLM. La réécriture n'est
gardée que si elle conserve les entités de la demande (sinon filet déterministe).
"""

from __future__ import annotations

import os
import re

_REWRITE_TIMEOUT = float(os.getenv("WEB_SEARCH_REWRITE_TIMEOUT", "12") or "12")
_REWRITE_ENABLED = (os.getenv("WEB_SEARCH_REWRITE", "1") or "1").strip() not in {
    "0",
    "false",
    "no",
    "off",
}

# Mots-outils. Une requête « dernières actualités X » perd le fluff, pas X.
_STOPWORDS = frozenset(
    """
    le la les de des du un une et en au aux pour dans sur avec sans que qui
    est sont pas plus par ce cette ces mon ma mes ne ou où quoi comment
    quand pourquoi aussi très tout tous toute toutes je tu il elle on nous
    vous ils elles son sa ses leur leurs d l y se à a the of to for from
    by about this that these those was were are you your our
    comme mais donc alors entre chez vers sous dans tout
    """.split()
)
_FLUFF_WORDS = frozenset(
    {
        "actualite",
        "actualité",
        "actualites",
        "actualités",
        "derniere",
        "dernière",
        "dernieres",
        "dernières",
        "dernier",
        "derniers",
        "latest",
        "news",
        "recent",
        "recente",
        "récente",
        "recentes",
        "récentes",
        "recents",
        "récents",
        "please",
        "stp",
        "cherche",
        "chercher",
        "recherche",
        "rechercher",
        "trouve",
        "trouver",
        "google",
        "search",
        "rapport",
        "report",
        "veille",
        "synthese",
        "synthèse",
        "peux-tu",
        "pourrais-tu",
    }
)
# Fluff générique seulement. « recherche opérationnelle » garde « recherche » :
# c'est le sujet, pas une formule de politesse.
_FLUFF_RE = re.compile(
    r"(?i)\b(?:"
    r"actualit[ée]s?|derni[eè]res?|derniers?|latest|news|r[eé]centes?|"
    r"s'il\s+te\s+pla[iî]t|s'il\s+vous\s+pla[iî]t|stp|please|"
    r"peux[-\s]?tu|pourrais[-\s]?tu|tu\s+peux|tu\s+pourrais|"
    r"sur\s+(?:le\s+)?(?:web|internet)|"
    r"notes?\s+de\s+recherche|avec\s+sources?"
    r")\b"
)
_LEADING_VERB_RE = re.compile(
    r"(?i)^(?:cherche(?:r|z)?|trouve(?:r|-moi|z)?|google|search)\s+"
)
_TOKEN_RE = re.compile(
    r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]+(?:[-'][0-9A-Za-zÀ-ÖØ-öø-ÿ]+)*"
)
_FR_HINTS = frozenset(
    """
    le la les de des du un une et en au aux pour dans sur avec sans que qui
    est sont pas plus par ce cette ces mon ma mes ne ou où quoi comment
    quand pourquoi aussi très tout je tu il elle nous vous cherche trouver
    météo meteo prévisions previsions aujourd hui bulletin où
    des dans pour avec
    """.split()
)
_EN_HINTS = frozenset(
    """
    the and or of to for in on with from by about what where when how why
    latest news search find please this that these those today weather
    forecast are was were you your release
    """.split()
)


def _rewrite_system(lang: str, today: str) -> str:
    langue = "français" if lang == "fr" else "anglais"
    return (
        "Tu reformules une demande utilisateur en UNE query de moteur de recherche.\n"
        "Réponds UNIQUEMENT avec la query (mots-clés), sans guillemets, sans phrase, sans markdown.\n"
        "Garde la langue du sujet (FR ou EN). 3 à 12 mots utiles. Pas de politesse.\n"
        "Conserve les entités importantes (noms propres, lieux, produits, sigles, années utiles).\n"
        "N'ajoute pas d'année si elle n'est pas dans la demande.\n"
        f"Date du jour : {today}. Langue détectée : {langue}."
    )


def _today_iso() -> str:
    try:
        from core.horloge import maintenant

        return maintenant().date().isoformat()
    except Exception:
        from datetime import date

        return date.today().isoformat()


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text or "")


def _is_fluff_token(token: str) -> bool:
    return token.casefold() in _FLUFF_WORDS


def _is_stopword(token: str) -> bool:
    return token.casefold() in _STOPWORDS


def content_tokens(text: str) -> list[str]:
    """Mots porteurs : ni mots-outils, ni fluff, ni mots d'une lettre."""
    out: list[str] = []
    for token in _tokens(text):
        low = token.casefold()
        if _is_fluff_token(token) or _is_stopword(token):
            continue
        if any(ch.isdigit() for ch in token) or (len(token) >= 2 and token.isupper()):
            out.append(low)
            continue
        if "-" in token and len(low) >= 3:
            out.append(low)
            continue
        if len(low) >= 3:
            out.append(low)
    return out


def anchor_tokens(text: str) -> set[str]:
    """Entités qu'une réécriture doit garder.

    Années, sigles, mots à trait d'union, capitales internes. S'il n'y en a
    pas, les deux mots porteurs les plus longs (évite un hors-sujet total).
    """
    parts = _tokens(text)
    anchors: list[str] = []
    for index, token in enumerate(parts):
        low = token.casefold()
        if _is_fluff_token(token) or _is_stopword(token):
            continue
        if any(ch.isdigit() for ch in token) or "-" in token or (
            len(token) >= 2 and token.isupper()
        ):
            anchors.append(low)
            continue
        if token[:1].isupper() and index > 0:
            anchors.append(low)
    if anchors:
        return set(anchors)
    ranked = sorted(set(content_tokens(text)), key=len, reverse=True)
    return set(ranked[:2])


def rewrite_keeps_anchors(source: str, rewritten: str) -> bool:
    """True si la query réécrite contient encore les entités de l'originale."""
    blob = (rewritten or "").casefold()
    if not blob:
        return False
    return all(token in blob for token in anchor_tokens(source))


def clean_search_query(text: str) -> str:
    """Retire le fluff (« actualités », « dernières », politesse) s'il reste une entité."""
    raw = re.sub(r"[«»\"'`]", " ", (text or "").strip())
    raw = re.sub(r"\s+", " ", raw).strip(" ?.!,;:")
    if not raw:
        return ""
    stripped = _FLUFF_RE.sub(" ", raw)
    stripped = re.sub(r"\s+", " ", stripped).strip(" ?.!,;:|-")
    stripped = _LEADING_VERB_RE.sub("", stripped).strip()
    words = stripped.split()
    while words and _is_stopword(words[0]):
        words.pop(0)
    while words and _is_stopword(words[-1]):
        words.pop()
    cleaned = " ".join(words).strip()
    if content_tokens(cleaned):
        if len(words) > 14:
            cleaned = " ".join(words[:14])
        return cleaned[:300]
    # Que du fluff : on garde la forme courte d'origine plutôt qu'une query vide.
    return raw[:300]


def detect_search_language(text: str) -> str:
    """« fr » par défaut, « en » si les indices anglais l'emportent."""
    fr = 0
    en = 0
    for token in _tokens(text):
        low = token.casefold()
        if low in _FR_HINTS:
            fr += 1
        if low in _EN_HINTS:
            en += 1
        if re.search(r"[àâäéèêëïîôùûüçœ]", low):
            fr += 2
    if en > fr and en > 0:
        return "en"
    return "fr"


def _env_region(name: str, default: str) -> str:
    return (os.getenv(name) or default).strip() or default


def resolve_search_region(text: str) -> tuple[str, str]:
    """(région pays-langue, langue). fr-fr par défaut ; us-en si l'anglais domine.

    WEB_SEARCH_REGION_FROM_LANG=0 force WEB_SEARCH_REGION quelle que soit la langue.
    """
    lang = detect_search_language(text)
    locked = (os.getenv("WEB_SEARCH_REGION_FROM_LANG", "1") or "1").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }
    region_fr = _env_region("WEB_SEARCH_REGION", "fr-fr")
    if locked or lang != "en":
        return region_fr, lang
    return _env_region("WEB_SEARCH_REGION_EN", "us-en"), lang


def deterministic_search_query(message: str | None, query: str | None = None) -> str:
    """Filet sans LLM : query parse ou message nettoyé."""
    q = (query or "").strip()
    if q and len(q.split()) <= 14 and not re.search(
        r"(?i)^\s*(?:tu\s+)?(?:peux|pourrais)", q
    ):
        return clean_search_query(q)[:300]
    text = (message or query or "").strip()
    if not text:
        return ""
    try:
        from input.parse_guard import _extract_search_query

        return clean_search_query(_extract_search_query(text))[:300]
    except Exception:
        return clean_search_query(text)[:300]


def _needs_llm_rewrite(fallback: str, message: str | None = None) -> bool:
    """Évite un appel Ollama si la query déterministe est déjà exploitable."""
    fb = (fallback or "").strip()
    if not fb:
        return bool((message or "").strip())
    # Mots-clés déjà propres (fast_path / extract) → pas de 2e LLM
    if len(fb.split()) <= 12 and not re.search(
        r"(?i)(?:tu\s+)?(?:peux|pourrais)|[?？]", fb
    ):
        return False
    return True


def rewrite_search_query(message: str | None, query: str | None = None) -> str:
    """Query courte pour les moteurs. LLM seulement si le filet n'est pas assez propre."""
    source = (message or query or "").strip()
    fallback = deterministic_search_query(message, query)
    if not fallback:
        fallback = clean_search_query(source)
    if not _REWRITE_ENABLED:
        return fallback
    if not _needs_llm_rewrite(fallback, message):
        return fallback
    user_bits = []
    if message and message.strip():
        user_bits.append(f"Message: {message.strip()[:500]}")
    if query and query.strip() and query.strip() != (message or "").strip():
        user_bits.append(f"Query parse: {query.strip()[:300]}")
    if fallback:
        user_bits.append(f"Query nettoyée: {fallback[:300]}")
    if not user_bits:
        return fallback
    lang = detect_search_language(source or fallback)
    today = _today_iso()
    try:
        from input.ollama_chat import ollama_chat

        raw = ollama_chat(
            [
                {"role": "system", "content": _rewrite_system(lang, today)},
                {"role": "user", "content": "\n".join(user_bits)},
            ],
            role="parse",
            temperature=0.0,
            think=False,
            timeout=max(3.0, min(_REWRITE_TIMEOUT, 8.0)),
            skip_mode_switch=True,
        )
        line = (raw or "").strip().splitlines()[0].strip().strip("\"'`")
        line = clean_search_query(line)
        # Refuse dump JSON / phrases trop longues / entités perdues
        if not line or line.startswith("{") or len(line) > 200:
            return fallback
        if len(line.split()) > 18:
            return fallback
        if not rewrite_keeps_anchors(source or fallback, line):
            return fallback
        return line[:300]
    except Exception:
        return fallback
