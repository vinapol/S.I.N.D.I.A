"""Alimentation contrôlée du graphe — schéma métier + candidates HITL.

Écrit uniquement dans ``relation_candidates`` (pending). L'acceptation UI /
auto-accept pousse vers Neo4j. Bruit AST interdit.
"""

from __future__ import annotations

import os
import re
from typing import Any

from core.relations_store import norm_symbol
from db import get_connection

# Kill switch Phase 3 — densifier graphe depuis triage mail
MAIL_GRAPH_FEED = os.getenv("MAIL_GRAPH_FEED", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

# --- Schéma figé (volontairement petit) ------------------------------------

ALLOWED_SETS = frozenset(
    {
        # métier
        "humain",
        "personne",
        "contact",
        "client",
        "prospect",
        "entreprise",
        "partenaire",
        "fournisseur",
        "projet",
        "outil",
        "offre",
        "newsletter",
        "promo",
        "organisation",
        # culture / geo déjà utiles au recall
        "ville",
        "lieu",
        "pay",
        "humain",
        "instrument",
        "compositeur",
    }
)

ALLOWED_PAIR_RELS = frozenset(
    {
        "travaille_pour",
        "concerne",
        "utilise",
        "depend_de",
        "relance",
        "decide",
        "situé_dans",
        "situe_dans",
        "capitale_de",
        "joue_de",
        "partenaire_de",
    }
)

AST_PAIR_RELS = frozenset({"definit_fonction", "definit_methode", "importe"})

_CODE_NOISE_RE = re.compile(
    r"(?i)(basemodel|pydantic|create$|request$|response$|schema$|test_)"
)


def schema_info() -> dict[str, Any]:
    return {
        "ok": True,
        "allowed_sets": sorted(ALLOWED_SETS),
        "allowed_pair_rels": sorted(ALLOWED_PAIR_RELS),
        "blocked_ast_rels": sorted(AST_PAIR_RELS),
    }


def _clean_sym(raw: str) -> str:
    s = norm_symbol(raw or "")
    s = re.sub(r"[^a-z0-9_]+", "_", s).strip("_")
    return s[:64]


def _is_noise_symbol(sym: str, *, min_len: int = 2) -> bool:
    if not sym or len(sym) < min_len:
        return True
    if _CODE_NOISE_RE.search(sym.replace("_", "")):
        return True
    if sym.startswith("test_") or sym.endswith("_test"):
        return True
    return False


def is_ast_noise_candidate(
    kind: str,
    gauche: str,
    rel: str,
    droite: str,
    *,
    min_len: int = 2,
) -> bool:
    """True si bruit structurel (AST / symboles code) — à écarter partout."""
    g, d = _clean_sym(gauche), _clean_sym(droite)
    r = _clean_sym(rel) if rel else ""
    if _is_noise_symbol(g, min_len=min_len) or _is_noise_symbol(d, min_len=min_len):
        return True
    if r in AST_PAIR_RELS:
        return True
    return False


def is_allowed_candidate(
    kind: str,
    gauche: str,
    rel: str,
    droite: str,
) -> bool:
    """Garde-fou feeds métier (mail/code/plan) : schéma + anti-AST.

    Ne pas appliquer aux faits mémoire (Phase 2bis) : subset/instance
    culturels (penguin ⊆ oiseau, veladrien ⊆ …) doivent rester proposables.
    """
    if is_ast_noise_candidate(kind, gauche, rel, droite):
        return False
    kind = (kind or "").strip().casefold()
    g, d = _clean_sym(gauche), _clean_sym(droite)
    r = _clean_sym(rel) if rel else ""
    if kind in {"instance", "subset"}:
        # droite = ensemble cible
        return d in ALLOWED_SETS or g in ALLOWED_SETS
    if kind == "pair":
        return r in ALLOWED_PAIR_RELS
    return False


def insert_candidate(
    user_id: str,
    *,
    kind: str,
    gauche: str,
    droite: str,
    rel: str = "",
    source: str = "graph_feed",
    fact_id: str | None = None,
    support: int = 1,
    auto_hitl: bool = True,
) -> dict[str, Any] | None:
    """Insert pending candidate si autorisée. None si filtrée / erreur."""
    g, d = _clean_sym(gauche), _clean_sym(droite)
    r = _clean_sym(rel) if rel else ""
    kind = (kind or "").strip().casefold()
    if not is_allowed_candidate(kind, g, r, d):
        return None
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO relation_candidates
                (user_id, kind, gauche, rel, droite, fact_id, source, support)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, kind, gauche, rel, droite, statut)
            DO UPDATE SET
                support = GREATEST(
                    relation_candidates.support + 1,
                    EXCLUDED.support
                ),
                fact_id = COALESCE(EXCLUDED.fact_id, relation_candidates.fact_id),
                source = COALESCE(EXCLUDED.source, relation_candidates.source)
            WHERE relation_candidates.statut = 'pending'
            RETURNING id, support
            """,
            (user_id, kind, g, r, d, fact_id, source, max(1, int(support))),
        ).fetchone()
        conn.commit()
        if not row:
            return None
        out = {
            "ok": True,
            "id": str(row["id"]),
            "kind": kind,
            "gauche": g,
            "rel": r,
            "droite": d,
            "source": source,
            "support": int(row.get("support") or support),
        }
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()

    if auto_hitl and out.get("id"):
        try:
            from memory.auto_accept import try_auto_accept_relation

            ar = try_auto_accept_relation(user_id, out["id"])
            if ar.get("accepted"):
                out["auto_accepted"] = True
        except Exception:
            pass
    return out


# Hôtes / locaux trop génériques → pas de candidate graphe
_DOMAIN_DENY = frozenset(
    {
        "gmail",
        "google",
        "googlemail",
        "outlook",
        "hotmail",
        "yahoo",
        "icloud",
        "me",
        "msn",
        "live",
        "aol",
        "mail",
        "email",
        "e",
        "fr",
        "com",
        "net",
        "org",
        "info",
        "msg",
        "new",
        "noreply",
        "no_reply",
        "donotreply",
        "notifications",
        "notification",
        "newsletter",
        "facebookmail",
        "facebook",
        "accounts",
    }
)
_LOCAL_DENY = frozenset(
    {
        "noreply",
        "no_reply",
        "donotreply",
        "mailer",
        "newsletter",
        "news",
        "info",
        "contact",
        "support",
        "hello",
        "team",
        "notifications",
        "notification",
        "mail",
        "email",
        "msg",
        "postmaster",
        "accounts",
    }
)


def _domain_from_addr(addr: str) -> str:
    a = (addr or "").strip()
    if "<" in a and ">" in a:
        a = a.split("<")[-1].split(">")[0].strip()
    if "@" not in a:
        return ""
    host = a.split("@")[-1].split(".")[0]
    sym = _clean_sym(host)
    if not sym or sym in _DOMAIN_DENY or len(sym) < 3:
        return ""
    return sym


def _local_from_addr(addr: str) -> str:
    a = (addr or "").strip()
    if "<" in a and ">" in a:
        # display name
        display = a.split("<")[0].strip().strip('"')
        if display and len(display) > 1:
            sym = _clean_sym(display.replace(" ", "_"))
            if sym and sym not in _LOCAL_DENY and len(sym) >= 3:
                return sym
        a = a.split("<")[-1].split(">")[0].strip()
    if "@" in a:
        sym = _clean_sym(a.split("@")[0].replace(".", "_"))
    else:
        sym = _clean_sym(a)
    if not sym or sym in _LOCAL_DENY or len(sym) < 3:
        return ""
    return sym


def _subject_set_hints(subject: str) -> list[tuple[str, int]]:
    """(ensemble, support) déduits du sujet — jamais le corps du mail."""
    low = (subject or "").casefold()
    out: list[tuple[str, int]] = []
    if re.search(r"(?i)facture|invoice|paiement|payment|re[cç]u", low):
        out.append(("fournisseur", 2))
    if re.search(r"(?i)banque|imp[oô]t|urssaf|assurance|mutuelle", low):
        out.append(("organisation", 2))
    if re.search(r"(?i)devis|contrat|proposition|offre|mission", low):
        out.append(("client", 3))
        out.append(("offre", 1))  # côté pair concerne
    if re.search(r"(?i)livraison|colis|suivi|shipping", low):
        out.append(("fournisseur", 1))
    if re.search(r"(?i)rdv|rendez[- ]vous|meeting|entretien", low):
        out.append(("contact", 2))
    return out


def feed_from_mail_items(
    user_id: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Après triage : candidates HITL selon guess utile/promo (pas de corps mail)."""
    if not MAIL_GRAPH_FEED:
        return {"ok": True, "skipped": True, "created": 0, "candidates": [], "auto_accepted": 0}
    created: list[dict] = []
    auto_n = 0

    def _add(c: dict[str, Any] | None) -> None:
        nonlocal auto_n
        if c and c.get("ok"):
            created.append(c)
            if c.get("auto_accepted"):
                auto_n += 1

    for it in items or []:
        guess = (it.get("guess") or "").casefold()
        addr = it.get("from_addr") or it.get("from") or ""
        domain = _domain_from_addr(addr)
        local = _local_from_addr(addr)
        subject = it.get("subject") or ""
        if guess == "utile":
            # Domaine → client (support 3 : eligible auto-HITL dès 1ère confirmation nette)
            if domain:
                _add(
                    insert_candidate(
                        user_id,
                        kind="instance",
                        gauche=domain,
                        droite="client",
                        source="mail:triage",
                        support=3,
                    )
                )
            if local and local != domain:
                _add(
                    insert_candidate(
                        user_id,
                        kind="instance",
                        gauche=local,
                        droite="contact",
                        source="mail:triage",
                        support=2,
                    )
                )
            if local and domain and local != domain:
                _add(
                    insert_candidate(
                        user_id,
                        kind="pair",
                        gauche=local,
                        rel="travaille_pour",
                        droite=domain,
                        source="mail:triage",
                        support=2,
                    )
                )
            # Indices sujet → ensembles / paires (toujours sans snippet)
            hints = _subject_set_hints(subject)
            for ens, sup in hints:
                if ens == "offre" and domain:
                    _add(
                        insert_candidate(
                            user_id,
                            kind="pair",
                            gauche=domain,
                            rel="concerne",
                            droite="offre",
                            source="mail:triage",
                            support=max(1, sup),
                        )
                    )
                elif ens in ALLOWED_SETS and domain and ens != "client":
                    # client déjà posé ci-dessus
                    _add(
                        insert_candidate(
                            user_id,
                            kind="instance",
                            gauche=domain,
                            droite=ens,
                            source="mail:triage",
                            support=max(1, sup),
                        )
                    )
                elif ens == "contact" and local:
                    _add(
                        insert_candidate(
                            user_id,
                            kind="instance",
                            gauche=local,
                            droite="humain",
                            source="mail:triage",
                            support=max(1, sup),
                        )
                    )
            if re.search(r"(?i)devis|contrat|proposition|offre", subject) and domain:
                _add(
                    insert_candidate(
                        user_id,
                        kind="pair",
                        gauche=domain,
                        rel="concerne",
                        droite="offre",
                        source="mail:triage",
                        support=2,
                    )
                )
        elif guess == "promo":
            if domain:
                _add(
                    insert_candidate(
                        user_id,
                        kind="instance",
                        gauche=domain,
                        droite="newsletter",
                        source="mail:triage",
                        support=2,
                    )
                )
                _add(
                    insert_candidate(
                        user_id,
                        kind="instance",
                        gauche=domain,
                        droite="promo",
                        source="mail:triage",
                        support=1,
                    )
                )
    return {
        "ok": True,
        "created": len(created),
        "auto_accepted": auto_n,
        "candidates": created[:20],
    }


