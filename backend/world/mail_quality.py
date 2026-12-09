"""Qualité brouillon mail — checklist déterministe + exemples few-shot.

Pas de score stylistique : pass/fail + raisons lisibles (HITL).
"""

from __future__ import annotations

import re
from typing import Any

# Objet trop vague / marketing vide
GENERIC_SUBJECTS = frozenset(
    {
        "proposition de site web",
        "prise de contact",
        "suite à notre échange",
        "proposition de collaboration",
        "opportunité de collaboration",
        "une solution innovante pour votre entreprise",
    }
)

_GENERIC_SUBJECT_RE = re.compile(
    r"(?i)^\s*"
    r"(?:une\s+)?(?:solution|proposition|offre)\s+innovante"
    r"|(?:pour\s+votre\s+entreprise)\s*$"
    r"|(?:opportunité|proposition)\s+de\s+(?:collab|partenariat)"
)

# Rencontre / date inventées (hors contexte fourni)
_MEETING_RE = re.compile(
    r"(?i)\b("
    r"lors\s+(?:de\s+)?(?:notre|la)\s+(?:r[eé]union|rencontre|[eé]change)"
    r"|nous\s+(?:nous\s+)?(?:sommes\s+)?(?:rencontr[eé]s?|vus)"
    r"|apr[eè]s\s+(?:notre|la)\s+(?:r[eé]union|rencontre)"
    r"|rendez[- ]vous\s+du"
    r"|le\s+\d{1,2}\s+(?:janvier|f[eé]vrier|mars|avril|mai|juin|juillet|"
    r"ao[uû]t|septembre|octobre|novembre|d[eé]cembre)"
    r"|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?"
    r")\b"
)

_FORBIDDEN_PROOF_RE = re.compile(
    r"(?i)\b(pictaderm|adostin|jst6|jean[\s\-]?s[eé]bastien)\b"
)

# Exemples courts — style à imiter, faits fictifs uniquement dans l'exemple
MAIL_EXAMPLES: list[dict[str, str]] = [
    {
        "id": "mail_ex_produit_court",
        "label": "prospection produit (court)",
        "subject": "Échange autour de votre plateforme de participation",
        "body": (
            "Bonjour,\n\n"
            "En regardant Cap Collectif — votre plateforme de participation "
            "citoyenne — je vois un produit où le cadrage produit et l’intégration "
            "comptent autant que le discours.\n\n"
            "De mon côté j’ai construit SINDIA (assistant déterministe local) et "
            "Wast’O (outil collectivités). Si un échange de 15 min peut être utile "
            "pour croiser vos besoins tech et mon expérience produit, je suis "
            "disponible.\n\n"
            "Bien cordialement,\nMoïse"
        ),
    },
    {
        "id": "mail_ex_preuve_unique",
        "label": "une seule preuve GitHub",
        "subject": "Échange produit avec Dust",
        "body": (
            "Bonjour,\n\n"
            "Dust (agents / collaboration multiplayer) m’intéresse pour le côté "
            "outil interne actionnable.\n\n"
            "J’ai notamment travaillé sur un assistant déterministe local (SINDIA) "
            "branché outils + graphe — pas un chatbot gadget. Ouvert à 15 min pour "
            "voir s’il y a un fit.\n\n"
            "Bien cordialement,\nMoïse"
        ),
    },
    {
        "id": "mail_ex_biolevate_style",
        "label": "fait destinataire + 1 preuve",
        "subject": "Échange autour de Traceable evidence",
        "body": (
            "Bonjour,\n\n"
            "Chez Biolevate, le positionnement « Traceable evidence » / Q&A médical "
            "gouverné m’a paru clair — la confiance sur les sources est le sujet.\n\n"
            "De mon côté, SINDIA ancre les réponses sur un graphe de faits plutôt "
            "que sur du texte libre. Si 15 min pour en parler vous va, dites-moi.\n\n"
            "Bien cordialement,\nMoïse"
        ),
    },
]


