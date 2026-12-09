"""Helpers : brouillon mail (LLM + HITL), prospection MCP-ready."""

from __future__ import annotations

import json
import re
from typing import Any

from memory.mail_drafts import clear_draft, get_draft, save_draft
from core.identity import DEFAULT_USER_ID, OWNER_DISPLAY_NAME
from world.mail_quality import GENERIC_SUBJECTS as _MQ_GENERIC

_MAIL_TO_RE = re.compile(
    r"(?i)(?:mail|e-?mail|courriel|message)\s+"
    r"(?:[àa]|pour)\s+([^\s,;]+(?:@[^\s,;]+)?)"
)
_MAIL_POUR_RE = re.compile(
    r"(?i)(?:pour|sujet|objet|afin\s+de)\s+[: ]?\s*(.+)$"
)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
_META_RE = re.compile(
    r"(?i)\b("
    r"propos(?:e|er)|tu\s+peux|peux[- ]tu|g[eé]n[eè]re|r[eé]dig(?:e|er)|"
    r"[eé]cri(?:s|re)|pr[eé]pare|un\s+texte|me\s+faire|"
    r"[àa]\s+envoyer"
    r")\b"
)
# « mail pour Biolevate » / « chez Dydu » — org sans @ dans le message
_ORG_AFTER_PREP_RE = re.compile(
    r"(?i)\b(?:pour|chez|destinataire)\s+"
    r"(?!un\b|une\b|le\b|la\b|les\b|des\b|ce\b|cette\b|mon\b|ma\b|mes\b|"
    r"dire\b|confirmer\b|proposer\b|site\b|offre\b|relance\b)"
    r"([A-Za-zÀ-ÿ0-9][\w.&'’\-]*(?:\s+[A-ZÀ-Ý0-9][\w.&'’\-]*){0,3})"
)
_EMAIL_REL_NAMES = frozenset(
    {
        "a_pour_email",
        "a_pour_mail",
        "a_pour_e_mail",
        "email",
        "mail",
        "courriel",
    }
)

_MAIL_COMPOSE_SYSTEM = f"""
Tu rédiges un brouillon d'e-mail de prospection personnalisé en français pour {OWNER_DISPLAY_NAME}.
Réponds UNIQUEMENT avec un JSON valide, sans markdown :
{{"subject":"…","body":"…"}}
Structure du body :
1) Accroche : nom de l'org + 1 fait concret du « Contexte destinataire » (produit / métier)
2) Pont : en quoi l'expérience produit / ingénierie de {OWNER_DISPLAY_NAME} peut aider CETTE org
3) Preuve : 1 réalisation GitHub / portfolio Moïse (SINDIA, Wast-O, HominidAi, RAG…),
  JAMAIS projets OpenClassrooms (Booki, Kasa, Ohmyfood…), JAMAIS Pictaderm / JST / WordPress
4) CTA léger (15 min)
Forme : commence par « Bonjour, », termine par « Bien cordialement,\\n{OWNER_DISPLAY_NAME} » ; 4–7 phrases.
1 seule preuve portfolio (max 2). Pas de catalogue de projets.
Interdits :
- pitch WordPress / grille 100–500 € / site-offre
- objet générique (« Proposition de site web », « solution innovante… »)
- inventer réunion, date, rencontre ou fait hors contexte destinataire / portfolio
- déduire un métier du local-part e-mail
- citer Pictaderm / JST / missions tiers
"""

_GENERIC_MAIL_SUBJECTS = frozenset(
    {
        "proposition de site web",
        "prise de contact",
        "suite à notre échange",
        "proposition de collaboration",
        "opportunité de collaboration",
        "une solution innovante pour votre entreprise",
        *_MQ_GENERIC,
    }
)


def _is_real_email(to: str) -> bool:
    t = (to or "").strip()
    if not _EMAIL_RE.fullmatch(t):
        return False
    return not t.lower().endswith(("@example.com", "@example.org", "@test.local"))


def _is_meta_instruction(text: str) -> bool:
    """True si le texte est une consigne (« propose un texte ») pas le contenu du mail."""
    t = (text or "").strip()
    if not t:
        return True
    if len(t) > 120 and _META_RE.search(t):
        return True
    return bool(
        re.search(
            r"(?i)\b(propos(?:e|er)\s+(?:moi\s+)?un\s+texte|tu\s+peux\s+me|"
            r"peux[- ]tu|g[eé]n[eè]re(?:r)?\s+(?:un\s+)?(?:mail|texte))\b",
            t,
        )
    )


def extract_org_candidates(message: str) -> list[str]:
    """Noms d'org / startup mentionnés pour résoudre un email graphe."""
    msg = (message or "").strip()
    if not msg:
        return []
    out: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        name = (raw or "").strip(" .,;:!?«»\"'()[]")
        if not name or "@" in name or len(name) < 2:
            return
        if _is_meta_instruction(name):
            return
        if re.fullmatch(
            r"(?i)mail|e-?mail|brouillon|message|texte|personnalis[ée]e?",
            name,
        ):
            return
        key = name.casefold()
        if key in seen:
            return
        seen.add(key)
        out.append(name)

    for m in _ORG_AFTER_PREP_RE.finditer(msg):
        _add(m.group(1))
    _title_stop = {
        "bonjour",
        "bien",
        "cordialement",
        "proposition",
        "wordpress",
        "gmail",
        "workspace",
        "brouillon",
        "personnalisé",
        "personnalise",
    }
    for tok in re.findall(r"\b([A-ZÀ-Ý][\w.&'’\-]{1,40})\b", msg):
        if tok.casefold() in _title_stop:
            continue
        _add(tok)
    return out


