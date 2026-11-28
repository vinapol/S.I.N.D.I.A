"""Première boucle world-model légère : triage mails pub / utiles.

- Classification heuristique (Gmail categories + en-têtes) — pas de LLM par défaut
- Propose 1 plan HITL (world_plans) avec UNE action réelle
- À l'acceptation : archive les pubs + label SINDIA/Utile
- Cadence basse + refuse si un autre job LLM tient le slot (si USE_LLM=1)
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

from db import get_connection
from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("MAIL_TRIAGE_ACTIVE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "False",
)
QUERY = os.getenv("MAIL_TRIAGE_QUERY", "in:inbox newer_than:7d")
# Scan quotidien léger (≤12) ; entraînement force jusqu'à TRAIN_MAX
MAX_PER_RUN = max(1, min(int(os.getenv("MAIL_TRIAGE_MAX", "5")), 12))
TRAIN_MAX = max(MAX_PER_RUN, min(int(os.getenv("MAIL_TRIAGE_TRAIN_MAX", "500")), 1000))
TRAIN_QUERY = os.getenv("MAIL_TRIAGE_TRAIN_QUERY", "in:inbox")
# Auto-apprend les guesses nettes en mode train (sans toucher Gmail)
TRAIN_AUTO_LEARN = os.getenv("MAIL_TRIAGE_TRAIN_AUTO_LEARN", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
DAILY_MAX = max(1, int(os.getenv("MAIL_TRIAGE_DAILY_MAX", "20")))
INTERVAL_S = max(60, int(os.getenv("MAIL_TRIAGE_INTERVAL_S", "21600")))  # 6 h
USE_LLM = os.getenv("MAIL_TRIAGE_USE_LLM", "0").strip().lower() in (
    "1",
    "true",
    "True",
)
LABEL_PUB = os.getenv("MAIL_TRIAGE_LABEL_PUB", "SINDIA/Pub")
LABEL_UTILE = os.getenv("MAIL_TRIAGE_LABEL_UTILE", "SINDIA/Utile")

_BACKEND = Path(__file__).resolve().parent.parent
_STATE_FILE = _BACKEND / "data" / "mail_triage_state.json"

_PROMO_LABELS = {
    "CATEGORY_PROMOTIONS",
    "CATEGORY_SOCIAL",
    "CATEGORY_UPDATES",
    "CATEGORY_FORUMS",
}
_UTILE_LABELS = {"CATEGORY_PERSONAL", "IMPORTANT", "STARRED"}

_FROM_PROMO = re.compile(
    r"(?i)\b("
    r"no[-_]?reply|noreply|donotreply|do[-_]?not[-_]?reply|"
    r"newsletter|news@|marketing|promo|mailer|notifications?|"
    r"info@|hello@|team@|updates?@|digest|bounces?"
    r")\b"
)
_TEXT_PROMO = re.compile(
    r"(?i)\b("
    r"unsubscribe|d[eé]sinscri|newsletter|promo(tion)?s?|"
    r"soldes?|remise|%\s*off|offre\s+exclusive|free\s+shipping|"
    r"ne\s+manquez|last\s+chance|black\s+friday|cyber\s+monday|"
    r"code\s+promo|parrainage|cashback"
    r")\b"
)
# Utile « dur » : argent / admin — on laisse passer même si bruit compte autour
_TEXT_UTILE_HARD = re.compile(
    r"(?i)\b("
    r"facture|invoice|re[cç]u(?:\s+de\s+paiement)?|paiement|payment|"
    r"pr[eé]l[eè]vement|virement|iban|rib|"
    r"banque|bancaire|cr[eé]dit\s+agricole|soci[eé]t[eé]\s+g[eé]n[eé]rale|"
    r"bnp|boursorama|fortuneo|nickel|imp[oô]t|urssaf|assurance|mutuelle|"
    r"contrat|signature|notaire|"
    r"livraison|suivi\s+colis|"
    r"rdv|rendez[- ]vous|passeport|carte\s+d['’]identit[eé]"
    r")\b"
)
# Ancien filet utile (hors hard) — score plus faible
_TEXT_UTILE_SOFT = re.compile(
    r"(?i)\b("
    r"urgent|otp|code\s+de\s+v[eé]rification|"
    r"mot\s+de\s+passe|password|reset"
    r")\b"
)
# Bruit « compte / abo / confirm email » → pas utile sauf hard (paiement/banque…)
_TEXT_ACCOUNT_NOISE = re.compile(
    r"(?i)\b("
    r"confirm(?:e[rz]?|ation)?\s+(?:votre\s+)?(?:adresse\s+)?e-?mails?|"
    r"v[eé]rifiez\s+(?:votre\s+)?(?:adresse\s+)?e-?mails?|"
    r"validate\s+your\s+e-?mail|verify\s+your\s+e-?mail|"
    r"bienvenue\s+sur|welcome\s+to|"
    r"cr[eé]e[zr]?\s+votre\s+compte|account\s+created|votre\s+compte\s+a\s+bien\s+[eé]t[eé]\s+cr[eé][eé]|"
    r"renouvellement\s+de\s+(?:votre\s+)?abonnement|renew(?:al)?\s+of\s+your\s+subscription|"
    r"n['’]avons\s+pas\s+pu\s+traiter|we\s+couldn['’]?t\s+process|"
    r"abonnement|subscription|essai\s+gratuit|free\s+trial|"
    r"mettre\s+[àa]\s+jour\s+(?:vos\s+)?(?:informations|moyen\s+de\s+paiement)"
    r")\b"
)
# « paiement » lié à un abo streaming ≠ facture/banque
_TEXT_PAYMENT_SUB_NOISE = re.compile(
    r"(?i)("
    r"moyen\s+de\s+paiement|"
    r"paiement\s+d['’]abonnement|"
    r"payment\s+method|"
    r"update\s+your\s+(?:billing|payment)|"
    r"renouvellement.{0,40}paiement|paiement.{0,40}abonnement"
    r")"
)


def ensure_schema(conn: Any | None = None) -> None:
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS mail_triage (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id TEXT NOT NULL,
                gmail_id TEXT NOT NULL,
                thread_id TEXT,
                from_addr TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                snippet TEXT NOT NULL DEFAULT '',
                guess TEXT NOT NULL DEFAULT 'incertain'
                    CHECK (guess IN ('promo', 'utile', 'incertain')),
                score REAL NOT NULL DEFAULT 0,
                reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
                label_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                statut TEXT NOT NULL DEFAULT 'pending'
                    CHECK (statut IN (
                        'pending', 'accepted', 'rejected', 'applied', 'skipped'
                    )),
                plan_id UUID,
                batch_id TEXT,
                meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                decided_at TIMESTAMPTZ,
                UNIQUE (user_id, gmail_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS mail_triage_user_statut_idx
                ON mail_triage (user_id, statut, created_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS mail_triage_batch_idx
                ON mail_triage (user_id, batch_id)
            """
        )
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def _load_state() -> dict[str, Any]:
    if not _STATE_FILE.exists():
        return {"last_run": 0.0, "day": "", "day_count": 0}
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"last_run": 0.0, "day": "", "day_count": 0}


