"""Apprentissage mail → poids sur element ∈ {promo, utile, incertain}.

À chaque tri : extraire les mots importants (stockés en meta.keywords).
Au feedback (apply / override) : attribuer / ajuster les poids graphe.
"""

from __future__ import annotations

import os
import re
from typing import Any

from core.relations_store import bump_instance, get_instance_poids, get_graph, norm_symbol

MAIL_SETS = frozenset({"promo", "utile", "incertain"})

DELTA_SUCCESS = 0.15
DELTA_ERROR = -0.25
DELTA_CORRECTION = 0.15
SCORE_K = 0.08
MAX_KEYWORDS = 8
MAX_SUBJECT_UNIGRAMS = 4

_GENERIC_LOCAL = frozenset(
    {
        "noreply",
        "no_reply",
        "no-reply",
        "donotreply",
        "mailer",
        "newsletter",
        "news",
        "info",
        "contact",
        "support",
        "hello",
        "team",
        "notifications",
        "notification",
        "alerts",
        "alert",
        "mail",
        "email",
        "bounce",
        "postmaster",
        "reply",
        "msg",
        "messages",
    }
)

# Bruit lexical FR/EN + fragments TLD / UI mail
_STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "you",
        "your",
        "with",
        "from",
        "this",
        "that",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "not",
        "but",
        "all",
        "can",
        "our",
        "out",
        "what",
        "when",
        "how",
        "why",
        "who",
        "its",
        "his",
        "her",
        "they",
        "them",
        "been",
        "will",
        "just",
        "more",
        "than",
        "then",
        "also",
        "into",
        "over",
        "only",
        "some",
        "any",
        "new",
        "day",
        "off",
        "get",
        "got",
        "les",
        "des",
        "une",
        "un",
        "le",
        "la",
        "de",
        "du",
        "et",
        "en",
        "au",
        "aux",
        "pour",
        "par",
        "sur",
        "dans",
        "avec",
        "sans",
        "plus",
        "vous",
        "nous",
        "votre",
        "vos",
        "mon",
        "mes",
        "ces",
        "cet",
        "cette",
        "qui",
        "que",
        "dont",
        "est",
        "sont",
        "pas",
        "mail",
        "email",
        "re",
        "fw",
        "fwd",
        "bonjour",
        "bonsoir",
        "salut",
        "hello",
        "merci",
        "voici",
        "semaine",
        "chez",
        "avez",
        "entre",
        "avoir",
        "etre",
        "être",
        "fait",
        "faire",
        "tout",
        "tous",
        "toute",
        "toutes",
        "comme",
        "aussi",
        "encore",
        "apres",
        "après",
        "avant",
        "sous",
        "vers",
        "chez",
        "donc",
        "mais",
        "ou",
        "où",
        "car",
        "si",
        "ne",
        "ni",
        "y",
        "ca",
        "ça",
        "il",
        "elle",
        "on",
        "je",
        "tu",
        "ils",
        "elles",
        "son",
        "sa",
        "ses",
        "leur",
        "leurs",
        "ce",
        "ceux",
        "celle",
        "celles",
        "com",
        "net",
        "org",
        "www",
        "http",
        "https",
        "html",
        "please",
        "verify",
        "identity",
        "account",
        "click",
        "here",
        "view",
        "open",
        "read",
        "now",
        "today",
        "free",
        "best",
        "top",
        "year",
        "years",
        "month",
        "months",
        "week",
        "weeks",
        "time",
        "date",
        "2024",
        "2025",
        "2026",
        "2027",
    }
)

_WORD_RE = re.compile(r"[a-z0-9_]{3,}", re.I)
_SET_NAMES = frozenset({"promo", "utile", "incertain", "client", "contact", "projet"})
_TLD_FRAG = frozenset(
    {"com", "fr", "net", "org", "io", "co", "uk", "de", "eu", "app", "dev"}
)
_DIGITS_RE = re.compile(r"^\d+$")


