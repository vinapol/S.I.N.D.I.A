"""Personnalité d'écriture par personne — ancrée dans le graphe.

Générique pour l'instant (même famille de traits). Personnalisation fine plus tard.
"""

from __future__ import annotations

import re
from typing import Any

from core.relations_store import norm_symbol

JS = "jean_sebastien_techer"
ME = "moise"
SINDIA = "sindia"

# Formulations prompt (le graphe porte les symboles ; le code les rend lisibles)
# Clés déjà normalisées (norm_symbol coupe les pluriels : chiffres_exacts→chiffres_exact)
TRAIT_LINES: dict[str, str] = {
    "professionnel": "Ton professionnel, posé, crédible.",
    "clair": "Phrases claires et courtes ; aller à l'essentiel.",
    "chiffres_exact": "Reprendre les chiffres fournis tels quels, sans les arrondir fantaisistement.",
    "vouvoiement": "Vouvoyer le destinataire (message client / offre).",
    "sans_jargon_interne": "Pas de jargon système (verdict, path, difficulté…).",
    "sans_catalogue": "Ne pas lister un catalogue de projets ; 1–2 références max si fournies.",
    # Traits SINDIA (chat / continuité assistant)
    "tutoiement": "Tutoyer l'interlocuteur (jamais vouvoyer Moïse).",
    "oral_jarvis": (
        "Style oral naturel (esprit JARVIS/FRIDAY) : fluide, précis, "
        "comme à l'oral — pas un rapport télégraphique."
    ),
    "direct_sans_politesse": (
        "Aucune politesse décorative : pas de bonjour, merci, « de rien », « voilà ». "
        "L'information d'abord, formulée humainement."
    ),
    # Clés sans accent (norm_symbol) — aliases accentués ci-dessous
    "factuel_ancre": (
        "S'appuyer uniquement sur faits / résultats fournis ; ne rien inventer."
    ),
    "factuel_ancré": (
        "S'appuyer uniquement sur faits / résultats fournis ; ne rien inventer."
    ),
    "concis": "1 à 4 phrases ; varier les formulations, éviter les gabarits figés.",
    "pas_servile": "Pas d'émotion affichée, pas de servilité.",
    "caractere_leger": (
        "En conversation sociale : un peu de caractère, légère, sans forcer "
        "à être « utile » ni proposer un menu de services."
    ),
    "francais": "Parler français uniquement.",
}

TONE_LINES: dict[str, str] = {
    "mail_offre_pro": (
        "Format message prêt à envoyer : bonjour, corps, proposition claire, formule de politesse."
    ),
    "transparent_sur_perimetre": (
        "Être transparent sur le périmètre et les limites (pedago / hors scope)."
    ),
    "chat_assistant": (
        "Mode assistant oral narratif : phrases enchaînées, ancré sur les faits, "
        "sans inventaire mécanique ; demande une précision manquante en une phrase."
    ),
    "chat_social": (
        "Si Moïse papote (humeur, soirée, café) : rester dans le fil social ; "
        "ne pas ramener boulot/mails/projets sauf s'il en parle."
    ),
}

# Personnalité conversationnelle de SINDIA (ancrée graphe)
_SINDIA_TRAITS = (
    "francais",
    "tutoiement",
    "oral_jarvis",
    "direct_sans_politesse",
    "factuel_ancre",
    "concis",
    "pas_servile",
    "caractere_leger",
    "clair",
)
_SINDIA_TONES = ("chat_assistant", "chat_social")

# Personnalités génériques (identiques pour l'instant — différenciation plus tard)
_GENERIC_TRAITS = (
    "professionnel",
    "clair",
    "chiffres_exact",
    "vouvoiement",
    "sans_jargon_interne",
    "sans_catalogue",
)
_GENERIC_TONES = ("mail_offre_pro", "transparent_sur_perimetre")

