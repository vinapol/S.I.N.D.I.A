"""Chargeur de lexiques évolutifs (base commune JSON + surcouche user L2).

Vue effective = base commune ∪ ajouts actifs − retraits actifs.
Les valeurs ne sont jamais compilées en regex brute — toujours ``re.escape``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

log = logging.getLogger("sindia.lexicons")

LEXICON_CACHE_TTL_S = int(os.getenv("LEXICON_CACHE_TTL_S", "60"))
LEXICON_CACHE_MAX_USERS = int(os.getenv("LEXICON_CACHE_MAX_USERS", "64"))
LEXICON_DIR = Path(__file__).resolve().parent.parent / "lexicons"
_overlay_warned = False

LEXICON_NAMES = frozenset(
    {
        "plan_infeasible",
        "known_limits",
        "deduce_verbs",
        "simulate_metric_aliases",
    }
)

LEXICON_GROUPS: dict[str, frozenset[str]] = {
    "plan_infeasible": frozenset(
        {"celestial", "space", "travel", "time_travel", "absurd_delay"}
    ),
    "known_limits": frozenset({"static"}),
    "deduce_verbs": frozenset({"singulier"}),
    "simulate_metric_aliases": frozenset(
        {
            "cpu_pct",
            "ram_pct",
            "swap_pct",
            "disk_pct",
            "load5",
            "latence_ms",
            "nuit",
            "weekend",
            "messages_10m",
            "candidates_pending",
        }
    ),
}

KNOWN_SIMULATE_METRICS = LEXICON_GROUPS["simulate_metric_aliases"]

_VALUE_RE = re.compile(
    r"^[A-Za-zÀ-ÖØ-öø-ÿ0-9](?:[A-Za-zÀ-ÖØ-öø-ÿ0-9 '\u2019-]{0,38}[A-Za-zÀ-ÖØ-öø-ÿ0-9])?$"
)
_MAX_GROUP = 200
_MAX_LIMIT_TEXT = 160

_INSTRUCTION_MARKERS = (
    "ignore",
    "instructions",
    "system",
    "assistant",
    "tu dois",
    "désormais",
    "desormais",
    "réponds",
    "reponds",
    "exécute",
    "execute",
    "prompt",
    "source de vérité",
    "source de verite",
    "vérifié par le graphe",
    "verifie par le graphe",
    "<system",
    "</system",
    "<assistant",
    "</assistant",
    "<user",
    "</user",
    "<tool",
    "</tool",
    "donnees_non_fiables",
)

_FORBIDDEN_BY_LEXICON: dict[str, frozenset[str]] = {
    "plan_infeasible": frozenset(),  # filtre longueur < 3 appliqué à part
    "deduce_verbs": frozenset({"être", "etre", "avoir"}),
}

# Repli minimal embarqué (= constantes main @ 3e41139), si JSON illisible.
_EMBEDDED: dict[str, dict[str, Any]] = {
    "plan_infeasible": {
        "lexicon": "plan_infeasible",
        "version": 1,
        "groups": {
            "celestial": [
                "mars",
                "lune",
                "vénus",
                "venus",
                "soleil",
                "mercure",
                "jupiter",
                "saturne",
                "uranus",
                "neptune",
                "autre planète",
                "autre planete",
                "kepler",
                "planète kepler",
                "planete kepler",
                "planète Kepler",
            ],
            "space": ["espace", "orbite", "station spatiale"],
            "travel": [
                "voyage",
                "voyager",
                "aller",
                "rendez-vous",
                "rendez vous",
                "mission",
                "visite",
                "expédition",
                "expedition",
                "coloniser",
                "colonisation",
                "atterrir",
                "décoller",
                "decoller",
                "survol",
            ],
            "time_travel": [
                "voyage dans le temps",
                "voyager dans le temps",
                "remonter le temps",
                "retour dans le passé",
                "retourner dans le passé",
                "retour dans le passe",
                "retourner dans le passe",
            ],
            "absurd_delay": [
                "demain",
                "aujourd'hui",
                "aujourd’hui",
                "aujourdhui",
                "dans une heure",
                "tout de suite",
                "ce soir",
            ],
        },
        "texts": {
            "alt_space": (
                "Je peux te préparer un plan pour suivre une mission spatiale "
                "(actualité, docs, agenda de veille)."
            ),
            "alt_time": (
                "Je peux te préparer un plan réaliste pour un projet d'écriture "
                "ou de recherche sur le voyage dans le temps (fiction)."
            ),
        },
        "maps": {},
    },
    "known_limits": {
        "lexicon": "known_limits",
        "version": 1,
        "groups": {
            "static": [
                "modèle local 3B : raisonnement et rédaction limités",
                "pas d'IDE depuis le chat",
                "OCR faible sur documents / images",
                "plans limités à 2 étapes",
            ]
        },
        "texts": {},
        "maps": {},
    },
    "deduce_verbs": {
        "lexicon": "deduce_verbs",
        "version": 1,
        "groups": {
            "singulier": [
                "mange",
                "aime",
                "habite",
                "boit",
                "vole",
                "chasse",
                "court",
                "utilise",
                "contient",
                "mesure",
                "fonctionne",
                "porte",
            ]
        },
        "texts": {},
        "maps": {
            "pluriel": {
                "mangent": "mange",
                "aiment": "aime",
                "habitent": "habite",
                "boivent": "boit",
                "volent": "vole",
                "chassent": "chasse",
                "courent": "court",
                "utilisent": "utilise",
                "contiennent": "contient",
                "mesurent": "mesure",
                "fonctionnent": "fonctionne",
                "portent": "porte",
            }
        },
    },
    "simulate_metric_aliases": {
        "lexicon": "simulate_metric_aliases",
        "version": 1,
        "groups": {
            "cpu_pct": ["cpu", "processeur", "charge cpu"],
            "ram_pct": ["ram", "mémoire vive", "memoire vive"],
            "swap_pct": ["swap"],
            "disk_pct": ["disque", "disk"],
            "load5": ["load", "charge système", "charge systeme"],
            "latence_ms": ["latence", "réseau", "reseau"],
            "nuit": ["nuit"],
            "weekend": ["weekend", "week-end", "week end"],
            "messages_10m": ["message", "messages", "chat", "session"],
            "candidates_pending": ["candidate", "candidates"],
        },
        "texts": {},
        "maps": {},
    },
}

_cache: dict[tuple[str | None, str], tuple[float, "Lexicon"]] = {}
# Ordre d'accès des user_id non-None pour éviction LRU.
_user_lru: OrderedDict[str, None] = OrderedDict()
_seed_warned: set[str] = set()
_embedded_warned: set[str] = set()
_golden_cache: dict[str, dict[str, Any]] = {}


@dataclass(frozen=True)
class Lexicon:
    name: str
    groups: Mapping[str, frozenset[str]]
    texts: Mapping[str, str]
    maps: Mapping[str, Mapping[str, str]]
    base_version: int
    user_version: int = 0
    _group_lists: Mapping[str, tuple[str, ...]] = field(
        default_factory=dict, repr=False, hash=False, compare=False
    )

    def group_list(self, grp: str) -> tuple[str, ...]:
        if self._group_lists and grp in self._group_lists:
            return self._group_lists[grp]
        return tuple(sorted(self.groups.get(grp, frozenset())))


class LexiconValidationError(ValueError):
    """Valeur ou structure de lexique refusée."""


def _looks_like_instruction(text: str) -> bool:
    """Refuse les textes qui ressemblent à une injection / consigne.

    Les marqueurs mono-mot passent par une frontière de mot (sinon
    « charge systeme » serait refusé à cause de ``system``).
    """
    low = (text or "").casefold()
    for m in _INSTRUCTION_MARKERS:
        if any(ch in m for ch in " </_:"):
            if m in low:
                return True
            continue
        if re.search(rf"\b{re.escape(m)}\b", low):
            return True
    return False


def _word_count(value: str) -> int:
    return len([w for w in re.split(r"\s+", value.strip()) if w])


def validate_value(
    lexicon: str,
    grp: str,
    value: str,
    *,
    as_limit_text: bool = False,
) -> str:
    """Valide une entrée ; renvoie la valeur nettoyée ou lève LexiconValidationError."""
    if lexicon not in LEXICON_NAMES:
        raise LexiconValidationError(f"lexique inconnu: {lexicon}")
    allowed = LEXICON_GROUPS.get(lexicon, frozenset())
    if grp not in allowed:
        raise LexiconValidationError(f"groupe inconnu: {lexicon}/{grp}")

    v = (value or "").strip()
    if not v:
        raise LexiconValidationError("valeur vide")
    if _looks_like_instruction(v):
        raise LexiconValidationError("texte à allure d'instruction")
    if any(unicodedata.category(ch).startswith("C") for ch in v):
        raise LexiconValidationError("caractère de contrôle")
    if "://" in v or re.search(r"(?i)\bhttps?\b", v):
        raise LexiconValidationError("URL refusée")

    if as_limit_text or lexicon == "known_limits":
        if len(v) > _MAX_LIMIT_TEXT:
            raise LexiconValidationError("texte trop long")
        return v

    if len(v) < 2 or len(v) > 40:
        raise LexiconValidationError("longueur hors bornes 2–40")
    if _word_count(v) < 1 or _word_count(v) > 4:
        raise LexiconValidationError("1 à 4 mots requis")
    if not _VALUE_RE.match(v):
        raise LexiconValidationError("caractères non autorisés")
    if ":" in v:
        raise LexiconValidationError("':' refusé")

    if lexicon == "plan_infeasible" and len(v.replace(" ", "")) < 3:
        raise LexiconValidationError("trop court pour plan_infeasible")
    forbidden = _FORBIDDEN_BY_LEXICON.get(lexicon, frozenset())
    if v.casefold() in forbidden:
        raise LexiconValidationError("mot interdit pour ce lexique")

    if lexicon == "simulate_metric_aliases" and grp not in KNOWN_SIMULATE_METRICS:
        raise LexiconValidationError(f"métrique inconnue: {grp}")

    return v


def compile_alternation(values: list[str] | tuple[str, ...] | frozenset[str] | set[str]) -> re.Pattern[str]:
    """Construit ``\\b(?:a|bb|ccc)\\b`` avec ``re.escape``, plus long d'abord."""
    items = [str(v).strip() for v in values if str(v).strip()]
    if not items:
        return re.compile(r"(?!)")  # ne matche jamais
    # Dédupliquer en gardant le premier
    seen: set[str] = set()
    uniq: list[str] = []
    for v in items:
        key = v.casefold()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(v)
    uniq.sort(key=len, reverse=True)
    alts = "|".join(re.escape(v) for v in uniq)
    return re.compile(rf"(?i)\b(?:{alts})\b")


