"""Checklist facture pilotée par le graphe (pairs mentionne).

Source de vérité : (facture_type_prestation, mention) ∈ mentionne
(seed : scripts/seed_facture_graph.py). Les prédicats Python ne font que
vérifier la présence des champs sur un snapshot déjà extrait.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from core.identity import DEFAULT_USER_ID

DEFAULT_INVOICE_TYPE = "facture_type_prestation"

# Mentions dont l'absence bloque l'émission FAC (aligné _blocking_gaps legacy)
BLOCKING_MENTIONS = frozenset(
    {
        "siren_vendeur",
        "adresse_vendeur",
        "siren_acheteur",
        "adresse_acheteur",
        "designation_produit_ou_prestation",
        "identite_vendeur",
        "identite_acheteur",
    }
)


@dataclass
class InvoiceSnapshot:
    """Champs déjà résolus par generate_invoice — pas de re-parse."""

    issuer_name: str = ""
    issuer_siren: str = ""
    issuer_siret: str = ""
    issuer_address: str = ""
    issuer_forme: str = ""
    issuer_tva: str = ""
    issuer_siren_ok: bool = False
    client_name: str = ""
    client_siren: str = ""
    client_address: str = ""
    client_tva: str = ""
    client_siren_ok: bool = False
    description: str = ""
    quantity: float | None = None
    unit_price_ht: float | None = None
    total_ht: float | None = None
    total_tva: float | None = None
    total_ttc: float | None = None
    tva_rate: float | None = None
    issue_date: str = ""
    service_date: str = ""
    due_date: str = ""
    invoice_number: str = ""
    franchise: bool = False
    has_penalties: bool = False
    has_indemnite_40: bool = False
    has_escompte: bool = False
    order_ref: str = ""
    lines: list[dict] = field(default_factory=list)


Predicate = Callable[[InvoiceSnapshot], bool]


def _nonempty(s: str | None, *, min_len: int = 1) -> bool:
    return len((s or "").strip()) >= min_len


def _address_ok(addr: str | None) -> bool:
    a = (addr or "").strip()
    if len(a) < 12:
        return False
    if not re.search(r"\b\d{5}\b", a):
        return False
    sans_cp = re.sub(r"\b\d{5}\b", "", a)
    if re.search(r"\d", sans_cp):
        return True
    return bool(
        re.search(
            r"(?i)\b(?:rue|av(?:enue)?|bd|boulevard|impasse|chemin|place|all[eé]e|route)\b",
            a,
        )
    )


def _description_ok(desc: str | None) -> bool:
    d = (desc or "").strip()
    if not d:
        return False
    if re.fullmatch(
        r"(?i)prestation(?:\s+de\s+services?)?\s*[—\-–:]\s*\d+[^\w].*\bjour.*",
        d,
    ):
        return False
    if re.fullmatch(r"(?i)prestation(?:\s+de\s+services?)?", d):
        return False
    # Soft : trop court hors cas « contrat SDR » géré côté generate ; ici ≥ 8
    return len(d) >= 8


def _positive(n: float | None) -> bool:
    try:
        return n is not None and float(n) > 0
    except (TypeError, ValueError):
        return False


def _tva_vendeur_ok(snap: InvoiceSnapshot) -> bool:
    t = (snap.issuer_tva or "").strip()
    if not t:
        return False
    if snap.franchise or "FRANCHISE" in t.upper() or "293" in t:
        return True
    return len(t) >= 4


# Symbole seed → présence sur le snapshot
MENTION_PREDICATES: dict[str, Predicate] = {
    "date_emission": lambda s: _nonempty(s.issue_date),
    "numero_facture": lambda s: _nonempty(s.invoice_number),
    "date_vente_ou_prestation": lambda s: _nonempty(s.service_date),
    "identite_vendeur": lambda s: _nonempty(s.issuer_name, min_len=2),
    "siren_vendeur": lambda s: bool(s.issuer_siren) and bool(s.issuer_siren_ok),
    "adresse_vendeur": lambda s: _address_ok(s.issuer_address),
    "forme_juridique_vendeur": lambda s: _nonempty(s.issuer_forme, min_len=3),
    "identite_acheteur": lambda s: _nonempty(s.client_name, min_len=2)
    and s.client_name.strip().lower() not in {"client", "le client"},
    "siren_acheteur": lambda s: bool(s.client_siren) and bool(s.client_siren_ok),
    "adresse_acheteur": lambda s: _address_ok(s.client_address),
    "adresse_facturation": lambda s: _address_ok(s.client_address),
    "numero_tva_vendeur": _tva_vendeur_ok,
    "numero_tva_acheteur": lambda s: _nonempty(s.client_tva, min_len=4)
    or s.franchise,  # B2B franchise : souvent non bloquant côté acheteur
    "designation_produit_ou_prestation": lambda s: _description_ok(s.description),
    "quantite": lambda s: _positive(s.quantity),
    "prix_unitaire_ht": lambda s: _positive(s.unit_price_ht),
    "taux_tva_ligne": lambda s: s.franchise or s.tva_rate is not None,
    "total_ht": lambda s: _positive(s.total_ht),
    "total_tva": lambda s: s.franchise or s.total_tva is not None,
    "total_ttc": lambda s: _positive(s.total_ttc),
    "date_echeance_paiement": lambda s: _nonempty(s.due_date),
    "penalites_retard": lambda s: bool(s.has_penalties),
    "indemnite_forfaitaire_40e": lambda s: bool(s.has_indemnite_40),
    "conditions_escompte": lambda s: bool(s.has_escompte) or True,  # souvent « néant »
    "numero_bon_commande": lambda s: True,  # optionnel métier
    "reduction_prix": lambda s: True,
    "capital_social_vendeur": lambda s: True,  # EI souvent N/A
    # e-invoicing : mappés plus tard
    "siren_client_e_invoice": lambda s: bool(s.client_siren) and bool(s.client_siren_ok),
    "categorie_operation_e_invoice": lambda s: True,
    "option_tva_debits": lambda s: True,
}


def required_mentions(
    user_id: str = DEFAULT_USER_ID,
    invoice_type: str = DEFAULT_INVOICE_TYPE,
    *,
    graph: dict[str, Any] | None = None,
) -> list[str]:
    """Mentions exigées : pairs (invoice_type, m) ∈ mentionne."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    typ = (invoice_type or DEFAULT_INVOICE_TYPE).strip() or DEFAULT_INVOICE_TYPE
    if graph is None:
        try:
            from core.relations_store import get_graph

            graph = get_graph(uid)
        except Exception:
            return []
    pairs = (graph or {}).get("pairs") or set()
    out: list[str] = []
    for p in pairs:
        if not isinstance(p, (tuple, list)) or len(p) < 3:
            continue
        rel, left, right = p[0], p[1], p[2]
        if rel == "mentionne" and left == typ and right:
            m = str(right).strip()
            if m and m not in out:
                out.append(m)
    return out