def _save_state(state: dict[str, Any]) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _today() -> str:
    from datetime import date

    return date.today().isoformat()


def load_triage_prior(user_id: str) -> dict[str, Any]:
    """Mémoire de jugement : décisions appliquées + faits descriptifs."""
    prior: dict[str, Any] = {
        "user_id": user_id,
        "promo_domains": set(),
        "utile_domains": set(),
        "promo_themes": set(),
        "utile_themes": set(),
        "fact_blobs": [],
    }
    conn = get_connection()
    try:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT from_addr, subject, guess
            FROM mail_triage
            WHERE user_id = %s AND statut = 'applied'
              AND guess IN ('promo', 'utile')
            ORDER BY COALESCE(decided_at, created_at) DESC
            LIMIT 100
            """,
            (user_id,),
        ).fetchall()
        for r in rows or []:
            dom = _short_from(r.get("from_addr") or "").casefold()
            theme = _theme_from_subject(r.get("subject") or "").casefold()
            if r.get("guess") == "promo":
                if dom and dom != "?":
                    prior["promo_domains"].add(dom)
                if theme:
                    prior["promo_themes"].add(theme)
            elif r.get("guess") == "utile":
                if dom and dom != "?":
                    prior["utile_domains"].add(dom)
                if theme:
                    prior["utile_themes"].add(theme)
        facts = conn.execute(
            """
            SELECT content FROM facts
            WHERE user_id = %s
              AND (
                source IN ('mail:triage', 'mail:sent', 'loop:mail')
                OR tags && ARRAY['triage', 'mail']::text[]
                OR tags && ARRAY['loop', 'mail']::text[]
              )
            ORDER BY created_at DESC
            LIMIT 25
            """,
            (user_id,),
        ).fetchall()
        prior["fact_blobs"] = [
            str(f.get("content") or "").casefold()
            for f in (facts or [])
            if f.get("content")
        ]
    except Exception:
        pass
    finally:
        conn.close()
    # Prior générique loop_learn (même domaine)
    try:
        from world.loop_learn import load_prior

        lp = load_prior(user_id, "mail", limit=10)
        for f in lp.get("facts") or []:
            blob = str(f).casefold()
            if blob and blob not in prior["fact_blobs"]:
                prior["fact_blobs"].append(blob)
    except Exception:
        pass
    # Graphe (chargé à part ; scoré par mail dans classify_row)
    prior.setdefault("graph_ready", True)
    return prior


def classify_row(
    row: dict,
    prior: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Heuristique locale + prior mémoire — score ∈ [-1, 1]."""
    labels = {str(x) for x in (row.get("label_ids") or [])}
    frm = row.get("from") or row.get("from_addr") or ""
    subject = row.get("title") or row.get("subject") or ""
    snippet = row.get("snippet") or ""
    blob = f"{frm}\n{subject}\n{snippet}"
    reasons: list[str] = []
    score = 0.0

    promo_labs = labels & _PROMO_LABELS
    if promo_labs:
        score -= 0.55
        reasons.append("catégorie Gmail " + ",".join(sorted(promo_labs)))
    utile_labs = labels & _UTILE_LABELS
    if utile_labs:
        score += 0.45
        reasons.append("signal utile " + ",".join(sorted(utile_labs)))

    if row.get("list_unsubscribe") or "List-Unsubscribe" in (row.get("headers") or {}):
        score -= 0.35
        reasons.append("List-Unsubscribe")
    prec = (row.get("precedence") or "").lower()
    if prec in {"bulk", "list", "junk"}:
        score -= 0.3
        reasons.append(f"Precedence:{prec}")

    soft_utile = bool(_TEXT_UTILE_SOFT.search(blob))
    account_noise = bool(_TEXT_ACCOUNT_NOISE.search(blob))
    payment_sub_noise = bool(_TEXT_PAYMENT_SUB_NOISE.search(blob))
    hard_utile = bool(_TEXT_UTILE_HARD.search(blob))
    # Facture/banque réelles seulement — pas « moyen de paiement » d'un abo
    if hard_utile and payment_sub_noise and not re.search(
        r"(?i)\b(facture|invoice|banque|bancaire|virement|pr[eé]l[eè]vement|"
        r"imp[oô]t|urssaf|assurance|contrat)\b",
        blob,
    ):
        hard_utile = False
        reasons.append("paiement d'abonnement ignoré (pas facture/banque)")

    # noreply/hello@ OK pour banques/factures — sinon ça écrase le signal argent
    if _FROM_PROMO.search(frm):
        if hard_utile:
            reasons.append("expéditeur auto toléré (paiement/banque)")
        else:
            score -= 0.4
            reasons.append("expéditeur automatisé")
    if _TEXT_PROMO.search(blob) and not hard_utile:
        score -= 0.35
        reasons.append("vocabulaire promo")

    if hard_utile:
        score += 0.55
        reasons.append("vocabulaire utile fort (paiement/banque/admin)")
    elif soft_utile and not account_noise:
        score += 0.35
        reasons.append("vocabulaire utile soft")
    if (account_noise or payment_sub_noise) and not hard_utile:
        # confirm email / abo / welcome → pas « utile » sauf argent/admin
        score -= 0.55
        reasons.append("bruit compte/abonnement/confirm email")

    # --- Apprentissage depuis souvenirs / décisions passées ---
    if prior:
        dom = _short_from(frm).casefold()
        theme = _theme_from_subject(subject).casefold()
        if dom and dom in (prior.get("promo_domains") or set()):
            score -= 0.45
            reasons.append(f"mémoire: domaine déjà pub ({dom})")
        if dom and dom in (prior.get("utile_domains") or set()):
            score += 0.45
            reasons.append(f"mémoire: domaine déjà utile ({dom})")
        if theme and theme in (prior.get("promo_themes") or set()):
            score -= 0.25
            reasons.append(f"mémoire: thème pub « {theme} »")
        if theme and theme in (prior.get("utile_themes") or set()):
            score += 0.25
            reasons.append(f"mémoire: thème utile « {theme} »")
        # Faits descriptifs (sans coller le brut mail)
        hay = " | ".join(prior.get("fact_blobs") or [])
        if hay and dom and dom in hay:
            if "pub" in hay or "archiv" in hay:
                score -= 0.15
                reasons.append("souvenir triage: domaine cité comme pub")
            if "utile" in hay or "marqué" in hay:
                score += 0.1
                reasons.append("souvenir triage: domaine cité comme utile")

    # Mots importants (toujours calculés — stockés en meta au scan)
    keywords: list[str] = []
    try:
        from world.mail_learn import extract_important, score_from_weights

        keywords = extract_important(
            from_addr=frm, subject=subject, snippet=snippet
        )
        uid = (prior or {}).get("user_id") or row.get("user_id") or DEFAULT_USER_ID
        sw = score_from_weights(str(uid), keywords)
        if sw.get("delta"):
            score += float(sw["delta"])
        for rsn in sw.get("reasons") or []:
            if rsn not in reasons:
                reasons.append(rsn)
        force_inc = bool(sw.get("force_incertain"))
    except Exception:
        force_inc = False

    # Prior graphe : entités connues (client/humain vs promo)
    try:
        from world.graph_prior import mail_entity_hints

        uid = (prior or {}).get("user_id") or row.get("user_id") or DEFAULT_USER_ID
        gh = mail_entity_hints(
            str(uid),
            from_addr=frm,
            subject=subject,
            snippet=snippet,
        )
        if gh.get("utile_boost"):
            score += float(gh["utile_boost"])
        if gh.get("promo_boost"):
            score -= float(gh["promo_boost"])
        for rsn in gh.get("reasons") or []:
            if rsn not in reasons:
                reasons.append(rsn)
    except Exception:
        pass

    score = max(-1.0, min(1.0, score))
    if force_inc and abs(score) < 0.35:
        guess = "incertain"
    elif score <= -0.25:
        guess = "promo"
    elif score >= 0.25:
        # Garde-fou : bruit compte/abo sans signal argent/admin → incertain (pas utile)
        if (account_noise or payment_sub_noise) and not hard_utile:
            guess = "incertain"
            reasons.append("garde-fou: utile bloqué sans paiement/banque/admin")
        else:
            guess = "utile"
    else:
        guess = "incertain"
    return {
        "guess": guess,
        "score": round(score, 3),
        "reasons": reasons,
        "keywords": keywords,
    }


