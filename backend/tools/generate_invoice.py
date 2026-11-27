"""Générer une facture PDF (prestations FR) — checklist graphe + ReportLab.

Pas encore Factur-X XML / PDP : PDF A4 avec mentions B2B utiles.
TJM par défaut : MOISE_TJM / SLACK_CODEUR_TJM (200).
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

_BACKEND = Path(__file__).resolve().parent.parent
MEDIA_ROOT = Path(os.getenv("MEDIA_PATH", str(_BACKEND / "data" / "media")))
if not MEDIA_ROOT.is_absolute():
    MEDIA_ROOT = (_BACKEND / MEDIA_ROOT).resolve()

_DEFAULT_TJM = float(os.getenv("MOISE_TJM") or os.getenv("SLACK_CODEUR_TJM") or "200")
_FRANCHISE_MARKERS = frozenset(
    {
        "franchise",
        "franchise_293b",
        "franchise-293b",
        "293b",
        "art.293b",
        "non_assujetti",
    }
)
_MENTION_293B = "TVA non applicable, art. 293 B du CGI"


def _is_franchise(tva_raw: str) -> bool:
    t = (tva_raw or "").strip().casefold().replace(" ", "_")
    if not t:
        return False
    if t in _FRANCHISE_MARKERS or t.startswith("franchise"):
        return True
    return "293" in t and "b" in t


def _issuer_defaults() -> dict[str, str]:
    return {
        "name": (os.getenv("INVOICE_ISSUER_NAME") or "Moïse Vinapol (EI)").strip(),
        "address": (
            os.getenv("INVOICE_ISSUER_ADDRESS") or "Paris, France"
        ).strip(),
        "siren": (os.getenv("INVOICE_ISSUER_SIREN") or "").strip(),
        "siret": (os.getenv("INVOICE_ISSUER_SIRET") or "").strip(),
        "tva": (os.getenv("INVOICE_ISSUER_TVA") or "").strip(),
        "email": (os.getenv("INVOICE_ISSUER_EMAIL") or "techermoisearhel@gmail.com").strip(),
        "forme": (os.getenv("INVOICE_ISSUER_FORME") or "Entrepreneur individuel").strip(),
    }


def _parse_lines(raw: Any, *, default_tva: float = 20.0) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        try:
            raw = json.loads(raw)
        except Exception:
            # "3j dev web" → une ligne
            return [
                {
                    "description": raw,
                    "quantity": 1.0,
                    "unit_price_ht": _DEFAULT_TJM,
                    "tva_rate": default_tva,
                }
            ]
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, str):
            out.append(
                {
                    "description": item,
                    "quantity": 1.0,
                    "unit_price_ht": _DEFAULT_TJM,
                    "tva_rate": default_tva,
                }
            )
            continue
        if not isinstance(item, dict):
            continue
        if "tva_rate" in item or "tva" in item:
            tr = float(item.get("tva_rate") if item.get("tva_rate") is not None else item.get("tva"))
        else:
            tr = default_tva
        out.append(
            {
                "description": str(
                    item.get("description")
                    or item.get("designation")
                    or item.get("label")
                    or "Prestation"
                ),
                "quantity": float(item.get("quantity") or item.get("qty") or 1),
                "unit_price_ht": float(
                    item.get("unit_price_ht")
                    or item.get("unit_price")
                    or item.get("prix")
                    or _DEFAULT_TJM
                ),
                "tva_rate": tr,
            }
        )
    return out


def _euro(n: float) -> str:
    return f"{n:,.2f} €".replace(",", " ").replace(".", ",")


def _invoice_number(explicit: str | None) -> str:
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    today = date.today()
    return f"FAC-{today.strftime('%Y%m')}-{uuid4().hex[:6].upper()}"


def _checklist_warnings(issuer: dict[str, str], client_siren: str) -> list[str]:
    w: list[str] = []
    if not issuer.get("siren") and not issuer.get("siret"):
        w.append("SIREN/SIRET émetteur manquant (INVOICE_ISSUER_SIREN)")
    tva = issuer.get("tva") or ""
    if not tva:
        w.append("N° TVA émetteur manquant (ou INVOICE_ISSUER_TVA=FRANCHISE_293B)")
    if not (client_siren or "").strip():
        w.append("SIREN client manquant (mention e-invoicing)")
    return w


def _blocking_gaps(warnings: list[str]) -> list[str]:
    """Mentions e-invoicing / identité bloquantes sans `force=True`."""
    keys = ("SIREN/SIRET émetteur", "SIREN client")
    return [w for w in warnings if any(k in w for k in keys)]


def generate_invoice_pdf(
    user_id: str = "moise",
    *,
    client_name: str | None = None,
    client_address: str | None = None,
    client_siren: str | None = None,
    client_tva: str | None = None,
    lines: Any = None,
    days: float | None = None,
    description: str | None = None,
    invoice_number: str | None = None,
    issue_date: str | None = None,
    service_date: str | None = None,
    due_days: int = 30,
    tva_rate: float | None = None,
    notes: str | None = None,
    force: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Crée une facture PDF sous MEDIA_PATH/invoices/{user}/…"""
    del _extra
    uid = (user_id or "moise").strip() or "moise"
    issuer = _issuer_defaults()
    client = (client_name or "Client").strip() or "Client"
    c_addr = (client_address or "").strip()
    c_siren = (client_siren or "").strip()
    c_tva = (client_tva or "").strip()
    franchise = _is_franchise(issuer.get("tva") or "")
    warnings = _checklist_warnings(issuer, c_siren)
    gaps = _blocking_gaps(warnings)
    if gaps and not force:
        return {
            "ok": False,
            "blocked": True,
            "error": "Checklist facture incomplète — renseigne SIREN ou force=true",
            "warnings": warnings,
            "blocking": gaps,
            "hint": "INVOICE_ISSUER_SIREN + client_siren, ou force=true pour brouillon",
        }

    default_rate = 0.0 if franchise else 20.0
    rate = float(tva_rate if tva_rate is not None else default_rate)
    parsed = _parse_lines(lines, default_tva=rate)
    if not parsed:
        qty = float(days if days is not None else 1.0)
        desc = (description or f"Prestation — {qty:g} jour(s)-homme").strip()
        parsed = [
            {
                "description": desc,
                "quantity": qty,
                "unit_price_ht": _DEFAULT_TJM,
                "tva_rate": rate,
            }
        ]
    # Franchise : forcer 0 % sauf taux explicitement passé en arg outil
    if franchise and tva_rate is None:
        for ln in parsed:
            ln["tva_rate"] = 0.0

    try:
        issued = (
            date.fromisoformat(issue_date)
            if issue_date
            else date.today()
        )
    except Exception:
        issued = date.today()
    try:
        serviced = (
            date.fromisoformat(service_date) if service_date else issued
        )
    except Exception:
        serviced = issued
    due = issued + timedelta(days=max(0, int(due_days if due_days is not None else 30)))
    number = _invoice_number(invoice_number)

    # Totaux
    rows_calc: list[dict[str, Any]] = []
    total_ht = 0.0
    total_tva = 0.0
    for ln in parsed:
        q = float(ln["quantity"])
        pu = float(ln["unit_price_ht"])
        tr = float(ln["tva_rate"])
        ht = q * pu
        tva = ht * (tr / 100.0)
        total_ht += ht
        total_tva += tva
        rows_calc.append({**ln, "ht": ht, "tva": tva})
    total_ttc = total_ht + total_tva

    # PDF
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except Exception as exc:
        return {
            "ok": False,
            "error": f"reportlab requis: {exc}",
            "hint": "pip install reportlab",
        }

    out_dir = MEDIA_ROOT / "invoices" / uid
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_num = re.sub(r"[^A-Za-z0-9._\-]+", "_", number)[:80]
    path = out_dir / f"{safe_num}.pdf"
    rel = f"invoices/{uid}/{path.name}"
    media_uri = f"/media/{rel}"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "InvTitle",
        parent=styles["Heading1"],
        fontSize=18,
        spaceAfter=8,
    )
    h_style = ParagraphStyle(
        "InvH",
        parent=styles["Heading2"],
        fontSize=11,
        spaceBefore=10,
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "InvBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
    )
    small = ParagraphStyle(
        "InvSmall",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#444444"),
    )

    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story: list[Any] = []
    story.append(Paragraph("FACTURE", title_style))
    story.append(Paragraph(f"N° <b>{number}</b>", body))
    story.append(
        Paragraph(
            f"Date d'émission : {issued.isoformat()}<br/>"
            f"Date de prestation : {serviced.isoformat()}<br/>"
            f"Échéance : {due.isoformat()}<br/>"
            f"Catégorie d'opération : <b>prestation de services</b>",
            body,
        )
    )
    story.append(Spacer(1, 8))

    issuer_txt = (
        f"<b>Émetteur</b><br/>{issuer['name']}<br/>{issuer['forme']}<br/>"
        f"{issuer['address']}<br/>"
    )
    if issuer.get("siren"):
        issuer_txt += f"SIREN : {issuer['siren']}<br/>"
    if issuer.get("siret"):
        issuer_txt += f"SIRET : {issuer['siret']}<br/>"
    if franchise:
        issuer_txt += f"{_MENTION_293B}<br/>"
    elif issuer.get("tva"):
        issuer_txt += f"N° TVA : {issuer['tva']}<br/>"
    else:
        issuer_txt += "TVA : (à compléter / franchise en base)<br/>"
    if issuer.get("email"):
        issuer_txt += f"{issuer['email']}<br/>"

    client_txt = f"<b>Client</b><br/>{client}<br/>"
    if c_addr:
        client_txt += f"{c_addr}<br/>"
    if c_siren:
        client_txt += f"SIREN : {c_siren}<br/>"
    if c_tva:
        client_txt += f"TVA : {c_tva}<br/>"

    parties = Table(
        [[Paragraph(issuer_txt, body), Paragraph(client_txt, body)]],
        colWidths=[85 * mm, 85 * mm],
    )
    parties.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (0, 0), 0.4, colors.lightgrey),
                ("BOX", (1, 0), (1, 0), 0.4, colors.lightgrey),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(parties)
    story.append(Paragraph("Prestations", h_style))

    table_data = [
        ["Désignation", "Qté", "PU HT", "TVA %", "Total HT"]
    ]
    for ln in rows_calc:
        table_data.append(
            [
                Paragraph(str(ln["description"]), body),
                f"{ln['quantity']:g}",
                _euro(ln["unit_price_ht"]),
                f"{ln['tva_rate']:g}",
                _euro(ln["ht"]),
            ]
        )
    tbl = Table(table_data, colWidths=[78 * mm, 18 * mm, 28 * mm, 20 * mm, 28 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#222222")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 8))
    totals_html = (
        f"Total HT : <b>{_euro(total_ht)}</b><br/>"
        f"Total TVA : <b>{_euro(total_tva)}</b><br/>"
        f"Total TTC : <b>{_euro(total_ttc)}</b>"
    )
    if franchise:
        totals_html += f"<br/><i>{_MENTION_293B}</i>"
    story.append(Paragraph(totals_html, body))
    story.append(Paragraph("Conditions de paiement", h_style))
    story.append(
        Paragraph(
            "Escompte pour paiement anticipé : néant.<br/>"
            "En cas de retard de paiement, des pénalités au taux légal seront "
            "exigibles sans rappel, ainsi qu'une indemnité forfaitaire de 40 € "
            "pour frais de recouvrement (art. L441-10 et D441-5 Code de commerce).",
            small,
        )
    )
    if notes:
        story.append(Paragraph("Notes", h_style))
        story.append(Paragraph(str(notes), small))
    if warnings:
        story.append(Paragraph("À compléter", h_style))
        story.append(
            Paragraph(
                "<br/>".join(f"• {w}" for w in warnings),
                small,
            )
        )
    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            "Document généré par S.I.N.D.I.A. — PDF de travail. "
            "Factur-X / dépôt PDP : prochaine étape.",
            small,
        )
    )

    doc.build(story)

    # Ancrage léger mémoire (best-effort)
    try:
        from memory.create_memory import create_memory

        create_memory(
            f"Facture {number} émise pour {client} — {_euro(total_ttc)} TTC "
            f"(media:{media_uri})",
            tags=["facture", "invoice", f"media:{media_uri}", number],
            user_id=uid,
            source="invoice:generate",
            confiance=0.9,
        )
    except Exception:
        pass

    return {
        "ok": True,
        "invoice_number": number,
        "path": str(path),
        "media_uri": media_uri,
        "client": client,
        "total_ht": round(total_ht, 2),
        "total_tva": round(total_tva, 2),
        "total_ttc": round(total_ttc, 2),
        "franchise_293b": franchise,
        "tjm": _DEFAULT_TJM,
        "warnings": warnings,
        "issue_date": issued.isoformat(),
        "due_date": due.isoformat(),
        "categorie_operation": "prestation_services",
        "format": "pdf",
    }