def _legacy_from_snapshot(snap: InvoiceSnapshot) -> list[str]:
    """Miroir de _checklist_warnings (fallback graphe vide)."""
    w: list[str] = []
    if not snap.issuer_siren and not snap.issuer_siret:
        w.append("SIREN/SIRET émetteur manquant (INVOICE_ISSUER_SIREN dans .env)")
    elif snap.issuer_siren and not snap.issuer_siren_ok:
        w.append(f"SIREN émetteur invalide (clé de contrôle) : {snap.issuer_siren}")
    if not _address_ok(snap.issuer_address):
        w.append(
            "Adresse postale émetteur incomplète "
            "(INVOICE_ISSUER_ADDRESS : rue, CP, ville)"
        )
    if not (snap.issuer_tva or "").strip():
        w.append("N° TVA émetteur manquant (ou INVOICE_ISSUER_TVA=FRANCHISE_293B)")
    if not (snap.client_siren or "").strip():
        w.append(
            "SIREN du client manquant — indique-le (9 chiffres) "
            "ex. « facture pour ACME SIREN 123456789 »"
        )
    elif not snap.client_siren_ok:
        w.append(f"SIREN client invalide (clé de contrôle) : {snap.client_siren}")
    if not _address_ok(snap.client_address):
        w.append(
            "Adresse postale du client manquante "
            "(ex. « adresse client : 10 rue X, 75015 Paris »)"
        )
    if not _description_ok(snap.description):
        w.append(
            "Désignation de prestation trop vague — précise l'objet "
            "(ex. « prestation : dev React + API, sprint mars »)"
        )
    return w


