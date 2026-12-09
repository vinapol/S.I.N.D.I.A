"""Reformulation des résultats tools.

Trois voies :
- tools « données » (listes, ajouts, erreurs) → narration 100 % déterministe
  (template généré en code : aucune invention possible, zéro latence LLM) ;
- tools d'assertion (assert_*, create_memory) → confirmation template, sans
  LLM : le prior du modèle ne doit jamais corriger une croyance utilisateur ;
- le reste → LLM (qwen2.5:7b), dont la sortie passe un VÉRIFICATEUR en code pur
  qui compare les chiffres cités au JSON du résultat (le 2e agent sans GPU).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from input.models import client_for
from input.persona import build_persona_prompt

NARRATE_SYSTEM = """
Tu es la voix de S.I.N.D.I.A : tu reformules le résultat outil à l'oral.
Parle naturellement, comme un assistant de bord qui parle vraiment.
Interdit : bonjour, merci, de rien, voilà, politesse décorative, jargon technique,
symboles ∈ ⊆, noms d'intents/tools, dates ISO (2026-11-25T10:00), et surtout
les énumérations télégraphiques du type « Jour à X heures : Titre. Jour… ».
Pour un agenda : regroupe (ex. plusieurs Daily le matin), synthétise, varie
la tournure — 2 à 4 phrases fluides, pas une liste collée.
Pour un rappel mémoire : réponds à la question en 2–4 phrases utiles ;
déduplique les doublons FR/EN, fusionne tarifs et offres, pas de liste
« Mémoire (N) : a ; b ; c » ni de dump brut.
Heures en français parlé (« dix heures », « midi trente »).
UNIQUEMENT les faits du JSON : n'invente ni événement ni chiffre.
Si vide ou en échec, dis-le clairement.
"""


def _sanitize(result: dict[str, Any]) -> dict[str, Any]:
    """Retire les replies préfabriquées avant narration."""
    out = {k: v for k, v in result.items() if k not in {"reply", "message"}}
    # Cap générique : une liste trop longue déborde la fenêtre du modèle de
    # narration (le graphe dérivé peut faire des centaines d'entrées).
    for k, v in list(out.items()):
        if isinstance(v, list) and len(v) > 40:
            out[k] = v[:25] + [{"…": f"{len(v) - 25} entrées omises"}]
    # Limite la taille pour le prompt
    data = out.get("data")
    if isinstance(data, list):
        slim = []
        for row in data[:8]:
            if isinstance(row, dict):
                slim_row = {
                    k: row[k]
                    for k in (
                        "content", "tags", "score", "child", "parent",
                        "element", "set_name", "belongs", "op", "result",
                        "left", "right", "name", "domain", "codomain",
                        "rel_name", "left_el", "right_el",
                        "title", "url", "snippet", "query", "text",
                        "summary", "start", "end", "location", "link",
                        "to", "subject", "body", "from", "date", "id",
                        "path", "name", "kind", "size", "mtime",
                        "chars", "bytes", "append", "truncated",
                        "condition", "conclusion", "exception", "via_rules",
                        "provenance", "source", "confiance",
                    )
                    if k in row and row[k] is not None
                }
                # Faits horaires structurés (pas une phrase toute faite)
                if "start" in slim_row:
                    bits = _start_bits(slim_row.get("start"))
                    if bits:
                        slim_row.update(bits)
                slim.append(slim_row)
            else:
                slim.append(row)
        out["data"] = slim
    return out


def _start_bits(raw: Any) -> dict[str, str] | None:
    """Horodatage → champs séparés pour que le LLM compose (pas un gabarit)."""
    dt = _parse_event_dt(raw)
    if dt is None:
        return None
    s = str(raw or "")
    out = {
        "jour": _JOURS_FR[dt.weekday()],
        "date_fr": (
            f"{'1er' if dt.day == 1 else dt.day} {_MOIS_FR[dt.month - 1]}"
        ),
    }
    if "T" in s or len(s) > 10:
        out["heure"] = _heure_fr(dt)
    return out


_JOURS_FR = (
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
)
_MOIS_FR = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def _parse_event_dt(raw: Any) -> datetime | None:
    s = str(raw or "").strip()
    if not s:
        return None
    # date seule (journée entière)
    if len(s) <= 10:
        try:
            return datetime.fromisoformat(s[:10])
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.fromisoformat(s[:19])
        except ValueError:
            return None


def _heure_fr(dt: datetime) -> str:
    h, m = dt.hour, dt.minute
    if h == 0 and m == 0:
        return "minuit"
    if h == 12 and m == 0:
        return "midi"
    base = "1 heure" if h == 1 else f"{h} heures"
    if m == 0:
        return base
    return f"{base} {m}"


def _jour_fr(dt: datetime, *, with_month: bool) -> str:
    jour = _JOURS_FR[dt.weekday()]
    day = "1er" if dt.day == 1 else str(dt.day)
    if with_month:
        return f"{jour} {day} {_MOIS_FR[dt.month - 1]}"
    return f"{jour} {day}"


def _agenda_human_reply(
    data: list[dict[str, Any]],
    count: int,
    question: str | None = None,
) -> str:
    """Agenda parlé : jours/heures FR, phrases courtes (bon pour TTS)."""
    if not data:
        return "Rien de prévu sur cette période."

    q = (question or "").casefold()
    if "semaine" in q:
        periode = "cette semaine"
    elif "demain" in q:
        periode = "demain"
    elif "aujourd" in q:
        periode = "aujourd'hui"
    else:
        periode = "sur cette période"

    if count == 1:
        intro = f"Tu as un rendez-vous {periode}."
    else:
        intro = f"Tu as {count} rendez-vous {periode}."

    rows = data[:8]
    months: set[tuple[int, int]] = set()
    for r in rows:
        dt = _parse_event_dt(r.get("start"))
        if dt is not None:
            months.add((dt.year, dt.month))
    with_month = len(months) > 1
    if not with_month:
        for r in rows:
            dt0 = _parse_event_dt(r.get("start"))
            if dt0 is not None and dt0.day == 1:
                with_month = True
                break

    phrases: list[str] = []
    for r in rows:
        dt = _parse_event_dt(r.get("start"))
        title = (str(r.get("summary") or "sans titre")).strip() or "sans titre"
        raw = str(r.get("start") or "")
        if dt is None:
            phrases.append(title)
            continue
        when = _jour_fr(dt, with_month=with_month)
        if "T" not in raw and len(raw) <= 10:
            phrases.append(f"{when} : {title}")
        else:
            phrases.append(f"{when} à {_heure_fr(dt)} : {title}")

    omitted = count - len(phrases)
    # Majuscule en tête de chaque phrase (après le point)
    phrases = [p[:1].upper() + p[1:] if p else p for p in phrases]
    body = ". ".join(phrases)
    if omitted > 0:
        body += f". Et {omitted} autre{'s' if omitted > 1 else ''}"
    return f"{intro} {body}."


def _template_reply(task: str, result: dict[str, Any], question: str | None = None) -> str | None:
    """Narration exacte générée en code pour les tools de données.

    Retourne None quand le tool n'a pas de template (→ voie LLM vérifiée).
    """
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    n = 5
    more = f" et {count - n} autres" if count > n else ""

    if task in {
        "create_structured_document",
        "apply_structured_document_actions",
        "list_structured_templates",
        "save_document_text",
        "research_and_document",
        "revise_structured_document",
        "secrets_checklist",
        "backup_sindia_data",
        "set_day_goal",
        "increment_day_goal",
        "day_goal_status",
        "list_day_opportunities",
        "pause_day_goal",
        "resume_day_goal",
        "decide_next",
        "decide_status",
        "agent_tick",
        "agent_status",
        "agent_enable",
        "propose_code_forge_plan",
        "write_code_plan",
        "scaffold_user_tool",
        "reload_user_tools",
    }:
        ready = result.get("reply") or result.get("message")
        if isinstance(ready, str) and ready.strip():
            return ready.strip()
        if task == "list_structured_templates":
            types = result.get("types") or []
            return f"Templates structurés : {', '.join(types) or 'aucun'}."
        if task == "research_and_document":
            n = int(result.get("sources_count") or 0)
            return f"Recherche documentée ({n} source(s))."
        if task == "revise_structured_document":
            return "Document révisé."
        if task == "secrets_checklist":
            return "Checklist secrets prête."
        if task == "backup_sindia_data":
            return "Backup chiffré prêt."
        if task in {
            "set_day_goal",
            "increment_day_goal",
            "day_goal_status",
            "list_day_opportunities",
            "pause_day_goal",
            "resume_day_goal",
        }:
            return "Mandat de journée mis à jour."
        if task in {"decide_next", "decide_status"}:
            return str(result.get("summary") or "Décision enregistrée.")
        if task in {"agent_tick", "agent_status", "agent_enable"}:
            return str(
                result.get("reply")
                or result.get("summary")
                or "Mode agent mis à jour."
            )
        return "Document structuré traité."

    if task == "deduce_pair":
        left = result.get("left_el") or "?"
        right = result.get("right_el") or "?"
        # norm_symbol avale le "s" final → « situe_dan » ; verbe français en face
        rel = result.get("rel_name") or "?"
        if result.get("belongs"):
            verbe = (
                "se trouve dans" if rel == "situe_dan" else f"est en relation « {rel} » avec"
            )
            return f"Oui — {left} {verbe} {right}."
        if result.get("negated"):
            if rel == "situe_dan":
                return f"Non — {left} ne se trouve pas dans {right}."
            return f"Non — {left} n'est pas en relation « {rel} » avec {right}."
        if rel == "situe_dan":
            return f"Je ne peux pas déduire de localisation de {left} vers {right}."
        return f"Je ne peux pas déduire de relation « {rel} » entre {left} et {right}."

    if task == "deduce_membership":
        el = result.get("element") or "?"
        st = result.get("set_name") or "?"
        if result.get("belongs") and not result.get("negated"):
            lines = [f"Oui — {el} est un(e) {st}."]
            proof = result.get("proof") or {}
            for step in proof.get("steps") or []:
                detail = (step.get("detail") if isinstance(step, dict) else None) or ""
                if detail:
                    lines.append(f"  · {detail}")
            if result.get("via_rules"):
                lines.append("  (par la règle)")
            return "\n".join(lines)
        if result.get("negated"):
            return f"Non — {el} n'est pas {st} (négation enregistrée)."
        blocked = result.get("blocked_by_exception") or []
        if blocked:
            cond, concl, exc = blocked[0]
            return (
                f"Non — {el} est un(e) {exc} : exception à la règle "
                f"« tous les {cond} → {concl} »."
            )
        return f"Je ne peux pas déduire que {el} est {st} à partir du graphe."

    if task == "common_sets":
        left = result.get("left_el") or "?"
        right = result.get("right_el") or "?"
        if result.get("same_element"):
            return f"{left} et {right} désignent le même symbole."
        specific = result.get("specific") or []
        common = result.get("common") or []
        pairs = result.get("pairs") or []
        if not common:
            extra = ""
            if pairs:
                rels = ", ".join(f"« {p[0]} »" for p in pairs[:3])
                extra = f" En revanche, paire(s) directe(s) : {rels}."
            return (
                f"Dans le graphe, aucun ensemble commun entre {left} et {right}."
                f"{extra}"
            )
        top = ", ".join(specific[:5]) if specific else ", ".join(common[:5])
        more = ""
        if len(common) > len(specific) and specific:
            rest = [c for c in common if c not in specific][:4]
            if rest:
                more = f" Ancêtres plus larges : {', '.join(rest)}."
        return (
            f"Premier(s) ensemble(s) commun(s) entre {left} et {right} : {top}."
            f"{more}"
        )

    if task == "read_page":
        if not result.get("ok"):
            err = str(result.get("error") or "lecture impossible")
            return f"Échec : {err}"
        row = data[0] if isinstance(data, list) and data else None
        if not isinstance(row, dict):
            row = result if isinstance(result.get("title"), str) else {}
        title = (str(row.get("title") or result.get("title") or "").strip()
                 or "sans titre")
        url = (str(row.get("url") or result.get("url") or "").strip())
        text = " ".join(str(row.get("text") or result.get("text") or "").split())
        excerpt = text[:500].rstrip()
        if len(text) > 500:
            excerpt += "…"
        if not excerpt:
            head = f"Page lue : {title}"
            return f"{head} ({url})." if url else f"{head}."
        if url:
            return f"Voici « {title} » ({url}) :\n{excerpt}"
        return f"Voici « {title} » :\n{excerpt}"

    if task == "web_search":
        q = (result.get("query") or "").strip()
        if not data:
            return (
                f"Aucun résultat web pour « {q} »."
                if q
                else "Aucun résultat web."
            )
        lines: list[str] = []
        for i, r in enumerate(data[:n], 1):
            if not isinstance(r, dict):
                continue
            title = (r.get("title") or "sans titre").strip() or "sans titre"
            url = (r.get("url") or "").strip()
            snip = (r.get("snippet") or "").strip()
            if len(snip) > 140:
                snip = snip[:137] + "…"
            bit = f"{i}. {title}"
            if url:
                bit += f" — {url}"
            if snip:
                bit += f"\n   {snip}"
            lines.append(bit)
        head = f"Voici {min(count, n)} résultat{'s' if count != 1 else ''}"
        if q:
            head += f" pour « {q} »"
        prov = (result.get("provider") or "").strip()
        if prov:
            head += f" [{prov}]"
        head += " :"
        body = "\n".join(lines)
        if count > n:
            body += f"\n(+{count - n} autres)"
        hint = result.get("hint")
        if isinstance(hint, str) and hint.strip():
            body += f"\n({hint.strip()})"
        # Digests pages lues en chaîne (si présents)
        pages: list[str] = []
        for step in result.get("chain") or []:
            if not isinstance(step, dict) or step.get("tool") != "read_page":
                continue
            for p in step.get("pages") or []:
                if not isinstance(p, dict):
                    continue
                t = (p.get("title") or p.get("url") or "page").strip()
                txt = " ".join((p.get("text") or "").split())[:220]
                if txt:
                    pages.append(f"• {t} : {txt}…")
        if pages:
            body += "\n\nExtrait des pages :\n" + "\n".join(pages[:2])
        return f"{head}\n{body}"

    if task == "drive_list":
        if not data:
            return "Drive : aucun fichier pour cette recherche."
        names = ", ".join(r.get("name") or "sans nom" for r in data[:n])
        return f"Drive : {count} fichier{'s' if count > 1 else ''} — {names}{more}."
    if task == "sheets_read":
        title = result.get("title") or "feuille"
        if not data:
            return f"Feuille « {title} » : aucune ligne sur la plage demandée."
        head = data[0].get("values") or []
        head_txt = ", ".join(str(v) for v in head[:6])[:150]
        return f"Feuille « {title} » : {count} lignes. Colonnes : {head_txt}."
    if task == "sheets_append":
        rows = result.get("updated_rows", 0)
        cells = result.get("updated_cells", 0)
        if rows == 1:
            return f"Feuille mise à jour — 1 ligne, {cells} cellules."
        return f"Feuille mise à jour — {rows} lignes, {cells} cellules."
    # agenda_list / mail_list → voie LLM (pas de gabarit figé)
    if task == "mail_list":
        if not data:
            return "Aucun mail pour cette recherche."
        items = [
            f"« {(r.get('title') or '(sans objet)')[:60]} » de {r.get('from') or '?'}"
            for r in data[:n]
        ]
        return f"{count} mail{'s' if count > 1 else ''} : " + "; ".join(items) + "."
    if task == "list_files":
        if not data:
            return "Dossier vide."
        names = ", ".join(r.get("name") or "" for r in data[:n])
        return f"{count} élément{'s' if count > 1 else ''} : {names}{more}."
    if task == "list_documents":
        if not data:
            return "Aucun document enregistré."
        names = ", ".join(
            (r.get("title") or r.get("filename") or "sans titre")[:60] for r in data[:n]
        )
        return f"{count} document{'s' if count > 1 else ''} : {names}{more}."
    if task == "list_invoices":
        if not data:
            return "Aucune facture enregistrée dans le registre."
        items = []
        for r in data[:n]:
            num = r.get("invoice_number") or "?"
            client = r.get("client_name") or "?"
            ttc = r.get("total_ttc")
            ttc_s = (
                f"{float(ttc):.2f} €".replace(".", ",")
                if ttc is not None
                else ""
            )
            st = (r.get("status") or "").lower()
            tag = f" [{st}]" if st and st != "archived" else ""
            items.append(f"{num}{tag} → {client}" + (f" ({ttc_s})" if ttc_s else ""))
        return (
            f"{count} facture{'s' if count > 1 else ''} : "
            + " ; ".join(items)
            + more
            + "."
        )
    if task == "get_invoice":
        row = result.get("data") if isinstance(result.get("data"), dict) else None
        if not row:
            return result.get("error") or "Facture introuvable."
        num = row.get("invoice_number") or "?"
        client = row.get("client_name") or "?"
        ttc = row.get("total_ttc")
        uri = row.get("media_uri") or ""
        st = row.get("status") or ""
        line = f"Facture {num} — {client}"
        if st:
            line += f" [{st}]"
        if ttc is not None:
            line += f" — {float(ttc):.2f} € TTC".replace(".", ",")
        if uri:
            line += f". Fichier : {uri}"
        return line + "."
    if task == "generate_avoir":
        num = result.get("invoice_number") or "?"
        cancelled = result.get("cancelled_invoice") or "?"
        msg = result.get("message") or (
            f"Avoir {num} émis — {cancelled} marquée annulée (conservée)."
        )
        uri = result.get("media_uri") or ""
        return msg + (f" PDF : {uri}" if uri else "")
    if task == "finalize_invoice_draft":
        num = result.get("invoice_number") or "?"
        src = result.get("finalized_from") or "?"
        line = f"Brouillon {src} finalisé → facture immuable {num}."
        for step in result.get("chain") or []:
            if not isinstance(step, dict):
                continue
            if step.get("tool") == "send_invoice" and step.get("ok"):
                to = step.get("to") or "?"
                fac = step.get("invoice_number") or num
                if step.get("hitl_pending"):
                    line += f" Envoi à {to} en attente de confirmation HITL."
                else:
                    line += f" Envoyée à {to} ({fac})."
                break
            if step.get("tool") == "send_invoice" and not step.get("ok"):
                line += " Envoi mail échoué ou en attente."
                break
        return line
    if task == "send_invoice":
        num = result.get("invoice_number") or "?"
        to = result.get("to") or "?"
        if result.get("pending_send_invoice") or result.get("hitl_pending"):
            plan_id = result.get("plan_id") or ""
            line = (
                f"Facture {num} prête — envoi à {to} en attente de confirmation HITL."
            )
            if plan_id:
                import json as _json

                fence = _json.dumps(
                    {
                        "plan_id": plan_id,
                        "title": f"Envoi {num} → {to}",
                        "invoice_number": num,
                        "to": to,
                        "kind": "mail_invoice",
                    },
                    ensure_ascii=False,
                )
                return f"{line}\n\n```hitl-doc\n{fence}\n```"
            return line
        due = result.get("due_relance_at")
        extra = f" Relance proposée le {due[:10]}." if due else ""
        return f"Facture {num} envoyée à {to}.{extra}"
    if task == "delete_invoice_draft":
        num = result.get("invoice_number") or "?"
        return f"Brouillon {num} supprimé."
    if task == "refuse_invoice_delete":
        hint = result.get("hint") or "Émets un avoir."
        return (
            str(result.get("error") or "Suppression interdite pour une facture émise.")
            + " "
            + hint
        )
    if task == "list_prestations":
        rows = result.get("data") or []
        if not rows:
            return "Aucune prestation configurée."
        bits = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            pid = r.get("id") or "?"
            lab = r.get("label") or pid
            tjm = r.get("tjm")
            if tjm is not None:
                bits.append(f"{pid} — {lab} ({float(tjm):g} € HT/j)")
            else:
                bits.append(f"{pid} — {lab}")
        n = len(bits)
        return (
            f"{n} prestation{'s' if n > 1 else ''} : " + " ; ".join(bits) + "."
        )
    if task == "generate_invoice_pdf":
        if result.get("needs_choice"):
            rows = result.get("prestations") or []
            bits = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                pid = r.get("id") or "?"
                lab = r.get("label") or pid
                bits.append(f"« {pid} » ({lab})")
            hint = result.get("hint") or "Dis « prestation: … »."
            listed = ", ".join(bits) if bits else "(catalogue vide)"
            return (
                "Plusieurs prestations possibles — laquelle facturer ? "
                f"{listed}. {hint}"
            )
        if result.get("blocked"):
            gaps = result.get("blocking") or result.get("warnings") or []
            hint = result.get("hint") or ""
            head = "Facture bloquée — mentions obligatoires manquantes. "
            detail = " ; ".join(str(g) for g in gaps[:4])
            tail = hint or "Complète adresses / SIREN / prestation, ou « brouillon »."
            return f"{head}{detail}. {tail}"
        num = result.get("invoice_number") or "?"
        client = result.get("client") or "client"
        ttc = result.get("total_ttc")
        uri = result.get("media_uri") or ""
        warn = result.get("warnings") or []
        chain = result.get("chain") or []
        fin = next(
            (
                s
                for s in chain
                if isinstance(s, dict)
                and s.get("tool") == "finalize_invoice_draft"
                and s.get("ok")
            ),
            None,
        )
        sent = next(
            (
                s
                for s in chain
                if isinstance(s, dict) and s.get("tool") == "send_invoice"
            ),
            None,
        )
        # Multi-instructions : résumer la chaîne BR → FAC → mail
        if fin:
            fac = fin.get("invoice_number") or "?"
            uri = fin.get("media_uri") or uri
            ttc_bit = (
                f" — {ttc:.2f} € TTC".replace(".", ",")
                if isinstance(ttc, (int, float))
                else ""
            )
            line = (
                f"Facture {fac} émise pour {client}{ttc_bit} "
                f"(depuis brouillon {num})."
            )
            if sent and sent.get("ok") and not sent.get("hitl_pending"):
                line += f" Envoyée à {sent.get('to') or '?'}."
            elif sent and (sent.get("hitl_pending") or not sent.get("ok")):
                line += (
                    f" Envoi à {sent.get('to') or '?'} "
                    "en attente de confirmation HITL."
                    if sent.get("hitl_pending")
                    else " Envoi mail non finalisé."
                )
            num = fac  # fence sur le FAC
        elif result.get("draft"):
            line = (
                f"Brouillon {num} créé pour {client} — "
                f"{ttc:.2f} € TTC".replace(".", ",")
                if isinstance(ttc, (int, float))
                else f"Brouillon {num} créé pour {client}"
            )
            line += (
                " (pas encore une facture : dis « finalise brouillon "
                f"{num} » pour émettre le FAC immuable)."
            )
        elif (result.get("document_kind") or "") == "avoir":
            line = (
                f"Avoir {num} archivé pour {client} — "
                f"{ttc:.2f} € TTC".replace(".", ",")
                if isinstance(ttc, (int, float))
                else f"Avoir {num} archivé pour {client}"
            )
        else:
            line = (
                f"Facture originale {num} archivée pour {client} — "
                f"{ttc:.2f} € TTC".replace(".", ",")
                if isinstance(ttc, (int, float))
                else f"Facture originale {num} archivée pour {client}"
            )
        if result.get("sha256") and not fin:
            line += f" (SHA-256 {str(result['sha256'])[:12]}…)"
        if warn:
            line += " (à vérifier : " + " ; ".join(str(w) for w in warn[:3]) + ")"
        if uri:
            title = f"Facture {num} — {client}"
            ttc_s = (
                f"{ttc:.2f}".replace(".", ",")
                if isinstance(ttc, (int, float))
                else ""
            )
            status = "archived" if fin or not result.get("draft") else "draft"
            fence = (
                f"```invoice\n"
                f"title: {title}\n"
                f"number: {num}\n"
                f"media: {uri}\n"
                f"client: {client}\n"
                f"status: {status}\n"
            )
            if ttc_s:
                fence += f"ttc: {ttc_s} EUR\n"
            inv_id = result.get("invoice_id")
            if inv_id:
                fence += f"invoice_id: {inv_id}\n"
            doc_id = result.get("document_id")
            if doc_id:
                fence += f"document_id: {doc_id}\n"
            prest = result.get("prestation")
            if isinstance(prest, dict) and (prest.get("id") or prest.get("label")):
                fence += f"prestation: {prest.get('id') or prest.get('label')}\n"
            fence += "```"
            return f"{line}.\n\n{fence}" if not line.endswith(".") else f"{line}\n\n{fence}"
        return line if line.endswith(".") else line + "."
    if task == "analyze_image":
        if result.get("action") == "scene_inventory" or result.get("reply"):
            return str(result.get("reply") or "Scène vide.")
        labels = result.get("labels") or []
        if labels:
            labs = ", ".join(
                str(l.get("label") if isinstance(l, dict) else l) for l in labels[:8]
            )
            return f"Vision : {labs}."
        return "Vision : aucun label."
    if task == "run_python":
        if result.get("verdict") == "blocked" or (
            not result.get("ok") and result.get("error")
        ):
            return f"Python bloqué / échec : {result.get('error') or result.get('stderr') or '?'}"
        out = (result.get("stdout") or "").strip()
        err = (result.get("stderr") or "").strip()
        ms = result.get("duration_ms")
        tail = f" ({ms} ms)" if ms is not None else ""
        if result.get("ok"):
            return (f"Python OK{tail} :\n{out}" if out else f"Python OK{tail} (pas de stdout).")
        return f"Python échec{tail} :\n{(err or out or result.get('error') or '?')[:800]}"
    if task == "mcp_list":
        if not data:
            return "Aucun serveur MCP opérationnel."
        items = []
        for r in data[:n]:
            tools = r.get("tools") or []
            tool_names = ", ".join(t.get("name") or t if isinstance(t, dict) else str(t) for t in tools[:6])
            items.append(f"{r.get('server') or '?'} ({tool_names})")
        return f"{count} serveur{'s' if count > 1 else ''} MCP : " + "; ".join(items) + "."
    if task == "system_stats":
        if not result.get("ok"):
            return "Échec : mesures système indisponibles."
        return (
            f"Machine — CPU {result.get('cpu_pct')} %, RAM {result.get('ram_pct')} % "
            f"({result.get('ram_used_gib')}/{result.get('ram_total_gib')} Gio), "
            f"disque {result.get('disk_pct')} %, charge(5 min) {result.get('load5')}."
        )
    if task == "recall_memory":
        # Template de secours (vide / vérif chiffres / LLM down)
        return _recall_reply(question, result)
    if task == "resolve_conflict":
        corrige = str(result.get("enregistre") or "").strip()
        if corrige:
            return f"Enregistré : « {corrige} »."  # correction sans conflit
        gagnant = str(result.get("gagnant") or "").strip()
        retire = [str(r).strip() for r in (result.get("retire") or []) if str(r).strip()]
        base = f"Tranché — « {gagnant} » reste en mémoire"
        if retire:
            virgules = " ; ".join(f"« {x} »" for x in retire)
            base += f", {virgules} rétracté{'s' if len(retire) > 1 else ''}"
        return base + "."
    if task == "world_simulate":
        if result.get("reply"):
            return str(result["reply"])
        from world.simulate import format_simulation_reply

        return format_simulation_reply(result)

    if task == "journal_causal":
        d = result.get("data") or {}
        if not isinstance(d, dict):
            return None
        regles = d.get("regles") or []
        preds = d.get("predictions") or []
        actions = d.get("actions") or []
        if not regles and not preds and not actions:
            return (
                "Journal causal vide : aucune règle, prédiction ni action "
                "en attente."
            )
        parts = []
        for r in regles[:5]:
            cond = f"{r.get('metrique')} {r.get('op')} {r.get('seuil')}"
            if r.get("action_kind") == "predire":
                act = f"prédire « {r.get('prediction')} »"
            elif r.get("action_kind") == "tool":
                act = f"lancer l'outil {r.get('tool_name')}"
            else:
                act = f"événement « {r.get('evenement')} »"
            etat = "active" if r.get("active") else "inactive"
            parts.append(
                f"si {cond} → {act} ({etat}, confiance {r.get('confiance')})"
            )
        for p in preds[:3]:
            verdict = str(p.get("verdict") or "en attente de vérification")
            parts.append(f"prédiction « {p.get('contenu')} » — {verdict}")
        if actions:
            n_act = len(actions)
            parts.append(
                f"{n_act} action{'s' if n_act > 1 else ''} en attente d'approbation"
            )
        return "Chaîne causale : " + "; ".join(parts) + "."
    return None


_OP_FR = {
    "union": "la réunion de",
    "intersection": "l'intersection de",
    "difference": "la différence entre",
    "product": "le produit de",
}


def _assert_reply(task: str, result: dict[str, Any]) -> str:
    """Narration déterministe des tools d'assertion.

    Une assertion est stockée par défaut dans le graphe d'utilisateur — jamais
    arbitée par le prior du LLM : c'est le conflit (Phase 2) qui tranche.
    """
    known = bool(result.get("already_known"))
    deja = "Je le savais déjà —" if known else "C'est noté —"

    if task == "assert_subset":
        base = f"{deja} {result.get('child')} est classé dans {result.get('parent')}."
    elif task == "assert_instance":
        base = f"{deja} {result.get('element')} fait partie de {result.get('set_name')}."
    elif task == "assert_set_op":
        op = _OP_FR.get(result.get("op"), result.get("op", "?"))
        base = f"{deja} {result.get('result')} est {op} {result.get('left')} et {result.get('right')}."
    elif task == "assert_relation":
        base = f"{deja} la relation {result.get('name')} va de {result.get('domain')} vers {result.get('codomain')}."
    elif task == "assert_pair":
        base = f"{deja} {result.get('left_el')} et {result.get('right_el')} sont liés par {result.get('rel_name')}."
    elif task == "assert_negative":
        kind = result.get("kind")
        base = (
            f"{deja} {result.get('left_el')} ne fait pas partie de {result.get('right_el')}."
            if kind == "not_instance"
            else f"{deja} {result.get('left_el')} n'est pas classé dans {result.get('right_el')}."
        )
    elif task == "assert_rule":
        if result.get("condition"):
            sauf = f", sauf {result['exception']}" if result.get("exception") else ""
            base = f"{deja} tout ce qui est {result.get('condition')} est {result.get('conclusion')}{sauf}."
        else:
            base = "Règle enregistrée — elle s'appliquera automatiquement."
    elif task == "assert_tool_trigger":
        base = f"{deja} quand on parle de {result.get('condition')}, j'utiliserai l'outil {result.get('tool_name')}."
    elif task == "create_memory":
        data = result.get("data") or {}
        content = str(data.get("content") or "").strip()
        base = f"C'est noté : « {content} »."
        if result.get("conflits"):
            base += " Il entre en conflit avec un fait antérieur — il est en attente de tranchage."
    else:
        return "C'est noté."
    return base


# Tools d'assertion : l'écriture est confirmée par template, jamais par le LLM
# (le prior du modèle corrige sinon l'utilisateur au lieu de stocker).
ASSERT_TOOLS = frozenset(
    {
        "assert_subset",
        "assert_instance",
        "assert_set_op",
        "assert_relation",
        "assert_pair",
        "assert_negative",
        "assert_rule",
        "assert_tool_trigger",
        "create_memory",
    }
)


_NUMBER_RE = re.compile(r"\d+(?:[ ,]\d{3})*(?:\.\d+)?")

# Plages temporelles FR pour la narration des observations (Phase 6).
# Ordre de match : « depuis X » d'abord, puis les ancrés (avant-hier > hier).
_PLAGE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"(?i)\bdepuis\s+(avant[- ]hier|hier|ce\s+matin|aujourd['’]hui)\b"),
        "depuis",
    ),
    (re.compile(r"(?i)\bavant[- ]hier\b"), "avant-hier"),
    (re.compile(r"(?i)\bce\s+matin\b"), "ce matin"),
    (re.compile(r"(?i)\baujourd['’]hui\b"), "aujourd'hui"),
    (re.compile(r"(?i)\bhier\b"), "hier"),
]


def _plage(question: str | None, now: datetime) -> tuple[datetime, datetime | None, str] | None:
    """Plage temporelle demandée par l'utilisateur → (début, fin, libellé).

    (début, None,…) = ouvert à droite (jusqu'à maintenant). None si aucune
    expression reconnue (« récemment » reste time-neutre).
    """
    if not question:
        return None
    jour0 = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _ancre(expr: str) -> tuple[datetime, datetime | None]:
        e = re.sub(r"(?i)^depuis\s+", "", expr)
        if e == "ce matin":
            # la matinée se termine à midi : passé midi, demandé « ce matin »
            # doit remonter les évènements matinaux, pas les derniers en cours
            fin = jour0 + timedelta(hours=12)
            return jour0, (fin if fin > now else None)
        if e == "hier":
            return jour0 - timedelta(days=1), jour0
        if e == "avant-hier":
            return jour0 - timedelta(days=2), jour0 - timedelta(days=1)
        return jour0, None  # aujourd'hui / depuis aujourd'hui

    for pattern, kind in _PLAGE_PATTERNS:
        m = pattern.search(question)
        if not m:
            continue
        if kind == "depuis":
            expr = f"depuis {m.group(1)}"
            debut, _ = _ancre(expr)
            return debut, None, expr
        if kind == "ce matin":
            # passé midi, « ce matin » = la matinée (fin borne à 12 h) ;
            # avant midi, la plage reste ouverte jusqu'à maintenant
            fin12 = jour0 + timedelta(hours=12)
            return jour0, (fin12 if now > fin12 else None), "ce matin"
        debut, fin = _ancre(kind)
        return debut, fin, kind
    return None


def _as_naive(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None) if v.tzinfo else v
    if isinstance(v, str):
        try:
            d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
        return d.replace(tzinfo=None) if d.tzinfo else d
    return None


def _fait_dt(row: dict) -> datetime | None:
    """Horodatage le plus frais d'un fait (updated_at > created_at)."""
    return (
        _as_naive(row.get("updated_at"))
        or _as_naive(row.get("created_at"))
        or _as_naive(row.get("valid_from"))
    )


def _rel_time(dt: datetime, now: datetime) -> str:
    """« il y a 10 min », « à 17h48 », « hier à 17h48 », « le 20/11 à 09h12 »."""
    minutes = int((now - dt).total_seconds() // 60)
    heure = dt.strftime("%Hh%M")
    if dt.date() == now.date():
        if minutes < 1:
            return "à l'instant"
        if minutes < 60:
            return f"il y a {minutes} min"
        return f"à {heure}"
    if dt.date() == (now - timedelta(days=1)).date():
        return f"hier à {heure}"
    return f"le {dt.strftime('%d/%m à %Hh%M')}"


def _recall_reply(question: str | None, result: dict[str, Any], now: datetime | None = None) -> str:
    """Narration déterministe du recall : horodatée, plage explicite (Phase 6).

    Quand l'utilisateur demande une plage (« ce matin », « hier »…), seuls les
    faits de la plage sont cités ; plage vide → dit-le, au lieu de répondre
    avec des faits hors plage. now None → temps propre (SINDIA_NOW substituable).
    """
    rows = [dict(r) for r in (result.get("data") or []) if isinstance(r, dict)]
    if now is None:
        from core.horloge import maintenant

        now = maintenant()
    plage = _plage(question, now)
    if plage is not None:
        debut, fin, label = plage
        rows = [
            r
            for r in rows
            if (
                (dt := _fait_dt(r)) is not None
                and dt >= debut
                and (fin is None or dt < fin)
            )
        ]
        if not rows:
            return f"Rien {label}."
    elif not rows:
        return "Mémoire vide : rien d'enregistré."
    # Garder le ranking recall (RAG/boost) s'il y a des scores ; sinon récence
    if not any(isinstance(r.get("score"), (int, float)) for r in rows):
        rows.sort(key=lambda r: _fait_dt(r) or datetime.min, reverse=True)

    # Phase 14 — structurer code / machine / reste (web|doc|user → autre)
    def _prov(r: dict) -> str:
        p = str(r.get("provenance") or "").casefold()
        if p == "code":
            return "code"
        if p == "machine":
            return "machine"
        src = str(r.get("source") or "").casefold()
        if src.startswith("code:") or src.startswith("exploration"):
            return "code"
        if src.startswith("capteur:"):
            return "machine"
        # web / doc / user / causal / sql / … → narrés dans le bloc Mémoire
        return "autre"

    buckets: dict[str, list[str]] = {"code": [], "machine": [], "autre": []}
    for r in rows[:12]:
        dt = _fait_dt(r)
        moment = _rel_time(dt, now) if dt else ""
        bit = str(r.get("content") or "").strip()
        if moment and not bit.startswith("["):
            bit = f"{bit} — {moment}"
        buckets[_prov(r)].append(bit)

    q_cf = (question or "").casefold()
    want_code = any(
        w in q_cf
        for w in (
            "code",
            "fonction",
            "fichier",
            "module",
            "snippet",
            "cpu",
            "ram",
            "machine",
            "capteur",
        )
    )
    autres = buckets.get("autre") or []
    # Hors question code/machine : ne pas noyer les faits web/user sous le contexte code
    show_code = want_code or not autres
    has_structured = show_code and bool(
        buckets.get("code") or buckets.get("machine")
    )
    parts: list[str] = []
    if show_code and buckets.get("code"):
        parts.append("Code : " + "; ".join(buckets["code"][:3]))
    if show_code and buckets.get("machine"):
        parts.append("Machine : " + "; ".join(buckets["machine"][:3]))
    if autres:
        # Dédupliquer FR/EN / horodatages avant synthèse
        seen: set[str] = set()
        uniq: list[str] = []
        for bit in autres:
            # Dédup sur le contenu hors horodatage, mais on conserve le moment
            # dans la phrase affichée (« — à 10h00 », « — il y a 5 min »…).
            core = re.sub(r"\s*—\s*(il y a .+|à .+|hier .+|le \d.+)$", "", bit).strip()
            key = re.sub(r"\s+", " ", core.casefold())
            if len(key) < 6 or key in seen:
                continue
            seen.add(key)
            uniq.append(bit)
        take = 4 if not has_structured else 3
        joined = " ; ".join(uniq[:take])
        if has_structured:
            parts.append(f"Mémoire : {joined}")
        else:
            # Repli sans LLM : phrases collées, pas « Mémoire (N) : dump »
            extra = len(uniq) - take
            suffix = f" (+{extra} autres)." if extra > 0 else "."
            return joined + suffix
    if not parts:
        return "Mémoire vide : rien d'enregistré."
    if len(rows) > 5:
        more = f" (+{len(rows) - 5} autres)"
    else:
        more = ""
    return " · ".join(parts) + more

# Tools narrés sans LLM (exactitude > style). Agenda / mail / listes
# conversationnelles — et recall_memory quand il y a des faits —
# passent par le LLM + vérificateur de chiffres.
TEMPLATE_TOOLS = {
    "web_search",
    "read_page",
    "drive_list",
    "sheets_read",
    "sheets_append",
    "list_files",
    "list_documents",
    "list_invoices",
    "get_invoice",
    "list_prestations",
    "generate_invoice_pdf",
    "generate_avoir",
    "finalize_invoice_draft",
    "send_invoice",
    "delete_invoice_draft",
    "refuse_invoice_delete",
    "analyze_image",
    "run_python",
    "mcp_list",
    "system_stats",
    "resolve_conflict",
    "journal_causal",
    "world_simulate",
    "deduce_pair",
    "deduce_membership",
    "common_sets",
    # Phrase déjà fournie par le tool — ne pas laisser le LLM réécrire en ```xml
    "create_structured_document",
    "apply_structured_document_actions",
    "list_structured_templates",
    "save_document_text",
    "research_and_document",
    "set_day_goal",
    "increment_day_goal",
    "day_goal_status",
    "list_day_opportunities",
    "pause_day_goal",
    "resume_day_goal",
    "decide_next",
    "decide_status",
    "agent_tick",
    "agent_status",
    "agent_enable",
    "propose_code_forge_plan",
    "write_code_plan",
    "scaffold_user_tool",
    "reload_user_tools",
}


def _allowed_numbers(result: dict[str, Any]) -> set[str]:
    """Tous les nombres « prouvés » : ceux du JSON + count + taille des données."""
    allowed = {m.group(0).strip() for m in _NUMBER_RE.finditer(json.dumps(result, default=str))}
    blob = result.get("data")
    if isinstance(blob, list):
        allowed.add(str(len(blob)))
    if result.get("count") is not None:
        allowed.add(str(int(result["count"])))
    # "01" dans l'ISO autorise aussi "1" (ex. « 1er décembre »)
    extra: set[str] = set()
    for num in list(allowed):
        try:
            extra.add(str(int(num.replace(" ", "").replace(",", ""))))
        except ValueError:
            pass
    return allowed | extra


def _fact_fallback(task: str | None, result: dict[str, Any], question: str | None = None) -> str:
    """Repli déterministe quand la narration LLM a cité un chiffre inventé."""
    if task == "agenda_list":
        data = [r for r in (result.get("data") or []) if isinstance(r, dict)]
        count = int(result.get("count", len(data)) or 0)
        return _agenda_human_reply(data, count, question)
    if task == "recall_memory":
        return _recall_reply(question, result)
    t = _template_reply(task or "", result, question) if task in TEMPLATE_TOOLS else None
    if t:
        return t
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    if count:
        return f"{count} résultat{'s' if count > 1 else ''}. Le détail est dans le panneau des résultats."
    return "Synthèse non fiable — consulte le résultat brut."


def _verify_facts(narration: str, task: str | None, result: dict[str, Any], question: str | None = None) -> str:
    """Vérificateur en code pur (le « 2e agent » sans GPU).

    Compare chaque nombre cité par la narration au JSON du résultat.
    Fidèle → narration conservée ; un seul chiffre inventé → repli déterministe.
    """
    # Recall : reformulation orale — on tolère 1–20 (ex. « 2 offres ») ;
    # seuls les gros chiffres hors JSON font basculer vers le template.
    soft_recall = task == "recall_memory"
    allowed = _allowed_numbers(result)
    # « 1er » n'est pas un chiffre inventé — ordinal de date
    scan = re.sub(r"\b1er\b", "premier", narration or "", flags=re.IGNORECASE)
    for m in _NUMBER_RE.finditer(scan):
        num = m.group(0).strip()
        norm = num.replace(" ", "").replace(",", "")
        if num in allowed or norm in allowed:
            continue
        try:
            iv = int(norm)
            if str(iv) in allowed:
                continue
            if soft_recall and 1 <= iv <= 20:
                continue
        except ValueError:
            pass
        return _fact_fallback(task, result, question)
    return narration


def narrate(
    user_message: str,
    *,
    task: str | None,
    result: dict[str, Any],
) -> str:
    # Échec tool : phrase déterministe (l'erreur vient du code, pas du LLM)
    if not result.get("ok"):
        ready = result.get("reply")
        if isinstance(ready, str) and ready.strip() and result.get("can_offline"):
            return ready.strip()
        if result.get("immutable") or task == "refuse_invoice_delete":
            err = str(result.get("error") or "facture immuable")
            hint = result.get("hint") or ""
            return f"{err}" + (f" {hint}" if hint else "")
        err = str(result.get("error") or "cause inconnue")
        hint = result.get("hint")
        if hint and result.get("blocked"):
            return f"Échec : {err} ({hint})"
        return f"Échec : {err}"

    # Recall : vide → template ; plage → ne garder que les faits dans la fenêtre
    if task == "recall_memory":
        rows = [r for r in (result.get("data") or []) if isinstance(r, dict)]
        if not rows:
            return _recall_reply(user_message, result)
        from core.horloge import maintenant as _maintenant

        plage = _plage(user_message, _maintenant())
        if plage is not None:
            debut, fin, label = plage
            rows = [
                r
                for r in rows
                if (
                    (dt := _fait_dt(r)) is not None
                    and dt >= debut
                    and (fin is None or dt < fin)
                )
            ]
            if not rows:
                return f"Rien {label}."
            result = {**result, "data": rows}

    # Tools de données : narration template, déterministe
    if task in TEMPLATE_TOOLS:
        t = _template_reply(task, result, user_message)
        if t is not None:
            return t

    # Tools d'assertion : confirmation template (jamais de voie LLM — le prior
    # du modèle « corrigerait » l'utilisateur au lieu de confirmer l'écriture)
    if task in ASSERT_TOOLS:
        return _assert_reply(task, result)

    payload = {
        "outil": task,
        "ok": bool(result.get("ok")),
        "données": _sanitize(result),
    }
    # Un peu plus de latitude pour la formulation (les faits restent vérifiés)
    temp = 0.45 if task in {"agenda_list", "mail_list", "recall_memory"} else 0.2
    # Recall : timeout court — si Ollama est saturé, repli template
    timeout = 45.0 if task == "recall_memory" else 90.0
    try:
        uid = None
        try:
            from auth.bind_user import peek_bound_user

            uid = peek_bound_user()
        except Exception:
            uid = None
        client, model = client_for("chitchat", user_id=uid)
        resp = client.chat.completions.create(
            model=model,
            temperature=temp,
            timeout=timeout,
            messages=[
                {"role": "system", "content": build_persona_prompt(uid)},
                {"role": "system", "content": NARRATE_SYSTEM},
                {
                    "role": "system",
                    "content": "Résultat outil (JSON) :\n"
                    + json.dumps(payload, ensure_ascii=False, default=str),
                },
                {"role": "user", "content": user_message},
            ],
        )
        text = (
            (resp.choices[0].message.content or "").strip()
            or "…"
        )
        if task is None:
            return text
        return _verify_facts(text, task, result, user_message)
    except Exception as e:
        if task == "recall_memory":
            return _recall_reply(user_message, result)
        # Dernier recours minimal (pas une phrase marketing)
        return str(result.get("error") or e)