def _pending_plan_for_user(user_id: str) -> dict | None:
    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id::text AS id, goal, steps, statut, created_at
            FROM world_plans
            WHERE user_id = %s AND statut = 'pending'
              AND source = 'mail_triage'
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        conn.close()


def list_pending(user_id: str, limit: int = 30) -> dict:
    lim = max(1, min(int(limit or 30), TRAIN_MAX))
    conn = get_connection()
    try:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id::text AS id, gmail_id, thread_id, from_addr, subject,
                   snippet, guess, score, reasons, label_ids, statut,
                   plan_id::text AS plan_id, batch_id, created_at, meta
            FROM mail_triage
            WHERE user_id = %s AND statut = 'pending'
            ORDER BY created_at DESC LIMIT %s
            """,
            (user_id, lim),
        ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            for k in ("reasons", "label_ids"):
                v = r.get(k)
                if isinstance(v, str):
                    try:
                        r[k] = json.loads(v)
                    except Exception:
                        pass
            if r.get("created_at") is not None and hasattr(r["created_at"], "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
            data.append(r)
        return {"ok": True, "data": data, "count": len(data)}
    except Exception as e:
        return {"ok": False, "error": str(e), "data": [], "count": 0}
    finally:
        conn.close()


def set_guess(user_id: str, item_id: str, guess: str) -> dict:
    if guess not in ("promo", "utile", "incertain"):
        return {"ok": False, "error": "guess invalide"}
    conn = get_connection()
    try:
        ensure_schema(conn)
        prev = conn.execute(
            """
            SELECT id::text AS id, guess, meta, from_addr, subject, snippet
            FROM mail_triage
            WHERE user_id = %s AND id = %s AND statut = 'pending'
            """,
            (user_id, item_id),
        ).fetchone()
        if not prev:
            return {"ok": False, "error": "item introuvable ou déjà tranché"}
        old_guess = prev["guess"]
        meta = prev.get("meta") or {}
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        keywords = list(meta.get("keywords") or [])
        if not keywords:
            from world.mail_learn import extract_important

            keywords = extract_important(
                from_addr=prev.get("from_addr") or "",
                subject=prev.get("subject") or "",
                snippet=prev.get("snippet") or "",
            )
        patch = {
            "manual_override": True,
            "guess_before": old_guess,
            "keywords": keywords,
        }
        row = conn.execute(
            """
            UPDATE mail_triage
            SET guess = %s, meta = coalesce(meta, '{}'::jsonb) || %s::jsonb
            WHERE user_id = %s AND id = %s AND statut = 'pending'
            RETURNING id::text AS id, guess, gmail_id, subject, meta
            """,
            (guess, json.dumps(patch, ensure_ascii=False), user_id, item_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "item introuvable ou déjà tranché"}
        # Apprentissage immédiat si correction
        learned = False
        if old_guess != guess and not meta.get("learned"):
            try:
                from world.mail_learn import learn_from_correction, mark_item_learned

                learn_from_correction(user_id, keywords, old_guess, guess)
                mark_item_learned(conn, user_id, item_id)
                learned = True
            except Exception:
                pass
        conn.commit()
        # Resync plan steps with current pending guesses of same batch
        _refresh_pending_plan_steps(user_id)
        out = dict(row)
        out["learned"] = learned
        return {"ok": True, "data": out}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def _refresh_pending_plan_steps(user_id: str) -> None:
    """Met à jour l'unique plan mail_triage pending selon les guesses actuelles."""
    conn = get_connection()
    try:
        plan = conn.execute(
            """
            SELECT id FROM world_plans
            WHERE user_id = %s AND statut = 'pending' AND source = 'mail_triage'
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if not plan:
            return
        items = conn.execute(
            """
            SELECT gmail_id, guess, subject, from_addr
            FROM mail_triage
            WHERE user_id = %s AND statut = 'pending'
              AND plan_id = %s
            """,
            (user_id, plan["id"]),
        ).fetchall()
        promo_ids = [r["gmail_id"] for r in items if r["guess"] == "promo"]
        utile_ids = [r["gmail_id"] for r in items if r["guess"] == "utile"]
        steps = [
            {
                "kind": "mail_triage_apply",
                "label": (
                    f"Archiver {len(promo_ids)} pub(s) "
                    f"+ marquer {len(utile_ids)} utile(s)"
                ),
                "action": {
                    "type": "mail_triage_apply",
                    "promo_ids": promo_ids,
                    "utile_ids": utile_ids,
                    "plan_id": str(plan["id"]),
                },
            }
        ]
        conn.execute(
            """
            UPDATE world_plans
            SET steps = %s::jsonb,
                goal = %s
            WHERE id = %s
            """,
            (
                json.dumps(steps, ensure_ascii=False),
                (
                    f"Trier la boîte : archiver {len(promo_ids)} pub(s), "
                    f"garder {len(utile_ids)} utile(s)"
                ),
                plan["id"],
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def run_triage(
    user_id: str = DEFAULT_USER_ID,
    *,
    force: bool = False,
    limit: int | None = None,
    query: str | None = None,
    train: bool = False,
) -> dict:
    """Scan inbox → classifie → crée items + 1 plan HITL (si pubs/utiles).

    ``train=True`` : jusqu'à TRAIN_MAX mails (défaut 200), query TRAIN_QUERY
    (inbox sans fenêtre 7j) — pour apprendre sur l'historique déjà reçu.
    """
    if not ACTIVE and not force:
        return {"ok": False, "error": "MAIL_TRIAGE_ACTIVE=0", "skipped": True}

    state = _load_state()
    now = time.time()
    today = _today()
    if state.get("day") != today:
        state["day"] = today
        state["day_count"] = 0
    if not force and not train:
        if state.get("day_count", 0) >= DAILY_MAX:
            return {
                "ok": True,
                "skipped": True,
                "reason": "daily_max",
                "day_count": state["day_count"],
            }
        last = float(state.get("last_run") or 0)
        if last and (now - last) < INTERVAL_S:
            existing = _pending_plan_for_user(user_id)
            return {
                "ok": True,
                "skipped": True,
                "reason": "interval",
                "retry_in_s": int(INTERVAL_S - (now - last)),
                "pending_plan": existing,
            }

    existing = _pending_plan_for_user(user_id)
    if existing and not force and not train:
        pending = list_pending(user_id)
        return {
            "ok": True,
            "skipped": True,
            "reason": "pending_plan",
            "plan": existing,
            "items": pending.get("data") or [],
            "reply": "Un triage est déjà en attente dans Suivi → Tri mail.",
        }

    if USE_LLM:
        from tools.llm_slot import try_acquire

        with try_acquire("mail_triage") as ok:
            if not ok:
                return {
                    "ok": False,
                    "error": "LLM occupé — réessaie plus tard",
                    "busy": True,
                }
            # Slot tenu seulement pour signaler ; classif reste heuristique ici.
            return _run_triage_body(
                user_id,
                limit=limit,
                state=state,
                now=now,
                force=force or train,
                query=query,
                train=train,
            )

    return _run_triage_body(
        user_id,
        limit=limit,
        state=state,
        now=now,
        force=force or train,
        query=query,
        train=train,
    )


def _run_triage_body(
    user_id: str,
    *,
    limit: int | None,
    state: dict,
    now: float,
    force: bool = False,
    query: str | None = None,
    train: bool = False,
) -> dict:
    from tools.google_api import mail_list

    cap = TRAIN_MAX if (train or (limit and limit > MAX_PER_RUN)) else MAX_PER_RUN
    n = max(1, min(int(limit or (TRAIN_MAX if train else MAX_PER_RUN)), cap))
    q = (query or "").strip() or (TRAIN_QUERY if train else QUERY)
    listed = mail_list(user_id, query=q, max_results=n)
    if not listed.get("ok"):
        return {"ok": False, "error": listed.get("error") or "mail_list échoué"}

    rows = listed.get("data") or []
    if not rows:
        state["last_run"] = now
        state["day"] = _today()
        _save_state(state)
        return {
            "ok": True,
            "batch_id": None,
            "classified": 0,
            "promo": 0,
            "utile": 0,
            "incertain": 0,
            "items": [],
            "plan": None,
            "reply": "Aucun mail à scanner (inbox vide pour la requête).",
        }

    batch_id = uuid.uuid4().hex[:12]
    classified: list[dict] = []
    prior = load_triage_prior(user_id)
    conn = get_connection()
    try:
        ensure_schema(conn)
        for row in rows:
            mid = str(row.get("id") or "")
            if not mid:
                continue
            prev = conn.execute(
                """
                SELECT id::text AS id, statut
                FROM mail_triage
                WHERE user_id = %s AND gmail_id = %s
                """,
                (user_id, mid),
            ).fetchone()
            prev_statut = (prev or {}).get("statut") if prev else None
            # Entraînement : on reclasse aussi l'historique déjà applied/skipped
            if not train:
                # Déjà appliqué (archivé / label) → ne pas re-proposer
                if prev_statut in {"applied", "executed"}:
                    continue
                # Déjà en attente → garde (sauf force : reclasse dans ce batch)
                if prev_statut == "pending" and not force:
                    continue
                # Sans force : ignore rejetés / skipped (déjà vus)
                if prev_statut in {"rejected", "skipped"} and not force:
                    continue

            clf = classify_row(row, prior=prior)
            classified.append({**row, **clf})
            subject = row.get("title") or row.get("subject") or ""
            snippet = (row.get("snippet") or "")[:240]
            reasons_js = json.dumps(clf["reasons"], ensure_ascii=False)
            labels_js = json.dumps(row.get("label_ids") or [])
            meta_js = json.dumps(
                {
                    "keywords": clf.get("keywords") or [],
                    "guess_initial": clf["guess"],
                },
                ensure_ascii=False,
            )
            if prev:
                conn.execute(
                    """
                    UPDATE mail_triage SET
                        thread_id = %s,
                        from_addr = %s,
                        subject = %s,
                        snippet = %s,
                        guess = %s,
                        score = %s,
                        reasons = %s::jsonb,
                        label_ids = %s::jsonb,
                        batch_id = %s,
                        statut = 'pending',
                        decided_at = NULL,
                        plan_id = NULL,
                        meta = coalesce(meta, '{}'::jsonb) || %s::jsonb
                    WHERE user_id = %s AND gmail_id = %s
                    """,
                    (
                        row.get("thread_id") or "",
                        row.get("from") or "",
                        subject,
                        snippet,
                        clf["guess"],
                        clf["score"],
                        reasons_js,
                        labels_js,
                        batch_id,
                        meta_js,
                        user_id,
                        mid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO mail_triage (
                        user_id, gmail_id, thread_id, from_addr, subject, snippet,
                        guess, score, reasons, label_ids, batch_id, statut, meta
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, 'pending',
                        %s::jsonb
                    )
                    ON CONFLICT (user_id, gmail_id) DO NOTHING
                    """,
                    (
                        user_id,
                        mid,
                        row.get("thread_id") or "",
                        row.get("from") or "",
                        subject,
                        snippet,
                        clf["guess"],
                        clf["score"],
                        reasons_js,
                        labels_js,
                        batch_id,
                        meta_js,
                    ),
                )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    # Uniquement les items de ce scan (pas les pending d'un ancien batch)
    pending = list_pending(user_id)
    items = [i for i in (pending.get("data") or []) if i.get("batch_id") == batch_id]

    promo_ids = [i["gmail_id"] for i in items if i.get("guess") == "promo"]
    utile_ids = [i["gmail_id"] for i in items if i.get("guess") == "utile"]
    incertains = [i for i in items if i.get("guess") == "incertain"]

    state["last_run"] = now
    state["day"] = _today()
    state["day_count"] = int(state.get("day_count") or 0) + len(classified)
    _save_state(state)

    if not classified:
        return {
            "ok": True,
            "batch_id": batch_id,
            "classified": 0,
            "promo": 0,
            "utile": 0,
            "incertain": 0,
            "items": [],
            "plan": None,
            "reply": (
                "Aucun mail nouveau à trier — inbox déjà traitée "
                "(ou uniquement des mails déjà archivés via SINDIA)."
            ),
        }

    # --- 2C : auto-apply si score assez net (jamais en mode train) ---
    auto_promo: list[str] = []
    auto_utile: list[str] = []
    train_learned = 0
    from world.mail_learn import auto_apply_enabled, is_confident_guess

    if train and TRAIN_AUTO_LEARN and items:
        # Full-inbox : apprend les guesses nettes (poids) sans toucher Gmail
        conf_ids = [
            i["gmail_id"]
            for i in items
            if i.get("gmail_id")
            and is_confident_guess(i.get("guess") or "", i.get("score"))
            and (i.get("guess") or "") in ("promo", "utile", "incertain")
        ]
        if conf_ids:
            try:
                _learn_weights_for_gmail_ids(user_id, conf_ids)
                train_learned = len(conf_ids)
                conn = get_connection()
                try:
                    ensure_schema(conn)
                    conn.execute(
                        """
                        UPDATE mail_triage
                        SET statut = 'skipped',
                            decided_at = CURRENT_TIMESTAMP,
                            meta = coalesce(meta, '{}'::jsonb)
                                || '{"learned": true, "train_only": true,
                                    "train_auto": true}'::jsonb
                        WHERE user_id = %s AND statut = 'pending'
                          AND gmail_id = ANY(%s)
                        """,
                        (user_id, conf_ids),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                finally:
                    conn.close()
                conf_set = set(conf_ids)
                promo_ids = [g for g in promo_ids if g not in conf_set]
                utile_ids = [g for g in utile_ids if g not in conf_set]
                items = [i for i in items if i.get("gmail_id") not in conf_set]
                incertains = [i for i in items if i.get("guess") == "incertain"]
            except Exception:
                train_learned = 0

    if (not train) and auto_apply_enabled():
        for i in items:
            gid = i.get("gmail_id")
            if not gid:
                continue
            if is_confident_guess(i.get("guess") or "", i.get("score")):
                if i.get("guess") == "promo":
                    auto_promo.append(gid)
                elif i.get("guess") == "utile":
                    auto_utile.append(gid)
        if auto_promo or auto_utile:
            try:
                apply_triage_action(
                    user_id,
                    promo_ids=auto_promo,
                    utile_ids=auto_utile,
                    plan_id=None,
                )
            except Exception:
                auto_promo, auto_utile = [], []
            # Retirer du pending HITL ce qui a déjà été appliqué
            auto_set = set(auto_promo) | set(auto_utile)
            promo_ids = [g for g in promo_ids if g not in auto_set]
            utile_ids = [g for g in utile_ids if g not in auto_set]
            items = [i for i in items if i.get("gmail_id") not in auto_set]
            incertains = [i for i in items if i.get("guess") == "incertain"]

    if not promo_ids and not utile_ids:
        bits = [
            f"Triage : {len(classified)} mail(s) scannés",
        ]
        if train_learned:
            bits.append(f"appris {train_learned} guess(es) nette(s)")
        if auto_promo or auto_utile:
            bits.append(
                f"auto-appliqué {len(auto_promo)} pub / {len(auto_utile)} utile"
            )
        if incertains:
            bits.append(f"{len(incertains)} incertain(s) en attente")
        elif not (auto_promo or auto_utile) and not train_learned:
            bits.append("rien d'assez net pour archiver")
        return {
            "ok": True,
            "batch_id": batch_id,
            "classified": len(classified),
            "promo": 0,
            "utile": 0,
            "incertain": len(incertains),
            "auto_promo": len(auto_promo),
            "auto_utile": len(auto_utile),
            "train_learned": train_learned,
            "items": items,
            "plan": None,
            "reply": " — ".join(bits) + ".",
        }

    steps = [
        {
            "kind": "mail_triage_apply",
            "label": (
                f"Archiver {len(promo_ids)} pub(s) "
                f"+ marquer {len(utile_ids)} utile(s)"
                + (
                    f" — {len(incertains)} laissé(s) de côté"
                    if incertains
                    else ""
                )
                + (
                    f" (déjà auto: {len(auto_promo)}p/{len(auto_utile)}u)"
                    if (auto_promo or auto_utile)
                    else ""
                )
            ),
            "action": {
                "type": "mail_triage_apply",
                "promo_ids": promo_ids,
                "utile_ids": utile_ids,
                "batch_id": batch_id,
            },
        }
    ]
    goal = (
        f"Trier la boîte : archiver {len(promo_ids)} pub(s), "
        f"garder {len(utile_ids)} utile(s)"
    )

    conn = get_connection()
    try:
        ensure_schema(conn)
        plan_row = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, steps, source)
            VALUES (%s, %s, 'mail', %s::jsonb, 'mail_triage')
            RETURNING id::text AS id, created_at
            """,
            (user_id, goal, json.dumps(steps, ensure_ascii=False)),
        ).fetchone()
        plan_id = plan_row["id"]
        # Lier items → plan ; injecter plan_id dans l'action
        steps[0]["action"]["plan_id"] = plan_id
        conn.execute(
            "UPDATE world_plans SET steps = %s::jsonb WHERE id = %s",
            (json.dumps(steps, ensure_ascii=False), plan_id),
        )
        conn.execute(
            """
            UPDATE mail_triage
            SET plan_id = %s
            WHERE user_id = %s AND batch_id = %s AND statut = 'pending'
            """,
            (plan_id, user_id, batch_id),
        )
        conn.commit()
        created = plan_row["created_at"]
        if hasattr(created, "isoformat"):
            created = created.isoformat()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e), "classified": len(classified)}
    finally:
        conn.close()

    reply = (
        f"Triage proposé ({len(promo_ids)} pub / {len(utile_ids)} utile"
        f"{f' / {len(incertains)} incertain' if incertains else ''})"
    )
    if train_learned:
        reply += f" — appris {train_learned} guess(es) nette(s)"
    if auto_promo or auto_utile:
        reply += (
            f" — auto-appliqué {len(auto_promo)} pub / {len(auto_utile)} utile"
        )
    reply += "."
    return {
        "ok": True,
        "batch_id": batch_id,
        "classified": len(classified),
        "promo": len(promo_ids),
        "utile": len(utile_ids),
        "incertain": len(incertains),
        "auto_promo": len(auto_promo),
        "auto_utile": len(auto_utile),
        "train_learned": train_learned,
        "items": items,
        "plan": {
            "id": plan_id,
            "goal": goal,
            "steps": steps,
            "statut": "pending",
            "created_at": created,
        },
        "reply": reply,
    }


def train_full_inbox(
    user_id: str = DEFAULT_USER_ID,
    *,
    limit: int | None = None,
    query: str | None = None,
) -> dict:
    """Scan large de l'inbox + auto-learn des guesses nettes (sans Gmail)."""
    n = max(1, min(int(limit or TRAIN_MAX), TRAIN_MAX))
    return run_triage(
        user_id,
        force=True,
        train=True,
        limit=n,
        query=query or TRAIN_QUERY,
    )