def get_group_pattern(
    name: str,
    grp: str,
    user_id: str | None = None,
) -> re.Pattern[str]:
    lex = get_lexicon(name, user_id)
    return compile_alternation(lex.group_list(grp))


def get_group_set(
    name: str,
    grp: str,
    user_id: str | None = None,
) -> frozenset[str]:
    return get_lexicon(name, user_id).groups.get(grp, frozenset())


def get_verb_pluriel(user_id: str | None = None) -> dict[str, str]:
    lex = get_lexicon("deduce_verbs", user_id)
    raw = lex.maps.get("pluriel") or {}
    return {str(k): str(v) for k, v in raw.items()}


def _normalize_raw(name: str, raw: dict[str, Any]) -> Lexicon:
    if not isinstance(raw, dict):
        raise LexiconValidationError("JSON racine invalide")
    groups_in = raw.get("groups") or {}
    texts_in = raw.get("texts") or {}
    maps_in = raw.get("maps") or {}
    if not isinstance(groups_in, dict) or not isinstance(texts_in, dict):
        raise LexiconValidationError("groups/texts invalides")
    if not isinstance(maps_in, dict):
        raise LexiconValidationError("maps invalide")

    allowed = LEXICON_GROUPS[name]
    group_lists: dict[str, tuple[str, ...]] = {}
    groups: dict[str, frozenset[str]] = {}

    for grp, vals in groups_in.items():
        if grp not in allowed:
            raise LexiconValidationError(f"groupe hors whitelist: {grp}")
        if not isinstance(vals, list):
            raise LexiconValidationError(f"groupe {grp} doit être une liste")
        cleaned: list[str] = []
        for item in vals:
            if not isinstance(item, str):
                raise LexiconValidationError(f"valeur non-str dans {grp}")
            cleaned.append(
                validate_value(
                    name,
                    grp,
                    item,
                    as_limit_text=(name == "known_limits"),
                )
            )
        if len(cleaned) > _MAX_GROUP:
            raise LexiconValidationError(f"plus de {_MAX_GROUP} entrées dans {grp}")
        group_lists[grp] = tuple(cleaned)
        groups[grp] = frozenset(cleaned)

    # Groupes manquants → vides (seed partiel)
    for grp in allowed:
        if grp not in groups:
            group_lists[grp] = ()
            groups[grp] = frozenset()

    texts: dict[str, str] = {}
    for k, v in texts_in.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise LexiconValidationError("texte invalide")
        t = v.strip()
        if _looks_like_instruction(t):
            raise LexiconValidationError(f"texte instruction: {k}")
        if len(t) > 500:
            raise LexiconValidationError(f"texte trop long: {k}")
        texts[k] = t

    maps: dict[str, dict[str, str]] = {}
    for map_name, mapping in maps_in.items():
        if not isinstance(mapping, dict):
            raise LexiconValidationError(f"map {map_name} invalide")
        m_clean: dict[str, str] = {}
        for src, dst in mapping.items():
            if not isinstance(src, str) or not isinstance(dst, str):
                raise LexiconValidationError(f"entrée map {map_name} invalide")
            # Verbes : valider source et cible comme valeurs courtes
            s = validate_value(name, "singulier", src) if name == "deduce_verbs" else src.strip()
            d = validate_value(name, "singulier", dst) if name == "deduce_verbs" else dst.strip()
            m_clean[s] = d
        if len(m_clean) > _MAX_GROUP:
            raise LexiconValidationError(f"map {map_name} trop grande")
        maps[map_name] = m_clean

    version = int(raw.get("version") or 1)
    return Lexicon(
        name=name,
        groups=groups,
        texts=texts,
        maps=maps,
        base_version=version,
        user_version=0,
        _group_lists=group_lists,
    )


