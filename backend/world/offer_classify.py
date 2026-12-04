"""Classification + estimation d'offre — déterministe, ancrée graphe.

Aligné Texer / JST6 :
  commercial_path ∈ {forfait, regie, pedago, zot_web}
  delivery_mode   ∈ {packaging, custom}
  verdict         ∈ {go, no_go, pedago}
  difficulté      ∈ {low, mid, high} → TJM

Sources tarifs publics : https://www.jst6.fr/tarifs/
  - Régie senior : 750 €/j (min 20 j → 15 k€), dégressif → 600 €/j à 24 mois
  - Packaging kits (ZOT SDK / Zot Web) : forfait typ. 5–10 k€ (~20 j kit mid)
  - Audit fit : gratuit 30 min
Profils Texer (TJM) : JS 750, Tech Lead 450, Moïse 400, Junior ops 300.
"""

from __future__ import annotations

import re
from typing import Any

from core.relations_store import norm_symbol

# —— Barèmes (vérité métier ; seedés aussi dans le graphe) ——
TJM_BY_DIFFICULTY: dict[str, int] = {
    "low": 300,  # junior / ops / kit support
    "mid": 450,  # tech lead
    "high": 750,  # CTO / founding engineer (régie critique)
}

ZOT_WEB_PACKAGES: dict[str, dict[str, Any]] = {
    "kit_entry": {
        "label": "Zot Web / kit entry",
        "price_min_eur": 5000,
        "price_max_eur": 7000,
        "days_typical": 12,
    },
    "kit_mid": {
        "label": "Zot Web / kit mid (plafond ~10 k€)",
        "price_min_eur": 7000,
        "price_max_eur": 10000,
        "days_typical": 20,
    },
}

REGIE_MIN_DAYS = 20
SOURCE_TARIFS = "https://www.jst6.fr/tarifs/"

_CUSTOM_THEMES = frozenset(
    {
        "medtech",
        "sante",
        "pharmacie",
        "paiement",
        "fintech",
        "cybersecurite",
        "iot",
        "cloud_souverain",
        "intelligence_artificielle",
    }
)
_PACKAGING_THEMES = frozenset(
    {
        "site_vitrine",
        "e_commerce",
        "mobile_app",
        "application_web",
        "saas_b2b",
        "startup",
    }
)
# Archétypes marché (texte) — élargissent le chiffrage hors thèmes portfolio
_PACKAGING_ARCHETYPES = frozenset(
    {"landing_page", "site_vitrine", "wordpress_elementor"}
)
_CUSTOM_ARCHETYPES = frozenset(
    {
        "medtech_hds",
        "fintech",
        "saas_b2b",
        "crm_commercial",
        "mobile_app",
        "api_backend",
        "data_etl",
        "devops_cloud",
        "ia_llm",
        "cybersecurite",
        "iot",
        "refonte_migration",
        "e_commerce",
        "mvp_startup",
    }
)
_HIGH_ARCHETYPES = frozenset({"medtech_hds", "fintech", "ia_llm"})
_PEDAGO_RE = re.compile(
    r"(?i)\b(?:logo|charte\s+graphique|flyer|community\s+manager|"
    r"vid[eé]aste|t[eé]l[eé]prospection|setter|commercial\s+ind[eé]pendant)\b"
)
_HDS_RE = re.compile(r"(?i)\b(?:hds|donn[eé]es?\s+de\s+sant[eé]|h[eé]bergeur\s+certifi)\b")
_ETUDE_RE = re.compile(
    r"(?i)\b(?:[eé]tude|prototype|devis\s+d[eé]taill[eé]|cadrage|apr[eè]s\s+nda|"
    r"deux\s+[eé]tapes?|phase\s+1)\b"
)
_REGIE_HINT_RE = re.compile(
    r"(?i)\b(?:r[eé]gie|tjm|jour(?:n[eé]e)?s?\s+homme|jh\b|taux\s+journalier)\b"
)
_FORFAIT_HINT_RE = re.compile(r"(?i)\b(?:forfait|prix\s+fixe|budget\s+global)\b")
_MVP_RE = re.compile(r"(?i)\b(?:mvp|kit|zot\s*web|wordpress|vitrine|landing)\b")
_BUDGET_RE = re.compile(
    r"(?i)(?:budget|enveloppe)\s*[:=]?\s*"
    r"(?:moins\s+de\s+|max(?:imum)?\s*)?"
    r"(\d[\d\s]*(?:[.,]\d+)?)\s*(k\s*€|k€|€|eur)?"
)
# « max 200 » sans € = trop ambigu (TJM / caractères) — exige devise
_BUDGET_MAX_RE = re.compile(
    r"(?i)max(?:imum)?\s*[:=]?\s*"
    r"(\d[\d\s]*(?:[.,]\d+)?)\s*(k\s*€|k€|€|eur)"
)