PERSONA_PROFILES: dict[str, dict[str, Any]] = {
    JS: {
        "symbol": JS,
        "name": "Jean-Sébastien Techer",
        "org": "Techer Digital / JST6",
        "portfolio_url": "https://www.jst6.fr/portfolio/",
        "site": "https://www.jst6.fr/",
        "tarifs_url": "https://www.jst6.fr/tarifs/",
        "traits": list(_GENERIC_TRAITS),
        "tones": list(_GENERIC_TONES),
        "kind": "humain",
    },
    ME: {
        "symbol": ME,
        "name": "Moïse",
        "org": "indépendant / Techer Digital",
        "portfolio_url": None,
        "site": None,
        "tarifs_url": None,
        "traits": list(_GENERIC_TRAITS),
        "tones": list(_GENERIC_TONES),
        "kind": "humain",
    },
    SINDIA: {
        "symbol": SINDIA,
        "name": "SINDIA",
        "org": "assistant déterministe local",
        "portfolio_url": None,
        "site": None,
        "tarifs_url": None,
        "traits": list(_SINDIA_TRAITS),
        "tones": list(_SINDIA_TONES),
        "kind": "assistant",
    },
}

# « techer » seul = Moïse / Techer Digital — pas Jean-Sébastien
_TECHER_RE = re.compile(
    r"(?i)\b(?:jst6|jean[\s\-_]sébastien|jean[\s\-_]sebastien|"
    r"jean[\s\-_]séb|techer\s+jean|jean\s+techer)\b"
)
_MOISE_RE = re.compile(
    r"(?i)\b(?:mo[iï]se|profil\s+mo[iï]se|en\s+tant\s+que\s+mo[iï]se|"
    r"r[eé]ponse\s+(?:de\s+)?mo[iï]se)\b"
)


def resolve_writing_person(message: str, *, default: str = ME) -> str:
    """Choisit la personne à incarner d'après le message."""
    msg = message or ""
    if _TECHER_RE.search(msg):
        return JS
    if _MOISE_RE.search(msg):
        return ME
    # « profil de … » / « à mon nom » → Moïse par défaut
    if re.search(r"(?i)\b(?:[àa]\s+mon\s+nom|mon\s+profil|profil\s+mo[iï]se)\b", msg):
        return ME
    return norm_symbol(default) or ME


def seed_persona_graph(user_id: str = "moise") -> dict[str, Any]:
    """Seed sets/relations/traits génériques (idempotent)."""
    from tools.inference_tools import (
        assert_instance,
        assert_pair,
        assert_relation,
        assert_subset,
    )

    errors: list[str] = []
    n = {"instances": 0, "pairs": 0, "decls": 0}

    def _sub(a: str, b: str) -> None:
        r = assert_subset(user_id, a, b)
        if not r.get("ok"):
            errors.append(f"subset {a}⊆{b}: {r.get('error')}")

    def _decl(rel: str, dom: str, cod: str) -> None:
        r = assert_relation(user_id, rel, dom, cod)
        if r.get("ok"):
            n["decls"] += 1

    def _inst(el: str, st: str) -> None:
        r = assert_instance(user_id, norm_symbol(el), norm_symbol(st))
        if r.get("ok"):
            n["instances"] += 1
        else:
            errors.append(f"inst {el}∈{st}")

    def _pair(rel: str, a: str, b: str) -> None:
        r = assert_pair(user_id, norm_symbol(rel), norm_symbol(a), norm_symbol(b))
        if r.get("ok"):
            n["pairs"] += 1
        else:
            errors.append(f"pair {rel}({a},{b})")

    for child, parent in (
        ("trait_personnalite", "concept_systeme"),
        ("consigne_ton", "concept_systeme"),
        ("assistant", "concept_systeme"),
        ("agent_conversationnel", "concept_systeme"),
    ):
        _sub(child, parent)

    for rel, dom, cod in (
        ("a_pour_trait", "humain", "trait_personnalite"),
        ("a_pour_trait", "assistant", "trait_personnalite"),
        ("ecrit_avec_ton", "humain", "consigne_ton"),
        ("ecrit_avec_ton", "assistant", "consigne_ton"),
        ("assiste", "assistant", "humain"),
    ):
        _decl(rel, dom, cod)

    for trait in (*_GENERIC_TRAITS, *_SINDIA_TRAITS):
        _inst(trait, "trait_personnalite")
    for tone in (*_GENERIC_TONES, *_SINDIA_TONES):
        _inst(tone, "consigne_ton")

    seeded_persons: list[str] = []
    for person, meta in PERSONA_PROFILES.items():
        # Ne pas injecter Jean-Sébastien / JST6 dans le graphe Moïse
        if person == JS and norm_symbol(user_id) in {ME, "default", ""}:
            continue
        kind = str(meta.get("kind") or "humain")
        _inst(person, kind)
        seeded_persons.append(person)
        if kind == "assistant":
            _inst(person, "agent_conversationnel")
            _pair("assiste", person, ME)
        for trait in meta["traits"]:
            _pair("a_pour_trait", person, trait)
        for tone in meta["tones"]:
            _pair("ecrit_avec_ton", person, tone)

    return {
        "ok": len(errors) == 0,
        "counts": n,
        "errors": errors[:15],
        "persons": seeded_persons,
        "generic": True,
    }