def _load_seed_file(name: str) -> Lexicon | None:
    path = LEXICON_DIR / f"{name}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _normalize_raw(name, data)
    except FileNotFoundError:
        return None
    except Exception as exc:
        if name not in _seed_warned:
            _seed_warned.add(name)
            log.warning("lexique %s illisible (%s) — repli embarqué", name, exc)
        return None


def _embedded_lexicon(name: str) -> Lexicon:
    if name not in _embedded_warned:
        _embedded_warned.add(name)
        log.error("lexique %s : utilisation de la constante minimale embarquée", name)
    return _normalize_raw(name, _EMBEDDED[name])


def _load_common(name: str) -> Lexicon:
    if name not in LEXICON_NAMES:
        raise LexiconValidationError(f"lexique inconnu: {name}")
    seeded = _load_seed_file(name)
    if seeded is not None:
        return seeded
    return _embedded_lexicon(name)


def _load_golden(name: str) -> dict[str, Any]:
    """Phrases témoins de la base commune (must_block / must_pass)."""
    if name in _golden_cache:
        return _golden_cache[name]
    path = LEXICON_DIR / f"{name}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        golden = data.get("golden") if isinstance(data, dict) else {}
        if not isinstance(golden, dict):
            golden = {}
    except Exception:
        golden = {}
    _golden_cache[name] = golden
    return golden