def apply_triage_action(
    user_id: str,
    *,
    promo_ids: list[str] | None = None,
    utile_ids: list[str] | None = None,
    plan_id: str | None = None,
) -> dict:
    """Action réelle unique : archive pubs + label utiles."""
    from tools.google_api import mail_archive, mail_mark_utile

    promo_ids = list(promo_ids or [])
    utile_ids = list(utile_ids or [])
    applied_promo: list[dict] = []
    applied_utile: list[dict] = []
    errors: list[str] = []

    for mid in promo_ids:
        res = mail_archive(mid, add_label_name=LABEL_PUB)
        if res.get("ok"):
            applied_promo.append({"id": mid})
            _mark_item(user_id, mid, "applied", guess="promo")
        else:
            errors.append(f"promo {mid}: {res.get('error')}")

    for mid in utile_ids:
        res = mail_mark_utile(mid, label_name=LABEL_UTILE)
        if res.get("ok"):
            applied_utile.append({"id": mid})
            _mark_item(user_id, mid, "applied", guess="utile")
        else:
            errors.append(f"utile {mid}: {res.get('error')}")

    # Incertains du même plan → skipped
    if plan_id:
        conn = get_connection()
        try:
            ensure_schema(conn)
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = 'skipped', decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND plan_id = %s AND statut = 'pending'
                  AND guess = 'incertain'
                """,
                (user_id, plan_id),
            )
            conn.execute(
                """
                UPDATE world_plans
                SET statut = 'executed', decided_at = COALESCE(decided_at, CURRENT_TIMESTAMP)
                WHERE id = %s AND user_id = %s
                """,
                (plan_id, user_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()

    ok = bool(applied_promo or applied_utile) or not (promo_ids or utile_ids)
    out = {
        "ok": ok and not (errors and not applied_promo and not applied_utile),
        "archived": len(applied_promo),
        "labeled_utile": len(applied_utile),
        "errors": errors,
        "plan_id": plan_id,
    }
    if errors and not (applied_promo or applied_utile):
        out["ok"] = False
        out["error"] = errors[0]
        if "droits" in errors[0].lower() or "insuffisant" in errors[0].lower():
            out["hint"] = (
                "Relancer l'OAuth Google pour gmail.modify : "
                "../.venv/bin/python tools/google_oauth.py"
            )
    if out["ok"]:
        _close_loop_result(
            user_id,
            archived=out["archived"],
            labeled_utile=out["labeled_utile"],
            plan_id=plan_id,
            promo_ids=promo_ids,
            utile_ids=utile_ids,
        )
    return out


def _short_from(addr: str) -> str:
    a = (addr or "").strip()
    if "<" in a and ">" in a:
        a = a.split("<")[-1].split(">")[0].strip()
    if "@" in a:
        return a.split("@")[-1].split(".")[0][:40]
    return a[:40] or "?"


def _theme_from_subject(subject: str) -> str:
    s = re.sub(r"\s+", " ", (subject or "").strip())
    s = re.sub(r"(?i)^(re|fw|fwd|tr)\s*:\s*", "", s)
    if not s:
        return "sans objet clair"
    # descriptif court, pas le sujet brut entier
    low = s.casefold()
    if re.search(r"facture|invoice|paiement|re[cç]u", low):
        return "facture / paiement"
    if re.search(r"rdv|rendez[- ]vous|meeting", low):
        return "prise de rendez-vous"
    if re.search(r"promo|solde|offre|newsletter|%|remise", low):
        return "newsletter / promo"
    if re.search(r"contrat|signature|devis", low):
        return "contrat / devis"
    if re.search(r"livraison|colis|suivi", low):
        return "livraison / suivi"
    words = [w for w in re.split(r"\W+", s) if len(w) > 2][:4]
    return " ".join(words).lower() if words else "échange mail"


def describe_triage_memory(
    user_id: str,
    *,
    archived: int,
    labeled_utile: int,
    promo_ids: list[str] | None = None,
    utile_ids: list[str] | None = None,
    at: str | None = None,
) -> str:
    """Descriptif à mémoriser — jamais de corps / snippet brut."""
    when = at or time.strftime("%Y-%m-%d %H:%M")
    bits: list[str] = [f"Triage inbox du {when}."]
    promo_ids = list(promo_ids or [])
    utile_ids = list(utile_ids or [])

    def _labels(ids: list[str], guess: str) -> list[str]:
        if not ids:
            return []
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT from_addr, subject FROM mail_triage
                WHERE user_id = %s AND gmail_id = ANY(%s::text[])
                """,
                (user_id, list(ids)),
            ).fetchall()
        except Exception:
            # fallback sans ANY
            try:
                rows = conn.execute(
                    """
                    SELECT from_addr, subject FROM mail_triage
                    WHERE user_id = %s AND gmail_id IN ({})
                    """.format(",".join(["%s"] * len(ids))),
                    (user_id, *ids),
                ).fetchall()
            except Exception:
                rows = []
        finally:
            conn.close()
        out: list[str] = []
        for r in rows or []:
            theme = _theme_from_subject(r.get("subject") or "")
            who = _short_from(r.get("from_addr") or "")
            out.append(f"{theme} ({who})")
        return out[:5]

    promo_lbl = _labels(promo_ids, "promo")
    utile_lbl = _labels(utile_ids, "utile")
    if archived:
        detail = ", ".join(promo_lbl) if promo_lbl else "divers"
        bits.append(f"{archived} pub(s) archivée(s) : {detail}.")
    if labeled_utile:
        detail = ", ".join(utile_lbl) if utile_lbl else "divers"
        bits.append(f"{labeled_utile} utile(s) marqué(s) : {detail}.")
    if not archived and not labeled_utile:
        bits.append("Aucun pub/utile appliqué.")
    return " ".join(bits)


