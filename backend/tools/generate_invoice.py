"""Générer une facture PDF finale archivée (prestations FR) — ReportLab + SIRENE.

PDF original inaltérable (écriture unique + empreinte SHA-256).
TJM par défaut : MOISE_TJM / SLACK_CODEUR_TJM.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from dotenv import load_dotenv
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND / ".env", override=False)

MEDIA_ROOT = Path(os.getenv("MEDIA_PATH", str(_BACKEND / "data" / "media")))
if not MEDIA_ROOT.is_absolute():
    MEDIA_ROOT = (_BACKEND / MEDIA_ROOT).resolve()

# Factures hors MEDIA (ex. …/sindia-data/invoices) — URI publique reste /media/invoices/…
_default_inv = Path(
    os.getenv("SINDIA_DATA_DIR") or (MEDIA_ROOT.parent.parent)
) / "invoices"
INVOICE_ROOT = Path(
    os.getenv("INVOICE_PATH") or os.getenv("INVOICES_PATH") or str(_default_inv)
)
if not INVOICE_ROOT.is_absolute():
    INVOICE_ROOT = (_BACKEND / INVOICE_ROOT).resolve()

_SIREN_RE = re.compile(r"\b(\d{9})\b")
_SIRET_RE = re.compile(r"\b(\d{14})\b")
_CP_RE = re.compile(r"\b\d{5}\b")

_DEFAULT_TJM = float(os.getenv("MOISE_TJM") or os.getenv("SLACK_CODEUR_TJM") or "200")
_DEFAULT_SERVICE = (
    os.getenv("INVOICE_DEFAULT_SERVICE")
    or "Prestation de services informatiques : développement / intégration web, "
    "automatisations et pilotage de projet"
).strip()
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
_PENALTY_LEGAL = (
    "Escompte pour paiement anticipé : néant.<br/>"
    "Pénalités de retard : taux d'intérêt égal au taux directeur de la Banque "
    "centrale européenne applicable à son opération de refinancement la plus "
    "récente, majoré de 10 points de pourcentage (art. L441-10 du Code de "
    "commerce), exigibles le jour suivant la date de règlement figurant sur "
    "la facture, sans qu'un rappel soit nécessaire.<br/>"
    "Indemnité forfaitaire pour frais de recouvrement : 40 € "
    "(art. D441-5 du Code de commerce)."
)

_entreprise_cache: dict[str, dict[str, str] | None] = {}


def _is_franchise(tva_raw: str) -> bool:
    t = (tva_raw or "").strip().casefold().replace(" ", "_")
    if not t:
        return False
    if t in _FRANCHISE_MARKERS or t.startswith("franchise"):
        return True
    return "293" in t and "b" in t


def _issuer_defaults() -> dict[str, str]:
    """Émetteur uniquement via .env — pas de nom/email personnel en dur."""
    return {
        "name": (os.getenv("INVOICE_ISSUER_NAME") or "").strip(),
        "address": (os.getenv("INVOICE_ISSUER_ADDRESS") or "").strip(),
        "siren": (os.getenv("INVOICE_ISSUER_SIREN") or "").strip(),
        "siret": (os.getenv("INVOICE_ISSUER_SIRET") or "").strip(),
        "tva": (os.getenv("INVOICE_ISSUER_TVA") or "").strip(),
        "email": (os.getenv("INVOICE_ISSUER_EMAIL") or "").strip(),
        "forme": (os.getenv("INVOICE_ISSUER_FORME") or "").strip(),
    }


def _siren_luhn_ok(siren: str) -> bool:
    s = re.sub(r"\D", "", siren or "")
    if len(s) != 9:
        return False
    total = 0
    for i, ch in enumerate(reversed(s)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _tva_intracom_fr(siren: str) -> str | None:
    s = re.sub(r"\D", "", siren or "")
    if not _siren_luhn_ok(s):
        return None
    key = (12 + 3 * (int(s) % 97)) % 97
    return f"FR{key:02d}{s}"


def _address_complete(addr: str | None) -> bool:
    a = (addr or "").strip()
    if len(a) < 12:
        return False
    if not _CP_RE.search(a):
        return False
    # Rue / n° : au moins un chiffre hors CP, ou un mot-type voie
    sans_cp = _CP_RE.sub("", a)
    if re.search(r"\d", sans_cp):
        return True
    return bool(
        re.search(
            r"(?i)\b(?:rue|av(?:enue)?|bd|boulevard|impasse|chemin|place|all[eé]e|route)\b",
            a,
        )
    )


def _description_detailed(desc: str | None) -> bool:
    d = (desc or "").strip()
    if not d:
        return False
    # Trop générique : « Prestation — 4 jour(s)-homme »
    if re.fullmatch(
        r"(?i)prestation(?:\s+de\s+services?)?\s*[—\-–:]\s*\d+[^\w].*\bjour.*",
        d,
    ):
        return False
    if re.fullmatch(r"(?i)prestation(?:\s+de\s+services?)?", d):
        return False
    # Objet explicite (ex. « contrat SDR — forfait … ») : seuil souple
    if len(d) >= 12 and not re.match(r"(?i)^prestation\b", d):
        return True
    return len(d) >= 40


def _lookup_entreprise(siren: str) -> dict[str, str] | None:
    """Annuaire Recherche Entreprises (SIRENE) — adresse / SIRET / nom."""
    s = re.sub(r"\D", "", siren or "")
    if not _siren_luhn_ok(s):
        return None
    if s in _entreprise_cache:
        return _entreprise_cache[s]
    url = (
        "https://recherche-entreprises.api.gouv.fr/search?"
        + urllib.parse.urlencode({"q": s, "page": 1, "per_page": 1})
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SINDIA-invoice/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        row = (data.get("results") or [None])[0]
        if not row:
            _entreprise_cache[s] = None
            return None
        siege = row.get("siege") or {}
        addr = (siege.get("adresse") or "").strip()
        out = {
            "name": (row.get("nom_complet") or row.get("nom_raison_sociale") or "").strip(),
            "address": addr,
            "siret": (siege.get("siret") or "").strip(),
            "siren": s,
        }
        _entreprise_cache[s] = out
        return out
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
        _entreprise_cache[s] = None
        return None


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
            tr = float(
                item.get("tva_rate")
                if item.get("tva_rate") is not None
                else item.get("tva")
            )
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


def _invoice_number(
    user_id: str,
    explicit: str | None,
    *,
    when: date | None = None,
) -> str:
    """N° séquentiel FAC-YYYYMM-NNNN (registre) ; explicite si fourni."""
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    try:
        from memory.invoices import allocate_invoice_number

        return allocate_invoice_number(user_id, when=when)
    except Exception:
        # Repli hors DB : horodatage + suffixe court (tests / CI)
        d = when or date.today()
        return f"FAC-{d.strftime('%Y%m')}-{uuid4().hex[:4].upper()}"


def _penalty_clause_html() -> str:
    custom = (os.getenv("INVOICE_PENALTY_CLAUSE") or "").strip()
    if custom:
        return custom.replace("\n", "<br/>")
    return _PENALTY_LEGAL


def _checklist_warnings(
    issuer: dict[str, str],
    *,
    client_siren: str,
    client_address: str,
    description: str,
    issuer_siren_ok: bool,
    client_siren_ok: bool,
) -> list[str]:
    w: list[str] = []
    if not issuer.get("siren") and not issuer.get("siret"):
        w.append("SIREN/SIRET émetteur manquant (INVOICE_ISSUER_SIREN dans .env)")
    elif issuer.get("siren") and not issuer_siren_ok:
        w.append(f"SIREN émetteur invalide (clé de contrôle) : {issuer.get('siren')}")
    if not _address_complete(issuer.get("address")):
        w.append(
            "Adresse postale émetteur incomplète "
            "(INVOICE_ISSUER_ADDRESS : rue, CP, ville)"
        )
    tva = issuer.get("tva") or ""
    if not tva:
        w.append("N° TVA émetteur manquant (ou INVOICE_ISSUER_TVA=FRANCHISE_293B)")
    if not (client_siren or "").strip():
        w.append(
            "SIREN du client manquant — indique-le (9 chiffres) "
            "ex. « facture pour ACME SIREN 123456789 »"
        )
    elif not client_siren_ok:
        w.append(f"SIREN client invalide (clé de contrôle) : {client_siren}")
    if not _address_complete(client_address):
        w.append(
            "Adresse postale du client manquante "
            "(ex. « adresse client : 10 rue X, 75015 Paris »)"
        )
    if not _description_detailed(description):
        w.append(
            "Désignation de prestation trop vague — précise l'objet "
            "(ex. « prestation : dev React + API, sprint mars »)"
        )
    return w


def _blocking_gaps(warnings: list[str]) -> list[str]:
    keys = (
        "SIREN/SIRET émetteur",
        "SIREN émetteur invalide",
        "SIREN du client",
        "SIREN client invalide",
        "Adresse postale émetteur",
        "Adresse postale du client",
        "Désignation de prestation",
    )
    return [w for w in warnings if any(k in w for k in keys)]


def _siren_from_text(text: str | None) -> str | None:
    if not text:
        return None
    siret = _SIRET_RE.search(text)
    if siret:
        return siret.group(1)[:9]
    m = _SIREN_RE.search(text)
    return m.group(1) if m else None


def _lookup_client_siren(user_id: str, client_name: str) -> str | None:
    """Cherche un SIREN lié au client dans les faits mémoire."""
    name = (client_name or "").strip()
    if not name or name.lower() in {"client", "le client"}:
        return None
    try:
        from db import get_connection

        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT content FROM facts
                WHERE user_id = %s
                  AND content ILIKE %s
                  AND content ~ '[0-9]{9}'
                ORDER BY created_at DESC NULLS LAST
                LIMIT 20
                """,
                (user_id, f"%{name}%"),
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            content = (
                str(row["content"] or "")
                if hasattr(row, "keys")
                else str(row[0] if row else "")
            )
            hit = _siren_from_text(content)
            issuer = (_issuer_defaults().get("siren") or "").strip()
            if hit and hit != issuer and _siren_luhn_ok(hit):
                return hit
    except Exception:
        return None
    return None