def lookup_email_for_org(user_id: str, org: str) -> str | None:
    """Résout org → email via graphe (a_pour_email) puis candidates acceptées."""
    org = (org or "").strip()
    if not org:
        return None
    try:
        from core.relations_store import norm_symbol

        nom = norm_symbol(org)
    except Exception:
        nom = org.casefold().strip()

    if not nom:
        return None

    use_neo = True
    try:
        from graph.store import vers_neo4j as _vers_neo

        use_neo = bool(_vers_neo())
    except Exception:
        use_neo = True

    # 1) Neo4j
    try:
        if use_neo:
            from graph.neo4j_store import get_driver

            drv = get_driver()
            with drv.session() as session:
                row = session.run(
                    """
                    MATCH (a:Symbole {user_id: $u, nom: $n})-[r:PAIR]->(b:Symbole)
                    WHERE b.nom CONTAINS '@'
                      AND (
                        r.rel IN $rels
                        OR toLower(coalesce(r.rel,'')) CONTAINS 'email'
                        OR toLower(coalesce(r.rel,'')) CONTAINS 'mail'
                      )
                    RETURN b.nom AS email
                    LIMIT 1
                    """,
                    u=user_id,
                    n=nom,
                    rels=list(_EMAIL_REL_NAMES),
                ).single()
                if row and _is_real_email(str(row["email"] or "")):
                    return str(row["email"]).strip()
                # fuzzy : nom contenu
                row = session.run(
                    """
                    MATCH (a:Symbole {user_id: $u})-[r:PAIR]->(b:Symbole)
                    WHERE toLower(a.nom) CONTAINS $frag
                      AND b.nom CONTAINS '@'
                      AND (
                        r.rel IN $rels
                        OR toLower(coalesce(r.rel,'')) CONTAINS 'email'
                        OR toLower(coalesce(r.rel,'')) CONTAINS 'mail'
                      )
                    RETURN b.nom AS email
                    ORDER BY size(a.nom) ASC
                    LIMIT 1
                    """,
                    u=user_id,
                    frag=nom[:24],
                    rels=list(_EMAIL_REL_NAMES),
                ).single()
                if row and _is_real_email(str(row["email"] or "")):
                    return str(row["email"]).strip()
    except Exception:
        pass

    # 2) Candidates acceptées (file relations)
    try:
        from db import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                """
                SELECT droite FROM relation_candidates
                WHERE user_id = %s AND statut = 'accepted'
                  AND droite ILIKE '%%@%%'
                  AND lower(gauche) LIKE %s
                  AND (
                    lower(rel) LIKE '%%email%%'
                    OR lower(rel) LIKE '%%mail%%'
                    OR lower(rel) LIKE '%%courriel%%'
                  )
                ORDER BY decided_at DESC NULLS LAST, created_at DESC
                LIMIT 1
                """,
                (user_id, f"%{nom}%"),
            ).fetchone()
            if row:
                mail = str(dict(row).get("droite") or "").strip()
                if _is_real_email(mail):
                    return mail
        finally:
            conn.close()
    except Exception:
        pass
    return None


def resolve_to_from_graph(user_id: str, message: str) -> tuple[str, str]:
    """(email, org) si une org du message a un a_pour_email connu."""
    for org in extract_org_candidates(message):
        mail = lookup_email_for_org(user_id, org)
        if mail:
            return mail, org
    return "", ""


def parse_mail_request(message: str) -> dict[str, str]:
    """Extrait to / subject / hint (consigne) — jamais la meta comme corps."""
    msg = (message or "").strip()
    to = ""
    em = _EMAIL_RE.search(msg)
    if em:
        to = em.group(0)
    else:
        m = _MAIL_TO_RE.search(msg)
        if m:
            cand = m.group(1).strip().rstrip(".,;")
            to = cand if "@" in cand else ""

    subject = ""
    hint = msg
    mp = _MAIL_POUR_RE.search(msg)
    if mp:
        cand = mp.group(1).strip()
        # « pour un site… à email@… » = sujet métier, pas l'objet du mail
        cand_no_mail = _EMAIL_RE.sub("", cand)
        cand_no_mail = re.sub(
            r"(?i)\b(tu\s+peux(?:\s+en)?(?:\s+[ée]crire)?(?:\s+un)?\??|"
            r"peux[- ]tu.*|s'il\s+te\s+pla[îi]t)\b.*$",
            "",
            cand_no_mail,
        )
        cand_no_mail = re.sub(r"\s+[àa]\s*[,;]?\s*$", "", cand_no_mail)
        cand_no_mail = cand_no_mail.strip(" ,;—-?")
        topic_like = bool(
            re.search(
                r"(?i)\b(site|sites|wordpress|offre|offres|web|prospection|"
                r"relance|devis|personnalis)",
                cand_no_mail,
            )
        )
        if _is_meta_instruction(cand) or "@" in cand or topic_like or len(cand) > 70:
            hint = cand_no_mail or msg
        else:
            hint = cand_no_mail or msg
            # Nom d'org seul (« pour Biolevate ») ≠ objet du mail
            bare_org = bool(
                re.fullmatch(
                    r"[A-Za-zÀ-ÿ0-9][\w.&'’\-]*(?:\s+[A-ZÀ-Ý0-9][\w.&'’\-]*){0,3}",
                    cand_no_mail or "",
                )
            )
            if not bare_org:
                subject = cand_no_mail.split(".")[0][:80].strip()
    if re.search(r"(?i)\bsite|wordpress|personnalis", msg) and re.search(
        r"(?i)\bprospect|relance|mail", msg
    ):
        if not subject:
            subject = "Proposition de site web"
    elif re.search(r"(?i)\bprospect|relance", msg) and not subject:
        subject = "Prise de contact"
    return {"to": to, "subject": subject, "hint": hint}