def _msg_for_mention(mention: str, snap: InvoiceSnapshot) -> str:
    mapping = {
        "siren_vendeur": (
            f"SIREN émetteur invalide (clé de contrôle) : {snap.issuer_siren}"
            if snap.issuer_siren and not snap.issuer_siren_ok
            else "SIREN/SIRET émetteur manquant (INVOICE_ISSUER_SIREN dans .env)"
        ),
        "adresse_vendeur": (
            "Adresse postale émetteur incomplète "
            "(INVOICE_ISSUER_ADDRESS : rue, CP, ville)"
        ),
        "siren_acheteur": (
            f"SIREN client invalide (clé de contrôle) : {snap.client_siren}"
            if snap.client_siren and not snap.client_siren_ok
            else (
                "SIREN du client manquant — indique-le (9 chiffres) "
                "ex. « facture pour ACME SIREN 123456789 »"
            )
        ),
        "adresse_acheteur": (
            "Adresse postale du client manquante "
            "(ex. « adresse client : 10 rue X, 75015 Paris »)"
        ),
        "adresse_facturation": (
            "Adresse postale du client manquante "
            "(ex. « adresse client : 10 rue X, 75015 Paris »)"
        ),
        "designation_produit_ou_prestation": (
            "Désignation de prestation trop vague — précise l'objet "
            "(ex. « prestation : dev React + API, sprint mars »)"
        ),
        "identite_vendeur": "Identité émetteur manquante (INVOICE_ISSUER_NAME)",
        "identite_acheteur": "Identité client manquante ou trop générique",
        "numero_tva_vendeur": (
            "N° TVA émetteur manquant (ou INVOICE_ISSUER_TVA=FRANCHISE_293B)"
        ),
        "forme_juridique_vendeur": "Forme juridique émetteur manquante",
    }
    return mapping.get(mention, f"Mention graphe manquante : {mention}")


def evaluate_invoice_mentions(
    user_id: str = DEFAULT_USER_ID,
    snapshot: InvoiceSnapshot | dict[str, Any] | None = None,
    *,
    invoice_type: str = DEFAULT_INVOICE_TYPE,
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare snapshot aux mentions exigées par le graphe.

    Retour :
      source: "graph" | "legacy"
      required, missing, unmapped, warnings, blocking, ok, hint?
    """
    if isinstance(snapshot, dict):
        snap = InvoiceSnapshot(**{k: v for k, v in snapshot.items() if k in InvoiceSnapshot.__dataclass_fields__})
    elif snapshot is None:
        snap = InvoiceSnapshot()
    else:
        snap = snapshot

    required = required_mentions(user_id, invoice_type, graph=graph)
    if not required:
        warnings = _legacy_from_snapshot(snap)
        blocking = [
            w
            for w in warnings
            if any(
                k in w
                for k in (
                    "SIREN/SIRET émetteur",
                    "SIREN émetteur invalide",
                    "SIREN du client",
                    "SIREN client invalide",
                    "Adresse postale émetteur",
                    "Adresse postale du client",
                    "Désignation de prestation",
                )
            )
        ]
        return {
            "ok": not blocking,
            "source": "legacy",
            "required": [],
            "required_count": 0,
            "missing": [],
            "unmapped": [],
            "warnings": warnings,
            "blocking": blocking,
            "hint": (
                "Graphe facture vide — lance "
                "`python -m scripts.seed_facture_graph` "
                "(checklist legacy utilisée)."
            ),
            "snapshot": asdict(snap),
        }

    missing: list[str] = []
    warnings: list[str] = []
    unmapped: list[str] = []
    for m in required:
        pred = MENTION_PREDICATES.get(m)
        if pred is None:
            unmapped.append(m)
            continue
        try:
            ok = bool(pred(snap))
        except Exception:
            ok = False
        if not ok:
            missing.append(m)
            warnings.append(_msg_for_mention(m, snap))

    blocking = [
        _msg_for_mention(m, snap)
        for m in missing
        if m in BLOCKING_MENTIONS
    ]
    # Dédup messages
    warnings = list(dict.fromkeys(warnings))
    blocking = list(dict.fromkeys(blocking))

    return {
        "ok": not blocking,
        "source": "graph",
        "required": required,
        "required_count": len(required),
        "missing": missing,
        "unmapped": unmapped,
        "warnings": warnings,
        "blocking": blocking,
        "hint": None,
        "snapshot": asdict(snap),
    }