def examples_prompt_block(*, limit: int = 2) -> str:
    """Bloc few-shot pour le prompt compose (pas à recopier tel quel)."""
    chunks = [
        "EXEMPLES de bons mails (imiter structure & sobriété ; "
        "NE PAS recopier ; adapter aux FAITS fournis seulement) :"
    ]
    for ex in MAIL_EXAMPLES[: max(1, limit)]:
        chunks.append(
            f"---\nObjet : {ex['subject']}\n{ex['body'].rstrip()}\n"
        )
    chunks.append(
        "---\nRappels : 1 fait destinataire du graphe, 1 preuve portfolio max, "
        "pas de réunion inventée, pas de catalogue de projets."
    )
    return "\n".join(chunks)


def seed_mail_examples_memory(user_id: str = "moise") -> dict[str, Any]:
    """Ancre les exemples en faits mémoire (idempotent via tags)."""
    from memory.create_memory import create_memory

    created = 0
    errors: list[str] = []
    for ex in MAIL_EXAMPLES:
        text = (
            f"[exemple mail] {ex['label']}\n"
            f"Objet : {ex['subject']}\n\n{ex['body']}"
        )
        out = create_memory(
            text,
            tags=["mail_exemple", "prospection", ex["id"]],
            user_id=user_id,
            source=f"seed:mail_exemple:{ex['id']}",
            confiance=0.9,
            channel="server",
        )
        if out.get("ok"):
            created += 1
        else:
            errors.append(str(out.get("error") or out)[:120])
    return {"ok": len(errors) == 0, "created": created, "errors": errors[:5]}


def _tokens(text: str, *, min_len: int = 4) -> set[str]:
    return {
        t.casefold()
        for t in re.findall(r"[A-Za-zÀ-ÿ0-9]{4,}", text or "")
        if len(t) >= min_len
    }


def _org_fact_tokens(org: str, org_ctx: str) -> set[str]:
    skip = {
        (org or "").casefold(),
        "http",
        "https",
        "www",
        "pour",
        "site",
        "web",
        "startup",
        "paris",
        "a_pour_produit",
        "a_pour",
        "provide",
        "bring",
        "connect",
    }
    out: set[str] = set()
    for t in _tokens(org_ctx, min_len=4):
        if t in skip or t.startswith("http"):
            continue
        if re.fullmatch(r"\d+", t):
            continue
        out.add(t)
    return out