_PORTFOLIO_SKIP = frozenset(
    {
        "site_offre",
        "wordpress",
        "wordpress_site",
        # Missions / cas JST6 — pas le portfolio GitHub de Moïse
        "pictaderm_medtech",
        "adostin_sante_connectee",
        "parallel_hds_rpa",
        "iterio_iot_flotte",
        "hodor_ai_gateway",
        "sgw_paiement",
        "scaleway_engineering_manager",
        "hiliup_cto",
        "olpo_cto",
        "trombinosnap",
        "iasset_methode",
        "oauth2_grpc_gateway",
        "jst6",
        "jean_sebastien_techer",
        # Parcours OpenClassrooms (formation) — pas des flagships
        "gh_booki",
        "gh_ohmyfood",
        "gh_print_it",
        "gh_kasa_project",
        "gh_sophie_bluel_portfolio",
        "gh_nina_carducci_portfolio",
        "gh_debuggez_une_application_en_react_j",
        "gh_portfolio",
        "argent_bank",
        "booki",
        "ohmyfood",
        "print_it",
        "kasa_project",
    }
)
_PORTFOLIO_OWN_BRANDS = frozenset(
    {
        "sindia",
        "sindia_showcase",
        "wasto",
        "wasto_tri_selectif",
        "zot_ai",
        "zot_si",
        "zot_web",
        "mi_koz",
        "rag_knowledge_bot",
        "hominid_ai",
    }
)


def _pretty_repo_label(pid: str) -> str:
    s = (pid or "").strip()
    if s.startswith("gh_"):
        s = s[3:]
    return s.replace("_", " ").strip()


def _portfolio_flagship_context(user_id: str = DEFAULT_USER_ID) -> str:
    """Portfolio Moïse = projets GitHub (+ marques propres), jamais cas clients JST."""
    blurbs: dict[str, str] = {}
    try:
        from world.portfolio_graph import PROJECTS

        for p in PROJECTS:
            pid = str(p.get("id") or "").strip()
            if not pid or pid in _PORTFOLIO_SKIP:
                continue
            try:
                from world.portfolio_import import is_openclassrooms_project

                if is_openclassrooms_project(
                    pid,
                    name=str(p.get("id") or ""),
                    description=str(p.get("blurb") or ""),
                ):
                    continue
            except Exception:
                pass
            # Exclure catalogue JST (owner / client renseigné)
            owner = str(p.get("owner") or "").casefold()
            if owner in {"jean_sebastien", "jean-sebastien", "jst6"} and pid not in _PORTFOLIO_OWN_BRANDS:
                continue
            if p.get("client") and pid not in _PORTFOLIO_OWN_BRANDS and not pid.startswith("gh_"):
                continue
            blurb = str(p.get("blurb") or "").strip()
            if blurb and "wordpress" not in blurb.casefold() and "pictaderm" not in blurb.casefold():
                blurbs[pid] = blurb
    except Exception:
        pass

    gh: list[str] = []
    brands: list[str] = []
    try:
        from world.portfolio_import import is_openclassrooms_project
        from graph.neo4j_store import get_driver
        from graph.store import vers_neo4j

        if vers_neo4j():
            drv = get_driver()
            with drv.session() as session:
                rows = list(
                    session.run(
                        """
                        MATCH (a:Symbole {user_id: $u, nom: 'moise'})
                              -[r:PAIR {rel: 'construit'}]->(b:Symbole)
                        WHERE NOT b.nom IN $skip
                        RETURN b.nom AS projet
                        ORDER BY projet
                        """,
                        u=user_id,
                        skip=list(_PORTFOLIO_SKIP),
                    )
                )
                for r in rows:
                    pid = str(r.get("projet") or "")
                    if not pid or is_openclassrooms_project(pid):
                        continue
                    if pid.startswith("gh_"):
                        gh.append(pid)
                    elif pid in _PORTFOLIO_OWN_BRANDS:
                        brands.append(pid)
    except Exception:
        from world.portfolio_import import is_openclassrooms_project as _is_oc

        gh = [
            k
            for k in blurbs
            if k.startswith("gh_") and not _is_oc(k)
        ]
        brands = [k for k in blurbs if k in _PORTFOLIO_OWN_BRANDS]

    # Priorité : marques propres, puis repos gh_* non-OC
    ordered = list(
        dict.fromkeys(
            brands
            + gh
            + [
                k
                for k in blurbs
                if k.startswith("gh_") and k not in _PORTFOLIO_SKIP
            ]
        )
    )
    if not ordered:
        return (
            "- Portfolio GitHub (vinapol) : SINDIA, chatbot-architectures-showcase, "
            "rag-knowledge-bot, HominidAi, Wast’O, Zot SI…\n"
            "- Angle : produits / flagships — pas OpenClassrooms "
            "(Booki, Kasa, Ohmyfood…) ni cas clients JST."
        )
    lines: list[str] = ["- Réalisations GitHub / portfolio Moïse :"]
    for pid in ordered:
        blurb = blurbs.get(pid) or ""
        label = _pretty_repo_label(pid)
        lines.append(f"  • {label}" + (f" — {blurb}" if blurb else ""))
        if len(lines) >= 10:
            break
    lines.append(
        "- Ne pas citer Pictaderm, Adostin ni d'autres missions JST6 comme "
        "si c'étaient les projets de Moïse."
    )
    return "\n".join(lines)


