"""Helpers : brouillon mail (LLM + HITL), prospection MCP-ready."""

from __future__ import annotations

import json
import re
from typing import Any

from memory.mail_drafts import clear_draft, get_draft, save_draft
from core.identity import DEFAULT_USER_ID, OWNER_DISPLAY_NAME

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

_MAIL_COMPOSE_SYSTEM = f"""
Tu rédiges un brouillon d'e-mail professionnel en français pour {OWNER_DISPLAY_NAME}
(prestations / services — détail fourni par le contexte mémoire).
Réponds UNIQUEMENT avec un JSON valide, sans markdown :
{{"subject":"…","body":"…"}}
Règles :
- body : commence par « Bonjour, », termine par « Bien cordialement,\\n{OWNER_DISPLAY_NAME} »
- 4 à 8 phrases utiles ; ne recopie JAMAIS la demande utilisateur telle quelle
- si prospection / relance : ton clair, valeur courte, call-to-action léger
- subject : 3 à 8 mots, professionnel, pas une question, JAMAIS d'adresse e-mail
- N'invente JAMAIS de métier à partir du local-part de l'adresse destinataire
- Si la demande parle d'une offre : utilise UNIQUEMENT le contexte mémoire
- Interdit d'inventer un autre business que celui du contexte / de la demande
"""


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
            subject = cand_no_mail.split(".")[0][:80].strip()
    if re.search(r"(?i)\bsite|wordpress|personnalis", msg) and re.search(
        r"(?i)\bprospect|relance|mail", msg
    ):
        if not subject:
            subject = "Proposition de site web"
    elif re.search(r"(?i)\bprospect|relance", msg) and not subject:
        subject = "Prise de contact"
    return {"to": to, "subject": subject, "hint": hint}


def _offer_memory_context(user_id: str = DEFAULT_USER_ID) -> str:
    """Faits offres (moise.pro / site) pour ancrer la rédaction."""
    try:
        from memory.recall_memory import recall_memory

        out = recall_memory(
            user_id=user_id,
            query="offres sites WordPress personnalisé devis 100 500",
        )
    except Exception:
        return ""
    seen: set[str] = set()
    bits: list[str] = []
    for row in out.get("data") or []:
        if not isinstance(row, dict):
            continue
        content = str(row.get("content") or "").strip()
        if len(content) < 12:
            continue
        src = str(row.get("source") or "").casefold()
        tags = {str(t).casefold() for t in (row.get("tags") or [])}
        blob = content.casefold()
        if not (
            "moise.pro" in tags
            or "site-offre" in src
            or "wordpress" in blob
            or "personnalis" in blob
            or "custom site" in blob
            or "€" in content
            or "devis" in blob
        ):
            continue
        key = re.sub(r"\s+", " ", blob)
        if key in seen:
            continue
        seen.add(key)
        bits.append(content)
        if len(bits) >= 6:
            break
    if not bits:
        return (
            "- Sites WordPress entre 100 et 500 € selon pages et contenu.\n"
            "- Sites personnalisés sur devis (quand le thème WordPress ne suffit pas)."
        )
    return "\n".join(f"- {b}" for b in bits)


def _fallback_mail(goal: str) -> tuple[str, str]:
    if re.search(r"(?i)site|wordpress|personnalis", goal or ""):
        return (
            "Proposition de site web",
            "Bonjour,\n\n"
            "Je me permets de vous écrire au sujet d'un site web sur mesure. "
            "Je propose des sites WordPress (environ 100 à 500 € selon le nombre "
            "de pages) et des sites personnalisés sur devis lorsque le parcours "
            "ou l'identité le demandent.\n\n"
            "Seriez-vous disponible pour un court échange afin de voir ce qui "
            "conviendrait à votre projet ?\n\n"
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


def compose_mail_llm(
    goal: str,
    to: str = "",
    *,
    user_id: str = DEFAULT_USER_ID,
    hint: str = "",
) -> tuple[str, str]:
    """Rédige objet + corps via LLM (repli déterministe si échec)."""
    try:
        from input.models import client_for

        offers = _offer_memory_context(user_id)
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
                        f"Destinataire : {to or '(à préciser plus tard)'}\n"
                        "Important : le destinataire n'indique PAS le métier "
                        "de Moïse — ignore le local-part de l'e-mail.\n"
                        f"Offres / faits mémoire à utiliser :\n{offers}"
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
                    "Proposition de site web"
                    if re.search(r"(?i)site|wordpress|personnalis", goal)
                    else "Prise de contact"
                )
            if re.search(r"(?i)\b(meuble|teck|furniture|teak)\b", body) and re.search(
                r"(?i)site|wordpress|web|personnalis", goal
            ):
                return _fallback_mail(goal)
            return subject, body
    except Exception:
        pass
    return _fallback_mail(goal)


def _format_draft_reply(to: str, subject: str, body: str, *, need_to: bool) -> str:
    shown_to = to if to else "(adresse manquante)"
    draft_block = f"À : {shown_to}\nObjet : {subject}\n\n{body}"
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
    return (
        "Brouillon prêt (non envoyé) — ouvre-le dans Workspace.\n\n"
        f"```mail\n{draft_block}\n```\n\n"
        f"{tip}"
    )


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
                + _format_draft_reply(to, subject, body, need_to=not _is_real_email(to))
            ),
            "deterministic": True,
        }

    parsed = parse_mail_request(message)
    to = parsed["to"]
    subject, body = compose_mail_llm(
        message,
        to=to,
        user_id=user_id,
        hint=parsed.get("hint") or "",
    )
    # Objet parse : seulement s'il est court, sans e-mail, non-meta
    ps = (parsed.get("subject") or "").strip()
    if (
        ps
        and not _is_meta_instruction(ps)
        and "@" not in ps
        and len(ps) <= 60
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
    )
    need_to = not _is_real_email(to)
    return {
        "ok": True,
        "draft": {"to": to, "subject": subject, "body": body},
        "reply": _format_draft_reply(to, subject, body, need_to=need_to),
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