def _learn_weights_for_gmail_ids(user_id: str, gmail_ids: list[str]) -> None:
    """Au apply : bump poids keywords ∈ guess si pas déjà learned (override)."""
    if not gmail_ids:
        return
    from world.mail_learn import (
        extract_important,
        learn_from_success,
        mark_item_learned,
    )

    conn = get_connection()
    try:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id::text AS id, guess, meta, from_addr, subject, snippet
            FROM mail_triage
            WHERE user_id = %s AND gmail_id = ANY(%s)
            """,
            (user_id, list(gmail_ids)),
        ).fetchall()
        for row in rows:
            meta = row.get("meta") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except Exception:
                    meta = {}
            if meta.get("learned"):
                continue
            keywords = list(meta.get("keywords") or [])
            if not keywords:
                keywords = extract_important(
                    from_addr=row.get("from_addr") or "",
                    subject=row.get("subject") or "",
                    snippet=row.get("snippet") or "",
                )
            guess = (row.get("guess") or "").strip()
            if guess not in ("promo", "utile", "incertain"):
                continue
            learn_from_success(user_id, keywords, guess)
            mark_item_learned(conn, user_id, row["id"])
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def _close_loop_result(
    user_id: str,
    *,
    archived: int,
    labeled_utile: int,
    plan_id: str | None = None,
    promo_ids: list[str] | None = None,
    utile_ids: list[str] | None = None,
) -> None:
    """Ferme la boucle : synthèse descriptive → mémoire → prior prochaine tâche."""
    try:
        _learn_weights_for_gmail_ids(
            user_id, list(promo_ids or []) + list(utile_ids or [])
        )
    except Exception:
        pass
    at = time.strftime("%Y-%m-%d %H:%M:%S")
    summary = describe_triage_memory(
        user_id,
        archived=archived,
        labeled_utile=labeled_utile,
        promo_ids=promo_ids,
        utile_ids=utile_ids,
        at=at,
    )
    try:
        state = _load_state()
        state["last_result"] = {
            "user_id": user_id,
            "at": at,
            "archived": int(archived or 0),
            "labeled_utile": int(labeled_utile or 0),
            "plan_id": plan_id,
            "summary": summary,
        }
        _save_state(state)
    except Exception:
        pass
    try:
        from world.loop_learn import record_outcome

        record_outcome(
            user_id,
            "mail",
            {
                "ok": True,
                "kind": "triage",
                "archived": int(archived or 0),
                "labeled_utile": int(labeled_utile or 0),
                "summary": summary,
            },
            summary=summary,
            source="mail:triage",
            extra_tags=["triage", "mail"],
        )
    except Exception:
        pass
    # Graphe métier : candidates HITL (client / newsletter / travaille_pour)
    try:
        from world.graph_feed import feed_from_mail_ids

        feed = feed_from_mail_ids(
            user_id, promo_ids=promo_ids, utile_ids=utile_ids
        )
        try:
            state = _load_state()
            lr = dict(state.get("last_result") or {})
            lr["graph_feed"] = {
                "created": int((feed or {}).get("created") or 0),
                "auto_accepted": int((feed or {}).get("auto_accepted") or 0),
            }
            state["last_result"] = lr
            _save_state(state)
        except Exception:
            pass
    except Exception:
        pass


def _mark_item(user_id: str, gmail_id: str, statut: str, guess: str | None = None) -> None:
    conn = get_connection()
    try:
        ensure_schema(conn)
        if guess:
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = %s, guess = %s, decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND gmail_id = %s
                """,
                (statut, guess, user_id, gmail_id),
            )
        else:
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = %s, decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND gmail_id = %s
                """,
                (statut, user_id, gmail_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def learn_pending(user_id: str = DEFAULT_USER_ID) -> dict:
    """Enregistre les poids graphe depuis les guesses pending — SANS toucher Gmail.

    Pour l'entraînement sur l'historique : corriger les guesses puis apprendre,
    sans archiver / labelliser.
    """
    pending = list_pending(user_id, limit=TRAIN_MAX)
    items = pending.get("data") or []
    if not items:
        return {"ok": True, "learned": 0, "reply": "Rien à apprendre."}
    gmail_ids = [i["gmail_id"] for i in items if i.get("gmail_id")]
    try:
        _learn_weights_for_gmail_ids(user_id, gmail_ids)
    except Exception as e:
        return {"ok": False, "error": str(e), "learned": 0}

    # Phase 3 — densifier candidates même sans toucher Gmail
    feed: dict = {}
    try:
        from world.graph_feed import feed_from_mail_items

        feed = feed_from_mail_items(user_id, items) or {}
    except Exception as e:
        feed = {"ok": False, "error": str(e), "created": 0}

    conn = get_connection()
    try:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE mail_triage
            SET statut = 'skipped',
                decided_at = CURRENT_TIMESTAMP,
                meta = coalesce(meta, '{}'::jsonb)
                    || '{"learned": true, "train_only": true}'::jsonb
            WHERE user_id = %s AND statut = 'pending'
              AND gmail_id = ANY(%s)
            """,
            (user_id, gmail_ids),
        )
        # Clôturer le plan HITL sans exécution Gmail
        plan_id = next((i.get("plan_id") for i in items if i.get("plan_id")), None)
        if plan_id:
            conn.execute(
                """
                UPDATE world_plans
                SET statut = 'executed',
                    decided_at = COALESCE(decided_at, CURRENT_TIMESTAMP)
                WHERE id = %s AND user_id = %s AND statut IN ('pending', 'accepted')
                """,
                (plan_id, user_id),
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e), "learned": 0}
    finally:
        conn.close()
    created = int(feed.get("created") or 0)
    auto_n = int(feed.get("auto_accepted") or 0)
    bits = [
        f"Apprentissage enregistré sur {len(gmail_ids)} mail(s) "
        "(poids graphe) — Gmail non modifié."
    ]
    if created:
        bits.append(f"Graphe : {created} candidate(s)")
        if auto_n:
            bits.append(f"dont {auto_n} auto-acceptée(s)")
    return {
        "ok": True,
        "learned": len(gmail_ids),
        "graph_feed": {
            "created": created,
            "auto_accepted": auto_n,
        },
        "reply": " ".join(bits),
    }