def feed_from_mail_ids(
    user_id: str,
    *,
    promo_ids: list[str] | None = None,
    utile_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Charge les lignes mail_triage puis feed_from_mail_items."""
    ids = list(promo_ids or []) + list(utile_ids or [])
    if not ids:
        return {"ok": True, "created": 0, "candidates": []}
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT gmail_id, from_addr, subject, guess
            FROM mail_triage
            WHERE user_id = %s AND gmail_id = ANY(%s)
            """,
            (user_id, ids),
        ).fetchall()
        items = [dict(r) for r in (rows or [])]
        # force guess selon listes si colonne absente
        promo_set = set(promo_ids or [])
        utile_set = set(utile_ids or [])
        for it in items:
            gid = it.get("gmail_id")
            if gid in utile_set:
                it["guess"] = "utile"
            elif gid in promo_set:
                it["guess"] = "promo"
    except Exception as exc:
        return {"ok": False, "error": str(exc), "created": 0}
    finally:
        conn.close()
    return feed_from_mail_items(user_id, items)


def feed_from_code_apply(
    user_id: str,
    *,
    path: str | None = None,
    project_name: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Après patch appliqué : projet ∈ projet, utilise(outil) selon extension."""
    created: list[dict] = []
    name = _clean_sym(project_name or "") or _clean_sym(str(project_id or "")[:12])
    if name:
        c = insert_candidate(
            user_id,
            kind="instance",
            gauche=name,
            droite="projet",
            source="code:apply",
            support=2,
        )
        if c and c.get("ok"):
            created.append(c)
    ext = ""
    if path and "." in path:
        ext = path.rsplit(".", 1)[-1].casefold()
    tool_map = {
        "py": "python",
        "ts": "typescript",
        "tsx": "typescript",
        "js": "javascript",
        "jsx": "javascript",
    }
    tool = tool_map.get(ext)
    if tool and name:
        c = insert_candidate(
            user_id,
            kind="pair",
            gauche=name,
            rel="utilise",
            droite=tool,
            source="code:apply",
            support=1,
        )
        if c and c.get("ok"):
            created.append(c)
        c2 = insert_candidate(
            user_id,
            kind="instance",
            gauche=tool,
            droite="outil",
            source="code:apply",
            support=1,
        )
        if c2 and c2.get("ok"):
            created.append(c2)
    # fichier concerne projet
    stem = _clean_sym((path or "").rsplit("/", 1)[-1].rsplit(".", 1)[0])
    if stem and name and stem != name:
        c = insert_candidate(
            user_id,
            kind="pair",
            gauche=stem,
            rel="concerne",
            droite=name,
            source="code:apply",
            support=1,
        )
        if c and c.get("ok"):
            created.append(c)
    return {"ok": True, "created": len(created), "candidates": created}


def feed_from_plan(
    user_id: str,
    *,
    goal: str | None = None,
    scenario: str | None = None,
    accept: bool = True,
) -> dict[str, Any]:
    """Après décision de plan : decide(goal_slug, scenario) en pair métier."""
    if not accept:
        return {"ok": True, "created": 0, "candidates": []}
    created: list[dict] = []
    g = _clean_sym((goal or "")[:80].replace(" ", "_"))
    scen = _clean_sym(scenario or "plan") or "plan"
    if not g:
        return {"ok": True, "created": 0, "candidates": []}
    # slug but ∈ organisation|projet selon scénario
    target_set = {
        "mail": "organisation",
        "code": "projet",
        "prospection": "offre",
        "organisation": "organisation",
    }.get(scen, "organisation")
    if target_set in ALLOWED_SETS:
        c = insert_candidate(
            user_id,
            kind="instance",
            gauche=g[:48],
            droite=target_set,
            source="plan:decide",
            support=1,
        )
        if c and c.get("ok"):
            created.append(c)
    c = insert_candidate(
        user_id,
        kind="pair",
        gauche=g[:48],
        rel="decide",
        droite=scen,
        source="plan:decide",
        support=1,
    )
    if c and c.get("ok"):
        created.append(c)
    return {"ok": True, "created": len(created), "candidates": created}
