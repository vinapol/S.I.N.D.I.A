"""Rédaction d'offre / candidature — LLM ancré sur le graphe.

Le modèle rédige le texte ; projets, classification, prix et personnalité
viennent du graphe / barèmes (pas d'invention).
"""

from __future__ import annotations

import os
import re
from typing import Any

from input.parse_guard import _WRITE_REPLY_RE

_SYSTEM = """Tu es un TRADUCTEUR : tu transformes FAITS GRAPHE + MATCHES + CLASSIFICATION
+ ESTIMATION + PERSONNALITÉ en message humain prêt à coller sur Codeur / au client.
Règles strictes :
0) VOIX : tu ÉCRIS EN TANT QUE la personne de PERSONNALITÉ (candidat → client).
   Ouverture OBLIGATOIRE : « Bonjour, » puis « Je suis {name} » (nom de PERSONNALITÉ).
   Tu t'adresses au client, PAS à la personne à incarner.
   INTERDIT : saluer la persona par son prénom (« Bonjour {name} »),
   signer « S.I.N.D.I.A. », parler COMME UN ASSISTANT qui relaie / présente /
   accueille la persona, « accueillir chez », « bienvenue chez »,
   ou parler DE la persona à la 3e personne.
1) Cite au plus 2 projets, UNIQUEMENT parmi MATCHES (ou « —construit→ » du graphe).
   Si MATCHES est vide : n'invente aucun projet. Si la consigne dit « pas d'exemple »
   ou « sans projet » : n'en cite aucun.
2) N'attribue HDS / santé / medtech que si le graphe ou le blurb MATCH le dit.
3) Prix, délais, TJM, forfait/régie/zot_web : UNIQUEMENT depuis ESTIMATION
   (chiffres tels quels). Interdit d'inventer d'autres montants.
4) Si verdict=pedago ou modèle=pedago : refuse poliment le chiffrage engineering,
   explique que ce n'est pas le cœur de métier (design/CM/logo…), propose un
   audit fit 30 min ou une réorientation — SANS catalogue de projets, SANS devis.
5) Respecte PERSONNALITÉ D'ÉCRITURE (ton, vouvoiement, clarté). INTERDIT de coller
   le jargon interne (verdict=, path=, difficulty=, « vérifié par le graphe »…).
6) Signe UNIQUEMENT le nom exact de PERSONNALITÉ (jamais SINDIA, jamais placeholder).
7) Sortie : uniquement le corps du message (pas de méta, pas de markdown lourd).
8) Si une limite de caractères est indiquée, respecte-la strictement."""


def is_write_reply(message: str) -> bool:
    return bool(_WRITE_REPLY_RE.search(message or ""))


def gather_offer_evidence(
    message: str,
    *,
    user_id: str = "moise",
) -> dict[str, Any]:
    """Collecte faits graphe + matches + classification + personnalité."""
    from world.offer_classify import classify_and_estimate, evidence_lines
    from world.persona_graph import (
        JS,
        load_writing_persona,
        persona_prompt_block,
        resolve_writing_person,
    )
    from world.portfolio_graph import match_offer_to_projects, themes_from_text

    msg = message or ""
    person = resolve_writing_person(msg, default="moise")
    themes = themes_from_text(msg)
    owner = JS if person == JS else None
    # Si Moïse : matches sur son portfolio ; Techer : filtre owner JS
    matched = match_offer_to_projects(
        [],
        themes,
        owner=owner if person == JS else "moise",
        limit=5,
    )
    hits = list((matched or {}).get("matches") or [])

    walk_lines: list[str] = []
    try:
        from world.graph_prior import walk_profile_for_message

        for row in walk_profile_for_message(user_id, msg, limit=14):
            c = (row.get("content") or "").strip()
            if c:
                walk_lines.append(c)
    except Exception:
        pass

    if len(walk_lines) < 4:
        try:
            from world.graph_prior import recall_lines

            for row in recall_lines(user_id, msg, limit=10):
                c = (row.get("content") or "").strip()
                if not c:
                    continue
                if "(vérifié par le graphe)" not in c:
                    c = f"{c} (vérifié par le graphe)"
                if c not in walk_lines:
                    walk_lines.append(c)
        except Exception:
            pass

    pricing = classify_and_estimate(msg, themes=themes, matches=hits)
    clf = pricing.get("classification") or {}
    est = pricing.get("estimate") or {}
    for line in evidence_lines(clf, est):
        if line not in walk_lines:
            walk_lines.insert(0, line)

    persona = load_writing_persona(user_id, person)
    for line in persona.get("tone_lines") or []:
        fact = f"personnalité — {line} (vérifié par le graphe)"
        if fact not in walk_lines:
            walk_lines.insert(0, fact)

    profile = {
        "symbol": persona.get("person"),
        "name": persona.get("name"),
        "org": persona.get("org"),
        "portfolio_url": persona.get("portfolio_url"),
        "site": persona.get("site"),
        "tarifs_url": persona.get("tarifs_url"),
        "persona_source": persona.get("source"),
        "persona_block": persona_prompt_block(persona),
        "traits": persona.get("traits"),
        "tone_lines": persona.get("tone_lines"),
    }

    return {
        "themes": themes,
        "person": person,
        "matches": [
            {
                "project": h.get("project"),
                "blurb": h.get("blurb"),
                "owner": h.get("owner"),
                "score": h.get("score"),
                "matched_themes": h.get("matched_themes"),
            }
            for h in hits[:5]
        ],
        "graph_facts": walk_lines[:20],
        "profile": profile,
        "persona": persona,
        "classification": clf,
        "estimate": est,
    }