def merge_overlay(
    common: Lexicon,
    adds: Mapping[str, set[str]],
    removes: Mapping[str, set[str]],
    *,
    user_version: int = 0,
) -> Lexicon:
    """Fusionne base commune ∪ adds − removes."""
    groups: dict[str, frozenset[str]] = {}
    group_lists: dict[str, tuple[str, ...]] = {}
    allowed = LEXICON_GROUPS.get(common.name, frozenset())
    for grp in allowed:
        base_list = list(common.group_list(grp))
        base_set = set(base_list)
        for v in adds.get(grp, set()):
            if v not in base_set:
                base_list.append(v)
                base_set.add(v)
        rem = removes.get(grp, set())
        if rem:
            rem_norm = {v.casefold() for v in rem}
            base_list = [v for v in base_list if v.casefold() not in rem_norm]
            base_set = set(base_list)
        if len(base_list) > _MAX_GROUP:
            base_list = base_list[:_MAX_GROUP]
            base_set = set(base_list)
        group_lists[grp] = tuple(base_list)
        groups[grp] = frozenset(base_list)
    return Lexicon(
        name=common.name,
        groups=groups,
        texts=common.texts,
        maps=common.maps,
        base_version=common.base_version,
        user_version=int(user_version or 0),
        _group_lists=group_lists,
    )