def _lookup_client_address(user_id: str, client_name: str) -> str | None:
    name = (client_name or "").strip()
    if not name or name.lower() in {"client", "le client"}:
        return None
    try:
        from db import get_connection

        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT content FROM facts
                WHERE user_id = %s
                  AND content ILIKE %s
                  AND content ~ '[0-9]{5}'
                ORDER BY created_at DESC NULLS LAST
                LIMIT 20
                """,
                (user_id, f"%{name}%"),
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            content = (
                str(row["content"] or "")
                if hasattr(row, "keys")
                else str(row[0] if row else "")
            )
            m = re.search(
                r"(?i)adresse(?:\s+(?:postale|client|si[eè]ge))?\s*[:=]\s*(.+)",
                content,
            )
            cand = (m.group(1).strip() if m else content.strip())
            if _address_complete(cand):
                return cand.split("\n")[0].strip()[:200]
    except Exception:
        return None
    return None


def _archive_write(path: Path, pdf_bytes: bytes) -> dict[str, str]:
    """Écrit un PDF final une seule fois + empreinte SHA-256 (inaltérable)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"facture déjà archivée : {path.name}")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(pdf_bytes)
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    meta = {
        "sha256": digest,
        "bytes": str(len(pdf_bytes)),
        "archived_at": date.today().isoformat(),
        "status": "original_archive",
    }
    meta_path = path.with_suffix(path.suffix + ".sha256.json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    try:
        path.chmod(0o444)
        meta_path.chmod(0o444)
    except OSError:
        pass
    return meta


def _draft_write(path: Path, pdf_bytes: bytes) -> dict[str, str]:
    """Écrit / écrase un PDF brouillon (modifiable, pas d'immutabilité)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for p in (path, path.with_suffix(path.suffix + ".sha256.json")):
        if p.exists():
            try:
                p.chmod(0o644)
            except OSError:
                pass
            p.unlink(missing_ok=True)
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    path.write_bytes(pdf_bytes)
    meta = {
        "sha256": digest,
        "bytes": str(len(pdf_bytes)),
        "archived_at": date.today().isoformat(),
        "status": "draft",
    }
    meta_path = path.with_suffix(path.suffix + ".sha256.json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def generate_invoice_pdf(
    user_id: str = DEFAULT_USER_ID,
    *,
    client_name: str | None = None,
    client_address: str | None = None,
    client_siren: str | None = None,
    client_tva: str | None = None,
    lines: Any = None,
    days: float | None = None,
    description: str | None = None,
    prestation: str | None = None,
    invoice_number: str | None = None,
    issue_date: str | None = None,
    service_date: str | None = None,
    due_days: int = 30,
    tva_rate: float | None = None,
    notes: str | None = None,
    force: bool = False,
    draft: bool = True,
    tjm: float | None = None,
    unit_price_ht: float | None = None,
    amount_ht: float | None = None,
    document_kind: str | None = None,
    credit_of: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Crée une facture PDF.

    Par défaut : brouillon ``BR-…`` (écrasable). L'émission ``FAC-…`` immuable
    passe par ``draft=False`` (finalisation) ou un avoir. Jamais de suppression d'émis.
    """
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    issuer = _issuer_defaults()
    client = (client_name or "Client").strip() or "Client"
    c_addr = (client_address or "").strip()
    c_siren = (client_siren or "").strip()
    c_tva = (client_tva or "").strip()
    desc_in = (description or "").strip()
    prestation_in = (prestation or _extra.get("prestation_id") or "").strip() or None

    def _as_price(*vals: Any) -> float | None:
        for v in vals:
            if v is None or v == "":
                continue
            try:
                n = float(str(v).replace(",", ".").replace("€", "").strip())
            except Exception:
                continue
            if n > 0:
                return n
        return None

    price_override = _as_price(
        unit_price_ht,
        tjm,
        _extra.get("unit_price_ht"),
        _extra.get("tjm"),
        _extra.get("prix"),
    )
    forfait_ht = _as_price(amount_ht, _extra.get("amount_ht"), _extra.get("total_ht"))

    blob = " ".join(
        str(x)
        for x in (
            client_siren,
            client_address,
            description,
            prestation_in,
            _extra.get("content"),
            _extra.get("query"),
            _extra.get("text"),
            notes,
            client,
        )
        if x
    )
    if not c_siren:
        c_siren = (_siren_from_text(blob) or "").strip()
    if not c_siren:
        c_siren = (_lookup_client_siren(uid, client) or "").strip()

    # Enrichissement SIRENE (émetteur + client)
    if issuer.get("siren") and (
        not _address_complete(issuer.get("address")) or not issuer.get("siret")
    ):
        ent_i = _lookup_entreprise(issuer["siren"])
        if ent_i:
            if not _address_complete(issuer.get("address")) and ent_i.get("address"):
                issuer["address"] = ent_i["address"]
            if not issuer.get("siret") and ent_i.get("siret"):
                issuer["siret"] = ent_i["siret"]

    if c_siren:
        ent_c = _lookup_entreprise(c_siren)
        if ent_c:
            if not c_addr and ent_c.get("address"):
                c_addr = ent_c["address"]
            if client.lower() in {"client", "le client"} and ent_c.get("name"):
                client = ent_c["name"]
            if not c_tva:
                # Assujetti probable → TVA intracom calculée (affichage)
                c_tva = _tva_intracom_fr(c_siren) or ""

    if not c_addr:
        c_addr = (_lookup_client_address(uid, client) or "").strip()

    # Adresse client dans le message
    if not c_addr:
        am = re.search(
            r"(?i)adresse(?:\s+client)?\s*[:=]\s*(.+?)(?:\s+siren\b|\s+siret\b|$)",
            blob,
        )
        if am and _address_complete(am.group(1)):
            c_addr = am.group(1).strip(" .,;")

    kind = (document_kind or _extra.get("document_kind") or "").strip().lower()
    if credit_of or kind == "avoir":
        kind = "avoir"
    is_avoir = kind == "avoir"

    # Nouvelle facture = toujours brouillon, sauf finalisation explicite (draft=False)
    # ou avoir (document émis).
    if "draft" in _extra:
        draft_flag = bool(_extra.get("draft"))
    else:
        draft_flag = bool(draft)
    if is_avoir:
        draft_flag = False
    # force = by-pass checklist uniquement — jamais d'émission FAC directe
    force_flag = bool(force) or bool(
        re.search(
            r"(?i)\b(?:force|r[eé]g[eé]n[eè]r\w*|refaire|recommenc\w*)\b",
            blob,
        )
    )
    if draft_flag:
        # Sur brouillon, « force » ne sert qu'à ignorer la checklist (déjà non bloquante)
        force_flag = False

    franchise = _is_franchise(issuer.get("tva") or "")
    issuer_ok = _siren_luhn_ok(issuer.get("siren") or "") if issuer.get("siren") else False
    client_ok = _siren_luhn_ok(c_siren) if c_siren else False

    default_rate = 0.0 if franchise else 20.0
    rate = float(tva_rate if tva_rate is not None else default_rate)
    parsed = _parse_lines(lines, default_tva=rate)
    chosen_prestation: dict[str, Any] | None = None
    unit_tjm = _DEFAULT_TJM
    if not parsed:
        from tools.prestations import resolve_prestation_for_invoice

        resolved = resolve_prestation_for_invoice(
            uid,
            prestation=prestation_in,
            description=desc_in or None,
            blob=blob,
        )
        if resolved.get("needs_choice"):
            return {
                "ok": False,
                "needs_choice": True,
                "blocked": True,
                "error": resolved.get("error")
                or "Plusieurs prestations — choisis-en une.",
                "prestations": resolved.get("prestations") or [],
                "hint": resolved.get("hint")
                or "Dis la prestation dans le chat (ex. prestation: développement React).",
                "count": resolved.get("count") or 0,
            }
        qty = float(days if days is not None else 1.0)
        nature = str(resolved.get("description") or desc_in or _DEFAULT_SERVICE).strip()
        chosen_prestation = resolved.get("prestation")
        try:
            unit_tjm = float(resolved.get("tjm") or _DEFAULT_TJM)
        except Exception:
            unit_tjm = _DEFAULT_TJM
        # Prix chat / tool prioritaire sur catalogue / .env
        if not price_override and blob:
            m_pu = re.search(
                r"(?:(?:\btjm\b|\bà)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*(?:€|eur)?"
                r"|(\d+(?:[.,]\d+)?)\s*(?:€|eur)\s*(?:ht\s*)?/\s*(?:jours?|jh|j\b))",
                blob,
                re.I,
            )
            if m_pu:
                price_override = _as_price(m_pu.group(1) or m_pu.group(2))
            if not forfait_ht:
                m_fo = re.search(
                    r"(?i)\b(?:forfait|total|montant)\s*[:=]?\s*"
                    r"(\d+(?:[.,]\d+)?)\s*(?:€|eur)?",
                    blob,
                )
                if m_fo:
                    forfait_ht = _as_price(m_fo.group(1))
        if price_override:
            unit_tjm = float(price_override)
        if forfait_ht and (days is None or qty == 1.0):
            # Forfait = 1 ligne au montant HT donné
            qty = 1.0
            unit_tjm = float(forfait_ht)
            desc = f"{nature} — forfait {_euro(unit_tjm)} HT"
        elif days is not None and not re.search(r"(?i)\bjour", nature):
            desc = (
                f"{nature} — {qty:g} jour(s)-homme à {_euro(unit_tjm)} HT / jour"
            )
        elif not desc_in and chosen_prestation:
            desc = (
                f"{nature} — {qty:g} jour(s)-homme à {_euro(unit_tjm)} HT / jour"
            )
        else:
            desc = nature
            if days is not None and not re.search(r"(?i)\bjour", desc):
                desc = f"{desc} — {qty:g} jour(s)-homme à {_euro(unit_tjm)} HT / jour"
            elif price_override and not re.search(r"(?i)\d[\d\s.,]*\s*€", desc):
                desc = f"{desc} — {_euro(unit_tjm)} HT / jour"
        parsed = [
            {
                "description": desc,
                "quantity": qty,
                "unit_price_ht": unit_tjm,
                "tva_rate": rate,
            }
        ]
    elif prestation_in or desc_in:
        # Lignes fournies : on mémorise quand même le choix si match catalogue
        try:
            from tools.prestations import resolve_prestation_for_invoice

            resolved = resolve_prestation_for_invoice(
                uid,
                prestation=prestation_in,
                description=desc_in or None,
                blob=blob,
            )
            if resolved.get("ok") and resolved.get("prestation"):
                chosen_prestation = resolved.get("prestation")
        except Exception:
            pass

    line_desc = " | ".join(str(ln["description"]) for ln in parsed)

    # Snapshot + checklist graphe (pairs mentionne) ; legacy si graphe vide
    from world.invoice_graph_check import InvoiceSnapshot, evaluate_invoice_mentions

    try:
        _issued_preview = (
            date.fromisoformat(issue_date) if issue_date else date.today()
        )
    except Exception:
        _issued_preview = date.today()
    try:
        _service_preview = (
            date.fromisoformat(service_date) if service_date else _issued_preview
        )
    except Exception:
        _service_preview = _issued_preview
    _due_preview = _issued_preview + timedelta(
        days=max(0, int(due_days if due_days is not None else 30))
    )
    _qty = sum(float(ln.get("quantity") or 0) for ln in parsed) or None
    _pu = float(parsed[0]["unit_price_ht"]) if parsed else None
    _ht = sum(
        float(ln.get("quantity") or 0) * float(ln.get("unit_price_ht") or 0)
        for ln in parsed
    )
    _tva_amt = sum(
        float(ln.get("quantity") or 0)
        * float(ln.get("unit_price_ht") or 0)
        * (float(ln.get("tva_rate") or 0) / 100.0)
        for ln in parsed
    )
    snap = InvoiceSnapshot(
        issuer_name=issuer.get("name") or "",
        issuer_siren=issuer.get("siren") or "",
        issuer_siret=issuer.get("siret") or "",
        issuer_address=issuer.get("address") or "",
        issuer_forme=issuer.get("forme") or "",
        issuer_tva=issuer.get("tva") or "",
        issuer_siren_ok=issuer_ok if issuer.get("siren") else False,
        client_name=client or "",
        client_siren=c_siren or "",
        client_address=c_addr or "",
        client_tva=c_tva or "",
        client_siren_ok=client_ok if c_siren else False,
        description=line_desc,
        quantity=_qty,
        unit_price_ht=_pu,
        total_ht=_ht if parsed else None,
        total_tva=_tva_amt if parsed else None,
        total_ttc=(_ht + _tva_amt) if parsed else None,
        tva_rate=rate if not franchise else 0.0,
        issue_date=_issued_preview.isoformat(),
        service_date=_service_preview.isoformat(),
        due_date=_due_preview.isoformat(),
        invoice_number=(invoice_number or "").strip(),
        franchise=franchise,
        has_penalties=True,  # PDF FR inclut toujours les mentions légales
        has_indemnite_40=True,
        has_escompte=True,
        lines=list(parsed),
    )
    graph_check = evaluate_invoice_mentions(uid, snap)
    warnings = list(graph_check.get("warnings") or [])
    gaps = list(graph_check.get("blocking") or [])
    # Brouillon : on émet quand même (warnings conservés). Force : by-pass.
    if gaps and not force_flag and not draft_flag:
        hint_parts = []
        if graph_check.get("hint"):
            hint_parts.append(str(graph_check["hint"]))
        if any("Adresse postale émetteur" in g for g in gaps):
            hint_parts.append("renseigne INVOICE_ISSUER_ADDRESS dans .env")
        if any("Adresse postale du client" in g for g in gaps):
            hint_parts.append("ajoute l'adresse client ou un SIREN reconnu SIRENE")
        if any("Désignation" in g for g in gaps):
            hint_parts.append("détaille la prestation (prestation: …)")
        if any("SIREN" in g for g in gaps):
            hint_parts.append("vérifie les SIREN (9 chiffres, clé valide)")
        detail = " ; ".join(gaps[:3])
        return {
            "ok": False,
            "blocked": True,
            "error": (
                "Checklist facture incomplète — "
                + (detail or "mentions obligatoires manquantes.")
            ),
            "warnings": warnings,
            "blocking": gaps,
            "graph_checklist": {
                "source": graph_check.get("source"),
                "required_count": graph_check.get("required_count"),
                "missing": graph_check.get("missing"),
                "unmapped": graph_check.get("unmapped"),
            },
            "hint": " ; ".join(hint_parts)
            or "Complète les mentions ou dis « brouillon » (provisoire).",
            "issuer_siren": issuer.get("siren") or None,
        }

    if franchise and tva_rate is None:
        for ln in parsed:
            ln["tva_rate"] = 0.0

    try:
        issued = date.fromisoformat(issue_date) if issue_date else date.today()
    except Exception:
        issued = date.today()
    try:
        serviced = date.fromisoformat(service_date) if service_date else issued
    except Exception:
        serviced = issued
    due = issued + timedelta(days=max(0, int(due_days if due_days is not None else 30)))

    # N° déjà référencé → bloquer (sauf force → nouveau n°, ou brouillon réécriture)
    if invoice_number and str(invoice_number).strip() and not force_flag and not draft_flag:
        try:
            from memory.invoices import number_exists

            if number_exists(uid, str(invoice_number).strip()):
                return {
                    "ok": False,
                    "blocked": True,
                    "error": (
                        f"N° {str(invoice_number).strip()} déjà enregistré "
                        "dans le registre (immuable)."
                    ),
                    "invoice_number": str(invoice_number).strip(),
                    "hint": (
                        "Consulte-le, ou annule via un avoir "
                        "(« avoir pour FAC-… »). Pas de suppression."
                    ),
                }
        except Exception:
            pass

    if draft_flag:
        if invoice_number and str(invoice_number).strip().upper().startswith("BR-"):
            number = str(invoice_number).strip()
        else:
            try:
                from memory.invoices import allocate_draft_number

                number = allocate_draft_number(uid, when=issued)
            except Exception:
                number = f"BR-{issued.strftime('%Y%m')}-{uuid4().hex[:4].upper()}"
    elif is_avoir:
        if invoice_number and str(invoice_number).strip().upper().startswith("AVOIR-"):
            number = str(invoice_number).strip()
        else:
            try:
                from memory.invoices import allocate_avoir_number

                number = allocate_avoir_number(uid, when=issued)
            except Exception:
                number = f"AVOIR-{issued.strftime('%Y%m')}-{uuid4().hex[:4].upper()}"
    else:
        number = _invoice_number(
            uid,
            None if force_flag and invoice_number else invoice_number,
            when=issued,
        )
        # force + n° déjà pris → allouer un nouveau FAC (jamais écraser)
        if force_flag and invoice_number:
            try:
                from memory.invoices import number_exists

                if number_exists(uid, str(invoice_number).strip()):
                    number = _invoice_number(uid, None, when=issued)
            except Exception:
                pass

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

    sub = "drafts" if draft_flag else "archive"
    out_dir = INVOICE_ROOT / uid / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_num = re.sub(r"[^A-Za-z0-9._\-]+", "_", number)[:80]
    path = out_dir / f"{safe_num}.pdf"
    rel = f"invoices/{uid}/{sub}/{path.name}"
    media_uri = f"/media/{rel}"

    if not draft_flag and path.exists() and not force_flag:
        return {
            "ok": False,
            "blocked": True,
            "error": f"Facture {number} déjà archivée (inaltérable).",
            "media_uri": media_uri,
            "path": str(path),
            "hint": "Pas de suppression : consulte l'archive ou émets un avoir.",
        }
    if not draft_flag and path.exists() and force_flag:
        # Jamais écraser un original : nouveau n° séquentiel
        if is_avoir:
            try:
                from memory.invoices import allocate_avoir_number

                number = allocate_avoir_number(uid, when=issued)
            except Exception:
                number = _invoice_number(uid, None, when=issued)
        else:
            number = _invoice_number(uid, None, when=issued)
        safe_num = re.sub(r"[^A-Za-z0-9._\-]+", "_", number)[:80]
        path = out_dir / f"{safe_num}.pdf"
        rel = f"invoices/{uid}/{sub}/{path.name}"
        media_uri = f"/media/{rel}"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "InvTitle", parent=styles["Heading1"], fontSize=18, spaceAfter=4
    )
    h_style = ParagraphStyle(
        "InvH",
        parent=styles["Heading2"],
        fontSize=11,
        spaceBefore=10,
        spaceAfter=4,
    )
    body = ParagraphStyle("InvBody", parent=styles["Normal"], fontSize=9, leading=12)
    small = ParagraphStyle(
        "InvSmall",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#444444"),
    )

    # Build en mémoire puis archive atomique
    import io

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story: list[Any] = []
    if draft_flag:
        doc_title = "BROUILLON — FACTURE"
    elif is_avoir:
        doc_title = "AVOIR"
    else:
        doc_title = "FACTURE"
    story.append(Paragraph(doc_title, title_style))
    story.append(Paragraph(f"N° <b>{number}</b>", body))
    if credit_of:
        story.append(
            Paragraph(
                f"Avoir relatif à la facture <b>{str(credit_of).strip()}</b>",
                body,
            )
        )
    story.append(
        Paragraph(
            f"Date d'émission : {issued.isoformat()}<br/>"
            f"Date de prestation : {serviced.isoformat()}<br/>"
            f"Échéance de paiement : {due.isoformat()} "
            f"({int(due_days if due_days is not None else 30)} jours)<br/>"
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
        issuer_txt += f"N° TVA intracommunautaire : {issuer['tva']}<br/>"
    else:
        computed = _tva_intracom_fr(issuer.get("siren") or "")
        if computed:
            issuer_txt += f"N° TVA intracommunautaire : {computed}<br/>"
    if issuer.get("email"):
        issuer_txt += f"{issuer['email']}<br/>"

    client_txt = f"<b>Client</b><br/>{client}<br/>"
    if c_addr:
        client_txt += f"{c_addr}<br/>"
    if c_siren:
        client_txt += f"SIREN : {c_siren}<br/>"
    if c_tva:
        client_txt += f"N° TVA intracommunautaire : {c_tva}<br/>"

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
    story.append(Paragraph("Désignation des prestations", h_style))

    table_data = [["Désignation", "Qté", "PU HT", "TVA %", "Total HT"]]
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
    story.append(Paragraph(_penalty_clause_html(), small))
    if notes:
        story.append(Paragraph("Notes", h_style))
        story.append(Paragraph(str(notes), small))
    if warnings and (force_flag or draft_flag):
        story.append(
            Paragraph(
                "Mentions à vérifier (brouillon)"
                if draft_flag
                else "Mentions à vérifier (émission forcée)",
                h_style,
            )
        )
        story.append(
            Paragraph("<br/>".join(f"• {w}" for w in warnings), small)
        )

    doc.build(story)
    pdf_bytes = buf.getvalue()
    try:
        meta = _draft_write(path, pdf_bytes) if draft_flag else _archive_write(path, pdf_bytes)
    except FileExistsError as exc:
        return {
            "ok": False,
            "blocked": True,
            "error": str(exc),
            "media_uri": media_uri,
            "path": str(path),
            "hint": "Pas de suppression d'une facture émise — utilise un avoir.",
        }

    status_val = "draft" if draft_flag else "archived"
    doc_label = (
        "Brouillon"
        if draft_flag
        else ("Avoir" if is_avoir else "Facture")
    )

    document_id: str | None = None
    try:
        from memory.documents import save_document

        saved = save_document(
            uid,
            path.name,
            pdf_bytes,
            mime_type="application/pdf",
            title=f"{doc_label} {number} — {client}",
        )
        if saved.get("ok") and isinstance(saved.get("data"), dict):
            document_id = str(saved["data"].get("id") or "") or None
    except Exception:
        document_id = None

    invoice_id: str | None = None
    try:
        from memory.invoices import register_invoice

        meta_extra: dict[str, Any] = {
            "categorie_operation": "prestation_services",
            "warnings": warnings,
            "document_kind": "avoir" if is_avoir else ("draft" if draft_flag else "invoice"),
        }
        if credit_of:
            meta_extra["credit_of"] = str(credit_of).strip()
        if chosen_prestation:
            meta_extra["prestation_id"] = chosen_prestation.get("id")
            meta_extra["prestation_label"] = chosen_prestation.get("label")

        reg = register_invoice(
            uid,
            {
                "invoice_number": number,
                "client_name": client,
                "client_siren": c_siren or None,
                "client_tva": c_tva or None,
                "client_address": c_addr or None,
                "issuer_name": issuer.get("name"),
                "issuer_siren": issuer.get("siren") or None,
                "issuer_siret": issuer.get("siret") or None,
                "issuer_address": issuer.get("address") or None,
                "issue_date": issued.isoformat(),
                "service_date": serviced.isoformat(),
                "due_date": due.isoformat(),
                "total_ht": round(total_ht, 2),
                "total_tva": round(total_tva, 2),
                "total_ttc": round(total_ttc, 2),
                "description": line_desc,
                "lines": [
                    {
                        "description": ln["description"],
                        "quantity": ln["quantity"],
                        "unit_price_ht": ln["unit_price_ht"],
                        "tva_rate": ln["tva_rate"],
                        "ht": round(ln["ht"], 2),
                    }
                    for ln in rows_calc
                ],
                "media_uri": media_uri,
                "document_id": document_id,
                "sha256": meta.get("sha256"),
                "status": status_val,
                "franchise_293b": franchise,
                "meta": meta_extra,
            },
        )
        if reg.get("ok"):
            invoice_id = reg.get("invoice_id")
    except Exception:
        invoice_id = None

    try:
        from memory.create_memory import create_memory

        verb = (
            "brouillon enregistré"
            if draft_flag
            else ("avoir archivé" if is_avoir else "archivée")
        )
        create_memory(
            f"{doc_label} {number} {verb} pour {client} — {_euro(total_ttc)} TTC "
            f"(media:{media_uri} sha256:{meta.get('sha256', '')[:16]}…"
            + (f" id:{invoice_id}" if invoice_id else "")
            + (f" doc:{document_id}" if document_id else "")
            + ")",
            tags=[
                "facture",
                "invoice",
                "draft" if draft_flag else "archive",
                f"media:{media_uri}",
                f"ref:{number}",
                number,
            ],
            user_id=uid,
            source="invoice:generate",
            confiance=0.95,
        )
    except Exception:
        pass

    return {
        "ok": True,
        "invoice_number": number,
        "invoice_id": invoice_id,
        "prestation": chosen_prestation,
        "path": str(path),
        "media_uri": media_uri,
        "document_id": document_id,
        "sha256": meta.get("sha256"),
        "archived": not draft_flag,
        "immutable": not draft_flag,
        "draft": draft_flag,
        "credit_of": str(credit_of).strip() if credit_of else None,
        "registered": bool(invoice_id),
        "client": client,
        "client_address": c_addr,
        "client_siren": c_siren,
        "client_tva": c_tva or None,
        "issuer_address": issuer.get("address"),
        "issuer_siren": issuer.get("siren"),
        "issuer_siret": issuer.get("siret") or None,
        "total_ht": round(total_ht, 2),
        "total_tva": round(total_tva, 2),
        "total_ttc": round(total_ttc, 2),
        "franchise_293b": franchise,
        "tjm": _DEFAULT_TJM,
        "warnings": warnings,
        "graph_checklist": {
            "source": graph_check.get("source"),
            "required_count": graph_check.get("required_count"),
            "missing": graph_check.get("missing"),
            "unmapped": graph_check.get("unmapped"),
            "hint": graph_check.get("hint"),
        },
        "issue_date": issued.isoformat(),
        "due_date": due.isoformat(),
        "categorie_operation": "prestation_services",
        "format": "pdf",
        "status": status_val,
        "document_kind": "avoir" if is_avoir else ("draft" if draft_flag else "invoice"),
    }