def _parse_budget_eur(text: str) -> int | None:
    src = text or ""
    # Ignorer les contraintes de longueur (« moins de 1000 caractères »)
    scrubbed = re.sub(
        r"(?i)(?:moins\s+de|max(?:imum)?)\s*\d[\d\s]*\s*caract\w*",
        " ",
        src,
    )
    # Ignorer les TJM (« TJM 200 €/j », « 450 €/j »)
    scrubbed = re.sub(
        r"(?i)\b(?:tjm|taux\s+journalier)\b[^.\n]{0,40}?\d[\d\s]*(?:[.,]\d+)?\s*(?:k\s*€|k€|€|eur)?",
        " ",
        scrubbed,
    )
    scrubbed = re.sub(
        r"(?i)\d[\d\s]*(?:[.,]\d+)?\s*(?:k\s*€|k€|€|eur)\s*/\s*j(?:our)?\b",
        " ",
        scrubbed,
    )

    m = _BUDGET_RE.search(scrubbed) or _BUDGET_MAX_RE.search(scrubbed)
    if not m:
        # « 10 000 € et plus » — hors contexte TJM déjà scrubbé
        m2 = re.search(
            r"(?i)(\d[\d\s]*(?:[.,]\d+)?)\s*(k\s*€|k€|€|eur)\s*(?:et\s+plus|minimum|min\.?)?",
            scrubbed,
        )
        if not m2:
            return None
        raw, unit = m2.group(1), (m2.group(2) or "").lower()
    else:
        raw, unit = m.group(1), (m.group(2) or "").lower()
    try:
        val = float(raw.replace(" ", "").replace(",", "."))
    except ValueError:
        return None
    if "k" in unit:
        val *= 1000
    return int(val)


