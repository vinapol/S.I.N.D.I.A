"""Cycle de vie facture — brouillon, finalisation, avoir, envoi.

Règle : une facture émise (FAC-… / AVOIR-…) n'est jamais supprimée.
Correction = avoir (crédit) qui annule / neutralise l'originale.
"""

from __future__ import annotations

import base64
import mimetypes
import re
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID
from memory.invoices import (
    delete_draft_invoice,
    get_invoice,
    update_invoice_status,
)
from tools.generate_invoice import INVOICE_ROOT, MEDIA_ROOT, generate_invoice_pdf


def _uid(user_id: str | None) -> str:
    return (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _pdf_path_from_row(row: dict[str, Any], uid: str) -> Path | None:
    uri = (row.get("media_uri") or "").strip()
    if uri.startswith("/media/"):
        rel = uri[len("/media/") :]
        p = MEDIA_ROOT / rel
        if p.is_file():
            return p
    number = (row.get("invoice_number") or "").strip()
    if not number:
        return None
    safe = re.sub(r"[^A-Za-z0-9._\-]+", "_", number)[:80]
    status = (row.get("status") or "").lower()
    sub = "drafts" if status == "draft" or number.upper().startswith("BR-") else "archive"
    p = INVOICE_ROOT / uid / sub / f"{safe}.pdf"
    return p if p.is_file() else None


def finalize_invoice_draft(
    user_id: str = DEFAULT_USER_ID,
    *,
    invoice_number: str | None = None,
    query: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Transforme un brouillon BR-… en facture FAC-… immuable."""
    uid = _uid(user_id)
    num = (invoice_number or query or _extra.get("content") or "").strip()
    m = re.search(r"(?i)\b(BR-\d{6}-\w+)\b", num)
    if m:
        num = m.group(1)
    if not num.upper().startswith("BR-"):
        return {
            "ok": False,
            "error": "Indique le n° de brouillon (BR-…).",
            "hint": "Ex. « finalise brouillon BR-202611-0001 ».",
        }
    got = get_invoice(uid, invoice_number=num)
    if not got.get("ok") or not isinstance(got.get("data"), dict):
        return {"ok": False, "error": got.get("error") or "brouillon introuvable"}
    row = got["data"]
    if (row.get("status") or "").lower() != "draft":
        return {
            "ok": False,
            "error": f"{num} n'est pas un brouillon.",
            "status": row.get("status"),
        }
    lines = row.get("lines") or []
    out = generate_invoice_pdf(
        uid,
        client_name=row.get("client_name"),
        client_address=row.get("client_address"),
        client_siren=row.get("client_siren"),
        client_tva=row.get("client_tva"),
        lines=lines,
        description=row.get("description"),
        draft=False,
        force=False,
        notes=f"Finalisation du brouillon {num}",
    )
    if not out.get("ok"):
        return out
    # Retirer le brouillon (seul cas de suppression autorisé)
    deleted = delete_draft_invoice(uid, num)
    draft_path = _pdf_path_from_row(row, uid)
    if draft_path and draft_path.exists():
        try:
            draft_path.chmod(0o644)
        except OSError:
            pass
        meta = draft_path.with_suffix(draft_path.suffix + ".sha256.json")
        draft_path.unlink(missing_ok=True)
        if meta.exists():
            try:
                meta.chmod(0o644)
            except OSError:
                pass
            meta.unlink(missing_ok=True)
    out["finalized_from"] = num
    out["draft_removed"] = bool(deleted.get("ok"))
    # Propager pour chaîne plan_next (finalize → send)
    send_to = (_extra.get("auto_send_to") or _extra.get("to") or "").strip()
    if send_to:
        out["auto_send_to"] = send_to
    return out


def generate_avoir(
    user_id: str = DEFAULT_USER_ID,
    *,
    invoice_number: str | None = None,
    query: str | None = None,
    reason: str | None = None,
    content: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Émet un avoir qui annule une facture émise (sans la supprimer)."""
    uid = _uid(user_id)
    blob = " ".join(str(x) for x in (invoice_number, query, content, reason) if x)
    m = re.search(r"(?i)\b(FAC-\d{6}-\w+)\b", blob)
    num = (invoice_number or "").strip()
    if m:
        num = m.group(1)
    if not num:
        return {
            "ok": False,
            "error": "Indique la facture à annuler (FAC-…).",
            "hint": "Ex. « avoir pour FAC-202611-0003 » — pas de suppression.",
        }
    got = get_invoice(uid, invoice_number=num)
    if not got.get("ok") or not isinstance(got.get("data"), dict):
        return {"ok": False, "error": got.get("error") or "facture introuvable"}
    row = got["data"]
    st = (row.get("status") or "").lower()
    if st == "draft":
        return {
            "ok": False,
            "error": "C'est un brouillon — tu peux le supprimer, pas d'avoir.",
            "hint": f"Dis « supprime brouillon {num} ».",
        }
    if st == "cancelled":
        return {
            "ok": False,
            "error": f"{num} est déjà annulée.",
            "hint": "Consulte le registre / l'avoir lié.",
        }
    if not num.upper().startswith("FAC-"):
        return {
            "ok": False,
            "error": "Un avoir porte sur une facture FAC-… émise.",
        }

    raw_lines = row.get("lines") or []
    lines: list[dict[str, Any]] = []
    for ln in raw_lines:
        if not isinstance(ln, dict):
            continue
        qty = float(ln.get("quantity") or 1)
        # Quantité négative = crédit
        lines.append(
            {
                "description": (
                    f"Avoir — {ln.get('description') or 'prestation'} "
                    f"(annulation {num})"
                ),
                "quantity": -abs(qty),
                "unit_price_ht": float(ln.get("unit_price_ht") or 0),
                "tva_rate": float(ln.get("tva_rate") or 0),
            }
        )
    if not lines:
        # Repli : une ligne au total HT négatif
        ht = float(row.get("total_ht") or 0)
        lines = [
            {
                "description": f"Avoir — annulation {num}",
                "quantity": -1.0,
                "unit_price_ht": abs(ht),
                "tva_rate": 0.0
                if abs(float(row.get("total_tva") or 0)) < 1e-9
                else 20.0,
            }
        ]

    note = (reason or "").strip() or f"Annulation de {num}"
    out = generate_invoice_pdf(
        uid,
        client_name=row.get("client_name"),
        client_address=row.get("client_address"),
        client_siren=row.get("client_siren"),
        client_tva=row.get("client_tva"),
        lines=lines,
        description=f"Avoir relatif à {num}",
        notes=note,
        document_kind="avoir",
        credit_of=num,
        draft=False,
        force=False,
    )
    if not out.get("ok"):
        return out

    upd = update_invoice_status(
        uid,
        num,
        "cancelled",
        meta_patch={
            "cancelled_by_avoir": out.get("invoice_number"),
            "cancel_reason": note,
        },
    )
    out["cancelled_invoice"] = num
    out["original_status_updated"] = bool(upd.get("ok"))
    out["message"] = (
        f"Avoir {out.get('invoice_number')} émis — "
        f"{num} marquée annulée (conservée au registre)."
    )
    return out


def send_invoice(
    user_id: str = DEFAULT_USER_ID,
    *,
    invoice_number: str | None = None,
    to: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    query: str | None = None,
    content: str | None = None,
    hitl_bypass: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Envoie une facture / avoir / brouillon par mail (PDF en pièce jointe)."""
    uid = _uid(user_id)
    blob = " ".join(str(x) for x in (invoice_number, query, content, to) if x)
    m_num = re.search(r"(?i)\b((?:FAC|BR|AVOIR)-\d{6}-\w+)\b", blob)
    num = (invoice_number or "").strip()
    if m_num:
        num = m_num.group(1)
    m_to = re.search(
        r"(?i)(?:à|a|to)\s+([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})",
        blob,
    )
    dest = (to or "").strip()
    if m_to and not dest:
        dest = m_to.group(1)
    if not num:
        return {
            "ok": False,
            "error": "Indique le n° de facture (FAC-… / BR-… / AVOIR-…).",
        }
    if not dest or "@" not in dest:
        return {
            "ok": False,
            "error": "Adresse destinataire manquante.",
            "hint": f"Ex. « envoie facture {num} à client@exemple.fr ».",
        }

    got = get_invoice(uid, invoice_number=num)
    if not got.get("ok") or not isinstance(got.get("data"), dict):
        return {"ok": False, "error": got.get("error") or "facture introuvable"}
    row = got["data"]
    pdf_path = _pdf_path_from_row(row, uid)
    if not pdf_path:
        return {
            "ok": False,
            "error": f"PDF introuvable pour {num}.",
            "media_uri": row.get("media_uri"),
        }

    client = row.get("client_name") or "client"
    ttc = row.get("total_ttc")
    ttc_s = (
        f"{float(ttc):.2f} € TTC".replace(".", ",")
        if ttc is not None
        else ""
    )
    subj = (subject or "").strip() or f"Facture {num} — {client}"
    corp = (body or "").strip() or (
        f"Bonjour,\n\nVeuillez trouver ci-joint la pièce {num}"
        + (f" ({ttc_s})" if ttc_s else "")
        + f".\n\nCordialement"
    )

    # HITL mail : plan avec PJ + n° (accept → send_invoice hitl_bypass)
    if not hitl_bypass:
        try:
            from documents.hitl_gate import mail_hitl_enabled, propose_mail_hitl

            if mail_hitl_enabled():
                plan = propose_mail_hitl(
                    uid,
                    to=dest,
                    subject=subj,
                    body=corp + f"\n\n[Pièce jointe prévue : {pdf_path.name}]",
                    attachment=str(pdf_path),
                    invoice_number=num,
                )
                if isinstance(plan, dict):
                    plan.setdefault("invoice_number", num)
                    plan.setdefault("attachment", str(pdf_path))
                    plan["pending_send_invoice"] = True
                    plan.setdefault("to", dest)
                    plan.setdefault("media_uri", row.get("media_uri"))
                return plan
            return {
                "ok": False,
                "sent": False,
                "error": "HITL mail requis — envoi facture refusé",
                "hitl_required": True,
                "invoice_number": num,
            }
        except Exception as exc:
            return {
                "ok": False,
                "sent": False,
                "error": f"HITL mail indisponible : {exc}",
                "hitl_required": True,
                "invoice_number": num,
            }

    try:
        from tools.google_api import GOOGLE_INTEGRATIONS, _get_service
    except Exception as exc:
        return {"ok": False, "error": f"Gmail indisponible : {exc}"}

    if not GOOGLE_INTEGRATIONS:
        return {
            "ok": False,
            "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)",
        }
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}

    message = EmailMessage()
    message["To"] = dest
    message["Subject"] = subj
    message.set_content(corp)
    ctype, _ = mimetypes.guess_type(str(pdf_path))
    maintype, subtype = (ctype or "application/pdf").split("/", 1)
    message.add_attachment(
        pdf_path.read_bytes(),
        maintype=maintype,
        subtype=subtype,
        filename=pdf_path.name,
    )
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    try:
        sent = (
            service.users()
            .messages()
            .send(userId="me", body={"raw": raw})
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"envoi impossible : {e}", "to": dest}

    gmail_id = sent.get("id", "")
    thread_id = sent.get("threadId", "")
    # Registre + relance (best-effort)
    meta = {
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "sent_to": dest,
        "gmail_id": gmail_id,
        "thread_id": thread_id,
    }
    status_out: dict[str, Any] = {}
    try:
        # FAC/AVOIR → statut « sent » ; brouillon reste draft mais meta sent_*
        st = "sent"
        if num.upper().startswith("BR-"):
            st = "draft"
        status_out = update_invoice_status(
            uid, num, st, meta_patch=meta
        )
    except Exception as exc:
        status_out = {"ok": False, "error": str(exc)}
    relance: dict[str, Any] = {}
    try:
        from memory.mail_threads import record_sent

        relance = record_sent(
            uid,
            to=dest,
            subject=subj,
            body=corp,
            gmail_id=gmail_id or None,
            thread_id=thread_id or None,
        )
    except Exception as exc:
        relance = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "invoice_number": num,
        "to": dest,
        "subject": subj,
        "attachment": pdf_path.name,
        "id": gmail_id,
        "thread_id": thread_id,
        "media_uri": row.get("media_uri"),
        "status": status_out.get("status") if status_out.get("ok") else None,
        "relance": relance if relance.get("ok") else None,
        "due_relance_at": relance.get("due_relance_at") if relance.get("ok") else None,
    }


def refuse_invoice_delete(
    user_id: str = DEFAULT_USER_ID,
    *,
    invoice_number: str | None = None,
    query: str | None = None,
    content: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Refuse toute suppression de facture émise ; oriente vers avoir / brouillon."""
    blob = " ".join(str(x) for x in (invoice_number, query, content) if x)
    m = re.search(r"(?i)\b((?:FAC|BR|AVOIR)-\d{6}-\w+)\b", blob)
    num = m.group(1) if m else (invoice_number or "").strip()
    if num.upper().startswith("BR-") or re.search(r"(?i)\bbrouillon\b", blob):
        return delete_invoice_draft(
            user_id,
            invoice_number=num or None,
            content=blob,
        )
    return {
        "ok": False,
        "blocked": True,
        "immutable": True,
        "error": (
            "Une facture émise ne se supprime pas. "
            "Pour la neutraliser, émets un avoir."
        ),
        "invoice_number": num or None,
        "hint": (
            f"Dis « avoir pour {num} »."
            if num
            else "Dis « avoir pour FAC-… »."
        ),
    }


def delete_invoice_draft(
    user_id: str = DEFAULT_USER_ID,
    *,
    invoice_number: str | None = None,
    query: str | None = None,
    content: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Supprime un brouillon BR-… (fichiers + registre)."""
    uid = _uid(user_id)
    blob = " ".join(str(x) for x in (invoice_number, query, content) if x)
    m = re.search(r"(?i)\b(BR-\d{6}-\w+)\b", blob)
    num = (invoice_number or "").strip()
    if m:
        num = m.group(1)
    if not num:
        return {"ok": False, "error": "Indique le brouillon BR-… à supprimer."}
    got = get_invoice(uid, invoice_number=num)
    row = got.get("data") if got.get("ok") else None
    res = delete_draft_invoice(uid, num)
    if res.get("ok") and isinstance(row, dict):
        p = _pdf_path_from_row(row, uid)
        if p and p.exists():
            try:
                p.chmod(0o644)
            except OSError:
                pass
            meta = p.with_suffix(p.suffix + ".sha256.json")
            p.unlink(missing_ok=True)
            if meta.exists():
                try:
                    meta.chmod(0o644)
                except OSError:
                    pass
                meta.unlink(missing_ok=True)
        # copies documents déjà nettoyées via document_id dans delete_draft_invoice
    return res