def _normalize_label(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").casefold())


def portfolio_labels_from_context(portfolio_ctx: str) -> list[str]:
    """Extrait les libellés preuves du bloc portfolio injecté au prompt."""
    labels: list[str] = []
    for line in (portfolio_ctx or "").splitlines():
        m = re.match(r"\s*[•\-]\s*(.+?)(?:\s+—\s+|$)", line)
        if not m:
            continue
        lab = m.group(1).strip()
        if not lab or lab.casefold().startswith("réalisations"):
            continue
        if lab.casefold().startswith("ne pas citer"):
            continue
        labels.append(lab)
    # Marques / repos usuels toujours autorisés
    for extra in (
        "sindia",
        "wasto",
        "wast'o",
        "zot si",
        "zot_si",
        "mi koz",
        "mi_koz",
        "hominid",
        "rag",
        "github",
    ):
        if extra not in {x.casefold() for x in labels}:
            labels.append(extra)
    return labels


def _trusted_site_urls(org_ctx: str) -> set[str]:
    """URLs du graphe (relation site), pas celles collées dans un résumé de page."""
    found: set[str] = set()
    for line in (org_ctx or "").splitlines():
        if not re.search(r"(?i)site|url|http", line):
            continue
        if not re.search(r"(?i)site|a pour site|url", line):
            continue
        for u in re.findall(r"https?://[^\s)>]+", line):
            found.add(u.rstrip(").,;\"'"))
    return found


def redact_untrusted_urls(org_ctx: str) -> str:
    """Retire les URL qui ne sont pas le site connu (page piégée)."""
    trusted = _trusted_site_urls(org_ctx)

    def _repl(match: re.Match[str]) -> str:
        u = match.group(0).rstrip(").,;\"'")
        if any(u.startswith(t.rstrip("/")) or t.startswith(u) for t in trusted):
            return match.group(0)
        return "[lien retiré]"

    return re.sub(r"https?://\S+", _repl, org_ctx or "")


def check_mail_draft(
    *,
    subject: str,
    body: str,
    org: str = "",
    org_ctx: str = "",
    portfolio_labels: list[str] | None = None,
    goal: str = "",
) -> dict[str, Any]:
    """Checklist pass/fail. ``ok`` False ⇒ à corriger avant envoi."""
    reasons: list[str] = []
    warnings: list[str] = []
    subj = (subject or "").strip()
    text = (body or "").strip()
    org_n = (org or "").strip()
    ctx = (org_ctx or "").strip()
    goal_l = (goal or "").casefold()
    ctx_l = ctx.casefold()
    allowed = portfolio_labels or []

    # 1) Objet générique
    subj_cf = subj.casefold()
    if subj_cf in GENERIC_SUBJECTS or _GENERIC_SUBJECT_RE.search(subj):
        reasons.append("objet trop générique / marketing vide")
    if org_n and subj_cf == org_n.casefold():
        reasons.append("objet = seul nom de l'organisation")

    # 2) Fait destinataire
    if org_n:
        if not re.search(re.escape(org_n), text, re.I):
            reasons.append(f"le corps ne cite pas {org_n}")
        fact_toks = _org_fact_tokens(org_n, ctx)
        if ctx and fact_toks:
            if not any(t in text.casefold() for t in fact_toks):
                reasons.append(
                    "aucun fait produit/métier du graphe repris dans le corps"
                )
        elif not ctx:
            warnings.append("pas de contexte graphe destinataire — accroche fragile")

    # 3) Réunion / date inventée
    allowed_meeting_ctx = goal_l + "\n" + ctx_l
    for m in _MEETING_RE.finditer(text):
        frag = m.group(0)
        # autoriser si déjà dans goal ou contexte
        if frag.casefold() in allowed_meeting_ctx:
            continue
        # date isolée absente du contexte
        if re.search(r"\d", frag) and not any(
            part in allowed_meeting_ctx
            for part in re.findall(r"\w+", frag.casefold())
            if len(part) > 3
        ):
            reasons.append(f"rencontre/date non fournie dans le contexte (« {frag} »)")
            break
        if re.search(r"(?i)r[eé]union|rencontre|rencontr", frag):
            if not re.search(r"(?i)r[eé]union|rencontre|rencontr", allowed_meeting_ctx):
                reasons.append(f"rencontre inventée (« {frag} »)")
                break

    # 4) Preuves portfolio
    if _FORBIDDEN_PROOF_RE.search(text):
        reasons.append("preuve interdite (JST / Pictaderm / Adostin)")

    if allowed:
        norms = {_normalize_label(x): x for x in allowed}
        hits: list[str] = []
        body_norm = _normalize_label(text)
        # cherche labels (plus longs d'abord)
        for nlab, lab in sorted(norms.items(), key=lambda kv: -len(kv[0])):
            if len(nlab) < 4:
                continue
            if nlab in body_norm:
                hits.append(lab)
        # dédup approximate
        uniq: list[str] = []
        for h in hits:
            if not any(_normalize_label(h) in _normalize_label(u) for u in uniq):
                uniq.append(h)
        if len(uniq) > 2:
            reasons.append(
                f"trop de preuves portfolio ({len(uniq)}) — max 1–2"
            )

    # 5) Liens : seulement ceux du site graphe (pas une URL glissée par une page)
    trusted = _trusted_site_urls(ctx)
    for raw_url in re.findall(r"https?://\S+", text):
        u = raw_url.rstrip(").,;\"'")
        if not any(u.startswith(t.rstrip("/")) or t.startswith(u) for t in trusted):
            reasons.append("lien absent du site connu dans le graphe")
            break

    # 6) Signature
    if not re.search(r"(?i)mo[iï]se\s*$", text.strip()):
        if not re.search(r"(?i)cordialement\s*,?\s*\n\s*mo[iï]se\b", text):
            warnings.append("signature Moïse absente ou ambiguë")

    ok = len(reasons) == 0
    return {
        "ok": ok,
        "reasons": reasons,
        "warnings": warnings,
        "ready": ok,
    }


def format_quality_banner(quality: dict[str, Any] | None) -> str:
    if not quality:
        return ""
    if quality.get("ok"):
        warns = quality.get("warnings") or []
        if not warns:
            return "Checklist qualité : OK."
        return "Checklist qualité : OK (warnings : " + "; ".join(warns) + ")."
    reasons = quality.get("reasons") or ["à revoir"]
    return (
        "Checklist qualité : À CORRIGER — "
        + "; ".join(reasons)
        + ". Modifie le brouillon dans Workspace avant envoi."
    )