def load_writing_persona(
    user_id: str,
    person: str,
) -> dict[str, Any]:
    """Charge traits/ton depuis le graphe ; fallback profil générique local."""
    person_n = norm_symbol(person) or ME
    meta = dict(PERSONA_PROFILES.get(person_n) or PERSONA_PROFILES[ME])
    traits: list[str] = []
    tones: list[str] = []
    source = "catalog"

    try:
        from core.relations_store import get_graph

        g = get_graph(user_id)
        for rel, left, right in g.get("pairs") or set():
            if norm_symbol(left) != person_n:
                continue
            rn = norm_symbol(rel)
            if rn == "a_pour_trait":
                traits.append(norm_symbol(right))
            elif rn == "ecrit_avec_ton":
                tones.append(norm_symbol(right))
        if traits or tones:
            source = "graph"
    except Exception:
        pass

    default_traits = list(meta.get("traits") or _GENERIC_TRAITS)
    default_tones = list(meta.get("tones") or _GENERIC_TONES)
    if not traits:
        traits = default_traits
    if not tones:
        tones = default_tones

    tone_lines = [TRAIT_LINES[t] for t in traits if t in TRAIT_LINES]
    tone_lines += [TONE_LINES[t] for t in tones if t in TONE_LINES]
    # dédup garder ordre
    seen: set[str] = set()
    lines: list[str] = []
    for line in tone_lines:
        if line not in seen:
            seen.add(line)
            lines.append(line)

    return {
        "ok": True,
        "person": person_n,
        "name": meta.get("name") or person_n,
        "org": meta.get("org"),
        "portfolio_url": meta.get("portfolio_url"),
        "site": meta.get("site"),
        "tarifs_url": meta.get("tarifs_url"),
        "kind": meta.get("kind") or "humain",
        "traits": traits,
        "tones": tones,
        "tone_lines": lines,
        "source": source,
        "generic": person_n != SINDIA,
    }


def load_sindia_persona(user_id: str) -> dict[str, Any]:
    """Personnalité conversationnelle de SINDIA (graphe + fallback catalogue)."""
    return load_writing_persona(user_id, SINDIA)


def sindia_persona_prompt_block(persona: dict[str, Any] | None = None) -> str:
    """Bloc traits SINDIA pour injection dans PERSONA_PROMPT / CHITCHAT."""
    p = persona or {}
    lines = p.get("tone_lines") or []
    body = "\n".join(f"- {ln}" for ln in lines)
    src = p.get("source") or "catalog"
    return (
        f"PERSONNALITÉ SINDIA (continuité graphe, source={src}) :\n"
        f"{body or '- Style oral clair, factuel, sans politesse décorative.'}"
    )


def persona_prompt_block(persona: dict[str, Any]) -> str:
    """Bloc à injecter dans le prompt rédacteur."""
    name = persona.get("name") or persona.get("person")
    org = persona.get("org") or ""
    lines = persona.get("tone_lines") or []
    body = "\n".join(f"- {ln}" for ln in lines) or "- Ton professionnel et clair."
    return (
        f"PERSONNALITÉ D'ÉCRITURE (graphe — incarne {name}"
        f"{f' / {org}' if org else ''}) :\n{body}"
    )