def classify_offer(
    message: str,
    *,
    themes: list[str] | None = None,
    matches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Règles déterministes → path / mode / verdict / difficulté."""
    msg = message or ""
    themes_n = {norm_symbol(t) for t in (themes or [])}
    hits = list(matches or [])
    top = hits[0] if hits else {}
    top_themes = {norm_symbol(t) for t in (top.get("matched_themes") or [])}
    healthish = bool(
        themes_n & {"medtech", "sante", "pharmacie"}
        or top_themes & {"medtech", "sante", "pharmacie"}
        or _HDS_RE.search(msg)
    )
    budget = _parse_budget_eur(msg)

    # —— Verdict & path ——
    if _PEDAGO_RE.search(msg) and not healthish:
        return {
            "ok": True,
            "verdict": "pedago",
            "commercial_path": "pedago",
            "delivery_mode": "packaging",
            "difficulty": "low",
            "reasons": ["signaux hors engineering produit (logo/CM/prospection…)"],
            "budget_detected_eur": budget,
            "source": SOURCE_TARIFS,
        }

    from world.market_effort import resolve_market_archetype

    market = resolve_market_archetype(msg, themes=list(themes or []) or list(themes_n))
    arch_key = market.get("archetype")

    custom_hit = bool(themes_n & _CUSTOM_THEMES) or healthish
    packaging_hit = bool(themes_n & _PACKAGING_THEMES) or bool(_MVP_RE.search(msg))
    market_custom = arch_key in _CUSTOM_ARCHETYPES
    market_pack = arch_key in _PACKAGING_ARCHETYPES

    if custom_hit or market_custom:
        delivery = "custom"
        # « paiement » seul (module CRM) ≠ fintech → mid ; fintech/HDS/IA → high
        difficulty = (
            "high"
            if healthish
            or arch_key in _HIGH_ARCHETYPES
            or "fintech" in themes_n
            else "mid"
        )
        if _REGIE_HINT_RE.search(msg) or _ETUDE_RE.search(msg) or healthish:
            path = "regie"
        elif (
            _FORFAIT_HINT_RE.search(msg)
            and budget
            and budget <= 12000
            and not healthish
            and arch_key not in _HIGH_ARCHETYPES
        ):
            path = "forfait"
            delivery = "packaging"
            difficulty = "mid"
        else:
            path = "regie"
        verdict = "go"
        reasons = [
            (
                f"archétype marché « {arch_key} » → custom"
                if market_custom and not custom_hit
                else "thèmes métier exigeants → custom"
            ),
            f"difficulté={difficulty}",
            f"path={path}",
        ]
    elif (packaging_hit or market_pack) and not custom_hit and not market_custom:
        delivery = "packaging"
        difficulty = "low"
        path = "zot_web"
        verdict = "go"
        reasons = [
            (
                f"archétype marché « {arch_key} » → packaging"
                if market_pack
                else "scope type kit / MVP / vitrine → Zot Web packaging"
            )
        ]
        if budget is not None and budget < 4000:
            verdict = "pedago"
            path = "pedago"
            reasons.append("budget trop bas pour un kit mid")
    else:
        # Défaut : régie mid si tech vague, sinon pedago
        if themes_n & {"application_web", "saas_b2b", "devops", "data"}:
            delivery, difficulty, path, verdict = "custom", "mid", "regie", "go"
            reasons = ["tech générique → régie mid"]
        else:
            delivery, difficulty, path, verdict = "packaging", "low", "pedago", "pedago"
            reasons = ["peu de signaux engineering → pedago"]

    if budget is not None and budget < 3000 and path != "pedago":
        verdict = "no_go"
        reasons.append(f"budget détecté trop bas ({budget} €)")

    return {
        "ok": True,
        "verdict": verdict,
        "commercial_path": path,
        "delivery_mode": delivery,
        "difficulty": difficulty,
        "reasons": reasons,
        "budget_detected_eur": budget,
        "source": SOURCE_TARIFS,
        "top_match": top.get("project"),
        "market_archetype": arch_key,
    }


def estimate_from_classification(
    classification: dict[str, Any],
    *,
    matches: list[dict[str, Any]] | None = None,
    message: str = "",
    themes: list[str] | None = None,
) -> dict[str, Any]:
    """Chiffrage déterministe : marché (JH) + barèmes JST6 + soft portfolio."""
    from world.market_effort import market_effort_estimate

    path = classification.get("commercial_path") or "regie"
    delivery = classification.get("delivery_mode") or "custom"
    difficulty = classification.get("difficulty") or "mid"
    verdict = classification.get("verdict") or "go"
    tjm = int(TJM_BY_DIFFICULTY.get(difficulty, TJM_BY_DIFFICULTY["mid"]))

    if verdict in {"no_go", "pedago"} and path == "pedago":
        return {
            "ok": True,
            "model": "pedago",
            "tjm_eur": None,
            "days_min": None,
            "days_max": None,
            "price_min_eur": None,
            "price_max_eur": None,
            "note": "Pas de chiffrage engineering — réorienter (pedago / hors scope).",
            "source": SOURCE_TARIFS,
        }

    market = market_effort_estimate(
        message or "",
        themes=themes,
        matches=matches,
        difficulty=str(difficulty),
    )

    if path == "zot_web" or delivery == "packaging":
        # Packaging : prix kit JST6 ; jours = max(kit, marché resserré) pour rester cohérent
        kit_key = "kit_mid"
        top = (matches or [{}])[0] if matches else {}
        score = int(top.get("score") or 0)
        if score <= 3 and difficulty == "low":
            kit_key = "kit_entry"
        kit = ZOT_WEB_PACKAGES[kit_key]
        days_min = int(kit["days_typical"] * 0.75)
        days_max = int(kit["days_typical"])
        # Si le marché dit plus court (landing), resserrer vers le bas du kit
        if market.get("ok") and market.get("archetype") in {
            "landing_page",
            "wordpress_elementor",
            "site_vitrine",
        }:
            days_min = min(days_min, int(market["days_min"]))
            days_max = min(days_max, max(days_min + 1, int(market["days_max"])))
        return {
            "ok": True,
            "model": "forfait_zot_web",
            "package": kit_key,
            "package_label": kit["label"],
            "tjm_eur": tjm,
            "days_min": days_min,
            "days_max": days_max,
            "price_min_eur": kit["price_min_eur"],
            "price_max_eur": kit["price_max_eur"],
            "market": {
                "archetype": market.get("archetype"),
                "label": market.get("label"),
                "days_min": market.get("days_min"),
                "days_max": market.get("days_max"),
            },
            "note": (
                f"Forfait packaging ({kit['label']}) — barème JST6 typ. "
                f"{kit['price_min_eur']}-{kit['price_max_eur']} € HT "
                f"(~{days_min}–{days_max} j). "
                f"Marché « {market.get('label')} » : "
                f"{market.get('days_min')}–{market.get('days_max')} JH."
            ),
            "source": SOURCE_TARIFS,
            "sources": [SOURCE_TARIFS, str(market.get("source") or "")],
        }

    # Régie / forfait custom : jours = marché (prior) borné par planchers difficulté
    days_min = int(market.get("days_min") or 15)
    days_max = int(market.get("days_max") or 40)
    if difficulty == "high":
        days_min = max(days_min, REGIE_MIN_DAYS)
        days_max = max(days_max, days_min + 5)

    etude_days = 5 if difficulty == "high" else 3
    price_min = days_min * tjm
    price_max = days_max * tjm
    if difficulty == "high":
        price_min = max(price_min, REGIE_MIN_DAYS * TJM_BY_DIFFICULTY["high"])

    model = "regie" if path == "regie" else "forfait_custom"
    return {
        "ok": True,
        "model": model,
        "tjm_eur": tjm,
        "difficulty": difficulty,
        "days_min": days_min,
        "days_max": days_max,
        "etude_days": etude_days,
        "etude_price_eur": etude_days * tjm,
        "price_min_eur": price_min,
        "price_max_eur": price_max,
        "market": {
            "archetype": market.get("archetype"),
            "label": market.get("label"),
            "via": market.get("via"),
            "note": market.get("note"),
        },
        "note": (
            f"{'Régie' if model == 'regie' else 'Forfait custom'} "
            f"TJM {tjm} €/j (difficulté {difficulty}) — "
            f"{days_min}–{days_max} JH "
            f"(marché « {market.get('label')} ») → "
            f"{price_min}–{price_max} € HT. "
            f"Étude/cadrage ~{etude_days} j ({etude_days * tjm} €). "
            f"{market.get('note') or ''}"
        ).strip(),
        "source": SOURCE_TARIFS,
        "sources": [SOURCE_TARIFS, str(market.get("source") or "")],
    }


def classify_and_estimate(
    message: str,
    *,
    themes: list[str] | None = None,
    matches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    clf = classify_offer(message, themes=themes, matches=matches)
    est = estimate_from_classification(
        clf, matches=matches, message=message, themes=themes
    )
    return {"ok": True, "classification": clf, "estimate": est}


def seed_offer_pricing_graph(user_id: str = "moise") -> dict[str, Any]:
    """Seed sets/relations/barèmes dans le graphe (idempotent)."""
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
        ("chemin_commercial", "concept_systeme"),
        ("mode_livraison", "concept_systeme"),
        ("verdict_offre", "concept_systeme"),
        ("difficulte_offre", "concept_systeme"),
        ("forfait_produit", "concept_systeme"),
        ("nombre", "entite"),
    ):
        _sub(child, parent)

    for rel, dom, cod in (
        ("a_pour_tjm", "difficulte_offre", "nombre"),
        ("a_pour_tjm", "humain", "nombre"),
        ("prix_min_eur", "forfait_produit", "nombre"),
        ("prix_max_eur", "forfait_produit", "nombre"),
        ("duree_jh", "forfait_produit", "nombre"),
        ("classifie_comme", "offre", "chemin_commercial"),
        ("livre_en", "offre", "mode_livraison"),
    ):
        _decl(rel, dom, cod)

    for path in ("forfait", "regie", "pedago", "zot_web"):
        _inst(path, "chemin_commercial")
    for mode in ("packaging", "custom"):
        _inst(mode, "mode_livraison")
    for v in ("go", "no_go", "pedago"):
        _inst(v, "verdict_offre")
    for d, tjm in TJM_BY_DIFFICULTY.items():
        _inst(d, "difficulte_offre")
        _inst(str(tjm), "nombre")
        _pair("a_pour_tjm", d, str(tjm))

    # TJM personnes (Texer / JST6)
    _inst("jean_sebastien_techer", "humain")
    _inst("750", "nombre")
    _pair("a_pour_tjm", "jean_sebastien_techer", "750")
    _inst("moise", "humain")
    _inst("400", "nombre")
    _pair("a_pour_tjm", "moise", "400")

    _inst("zot_web", "marque")
    for key, kit in ZOT_WEB_PACKAGES.items():
        _inst(key, "forfait_produit")
        _pair("prix_min_eur", key, str(kit["price_min_eur"]))
        _pair("prix_max_eur", key, str(kit["price_max_eur"]))
        _pair("duree_jh", key, str(kit["days_typical"]))
        _inst(str(kit["price_min_eur"]), "nombre")
        _inst(str(kit["price_max_eur"]), "nombre")
        _inst(str(kit["days_typical"]), "nombre")

    market_seed: dict[str, Any] = {}
    try:
        from world.market_effort import seed_market_effort_graph

        market_seed = seed_market_effort_graph(user_id)
    except Exception as exc:
        market_seed = {"ok": False, "error": str(exc)[:160]}

    return {
        "ok": len(errors) == 0 and bool(market_seed.get("ok", True)),
        "counts": n,
        "errors": errors[:15],
        "tjm_by_difficulty": dict(TJM_BY_DIFFICULTY),
        "zot_web_packages": {k: dict(v) for k, v in ZOT_WEB_PACKAGES.items()},
        "market_effort": market_seed,
        "source": SOURCE_TARIFS,
    }


def evidence_lines(classification: dict[str, Any], estimate: dict[str, Any]) -> list[str]:
    """Lignes à injecter comme faits « vérifiés » pour le LLM traducteur."""
    lines: list[str] = []
    clf = classification or {}
    est = estimate or {}
    lines.append(
        f"classification —chemin→ {clf.get('commercial_path')} "
        f"/ livraison→ {clf.get('delivery_mode')} "
        f"/ verdict→ {clf.get('verdict')} "
        f"/ difficulté→ {clf.get('difficulty')} (vérifié par le graphe tarifaire)"
    )
    if est.get("model") == "pedago":
        lines.append(f"estimation — {est.get('note')} (vérifié par le graphe tarifaire)")
        return lines
    if est.get("price_min_eur") is not None:
        lines.append(
            f"estimation — modèle {est.get('model')} "
            f"prix {est.get('price_min_eur')}–{est.get('price_max_eur')} € HT "
            f"(vérifié par le graphe tarifaire)"
        )
    if est.get("tjm_eur"):
        lines.append(
            f"estimation — TJM {est.get('tjm_eur')} €/j "
            f"jours {est.get('days_min')}–{est.get('days_max')} "
            f"(vérifié par le graphe tarifaire)"
        )
    if est.get("etude_days"):
        lines.append(
            f"estimation — étude/cadrage ~{est.get('etude_days')} j "
            f"({est.get('etude_price_eur')} € HT) (vérifié par le graphe tarifaire)"
        )
    if est.get("package_label"):
        lines.append(
            f"estimation — package {est.get('package_label')} "
            f"(vérifié par le graphe tarifaire)"
        )
    lines.append(f"barème source — {SOURCE_TARIFS} (vérifié par le graphe tarifaire)")
    return lines
