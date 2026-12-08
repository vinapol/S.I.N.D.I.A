"""Kill switches et budgets d'auto-amélioration."""

from __future__ import annotations

import os


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() not in ("", "0", "false", "no", "off")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


# Défaut OFF — non négociable (plan §B5).
SELF_IMPROVE_ENABLED = _flag("SELF_IMPROVE_ENABLED", "0")
SELF_IMPROVE_CRITIC_LLM = _flag("SELF_IMPROVE_CRITIC_LLM", "0")
SELF_IMPROVE_HITL_SELF_MODEL = _flag("SELF_IMPROVE_HITL_SELF_MODEL", "1")
# Scheduler de fond — second verrou (défaut OFF). Nécessite aussi ENABLED=1.
SELF_IMPROVE_SCHEDULER = _flag("SELF_IMPROVE_SCHEDULER", "0")
# Intervalle entre cycles (s) — 1 jour par défaut (D7).
SELF_IMPROVE_INTERVAL_S = _int("SELF_IMPROVE_INTERVAL_S", 86400)

# Rétention télémétrie (jours).
SELF_TRACES_TTL_DAYS = float(os.getenv("SELF_TRACES_TTL_DAYS", "30") or "30")
SELF_TRACES_DEFAULT_CONFIDENCE = float(
    os.getenv("SELF_TRACES_DEFAULT_CONFIDENCE", "0.85") or "0.85"
)

# Budgets quotidiens (S4–S7) — bornes dures. cycles=1 / jour (D7).
SELF_IMPROVE_MAX_CYCLES_PER_DAY = _int("SELF_IMPROVE_MAX_CYCLES_PER_DAY", 1)
SELF_IMPROVE_MAX_WEB_QUERIES = _int("SELF_IMPROVE_MAX_WEB_QUERIES", 20)
SELF_IMPROVE_MAX_IDE_MINUTES = _int("SELF_IMPROVE_MAX_IDE_MINUTES", 30)
SELF_IMPROVE_MAX_LLM_TOKENS = _int("SELF_IMPROVE_MAX_LLM_TOKENS", 50_000)

# Plafonds par faiblesse (recherche).
SELF_IMPROVE_MAX_QUERIES_PER_WEAKNESS = _int("SELF_IMPROVE_MAX_QUERIES_PER_WEAKNESS", 4)
SELF_IMPROVE_MAX_PAGES_PER_WEAKNESS = _int("SELF_IMPROVE_MAX_PAGES_PER_WEAKNESS", 6)

# L4 — boucle lexiques (autocritique → preuves web → forge). Défaut OFF.
SELF_IMPROVE_LEXICON_LOOP = _flag("SELF_IMPROVE_LEXICON_LOOP", "0")
SELF_IMPROVE_LEXICON_WEB_QUERIES = _int("SELF_IMPROVE_LEXICON_WEB_QUERIES", 3)


def is_enabled() -> bool:
    """Relecture dynamique (tests / flip env sans rechargement)."""
    return _flag("SELF_IMPROVE_ENABLED", "0")


def scheduler_enabled() -> bool:
    """Second verrou scheduler — relecture dynamique."""
    return _flag("SELF_IMPROVE_SCHEDULER", "0")


def interval_s() -> int:
    """Secondes entre cycles. ``0`` = pas d'attente (tests)."""
    return max(0, _int("SELF_IMPROVE_INTERVAL_S", 86400))


class UserIdRequired(ValueError):
    """user_id vide refusé — pas de seau « default » multi-utilisateur."""


def require_user_id(user_id: str | None) -> str:
    """Refuse uid vide ; jeton lié prioritaire (pas de spoof client sous auth)."""
    try:
        from auth.bind_user import peek_bound_user
        from auth.config import AUTH_ENABLED

        bound = peek_bound_user()
        if bound:
            return bound
        if AUTH_ENABLED:
            raise UserIdRequired("user_id_required")
    except UserIdRequired:
        raise
    except Exception:
        pass
    uid = (user_id or "").strip()
    if not uid:
        raise UserIdRequired("user_id_required")
    return uid


def critic_llm_enabled() -> bool:
    return _flag("SELF_IMPROVE_CRITIC_LLM", "0")


def hitl_self_model_required() -> bool:
    """Acceptation HITL des mises à jour du graphe de soi (stub flag)."""
    return _flag("SELF_IMPROVE_HITL_SELF_MODEL", "1")