def is_noise_keyword(sym: str) -> bool:
    """True si le symbole ne doit pas porter de poids métier."""
    s = norm_symbol(sym or "")
    if not s or len(s) < 3:
        return True
    if s in _STOP or s in _SET_NAMES or s in _TLD_FRAG or s in _GENERIC_LOCAL:
        return True
    if _DIGITS_RE.match(s):
        return True
    if len(s) <= 3 and s.isalpha():  # trop court / ambigu (web, new, day…)
        return True
    return False


def _domain_root(from_addr: str) -> str:
    m = re.search(r"@([\w.-]+)", from_addr or "")
    if not m:
        return ""
    host = m.group(1).casefold()
    parts = [
        p
        for p in host.split(".")
        if p and p not in _TLD_FRAG and p not in {"www"}
    ]
    if not parts:
        parts = [p for p in host.split(".") if p][:1]
    raw = parts[0] if parts else ""
    return norm_symbol(raw.replace("-", "_"))


def _local_part(from_addr: str) -> str:
    m = re.search(r"([\w.+-]+)@", from_addr or "")
    if not m:
        return ""
    local = m.group(1).casefold().replace(".", "_").replace("+", "_").replace("-", "_")
    base = local.split("_")[0]
    if base in _GENERIC_LOCAL or local in _GENERIC_LOCAL:
        return ""
    return norm_symbol(local)[:48]


def extract_important(
    *,
    from_addr: str = "",
    subject: str = "",
    snippet: str = "",
    limit: int = MAX_KEYWORDS,
) -> list[str]:
    """Mots / attributs saillants (domaine > local > unigrams sujet).

    ``snippet`` est ignoré volontairement (trop de bruit boilerplate).
    """
    _ = snippet  # réservé / compat signature
    out: list[str] = []
    seen: set[str] = set()

    def push(sym: str) -> None:
        s = norm_symbol(sym or "")
        if not s or s in seen:
            return
        seen.add(s)
        out.append(s)

    dom = _domain_root(from_addr)
    if dom and dom not in _STOP and dom not in _TLD_FRAG and not _DIGITS_RE.match(dom):
        push(dom)
    loc = _local_part(from_addr)
    if loc and not is_noise_keyword(loc):
        push(loc)

    n_subj = 0
    for m in _WORD_RE.finditer((subject or "").casefold()):
        if n_subj >= MAX_SUBJECT_UNIGRAMS or len(out) >= limit:
            break
        tok = norm_symbol(m.group(0))
        if is_noise_keyword(tok) or tok in seen:
            continue
        push(tok)
        n_subj += 1

    return out[:limit]


def score_from_weights(
    user_id: str, keywords: list[str]
) -> dict[str, Any]:
    """Lit les poids promo/utile/incertain pour les keywords → delta score + reasons."""
    w_promo = 0.0
    w_utile = 0.0
    w_inc = 0.0
    reasons: list[str] = []
    details: list[dict[str, Any]] = []
    clean = [k for k in keywords if not is_noise_keyword(k)]

    for kw in clean:
        for ens in ("promo", "utile", "incertain"):
            p = get_instance_poids(user_id, kw, ens)
            if p is None:
                continue
            details.append({"element": kw, "set_name": ens, "poids": p})
            if ens == "promo":
                w_promo += p
                reasons.append(f"poids: {kw}∈promo ×{p:.2f}")
            elif ens == "utile":
                w_utile += p
                reasons.append(f"poids: {kw}∈utile ×{p:.2f}")
            else:
                w_inc += p
                reasons.append(f"poids: {kw}∈incertain ×{p:.2f}")

    delta = SCORE_K * (w_utile - w_promo)
    delta = max(-0.6, min(0.6, delta))
    return {
        "delta": round(delta, 4),
        "w_promo": w_promo,
        "w_utile": w_utile,
        "w_incertain": w_inc,
        "reasons": reasons[:8],
        "details": details,
        "force_incertain": bool(
            w_inc > 0 and w_inc >= w_promo and w_inc >= w_utile and abs(delta) < 0.2
        ),
    }