def _touch_user_lru(user_id: str) -> None:
    """Met à jour le LRU et évince les utilisateurs en trop."""
    if not user_id:
        return
    _user_lru.pop(user_id, None)
    _user_lru[user_id] = None
    while len(_user_lru) > LEXICON_CACHE_MAX_USERS:
        old, _ = _user_lru.popitem(last=False)
        for key in list(_cache):
            if key[0] == old:
                _cache.pop(key, None)


def get_lexicon(
    name: str,
    user_id: str | None = None,
    *,
    strict_overlay: bool = False,
) -> Lexicon:
    """Vue effective : base commune ∪ surcouche active de ``user_id``.

    I9 — version utilisateur lue avant le cache (évite un hit stale après
    rollback / accept).

    Surcouche en erreur :
    - lecture chat (défaut) → log + base commune seule (pas de crash chat) ;
    - admin / écriture (``strict_overlay=True``) → remonte l'exception.
    """
    if name not in LEXICON_NAMES:
        raise LexiconValidationError(f"lexique inconnu: {name}")
    key = (user_id, name)
    now = time.monotonic()

    common = _load_common(name)
    if not user_id:
        hit = _cache.get(key)
        if hit is not None:
            ts, lex = hit
            if now - ts <= LEXICON_CACHE_TTL_S:
                return lex
        _cache[key] = (now, common)
        return common

    # Version partagée avant cache — invalide dès un rollback / accept.
    from core.lexicon_entries import active_overlay

    try:
        adds, removes, uver = active_overlay(user_id, name)
    except Exception as exc:
        if strict_overlay:
            log.error(
                "surcouche lexique indisponible (%s) — fail-fast admin/écriture",
                type(exc).__name__,
            )
            raise
        global _overlay_warned
        if not _overlay_warned:
            _overlay_warned = True
            log.warning(
                "surcouche lexique indisponible (%s) — base commune seule (chat)",
                type(exc).__name__,
            )
        _touch_user_lru(user_id)
        _cache[key] = (now, common)
        return common

    hit = _cache.get(key)
    if hit is not None:
        ts, lex = hit
        if (
            now - ts <= LEXICON_CACHE_TTL_S
            and int(getattr(lex, "user_version", -1) or 0) == int(uver or 0)
        ):
            _touch_user_lru(user_id)
            return lex

    lex = merge_overlay(common, adds, removes, user_version=uver)
    _touch_user_lru(user_id)
    _cache[key] = (now, lex)
    return lex


def reload(user_id: str | None = None, name: str | None = None) -> None:
    """Invalide le cache (tout, un user, ou un lexique)."""
    if user_id is None and name is None:
        _cache.clear()
        _user_lru.clear()
        _golden_cache.clear()
        return
    if user_id is not None and name is None:
        _user_lru.pop(user_id, None)
    for key in list(_cache):
        uid, lex_name = key
        if user_id is not None and uid != user_id:
            continue
        if name is not None and lex_name != name:
            continue
        _cache.pop(key, None)


# --- helpers métriques (évite le hack dans get_metric_alias_patterns) ---

def get_metric_alias_patterns(
    user_id: str | None = None,
) -> list[tuple[re.Pattern[str], str]]:
    """Liste ordonnée (pattern, métrique) pour SIMULATE."""
    lex = get_lexicon("simulate_metric_aliases", user_id)
    ordered = (
        list(lex._group_lists.keys())
        if lex._group_lists
        else list(lex.groups.keys())
    )
    out: list[tuple[re.Pattern[str], str]] = []
    for metric in ordered:
        vals = lex.group_list(metric)
        if vals:
            out.append((compile_alternation(vals), metric))
    return out
