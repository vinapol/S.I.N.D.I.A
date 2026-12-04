"""Registre factures — numéros séquentiels + références persistées."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from uuid import UUID

from db import get_connection
from core.identity import DEFAULT_USER_ID


def _row(r: Any) -> dict[str, Any]:
    if r is None:
        return {}
    d = dict(r)
    for k, v in list(d.items()):
        if isinstance(v, UUID):
            d[k] = str(v)
        elif isinstance(v, (date, datetime)):
            d[k] = v.isoformat()
        elif hasattr(v, "as_tuple") and k.startswith("total_"):
            d[k] = float(v)
    return d


def _allocate_prefixed_number(
    user_id: str,
    *,
    prefix: str,
    period: str,
) -> str:
    """Alloue PREFIX-PERIOD-NNNN (séquence atomique par user / période)."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    pref = (prefix or "FAC").strip().upper() or "FAC"
    per = (period or "").strip()
    if not per:
        raise ValueError("period requis")
    # Clé séquence distincte par préfixe (FAC / BR / AVOIR)
    seq_key = f"{pref}:{per}"
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        row = conn.execute(
            """
            INSERT INTO invoice_sequences (user_id, period, last_seq)
            VALUES (%s, %s, 1)
            ON CONFLICT (user_id, period)
            DO UPDATE SET last_seq = invoice_sequences.last_seq + 1
            RETURNING last_seq
            """,
            (uid, seq_key),
        ).fetchone()
        conn.commit()
        seq = int(row["last_seq"] if hasattr(row, "keys") else row[0])
        return f"{pref}-{per}-{seq:04d}"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def allocate_invoice_number(user_id: str, *, when: date | None = None) -> str:
    """Alloue FAC-YYYYMM-NNNN (séquence atomique par user / mois).

    Conserve la clé historique ``YYYYMM`` (sans préfixe) pour ne pas
    réinitialiser le compteur des factures déjà émises.
    """
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    d = when or date.today()
    period = d.strftime("%Y%m")
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        row = conn.execute(
            """
            INSERT INTO invoice_sequences (user_id, period, last_seq)
            VALUES (%s, %s, 1)
            ON CONFLICT (user_id, period)
            DO UPDATE SET last_seq = invoice_sequences.last_seq + 1
            RETURNING last_seq
            """,
            (uid, period),
        ).fetchone()
        conn.commit()
        seq = int(row["last_seq"] if hasattr(row, "keys") else row[0])
        return f"FAC-{period}-{seq:04d}"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def allocate_draft_number(user_id: str, *, when: date | None = None) -> str:
    """Alloue BR-YYYYMM-NNNN (brouillon, hors séquence facture)."""
    d = when or date.today()
    return _allocate_prefixed_number(
        user_id, prefix="BR", period=d.strftime("%Y%m")
    )


def allocate_avoir_number(user_id: str, *, when: date | None = None) -> str:
    """Alloue AVOIR-YYYYMM-NNNN."""
    d = when or date.today()
    return _allocate_prefixed_number(
        user_id, prefix="AVOIR", period=d.strftime("%Y%m")
    )