def _offer_memory_context(user_id: str = DEFAULT_USER_ID) -> str:
    """Contexte offre = portfolio phare (plus de site-offre / WordPress)."""
    return _portfolio_flagship_context(user_id)


_ORG_CTX_SKIP_RELS = frozenset(
    {
        "a_pour_email",
        "a_pour_mail",
        "email",
        "mail",
        "courriel",
    }
)


def _org_graph_context(user_id: str, org: str, *, limit: int = 8) -> str:
    """Relations graphe utiles sur l'org destinataire (produit, site…)."""
    org = (org or "").strip()
    if not org:
        return ""
    try:
        from core.relations_store import norm_symbol
        from graph.neo4j_store import get_driver
        from graph.store import vers_neo4j

        if not vers_neo4j():
            return ""
        nom = norm_symbol(org)
        if not nom:
            return ""
        drv = get_driver()
        with drv.session() as session:
            rows = list(
                session.run(
                    """
                    MATCH (a:Symbole {user_id: $u, nom: $n})-[r:PAIR]->(b:Symbole)
                    RETURN r.rel AS rel, b.nom AS droite
                    LIMIT 40
                    """,
                    u=user_id,
                    n=nom,
                )
            )
    except Exception:
        return ""
    prefer = (
        "produit",
        "site",
        "web",
        "startup",
        "propose",
        "provide",
        "offre",
        "metier",
        "secteur",
    )
    scored: list[tuple[int, str]] = []
    for row in rows:
        rel = str(row.get("rel") or "").strip()
        droite = str(row.get("droite") or "").strip()
        if not rel or not droite or "@" in droite:
            continue
        if rel.casefold() in _ORG_CTX_SKIP_RELS:
            continue
        if droite.startswith("http") and "site" not in rel.casefold():
            # garder quand même les sites
            pass
        low = f"{rel} {droite}".casefold()
        score = 0
        for p in prefer:
            if p in low:
                score += 2
        if "http" in low:
            score += 1
        # bruit marketing verbe anglais générique
        if rel.casefold() in {"bridge", "turn", "ensure", "support", "automate"}:
            score -= 1
        line = f"- {org} —{rel}→ {droite}"
        scored.append((score, line))
    scored.sort(key=lambda x: (-x[0], x[1]))
    lines = [ln for sc, ln in scored if sc >= 0][:limit]
    if not lines and scored:
        lines = [ln for _, ln in scored[:3]]
    # Enrichir avec souvenir « produits sites lus » si présent
    try:
        from db import get_connection

        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT left(content, 420) AS c FROM facts
                WHERE user_id=%s
                  AND (
                    content ILIKE %s
                    OR %s = ANY(tags)
                  )
                ORDER BY created_at DESC NULLS LAST
                LIMIT 3
                """,
                (user_id, f"%{org}%", "startup"),
            )
            for row in cur.fetchall() or []:
                c = str(row.get("c") or "").strip()
                if not c or org.casefold() not in c.casefold():
                    continue
                # extraire la ligne qui cite l'org
                pick = ""
                for line in c.splitlines():
                    if org.casefold() in line.casefold() and len(line.strip()) >= 12:
                        pick = line.strip()
                        break
                if not pick:
                    pick = c.splitlines()[0].strip()
                lines.append(f"- mémoire produit : {pick[:220]}")
                break
    except Exception:
        pass
    return "\n".join(lines[: limit + 2])


def _fallback_mail(goal: str, *, org: str = "", org_ctx: str = "") -> tuple[str, str]:
    org_l = (org or "").strip()
    # Accroche légère si on connaît l'org
    if org_l and org_ctx:
        hook = ""
        for ln in org_ctx.splitlines():
            if "→" not in ln or "http" in ln.casefold():
                continue
            # « Org —rel→ value » → phrase courte
            m = re.search(r"—\s*([^→]+)\s*→\s*(.+)$", ln)
            if not m:
                continue
            rel = re.sub(r"[_]+", " ", m.group(1)).strip()
            val = m.group(2).strip().replace("_", " ")
            if rel.casefold().startswith("a pour"):
                hook = val
            else:
                hook = f"{val}"
            break
        if not hook:
            for ln in org_ctx.splitlines():
                if "http" in ln.casefold():
                    m = re.search(r"(https?://\S+)", ln)
                    if m:
                        hook = f"votre site {m.group(1).rstrip('/')}"
                    break
        subject = f"Échange produit avec {org_l}"
        if hook:
            lead = (
                f"En suivant le travail de {org_l} sur « {hook} », "
                "je me suis demandé si un regard externe produit / ingénierie "
                "pourrait vous être utile (cadrage, vitrine technique, intégrations)."
            )
        else:
            lead = (
                f"Je suis le travail de {org_l} et je me demandais si mon expérience "
                "produit / IA / SI pourrait croiser un besoin de votre côté."
            )
        body = (
            "Bonjour,\n\n"
            f"{lead}\n\n"
            "Mes réalisations publiques sont sur GitHub (vinapol) — notamment "
            "SINDIA, un bot RAG, HominidAi et Wast’O. "
            "Auriez-vous 15 minutes pour voir s’il y a un angle pertinent ?\n\n"
            "Bien cordialement,\nMoïse"
        )
        return subject, body
    if org_l:
        return (
            f"Échange produit avec {org_l}",
            "Bonjour,\n\n"
            f"Je me permets de vous écrire au sujet de {org_l}. "
            "Je construis des produits logiciels (assistant déterministe, RAG, "
            "apps web) — visibles sur mon GitHub — et cherche des échanges ciblés.\n\n"
            "Seriez-vous disponible pour un court échange ?\n\n"
            "Bien cordialement,\nMoïse",
        )
    if re.search(r"(?i)site|wordpress|personnalis|vitrine", goal or ""):
        return (
            "Échange autour de votre produit",
            "Bonjour,\n\n"
            "Je me permets de vous écrire : j’aide des équipes à clarifier et "
            "livrer leur produit logiciel, à partir de réalisations GitHub comme "
            "SINDIA, HominidAi ou un bot RAG.\n\n"
            "Seriez-vous disponible pour un court échange afin de voir ce qui "
            "pourrait vous être utile ?\n\n"
            "Bien cordialement,\nMoïse",
        )
    if re.search(r"(?i)prospect|relance", goal or ""):
        return (
            "Prise de contact",
            "Bonjour,\n\n"
            "Je me permets de vous écrire au sujet d'une opportunité de collaboration. "
            "Seriez-vous disponible pour un court échange cette semaine ?\n\n"
            "Bien cordialement,\nMoïse",
        )
    return (
        "Suite à notre échange",
        "Bonjour,\n\n"
        "Je reviens vers vous comme convenu. N'hésitez pas à me dire "
        "quand vous êtes disponible pour en parler.\n\n"
        "Bien cordialement,\nMoïse",
    )


def _parse_compose_json(raw: str) -> tuple[str, str] | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
        data = json.loads(text)
    except Exception:
        return None
    subject = str(data.get("subject") or "").strip()
    body = str(data.get("body") or "").strip()
    if not body:
        return None
    if _is_meta_instruction(body) or _is_meta_instruction(subject):
        return None
    if not subject:
        subject = "Suite à notre échange"
    return subject[:120], body


def _score_mail_draft(
    subject: str,
    body: str,
    *,
    org: str,
    org_ctx: str,
    portfolio_ctx: str,
    goal: str,
) -> dict[str, Any]:
    from world.mail_quality import check_mail_draft, portfolio_labels_from_context

    return check_mail_draft(
        subject=subject,
        body=body,
        org=org,
        org_ctx=org_ctx,
        portfolio_labels=portfolio_labels_from_context(portfolio_ctx),
        goal=goal,
    )


def compose_mail_llm(
    goal: str,
    to: str = "",
    *,
    user_id: str = DEFAULT_USER_ID,
    hint: str = "",
    org: str = "",
) -> tuple[str, str, dict[str, Any]]:
    """Rédige objet + corps via LLM ; checklist qualité en 3e valeur."""
    from world.mail_quality import examples_prompt_block

    org_name = (org or "").strip()
    if not org_name:
        for cand in extract_org_candidates(goal or ""):
            org_name = cand
            break
    org_ctx_raw = _org_graph_context(user_id, org_name) if org_name else ""
    from world.mail_quality import redact_untrusted_urls

    org_ctx = redact_untrusted_urls(org_ctx_raw)
    offers = _offer_memory_context(user_id)
    examples = examples_prompt_block(limit=2)

    def _finalize(subject: str, body: str) -> tuple[str, str, dict[str, Any]]:
        q = _score_mail_draft(
            subject,
            body,
            org=org_name,
            org_ctx=org_ctx,
            portfolio_ctx=offers,
            goal=goal,
        )
        return subject, body, q

    try:
        from input.models import client_for

        client, model = client_for("chitchat")
        r = client.chat.completions.create(
            model=model,
            temperature=0.35,
            timeout=45.0,
            messages=[
                {"role": "system", "content": _MAIL_COMPOSE_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"Demande utilisateur : {goal}\n"
                        f"Sujet / angle : {hint or '(déduire de la demande)'}\n"
                        f"Destinataire (email) : {to or '(à préciser plus tard)'}\n"
                        f"Organisation : {org_name or '(inconnue)'}\n"
                        "Important : le destinataire n'indique PAS le métier "
                        "de Moïse — ignore le local-part de l'e-mail.\n"
                        f"Contexte destinataire (graphe, à citer) :\n"
                        f"{org_ctx or '(aucun fait graphe)'}\n"
                        f"Offres / faits mémoire à utiliser :\n{offers}\n\n"
                        f"{examples}"
                    ),
                },
            ],
        )
        parsed = _parse_compose_json(r.choices[0].message.content or "")
        if parsed:
            subject, body = parsed
            # Garde-fous post-LLM
            if "@" in subject or _EMAIL_RE.search(subject):
                subject = (
                    f"Échange autour de {org_name}"
                    if org_name
                    else (
                        "Proposition de site web"
                        if re.search(r"(?i)site|wordpress|personnalis", goal)
                        else "Prise de contact"
                    )
                )
            if org_name and subject.strip().casefold() == org_name.casefold():
                subject = f"Échange produit avec {org_name}"
            if subject.strip().casefold() in _GENERIC_MAIL_SUBJECTS and org_name:
                subject = f"Échange produit avec {org_name}"
            if re.search(r"(?i)\b(meuble|teck|furniture|teak)\b", body) and re.search(
                r"(?i)site|wordpress|web|personnalis", goal
            ):
                fs, fb = _fallback_mail(goal, org=org_name, org_ctx=org_ctx)
                return _finalize(fs, fb)
            # Trop générique : pitch WP sans le destinataire ni un fait contexte
            if org_name and org_ctx:
                has_org = bool(re.search(re.escape(org_name), body, re.I))
                ctx_tokens = [
                    t
                    for t in re.findall(r"[A-Za-zÀ-ÿ]{4,}", org_ctx)
                    if t.casefold() not in {org_name.casefold(), "http", "https", "www"}
                ][:12]
                has_fact = any(
                    re.search(re.escape(t), body, re.I) for t in ctx_tokens if len(t) > 4
                )
                generic_wp = bool(
                    re.search(r"(?i)wordpress.{0,40}100.{0,10}500", body)
                ) and not has_fact
                if (not has_org and not has_fact) or generic_wp:
                    fs, fb = _fallback_mail(goal, org=org_name, org_ctx=org_ctx)
                    return _finalize(fs, fb)
            subject, body, quality = _finalize(subject, body)
            if not quality.get("ok"):
                # Repli ancré graphe si le LLM invente / rate la checklist
                fs, fb = _fallback_mail(goal, org=org_name, org_ctx=org_ctx)
                fs, fb, q2 = _finalize(fs, fb)
                if q2.get("ok") or len(q2.get("reasons") or []) <= len(
                    quality.get("reasons") or []
                ):
                    return fs, fb, q2
            return subject, body, quality
    except Exception:
        pass
    fs, fb = _fallback_mail(goal, org=org_name, org_ctx=org_ctx)
    return _finalize(fs, fb)


def _format_draft_reply(
    to: str,
    subject: str,
    body: str,
    *,
    need_to: bool,
    quality: dict[str, Any] | None = None,
) -> str:
    from world.mail_quality import format_quality_banner

    shown_to = to if to else "(adresse manquante)"
    draft_block = f"À : {shown_to}\nObjet : {subject}\n\n{body}"
    banner = format_quality_banner(quality)
    if need_to:
        tip = (
            "Gmail est OK — il manque une vraie adresse. "
            "Dis par ex. « le destinataire est alice@domaine.com »."
        )
    else:
        tip = (
            "Ouvre le brouillon dans Workspace pour le modifier et l’envoyer. "
            "Une fois envoyé, le fil apparaît dans Suivi."
        )
    head = (
        "Brouillon prêt (non envoyé) — ouvre-le dans Workspace."
        if not quality or quality.get("ok")
        else "Brouillon à corriger (checklist) — ouvre-le dans Workspace."
    )
    parts = [head, "", f"```mail\n{draft_block}\n```"]
    if banner:
        parts.extend(["", banner])
    parts.extend(["", tip])
    return "\n".join(parts)


def build_mail_draft(
    message: str,
    user_id: str = DEFAULT_USER_ID,
    *,
    project_id: str | None = None,
) -> dict[str, Any]:
    # Si un brouillon existe : patch destinataire et/ou objet (sans régénérer)
    existing = get_draft(user_id)
    only_email = _EMAIL_RE.fullmatch((message or "").strip())
    patch_to = None
    m_dest = re.search(
        r"(?i)(?:destinataire|adresse|envoie\s+[àa]|envoyer\s+[àa]|mail\s+[àa])\s+"
        r"(?:est\s+|:\s*)?([\w.+-]+@[\w.-]+\.\w+)",
        message or "",
    )
    if m_dest:
        patch_to = m_dest.group(1)
    elif only_email:
        patch_to = (message or "").strip()

    patch_subject = None
    m_subj = re.search(
        r"(?i)(?:objet|sujet)(?:\s+du\s+mail)?\s*(?:est|:|en)\s*"
        r"[«\"']?(.+?)[»\"']?\s*$",
        (message or "").strip(),
    )
    if m_subj:
        cand = m_subj.group(1).strip().rstrip(".")
        if cand and "@" not in cand and len(cand) <= 120:
            patch_subject = cand

    pid = project_id or (existing or {}).get("project_id")

    if existing and (
        (patch_to and _is_real_email(patch_to)) or patch_subject
    ):
        to = (
            patch_to
            if patch_to and _is_real_email(patch_to)
            else (existing.get("to") or "")
        )
        subject = patch_subject or existing.get("subject") or "Suite à notre échange"
        body = existing.get("body") or ""
        save_draft(
            user_id,
            to=to,
            subject=subject,
            body=body,
            goal=existing.get("goal") or message,
            project_id=pid,
        )
        bits = []
        if patch_to and _is_real_email(patch_to):
            bits.append(f"destinataire → {to}")
        if patch_subject:
            bits.append(f"objet → « {subject} »")
        return {
            "ok": True,
            "draft": {"to": to, "subject": subject, "body": body},
            "reply": (
                "Brouillon mis à jour ("
                + ", ".join(bits)
                + ").\n\n"
                + _format_draft_reply(
                    to,
                    subject,
                    body,
                    need_to=not _is_real_email(to),
                    quality=(existing or {}).get("quality"),
                )
            ),
            "deterministic": True,
        }

    parsed = parse_mail_request(message)
    to = parsed["to"]
    org_hint = ""
    if not _is_real_email(to):
        to, org_hint = resolve_to_from_graph(user_id, message)
    if not org_hint:
        for cand in extract_org_candidates(message):
            org_hint = cand
            break
    hint = (parsed.get("hint") or "").strip()
    if org_hint and org_hint.casefold() not in hint.casefold():
        hint = f"{hint} — destinataire : {org_hint}".strip(" —")
    composed = compose_mail_llm(
        message,
        to=to,
        user_id=user_id,
        hint=hint,
        org=org_hint,
    )
    if len(composed) == 3:
        subject, body, quality = composed
    else:
        subject, body = composed  # type: ignore[misc]
        quality = {"ok": True, "reasons": [], "warnings": ["checklist non exécutée"]}
    # Objet parse : ne jamais écraser un objet composé par un défaut générique
    # (« Proposition de site web ») ni par le seul nom d'org.
    ps = (parsed.get("subject") or "").strip()
    if (
        ps
        and not org_hint
        and not _is_meta_instruction(ps)
        and "@" not in ps
        and len(ps) <= 60
        and ps.casefold() not in _GENERIC_MAIL_SUBJECTS
        and not re.search(r"(?i)\b(peux|rédig|écrit|propos)\b", ps)
    ):
        subject = ps
    save_draft(
        user_id,
        to=to,
        subject=subject,
        body=body,
        goal=message,
        project_id=pid,
        quality=quality,
    )
    need_to = not _is_real_email(to)
    return {
        "ok": True,
        "draft": {"to": to, "subject": subject, "body": body, "quality": quality},
        "quality": quality,
        "reply": _format_draft_reply(
            to, subject, body, need_to=need_to, quality=quality
        ),
        "deterministic": False,
    }


def parse_draft_panel(text: str) -> dict[str, str]:
    """Parse le panneau « À : / Objet : / corps » édité dans le chat."""
    raw = (text or "").replace("\r\n", "\n").strip()
    to, subject = "", ""
    body_lines: list[str] = []
    seen_blank_after_headers = False
    for line in raw.split("\n"):
        if not seen_blank_after_headers:
            m_to = re.match(r"(?i)^À\s*:\s*(.*)$", line)
            m_subj = re.match(r"(?i)^Objet\s*:\s*(.*)$", line)
            if m_to:
                cand = m_to.group(1).strip()
                if cand and "manquante" not in cand.casefold():
                    to = cand
                continue
            if m_subj:
                subject = m_subj.group(1).strip()
                continue
            if line.strip() == "":
                seen_blank_after_headers = True
                continue
            # Ligne hors en-tête → début du corps
            seen_blank_after_headers = True
            body_lines.append(line)
            continue
        body_lines.append(line)
    return {
        "to": to,
        "subject": subject,
        "body": "\n".join(body_lines).strip(),
    }


def confirm_mail_send(
    user_id: str = DEFAULT_USER_ID,
    message: str | None = None,
    *,
    to: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    draft = get_draft(user_id)
    if not draft and not (to or subject or body):
        return {
            "ok": False,
            "error": "aucun brouillon en attente",
            "reply": "Aucun brouillon à envoyer. Demande d'abord « rédige un mail à… ».",
            "deterministic": True,
        }
    draft = draft or {"to": "", "subject": "", "body": "", "goal": None}
    pid = project_id or draft.get("project_id")

    # Destinataire figé à la confirmation (H2) : seul le kwarg explicite
    # ``to`` (bouton / panneau UI) peut le poser. Jamais une adresse scrapée
    # dans le message chat (texte piégé → exfiltration).
    new_to = (to or "").strip() or (draft.get("to") or "")
    new_subject = (subject if subject is not None else None)
    new_body = (body if body is not None else None)
    if message and to is None and subject is None and body is None:
        # Chat « envoie » court : on n'altère ni destinataire ni contenu.
        # Le panneau éditable passe toujours par to/subject/body explicites
        # (assist_mail_send).
        pass
    elif message:
        panel = parse_draft_panel(message)
        # Ne jamais prendre panel["to"] — destinataire réservé aux kwargs UI.
        if subject is None and panel.get("subject"):
            new_subject = panel["subject"]
        if body is None and panel.get("body"):
            new_body = panel["body"]

    if new_subject is None:
        new_subject = draft.get("subject") or ""
    if new_body is None:
        new_body = draft.get("body") or ""

    save_draft(
        user_id,
        to=new_to,
        subject=str(new_subject),
        body=str(new_body),
        goal=draft.get("goal"),
        project_id=pid,
    )
    draft = get_draft(user_id) or draft
    send_to = draft.get("to") or ""

    if not _is_real_email(send_to):
        return {
            "ok": False,
            "error": "destinataire invalide",
            "reply": (
                "Gmail est connecté, mais le destinataire manque ou est un placeholder. "
                "Indique une adresse dans « À : » puis clique Envoyer."
            ),
            "draft": draft,
            "deterministic": True,
        }
    from tools.google_api import mail_send

    # Bouton Envoyer = confirmation explicite → bypass gate HITL_DOCS
    res = mail_send(
        user_id=user_id,
        to=send_to,
        subject=draft.get("subject") or "(sans objet)",
        body=draft.get("body") or "",
        hitl_bypass=True,
    )
    if res.get("ok"):
        clear_draft(user_id)
        track = None
        try:
            from memory.mail_threads import record_sent

            track = record_sent(
                user_id,
                to=send_to,
                subject=draft.get("subject") or "(sans objet)",
                body=draft.get("body") or "",
                gmail_id=res.get("id"),
                thread_id=res.get("threadId") or res.get("thread_id"),
            )
        except Exception as e:
            track = {"ok": False, "error": str(e)}
        # Boucle learn : synthèse descriptive (jamais le corps) → mémoire → prior
        try:
            from world.loop_learn import record_outcome

            goal = (draft.get("goal") or "").strip()
            subj = (draft.get("subject") or "").strip()
            theme = ""
            src = goal or subj
            if re.search(r"(?i)prospect|offre|site|wordpress|devis", src):
                theme = "prospection / offre site web"
            elif re.search(r"(?i)relance", src):
                theme = "relance"
            elif re.search(r"(?i)rdv|rendez", src):
                theme = "prise de rendez-vous"
            elif subj:
                words = [w for w in re.split(r"\W+", subj) if len(w) > 2][:5]
                theme = " ".join(words).lower() or "suivi"
            else:
                theme = "suivi"
            to_domain = send_to.split("@")[-1] if "@" in send_to else send_to
            record_outcome(
                user_id,
                "mail",
                {
                    "ok": True,
                    "kind": "sent",
                    "theme": theme,
                    "to_domain": to_domain,
                },
                project_id=pid,
                source="mail:sent",
                extra_tags=["envoyé", "mail"],
            )
        except Exception:
            pass
        due = (track or {}).get("due_relance_at")
        tip = (
            f" Je suivrai ce fil — relance proposée vers le {str(due)[:10]}."
            if track and track.get("ok") and due
            else ""
        )
        return {
            "ok": True,
            "reply": (
                f"Mail envoyé à {send_to} — objet « {draft.get('subject')} ».{tip}"
            ),
            "result": res,
            "thread": track,
            "deterministic": True,
        }
    return {
        "ok": False,
        "error": res.get("error"),
        "reply": (
            f"Envoi impossible : {res.get('error') or 'erreur Gmail'}. "
            "Si l'auth a expiré : `../.venv/bin/python tools/google_oauth.py`."
        ),
        "result": res,
        "deterministic": True,
    }


def prospect_assist(user_id: str, message: str) -> dict[str, Any]:
    """Tente MCP Texer / fallback message clair."""
    # Demande de texte / mail de prospection → rédaction HITL
    if re.search(
        r"(?i)\b(propos(?:e|er)|r[eé]dig(?:e|er)|texte|[eé]cri(?:s|re)|mail|"
        r"relance|message)\b",
        message or "",
    ):
        return build_mail_draft(message, user_id=user_id)
    try:
        from tools.mcp_client import mcp_call, mcp_servers

        servers = mcp_servers()
        names = [s.get("name") for s in servers if s.get("name")]
        target = next(
            (
                n
                for n in names
                if n and ("texer" in n.lower() or "opportun" in n.lower())
            ),
            names[0] if names else None,
        )
        if target:
            for tool in (
                "opportunity_list",
                "opportunity_stats_sdr",
                "leads_list",
            ):
                try:
                    out = mcp_call(
                        user_id=user_id, server=target, tool=tool, arguments={}
                    )
                    if out.get("ok"):
                        payload = _short(out)
                        return {
                            "ok": True,
                            "reply": (
                                f"Prospection via MCP « {target}.{tool} ».\n\n"
                                f"```prospect\n{payload}\n```"
                            ),
                            "mcp": out,
                            "deterministic": True,
                        }
                except Exception:
                    continue
        return {
            "ok": True,
            "reply": (
                "Aucun outil de prospection MCP joignable pour l'instant. "
                "Branche ton serveur MCP (ex. Texer) dans le panneau MCP, "
                "ou demande « rédige un mail de relance à… » pour un brouillon local."
            ),
            "mcp_servers": names,
            "deterministic": True,
        }
    except Exception as e:
        return {
            "ok": True,
            "reply": (
                "Prospection : MCP indisponible. "
                f"({e}) Branche un serveur ou passe par un brouillon mail."
            ),
            "deterministic": True,
        }


def _short(out: dict) -> str:
    data = out.get("data") or out.get("result") or out
    text = str(data)
    if len(text) > 800:
        return text[:800] + "…"
    return text
