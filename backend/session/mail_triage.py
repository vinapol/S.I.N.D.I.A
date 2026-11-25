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

ACTIVE = os.getenv("MAIL_TRIAGE_ACTIVE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "False",
)
QUERY = os.getenv("MAIL_TRIAGE_QUERY", "in:inbox newer_than:7d")
MAX_PER_RUN = max(1, min(int(os.getenv("MAIL_TRIAGE_MAX", "5")), 12))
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
_TEXT_UTILE = re.compile(
    r"(?i)\b("
    r"facture|invoice|re[cç]u|paiement|payment|rdv|rendez[- ]vous|"
    r"contrat|signature|urgent|otp|code\s+de\s+v[eé]rification|"
    r"mot\s+de\s+passe|password|reset|livraison|suivi\s+colis|"
    r"banque|imp[oô]t|urssaf|assurance"
    r")\b"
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


def classify_row(row: dict) -> dict[str, Any]:
    """Heuristique locale — score ∈ [-1, 1], guess ∈ promo|utile|incertain."""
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

    if _FROM_PROMO.search(frm):
        score -= 0.4
        reasons.append("expéditeur automatisé")
    if _TEXT_PROMO.search(blob):
        score -= 0.35
        reasons.append("vocabulaire promo")
    if _TEXT_UTILE.search(blob):
        score += 0.5
        reasons.append("vocabulaire utile")

    score = max(-1.0, min(1.0, score))
    if score <= -0.25:
        guess = "promo"
    elif score >= 0.25:
        guess = "utile"
    else:
        guess = "incertain"
    return {
        "guess": guess,
        "score": round(score, 3),
        "reasons": reasons,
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
    conn = get_connection()
    try:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id::text AS id, gmail_id, thread_id, from_addr, subject,
                   snippet, guess, score, reasons, label_ids, statut,
                   plan_id::text AS plan_id, batch_id, created_at
            FROM mail_triage
            WHERE user_id = %s AND statut = 'pending'
            ORDER BY created_at DESC LIMIT %s
            """,
            (user_id, limit),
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
        row = conn.execute(
            """
            UPDATE mail_triage
            SET guess = %s, meta = meta || %s::jsonb
            WHERE user_id = %s AND id = %s AND statut = 'pending'
            RETURNING id::text AS id, guess, gmail_id, subject
            """,
            (
                guess,
                json.dumps({"manual_override": True}),
                user_id,
                item_id,
            ),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "item introuvable ou déjà tranché"}
        conn.commit()
        # Resync plan steps with current pending guesses of same batch
        _refresh_pending_plan_steps(user_id)
        return {"ok": True, "data": dict(row)}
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
    user_id: str = "moise",
    *,
    force: bool = False,
    limit: int | None = None,
) -> dict:
    """Scan inbox → classifie → crée items + 1 plan HITL (si pubs/utiles)."""
    if not ACTIVE and not force:
        return {"ok": False, "error": "MAIL_TRIAGE_ACTIVE=0", "skipped": True}

    state = _load_state()
    now = time.time()
    today = _today()
    if state.get("day") != today:
        state["day"] = today
        state["day_count"] = 0
    if not force:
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
    if existing and not force:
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
            return _run_triage_body(user_id, limit=limit, state=state, now=now)

    return _run_triage_body(user_id, limit=limit, state=state, now=now)


def _run_triage_body(
    user_id: str,
    *,
    limit: int | None,
    state: dict,
    now: float,
) -> dict:
    from tools.google_api import mail_list

    n = max(1, min(limit or MAX_PER_RUN, MAX_PER_RUN))
    listed = mail_list(user_id, query=QUERY, max_results=n)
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
            "reply": "Aucun mail à scanner.",
        }

    batch_id = uuid.uuid4().hex[:12]
    classified: list[dict] = []
    conn = get_connection()
    try:
        ensure_schema(conn)
        for row in rows:
            mid = str(row.get("id") or "")
            if not mid:
                continue
            # Skip déjà vus (quelque statut)
            exists = conn.execute(
                """
                SELECT id FROM mail_triage
                WHERE user_id = %s AND gmail_id = %s
                """,
                (user_id, mid),
            ).fetchone()
            if exists:
                continue
            clf = classify_row(row)
            classified.append({**row, **clf})
            conn.execute(
                """
                INSERT INTO mail_triage (
                    user_id, gmail_id, thread_id, from_addr, subject, snippet,
                    guess, score, reasons, label_ids, batch_id, statut
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, 'pending'
                )
                ON CONFLICT (user_id, gmail_id) DO NOTHING
                """,
                (
                    user_id,
                    mid,
                    row.get("thread_id") or "",
                    row.get("from") or "",
                    row.get("title") or row.get("subject") or "",
                    (row.get("snippet") or "")[:240],
                    clf["guess"],
                    clf["score"],
                    json.dumps(clf["reasons"], ensure_ascii=False),
                    json.dumps(row.get("label_ids") or []),
                    batch_id,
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
            "reply": "Aucun nouveau mail à trier (déjà vus).",
        }

    if not promo_ids and not utile_ids:
        return {
            "ok": True,
            "batch_id": batch_id,
            "classified": len(classified),
            "promo": 0,
            "utile": 0,
            "incertain": len(incertains),
            "items": items,
            "plan": None,
            "reply": (
                f"Triage : {len(classified)} mail(s) scannés — "
                f"rien d'assez net pour archiver "
                f"({len(incertains)} incertain(s))."
            ),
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
        f"{f' / {len(incertains)} incertain' if incertains else ''})."
    )
    return {
        "ok": True,
        "batch_id": batch_id,
        "classified": len(classified),
        "promo": len(promo_ids),
        "utile": len(utile_ids),
        "incertain": len(incertains),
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
    }
    if errors and not (applied_promo or applied_utile):
        out["ok"] = False
        out["error"] = errors[0]
        if "droits" in errors[0].lower() or "insuffisant" in errors[0].lower():
            out["hint"] = (
                "Relancer l'OAuth Google pour gmail.modify : "
                "../.venv/bin/python tools/google_oauth.py"
            )
    return out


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


def apply_pending(user_id: str = "moise") -> dict:
    """Valide le triage courant (guesses pending) — indépendant du statut du plan."""
    pending = list_pending(user_id, limit=50)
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
        out["reply"] = "Tri appliqué : " + (", ".join(bits) if bits else "ok") + "."
        if out.get("errors"):
            out["reply"] += f" ({len(out['errors'])} erreur(s) restantes)"
    return out


def reject_pending(user_id: str = "moise") -> dict:
    pending = list_pending(user_id, limit=50)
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
    return {
        "pending": len(items),
        "promo": sum(1 for i in items if i.get("guess") == "promo"),
        "utile": sum(1 for i in items if i.get("guess") == "utile"),
        "incertain": sum(1 for i in items if i.get("guess") == "incertain"),
        "active": ACTIVE,
        "use_llm": USE_LLM,
        "interval_s": INTERVAL_S,
        "max_per_run": MAX_PER_RUN,
    }


def format_triage_reply(result: dict) -> str:
    if result.get("reply"):
        return str(result["reply"])
    if not result.get("ok"):
        err = result.get("error") or "échec"
        hint = result.get("hint") or ""
        return f"Triage impossible : {err}." + (f" {hint}" if hint else "")
    return "Triage terminé."