def update_invoice_status(
    user_id: str,
    invoice_number: str,
    status: str,
    *,
    meta_patch: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Met à jour le statut (ex. cancelled) — ne supprime jamais la ligne."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    number = (invoice_number or "").strip()
    st = (status or "").strip().lower()
    if st not in {"draft", "archived", "cancelled", "paid", "sent"}:
        return {"ok": False, "error": f"statut invalide : {status}"}
    if not number:
        return {"ok": False, "error": "invoice_number requis"}
    conn = get_connection()
    try:
        if meta_patch:
            row = conn.execute(
                """
                UPDATE invoices
                SET status = %s,
                    meta = COALESCE(meta, '{}'::jsonb) || %s::jsonb
                WHERE user_id = %s AND invoice_number = %s
                RETURNING *
                """,
                (st, json.dumps(meta_patch, ensure_ascii=False), uid, number),
            ).fetchone()
        else:
            row = conn.execute(
                """
                UPDATE invoices
                SET status = %s
                WHERE user_id = %s AND invoice_number = %s
                RETURNING *
                """,
                (st, uid, number),
            ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "facture introuvable"}
        data = _row(row)
        return {"ok": True, "data": data, "invoice_number": number, "status": st}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def delete_draft_invoice(user_id: str, invoice_number: str) -> dict[str, Any]:
    """Supprime uniquement un brouillon (status=draft). Jamais une facture émise."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    number = (invoice_number or "").strip()
    if not number:
        return {"ok": False, "error": "invoice_number requis"}
    if not number.upper().startswith("BR-"):
        return {
            "ok": False,
            "error": (
                "Impossible de supprimer une facture émise. "
                "Utilise un avoir (annulation) pour la neutraliser."
            ),
            "hint": f"Dis « avoir pour {number} » ou « annule facture {number} ».",
        }
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, status, media_uri, document_id
            FROM invoices
            WHERE user_id = %s AND invoice_number = %s
            """,
            (uid, number),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "brouillon introuvable"}
        data = _row(row)
        if (data.get("status") or "").lower() != "draft":
            return {
                "ok": False,
                "error": "Ce n° n'est plus un brouillon — suppression interdite.",
                "hint": "Émets un avoir pour annuler une facture archivée.",
            }
        if data.get("document_id"):
            conn.execute(
                "DELETE FROM documents WHERE user_id = %s AND id = %s",
                (uid, data["document_id"]),
            )
        conn.execute(
            "DELETE FROM invoices WHERE user_id = %s AND invoice_number = %s AND status = 'draft'",
            (uid, number),
        )
        conn.commit()
        return {
            "ok": True,
            "deleted": True,
            "invoice_number": number,
            "media_uri": data.get("media_uri"),
            "document_id": data.get("document_id"),
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def register_invoice(user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Enregistre (ou met à jour) une facture dans le registre."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    number = (payload.get("invoice_number") or "").strip()
    if not number:
        return {"ok": False, "error": "invoice_number requis"}

    lines = payload.get("lines") or []
    if isinstance(lines, str):
        try:
            lines = json.loads(lines)
        except Exception:
            lines = []
    meta = payload.get("meta") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            meta = {}

    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO invoices (
                user_id, invoice_number, client_name, client_siren, client_tva,
                client_address, issuer_name, issuer_siren, issuer_siret,
                issuer_address, issue_date, service_date, due_date,
                total_ht, total_tva, total_ttc, currency, description, lines,
                media_uri, document_id, sha256, status, franchise_293b, meta
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s::jsonb,
                %s, %s, %s, %s, %s, %s::jsonb
            )
            ON CONFLICT (user_id, invoice_number) DO UPDATE SET
                client_name = EXCLUDED.client_name,
                client_siren = COALESCE(EXCLUDED.client_siren, invoices.client_siren),
                client_tva = COALESCE(EXCLUDED.client_tva, invoices.client_tva),
                client_address = COALESCE(EXCLUDED.client_address, invoices.client_address),
                media_uri = COALESCE(EXCLUDED.media_uri, invoices.media_uri),
                document_id = COALESCE(EXCLUDED.document_id, invoices.document_id),
                sha256 = COALESCE(EXCLUDED.sha256, invoices.sha256),
                status = EXCLUDED.status,
                total_ht = EXCLUDED.total_ht,
                total_tva = EXCLUDED.total_tva,
                total_ttc = EXCLUDED.total_ttc,
                description = COALESCE(EXCLUDED.description, invoices.description),
                lines = EXCLUDED.lines,
                meta = invoices.meta || EXCLUDED.meta
            RETURNING *
            """,
            (
                uid,
                number,
                (payload.get("client_name") or payload.get("client") or "Client").strip(),
                payload.get("client_siren"),
                payload.get("client_tva"),
                payload.get("client_address"),
                payload.get("issuer_name"),
                payload.get("issuer_siren"),
                payload.get("issuer_siret"),
                payload.get("issuer_address"),
                payload.get("issue_date") or date.today().isoformat(),
                payload.get("service_date"),
                payload.get("due_date"),
                float(payload.get("total_ht") or 0),
                float(payload.get("total_tva") or 0),
                float(payload.get("total_ttc") or 0),
                payload.get("currency") or "EUR",
                payload.get("description"),
                json.dumps(lines, ensure_ascii=False),
                payload.get("media_uri"),
                payload.get("document_id"),
                payload.get("sha256"),
                payload.get("status") or "archived",
                bool(payload.get("franchise_293b")),
                json.dumps(meta, ensure_ascii=False),
            ),
        ).fetchone()
        conn.commit()
        data = _row(row)
        return {"ok": True, "data": data, "invoice_id": data.get("id"), "invoice_number": number}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def get_invoice(
    user_id: str,
    *,
    invoice_number: str | None = None,
    invoice_id: str | None = None,
) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    conn = get_connection()
    try:
        if invoice_id:
            row = conn.execute(
                "SELECT * FROM invoices WHERE user_id = %s AND id = %s",
                (uid, invoice_id),
            ).fetchone()
        elif invoice_number:
            row = conn.execute(
                "SELECT * FROM invoices WHERE user_id = %s AND invoice_number = %s",
                (uid, invoice_number.strip()),
            ).fetchone()
        else:
            return {"ok": False, "error": "invoice_number ou invoice_id requis"}
        if not row:
            return {"ok": False, "error": "facture introuvable"}
        return {"ok": True, "data": _row(row)}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def list_invoices(
    user_id: str,
    *,
    client: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    lim = max(1, min(int(limit or 50), 200))
    conn = get_connection()
    try:
        if client and client.strip():
            rows = conn.execute(
                """
                SELECT id, invoice_number, client_name, client_siren,
                       issue_date, due_date, total_ht, total_ttc, status,
                       media_uri, document_id, sha256, created_at
                FROM invoices
                WHERE user_id = %s AND client_name ILIKE %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (uid, f"%{client.strip()}%", lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, invoice_number, client_name, client_siren,
                       issue_date, due_date, total_ht, total_ttc, status,
                       media_uri, document_id, sha256, created_at
                FROM invoices
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (uid, lim),
            ).fetchall()
        data = [_row(r) for r in rows]
        return {"ok": True, "data": data, "count": len(data)}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def number_exists(user_id: str, invoice_number: str) -> bool:
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT 1 FROM invoices
            WHERE user_id = %s AND invoice_number = %s
            LIMIT 1
            """,
            (uid, invoice_number.strip()),
        ).fetchone()
        return row is not None
    except Exception:
        return False
    finally:
        conn.close()