def _truncate_offer(msg: str, max_chars: int = 3500) -> str:
    msg = (msg or "").strip()
    if len(msg) <= max_chars:
        return msg
    return msg[: max_chars - 20].rstrip() + "\n[…offre tronquée…]"


def _max_chars_constraint(msg: str) -> int | None:
    m = re.search(
        r"(?i)(?:moins\s+de|max(?:imum)?|≤|<\s*)\s*(\d{3,5})\s*caract",
        msg or "",
    )
    if not m:
        return None
    try:
        return max(200, min(int(m.group(1)), 4000))
    except ValueError:
        return None


def _offer_hint_from_msg(msg: str) -> str:
    """Titre / slug utile pour le fallback déterministe."""
    for line in (msg or "").splitlines():
        line = line.strip()
        if not line or is_write_reply(line):
            continue
        if "codeur.com" in line.casefold():
            m = re.search(r"/projects/\d+-([^\s?#]+)", line, re.I)
            if m:
                return m.group(1).replace("-", " ")
            continue
        if re.search(r"(?i)génère|écris|rédige|en tant que|caract", line):
            continue
        return line[:160]
    return ""


def _voice_ok(reply: str, persona_name: str) -> bool:
    """False si mauvaise voix (parle À la persona / signe SINDIA / pas à la 1re personne)."""
    text = (reply or "").strip()
    if not text:
        return False
    if re.search(r"(?i)s\.?i\.?n\.?d\.?i\.?a", text):
        return False
    # Signature compressée type JeanSébTecher
    if re.search(r"(?i)jeans[eé]b\w*techer\s*$", text):
        return False
    # Accueil / présentation externe (« accueillir chez », « chez Moïse »)
    if re.search(
        r"(?i)\b(?:accueillir|accueille|bienvenue)\b.{0,20}\bchez\b"
        r"|\bchez\s+mo[iï]se\b"
        r"|\baccueillir\b",
        text,
    ):
        return False
    name = (persona_name or "").strip()
    first = name.split()[0] if name else ""
    # S'adresse à la persona
    if first and len(first) >= 3:
        if re.search(rf"(?i)^\s*bonjour\s+{re.escape(first)}\b", text):
            return False
        if re.search(rf"(?i)^\s*{re.escape(first)}\b.{{0,40}}\bsur\s+codeur", text):
            return False
        if re.search(
            rf"(?i)\b(?:votre|vos)\s+expertise\b.{{0,40}}\b{re.escape(first)}\b"
            rf"|\b{re.escape(first)}\b.{{0,60}}\b(?:votre|vos)\s+expertise\b",
            text,
        ):
            return False
        # Commence par le prénom persona sans « Je suis »
        if re.search(rf"(?i)^\s*{re.escape(first)}\b", text) and not re.search(
            r"(?i)^\s*je\s+suis\b", text
        ):
            return False
    # 1re personne OU signature correcte en bas
    first_person = bool(
        re.search(r"(?i)\bje\s+(?:suis|peux|propose|serais|voudrais)\b", text)
    )
    signed = bool(name) and bool(
        re.search(
            rf"(?i)cordialement\s*,?\s*\n\s*{re.escape(name)}\s*$",
            text,
        )
    )
    if not first_person and not signed:
        return False
    return True