def learn_from_success(
    user_id: str,
    keywords: list[str],
    guess: str,
) -> dict[str, Any]:
    """Apply sans override : bump(+0.15) keywords ∈ guess."""
    ens = (guess or "").strip().casefold()
    clean = [k for k in keywords if not is_noise_keyword(k)]
    if ens not in MAIL_SETS or not clean:
        return {"ok": False, "error": "guess ou keywords invalides", "bumps": []}
    bumps = []
    errors = []
    for kw in clean:
        r = bump_instance(user_id, kw, ens, DELTA_SUCCESS)
        if r.get("ok"):
            bumps.append(r)
        else:
            errors.append(r.get("error") or "bump failed")
    return {
        "ok": bool(bumps) or not clean,
        "ensemble": ens,
        "bumps": bumps,
        "errors": errors[:5],
    }


def learn_from_correction(
    user_id: str,
    keywords: list[str],
    old_guess: str,
    new_guess: str,
) -> dict[str, Any]:
    """Override A→B : -0.25 sur A, +0.15 sur B."""
    a = (old_guess or "").strip().casefold()
    b = (new_guess or "").strip().casefold()
    clean = [k for k in keywords if not is_noise_keyword(k)]
    if b not in MAIL_SETS or not clean:
        return {"ok": False, "error": "new_guess ou keywords invalides", "bumps": []}
    bumps = []
    if a in MAIL_SETS and a != b:
        for kw in clean:
            r = bump_instance(user_id, kw, a, DELTA_ERROR)
            if r.get("ok"):
                bumps.append(r)
    for kw in clean:
        r = bump_instance(user_id, kw, b, DELTA_CORRECTION)
        if r.get("ok"):
            bumps.append(r)
    return {"ok": True, "from": a, "to": b, "bumps": bumps}


def purge_noise_weights(user_id: str) -> dict[str, Any]:
    """Supprime les ∈ promo|utile|incertain dont l'élément est du bruit."""
    from memory.relations_manage import delete_instance

    removed: list[str] = []
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e), "removed": []}
    for w in g.get("instances_weighted") or []:
        ens = (w.get("set_name") or "").strip()
        el = (w.get("element") or "").strip()
        if ens not in MAIL_SETS:
            continue
        if not is_noise_keyword(el):
            continue
        r = delete_instance(user_id, el, ens)
        if r.get("ok"):
            removed.append(f"{el}∈{ens}")
    # Fallback frozenset sans poids
    if not g.get("instances_weighted"):
        for el, ens in g.get("instances") or set():
            if ens not in MAIL_SETS or not is_noise_keyword(el):
                continue
            r = delete_instance(user_id, el, ens)
            if r.get("ok"):
                removed.append(f"{el}∈{ens}")
    return {"ok": True, "removed": removed, "count": len(removed)}


def mark_item_learned(conn: Any, user_id: str, item_id: str) -> None:
    conn.execute(
        """
        UPDATE mail_triage
        SET meta = coalesce(meta, '{}'::jsonb) || '{"learned": true}'::jsonb
        WHERE user_id = %s AND id = %s
        """,
        (user_id, item_id),
    )


def auto_apply_enabled() -> bool:
    return os.getenv("MAIL_AUTO_APPLY", "1").strip().lower() not in (
        "",
        "0",
        "false",
        "False",
        "off",
    )


def auto_apply_min_score() -> float:
    try:
        return float(os.getenv("MAIL_AUTO_APPLY_MIN_SCORE", "0.55"))
    except ValueError:
        return 0.55


def is_confident_guess(guess: str, score: float | None) -> bool:
    """Assez sûr pour auto-apply Gmail (2C)."""
    g = (guess or "").strip().casefold()
    if g not in {"promo", "utile"}:
        return False
    try:
        s = float(score if score is not None else 0)
    except (TypeError, ValueError):
        return False
    thr = auto_apply_min_score()
    if g == "promo":
        return s <= -thr
    return s >= thr