def max_cycles_per_day() -> int:
    return _int("SELF_IMPROVE_MAX_CYCLES_PER_DAY", 1)


def max_web_queries() -> int:
    return _int("SELF_IMPROVE_MAX_WEB_QUERIES", 20)


def max_ide_minutes() -> int:
    return _int("SELF_IMPROVE_MAX_IDE_MINUTES", 30)


def max_llm_tokens() -> int:
    return _int("SELF_IMPROVE_MAX_LLM_TOKENS", 50_000)


def max_queries_per_weakness() -> int:
    return _int("SELF_IMPROVE_MAX_QUERIES_PER_WEAKNESS", 4)


def max_pages_per_weakness() -> int:
    return _int("SELF_IMPROVE_MAX_PAGES_PER_WEAKNESS", 6)


def lexicon_loop_enabled() -> bool:
    """Boucle L4 lexiques — relecture dynamique (nécessite aussi ENABLED)."""
    return _flag("SELF_IMPROVE_LEXICON_LOOP", "0")


def max_lexicon_web_queries() -> int:
    """Plafond requêtes web par cycle de boucle lexique (défaut 3)."""
    return max(0, _int("SELF_IMPROVE_LEXICON_WEB_QUERIES", 3))


def owner_user_id() -> str:
    """Propriétaire autorisé pour cycle run / decide (SELF_IMPROVE_USER_ID)."""
    return (
        (os.getenv("SELF_IMPROVE_USER_ID") or "").strip()
        or (os.getenv("CONSOLIDATION_USER_ID") or "").strip()
        or "moise"
    )


def is_owner_user(user_id: str | None) -> bool:
    try:
        return require_user_id(user_id) == owner_user_id()
    except UserIdRequired:
        return False


def refresh() -> None:
    """Resynchronise les constantes de module après un setenv (tests)."""
    global SELF_IMPROVE_ENABLED, SELF_IMPROVE_CRITIC_LLM, SELF_IMPROVE_HITL_SELF_MODEL
    global SELF_IMPROVE_SCHEDULER, SELF_IMPROVE_INTERVAL_S
    global SELF_TRACES_TTL_DAYS, SELF_TRACES_DEFAULT_CONFIDENCE
    global SELF_IMPROVE_MAX_CYCLES_PER_DAY, SELF_IMPROVE_MAX_WEB_QUERIES
    global SELF_IMPROVE_MAX_IDE_MINUTES, SELF_IMPROVE_MAX_LLM_TOKENS
    global SELF_IMPROVE_MAX_QUERIES_PER_WEAKNESS, SELF_IMPROVE_MAX_PAGES_PER_WEAKNESS
    global SELF_IMPROVE_LEXICON_LOOP, SELF_IMPROVE_LEXICON_WEB_QUERIES
    SELF_IMPROVE_ENABLED = is_enabled()
    SELF_IMPROVE_CRITIC_LLM = critic_llm_enabled()
    SELF_IMPROVE_HITL_SELF_MODEL = hitl_self_model_required()
    SELF_IMPROVE_SCHEDULER = scheduler_enabled()
    SELF_IMPROVE_INTERVAL_S = interval_s()
    SELF_TRACES_TTL_DAYS = float(os.getenv("SELF_TRACES_TTL_DAYS", "30") or "30")
    SELF_TRACES_DEFAULT_CONFIDENCE = float(
        os.getenv("SELF_TRACES_DEFAULT_CONFIDENCE", "0.85") or "0.85"
    )
    SELF_IMPROVE_MAX_CYCLES_PER_DAY = max_cycles_per_day()
    SELF_IMPROVE_MAX_WEB_QUERIES = max_web_queries()
    SELF_IMPROVE_MAX_IDE_MINUTES = max_ide_minutes()
    SELF_IMPROVE_MAX_LLM_TOKENS = max_llm_tokens()
    SELF_IMPROVE_MAX_QUERIES_PER_WEAKNESS = max_queries_per_weakness()
    SELF_IMPROVE_MAX_PAGES_PER_WEAKNESS = max_pages_per_weakness()
    SELF_IMPROVE_LEXICON_LOOP = lexicon_loop_enabled()
    SELF_IMPROVE_LEXICON_WEB_QUERIES = max_lexicon_web_queries()