def _fallback_client_reply(
    profile: dict[str, Any],
    est: dict[str, Any],
    *,
    offer_hint: str = "",
) -> str:
    name = profile.get("name") or "Moïse"
    org = profile.get("org") or ""
    org_bit = f" ({org})" if org else ""
    tarifs = (profile.get("tarifs_url") or "").strip()
    tarifs_bit = f" Tarifs : {tarifs}\n\n" if tarifs else "\n"
    tjm = est.get("tjm_eur")
    price = ""
    if est.get("price_min_eur") and est.get("price_max_eur"):
        price = (
            f"Ordre de grandeur : {est['price_min_eur']}–{est['price_max_eur']} € HT "
            f"({est.get('model') or 'estimation'}).\n\n"
        )
    elif tjm:
        price = f"Régie possible autour de {tjm} €/j.\n\n"
    hint = (offer_hint or "").strip()
    if hint:
        sujet = f"Votre besoin ({hint[:120].rstrip('.')}) m'intéresse"
    else:
        sujet = "Votre annonce m'intéresse"
    return (
        f"Bonjour,\n\n"
        f"Je suis {name}{org_bit}. {sujet} : "
        f"je peux prendre en charge l'intégration / le développement demandé.\n\n"
        f"{price}"
        f"Si vous le souhaitez, on peut caler un court échange pour cadrer "
        f"le périmètre.{tarifs_bit}"
        f"Cordialement,\n{name}"
    )