def apply_pending(user_id: str = DEFAULT_USER_ID) -> dict:
    """Valide le triage courant (guesses pending) — indépendant du statut du plan."""
    pending = list_pending(user_id, limit=TRAIN_MAX)
    items = pending.get("data") or []
    if not items:
        return {"ok": True, "archived": 0, "labeled_utile": 0, "reply": "Rien à appliquer."}
    promo_ids = [i["gmail_id"] for i in items if i.get("guess") == "promo"]
    utile_ids = [i["gmail_id"] for i in items if i.get("guess") == "utile"]
    plan_id = next((i.get("plan_id") for i in items if i.get("plan_id")), None)
    if not promo_ids and not utile_ids:
        conn = get_connection()
        try:
            ensure_schema(conn)
            inc_ids = [
                i["gmail_id"]
                for i in items
                if i.get("guess") == "incertain" and i.get("gmail_id")
            ]
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = 'skipped', decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND statut = 'pending' AND guess = 'incertain'
                """,
                (user_id,),
            )
            if plan_id:
                conn.execute(
                    """
                    UPDATE world_plans
                    SET statut = 'executed',
                        decided_at = COALESCE(decided_at, CURRENT_TIMESTAMP)
                    WHERE id = %s AND user_id = %s
                    """,
                    (plan_id, user_id),
                )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return {"ok": False, "error": str(e)}
        finally:
            conn.close()
        try:
            _learn_weights_for_gmail_ids(user_id, inc_ids)
        except Exception:
            pass
        return {
            "ok": True,
            "archived": 0,
            "labeled_utile": 0,
            "reply": "Aucun pub/utile à appliquer (incertains ignorés).",
        }
    # Si le plan était resté « accepted » sans exécution complète → réouvrir
    if plan_id:
        conn = get_connection()
        try:
            conn.execute(
                """
                UPDATE world_plans
                SET statut = 'pending', decided_at = NULL
                WHERE id = %s AND user_id = %s AND statut = 'accepted'
                """,
                (plan_id, user_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()

    out = apply_triage_action(
        user_id,
        promo_ids=promo_ids,
        utile_ids=utile_ids,
        plan_id=plan_id,
    )
    if out.get("ok"):
        bits = []
        if out.get("archived"):
            bits.append(f"{out['archived']} pub(s) archivée(s)")
        if out.get("labeled_utile"):
            bits.append(f"{out['labeled_utile']} utile(s) labellisé(s)")
        gf = {}
        try:
            gf = ((_load_state().get("last_result") or {}).get("graph_feed")) or {}
        except Exception:
            gf = {}
        if gf:
            out["graph_feed"] = gf
            if gf.get("created"):
                bits.append(f"{gf['created']} candidate(s) graphe")
            if gf.get("auto_accepted"):
                bits.append(f"{gf['auto_accepted']} auto-HITL")
        out["reply"] = "Tri appliqué : " + (", ".join(bits) if bits else "ok") + "."
        if out.get("errors"):
            out["reply"] += f" ({len(out['errors'])} erreur(s) restantes)"
    return out


def reject_pending(user_id: str = DEFAULT_USER_ID) -> dict:
    pending = list_pending(user_id, limit=TRAIN_MAX)
    items = pending.get("data") or []
    plan_id = next((i.get("plan_id") for i in items if i.get("plan_id")), None)
    out = reject_batch(user_id, plan_id=plan_id)
    if plan_id:
        conn = get_connection()
        try:
            conn.execute(
                """
                UPDATE world_plans
                SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                WHERE id = %s AND user_id = %s AND statut IN ('pending', 'accepted')
                """,
                (plan_id, user_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            conn.close()
    if out.get("ok"):
        out["reply"] = "Tri rejeté."
    return out


def reject_batch(user_id: str, plan_id: str | None = None) -> dict:
    conn = get_connection()
    try:
        ensure_schema(conn)
        if plan_id:
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND plan_id = %s AND statut = 'pending'
                """,
                (user_id, plan_id),
            )
        else:
            conn.execute(
                """
                UPDATE mail_triage
                SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND statut = 'pending'
                """,
                (user_id,),
            )
        conn.commit()
        return {"ok": True}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def brief(user_id: str) -> dict[str, Any]:
    pending = list_pending(user_id, limit=50)
    items = pending.get("data") or []
    last = None
    try:
        state = _load_state()
        lr = state.get("last_result")
        if isinstance(lr, dict) and lr.get("user_id") in (None, user_id):
            last = {
                "at": lr.get("at"),
                "archived": lr.get("archived", 0),
                "labeled_utile": lr.get("labeled_utile", 0),
                "plan_id": lr.get("plan_id"),
                "summary": lr.get("summary"),
            }
    except Exception:
        last = None
    return {
        "pending": len(items),
        "promo": sum(1 for i in items if i.get("guess") == "promo"),
        "utile": sum(1 for i in items if i.get("guess") == "utile"),
        "incertain": sum(1 for i in items if i.get("guess") == "incertain"),
        "active": ACTIVE,
        "use_llm": USE_LLM,
        "interval_s": INTERVAL_S,
        "max_per_run": MAX_PER_RUN,
        "last_result": last,
    }


def format_triage_reply(result: dict) -> str:
    if result.get("reply"):
        return str(result["reply"])
    if not result.get("ok"):
        err = result.get("error") or "échec"
        hint = result.get("hint") or ""
        return f"Triage impossible : {err}." + (f" {hint}" if hint else "")
    return "Triage terminé."