def compose_offer_reply(
    message: str,
    *,
    user_id: str = "moise",
) -> dict[str, Any] | None:
    """Rédige via LLM en s'appuyant sur le graphe + barèmes. None si hors consigne."""
    msg = message or ""
    if not is_write_reply(msg):
        return None

    evidence = gather_offer_evidence(msg, user_id=user_id)
    if (
        not evidence.get("graph_facts")
        and not evidence.get("matches")
        and not evidence.get("estimate")
    ):
        return None

    clf = evidence.get("classification") or {}
    est = evidence.get("estimate") or {}
    profile = evidence.get("profile") or {}
    persona = evidence.get("persona") or {}

    # pedago / no_go : pas de LLM (le petit modèle invente des prix / faux métier)
    if clf.get("verdict") in {"pedago", "no_go"} or est.get("model") == "pedago":
        name = profile.get("name") or "Moïse"
        org = profile.get("org") or ""
        tarifs = (profile.get("tarifs_url") or "").strip()
        org_bit = f" ({org})" if org else ""
        tarifs_line = f"Barème public : {tarifs}\n\n" if tarifs else "\n"
        if clf.get("verdict") == "no_go":
            body = (
                f"Bonjour,\n\n"
                f"Je suis {name}{org_bit}. Merci pour votre message.\n\n"
                f"Avec le budget / le périmètre indiqués, je ne peux pas engager "
                f"une mission engineering dans de bonnes conditions. "
                f"Je préfère être transparent plutôt que de forcer un devis.\n\n"
                f"Si vous le souhaitez, on peut faire un audit fit de 30 min "
                f"(gratuit) pour clarifier le besoin ou une réorientation.\n"
                f"{tarifs_line}"
                f"Cordialement,\n{name}"
            )
        else:
            tarifs_tech = f"Tarifs tech : {tarifs}\n\n" if tarifs else "\n"
            body = (
                f"Bonjour,\n\n"
                f"Je suis {name}{org_bit}. Merci pour votre demande "
                f"(logo / design / animation / prospection…).\n\n"
                f"Ce n'est pas mon cœur de métier engineering "
                f"(produit software, architecture, packaging, régie tech). "
                f"Je ne chiffrerai donc pas cette mission en engineering.\n\n"
                f"Si votre besoin évolue vers un site / MVP / app, un audit fit "
                f"de 30 min gratuit permet de cadrer — sinon je peux vous "
                f"orienter vers un profil design adapté.\n"
                f"{tarifs_tech}"
                f"Cordialement,\n{name}"
            )
        return {
            "ok": True,
            "reply": body,
            "deterministic": True,
            "source": "offer_reply_pedago",
            "graph_grounded": True,
            "person": evidence.get("person"),
            "matches": evidence["matches"],
            "graph": evidence["graph_facts"][:8],
            "classification": clf,
            "estimate": est,
            "persona": {
                "person": persona.get("person"),
                "traits": persona.get("traits"),
                "source": persona.get("source"),
            },
        }

    graph_block = "\n".join(f"- {g}" for g in evidence["graph_facts"]) or "(aucun)"
    match_block = "\n".join(
        (
            f"- {m.get('project')}: {m.get('blurb') or ''} "
            f"[thèmes: {', '.join(m.get('matched_themes') or [])}]"
        ).strip()
        for m in evidence["matches"][:2]
    ) or "(aucun — n'invente aucun projet)"
    class_block = (
        f"verdict={clf.get('verdict')} path={clf.get('commercial_path')} "
        f"livraison={clf.get('delivery_mode')} difficulté={clf.get('difficulty')}\n"
        f"raisons: {'; '.join(clf.get('reasons') or [])}"
    )
    est_block = (
        f"modèle={est.get('model')} TJM={est.get('tjm_eur')} "
        f"jours={est.get('days_min')}–{est.get('days_max')} "
        f"prix={est.get('price_min_eur')}–{est.get('price_max_eur')} € HT\n"
        f"note: {est.get('note')}\n"
        f"source: {est.get('source')}"
    )
    persona_block = profile.get("persona_block") or (
        f"Profil à incarner : {profile.get('name')} ({profile.get('org')})."
    )
    urls = []
    if profile.get("portfolio_url"):
        urls.append(f"Portfolio : {profile['portfolio_url']}")
    if profile.get("tarifs_url"):
        urls.append(f"Tarifs : {profile['tarifs_url']}")
    profile_meta = " ".join(urls)

    max_chars = _max_chars_constraint(msg)
    no_examples = bool(
        re.search(r"(?i)pas\s+(?:besoin|la\s+peine).{0,20}exemple|sans\s+exemple", msg)
    )
    constraints = []
    if max_chars:
        constraints.append(f"Maximum {max_chars} caractères (espaces inclus).")
    if no_examples:
        constraints.append("Ne cite aucun projet / exemple portfolio.")
    constraints.append(
        f"Tu es {profile.get('name')} : message au CLIENT, signature = {profile.get('name')}."
    )
    constraint_block = "\n".join(f"- {c}" for c in constraints)

    user_prompt = (
        f"{persona_block}\n{profile_meta}\n\n"
        f"FAITS GRAPHE (source de vérité) :\n{graph_block}\n\n"
        f"MATCHES PORTFOLIO :\n{match_block}\n\n"
        f"CLASSIFICATION (déterministe) :\n{class_block}\n\n"
        f"ESTIMATION (déterministe — chiffres à utiliser tels quels) :\n{est_block}\n\n"
        f"CONTRAINTES :\n{constraint_block}\n\n"
        f"MESSAGE / OFFRE + CONSIGNE :\n{_truncate_offer(msg)}\n\n"
        f"Signe obligatoirement : {profile.get('name')}.\n"
        "Rédige la réponse au client maintenant."
    )

    timeout = float(os.getenv("OFFER_REPLY_TIMEOUT", "120") or "120")
    try:
        from input.ollama_chat import ollama_chat

        reply = ollama_chat(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user_prompt},
            ],
            role="chitchat",
            temperature=0.35,
            think=False,
            timeout=timeout,
        ).strip()
    except Exception as exc:
        hint = _offer_hint_from_msg(msg)
        reply = _fallback_client_reply(profile, est, offer_hint=hint)
        if max_chars and len(reply) > max_chars:
            reply = reply[: max_chars - 1].rstrip() + "…"
        return {
            "ok": True,
            "reply": reply,
            "deterministic": True,
            "voice_repaired": True,
            "error": str(exc)[:240],
            "source": "offer_reply",
            "graph_grounded": True,
            "person": evidence.get("person"),
            "classification": clf,
            "estimate": est,
            "graph": evidence["graph_facts"][:8],
            "matches": evidence["matches"],
            "persona": {
                "person": persona.get("person"),
                "traits": persona.get("traits"),
                "source": persona.get("source"),
            },
        }

    if not reply:
        return None

    name = str(profile.get("name") or "")
    repaired = False
    if not _voice_ok(reply, name):
        reply = _fallback_client_reply(
            profile, est, offer_hint=_offer_hint_from_msg(msg)
        )
        repaired = True
    if max_chars and len(reply) > max_chars:
        reply = reply[: max_chars - 1].rstrip() + "…"

    return {
        "ok": True,
        "reply": reply,
        "deterministic": repaired,
        "voice_repaired": repaired,
        "source": "offer_reply",
        "graph_grounded": True,
        "person": evidence.get("person"),
        "matches": evidence["matches"],
        "graph": evidence["graph_facts"][:8],
        "classification": clf,
        "estimate": est,
        "persona": {
            "person": persona.get("person"),
            "traits": persona.get("traits"),
            "source": persona.get("source"),
        },
    }
