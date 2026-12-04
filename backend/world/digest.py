"""Digests matin / soir — pack + briefing, résumé de fin de journée.

Matin : ensure pack quotidien + announce briefing.
Soir : résumé plans ouverts + faits récents (best-effort).
Scheduler optionnel (thread) si DIGEST_SCHEDULER=1.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("DIGEST_ACTIVE", "1") not in ("", "0", "false", "False")
SCHEDULER_ON = os.getenv("DIGEST_SCHEDULER", "0") not in (
    "",
    "0",
    "false",
    "False",
)
MORNING_HOUR = int(os.getenv("DIGEST_MORNING_HOUR", "8"))
EVENING_HOUR = int(os.getenv("DIGEST_EVENING_HOUR", "18"))
TZ_NAME = os.getenv("DIGEST_TZ", "Europe/Paris")
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)
POLL_S = max(15, int(os.getenv("DIGEST_POLL_S", "30")))

_STATE_PATH = Path(
    os.getenv("DIGEST_STATE")
    or (Path(__file__).resolve().parent.parent / "data" / "digest_state.json")
)

_thread: threading.Thread | None = None
_stop = threading.Event()


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(TZ_NAME)
    except Exception:
        return ZoneInfo("Europe/Paris")


def _today_local() -> str:
    return datetime.now(_tz()).date().isoformat()


def _load() -> dict[str, Any]:
    try:
        raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save(state: dict[str, Any]) -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _record_run(
    user_id: str,
    kind: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    st = _load()
    users = dict(st.get("users") or {})
    u = dict(users.get(user_id) or {})
    day = _today_local()
    entry = {
        "kind": kind,
        "day": day,
        "at": datetime.now(timezone.utc).isoformat(),
        "ok": bool(payload.get("ok")),
        "text": (payload.get("text") or payload.get("reply") or "")[:800],
        "error": payload.get("error"),
    }
    runs = list(u.get("runs") or [])
    runs.append(entry)
    u["runs"] = runs[-20:]
    u["last"] = entry
    u[f"last_{kind}"] = entry
    u[f"fired_{kind}"] = day
    users[user_id] = u
    st["users"] = users
    _save(st)
    return entry


def status(user_id: str | None = None) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _load()
    u = (st.get("users") or {}).get(uid) or {}
    return {
        "ok": True,
        "active": ACTIVE,
        "scheduler": SCHEDULER_ON,
        "morning_hour": MORNING_HOUR,
        "evening_hour": EVENING_HOUR,
        "tz": TZ_NAME,
        "user_id": uid,
        "day": _today_local(),
        "last": u.get("last"),
        "last_morning": u.get("last_morning"),
        "last_evening": u.get("last_evening"),
        "fired_morning": u.get("fired_morning"),
        "fired_evening": u.get("fired_evening"),
    }


def _open_plans_summary(
    user_id: str, limit: int = 12
) -> tuple[list[str], int, list[dict]]:
    lines: list[str] = []
    rows_out: list[dict] = []
    try:
        from world.plan import list_plans

        listed = list_plans(user_id, statut="pending", limit=limit)
        plans = list(listed.get("data") or [])
        for p in plans:
            goal = (p.get("goal") or "?").strip()
            scen = (p.get("scenario") or "?").upper()
            pid = str(p.get("id") or "")
            lines.append(f"[{scen}] {goal}")
            inv = None
            for step in p.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                action = step.get("action") if isinstance(step.get("action"), dict) else {}
                inv = action.get("invoice_number") or inv
            rows_out.append(
                {
                    "id": pid,
                    "goal": goal,
                    "scenario": p.get("scenario"),
                    "invoice_number": inv,
                    "pending_send_invoice": bool(inv),
                }
            )
        return lines, len(plans), rows_out
    except Exception:
        return [], 0, []


def _pending_invoice_sends(plans: list[dict]) -> list[dict]:
    return [p for p in plans if p.get("pending_send_invoice") and p.get("invoice_number")]


def _recent_facts_summary(user_id: str, limit: int = 5) -> list[str]:
    try:
        from memory.manage import list_facts

        out = list_facts(user_id, limit=limit, sort="recent")
        rows = list(out.get("data") or [])
        lines: list[str] = []
        for r in rows:
            content = str(r.get("content") or "").strip()
            if content:
                lines.append(content[:160])
        return lines
    except Exception:
        return []


def compose_evening_text(
    *,
    open_goals: list[str] | None = None,
    open_n: int = 0,
    recent_facts: list[str] | None = None,
    pending_invoices: list[dict] | None = None,
    predict_line: str | None = None,
    day_goal_line: str | None = None,
    day_goal_opps: list[dict] | None = None,
) -> str:
    parts = ["Résumé du soir."]
    if day_goal_line:
        parts.append(day_goal_line)
        for o in (day_goal_opps or [])[:5]:
            title = (o.get("title") or o.get("url") or "?")[:80]
            url = (o.get("url") or "").strip()
            parts.append(f"— {title}" + (f"\n  {url}" if url else ""))
    pend = pending_invoices or []
    if pend:
        parts.append(
            f"{len(pend)} facture{'s' if len(pend) != 1 else ''} "
            f"en attente d'envoi HITL :"
        )
        for p in pend[:5]:
            parts.append(
                f"— {p.get('invoice_number')} "
                f"(plan {str(p.get('id') or '')[:8]}…)"
            )
    if open_n:
        parts.append(
            f"{open_n} plan{'s' if open_n != 1 else ''} HITL encore ouvert"
            f"{'s' if open_n != 1 else ''}."
        )
        for g in (open_goals or [])[:5]:
            parts.append(f"— {g}")
    else:
        parts.append("Aucun plan HITL en attente.")
    facts = recent_facts or []
    if facts:
        parts.append(f"{len(facts)} fait{'s' if len(facts) != 1 else ''} récent{'s' if len(facts) != 1 else ''} :")
        for f in facts[:3]:
            parts.append(f"· {f}")
    if predict_line:
        parts.append(predict_line)
    return "\n".join(parts)


def _day_goal_evening(user_id: str) -> tuple[str | None, list[dict], dict | None]:
    """Ligne + top opportunités pour le digest soir."""
    try:
        from world.day_goal import day_goal_status, list_day_opportunities

        st = day_goal_status(user_id)
        if not st.get("active"):
            return None, [], None
        goal = st.get("goal") or {}
        inbox = list_day_opportunities(user_id, limit=8)
        opps = list(inbox.get("data") or [])
        n = int(inbox.get("count") or st.get("opportunity_count") or 0)
        stats = goal.get("stats") or {}
        line = (
            f"Mandat « {str(goal.get('goal') or '')[:80]} » : "
            f"{n} opportunité(s) "
            f"(seed queries={stats.get('queries', 0)}, "
            f"pages={stats.get('pages_read', 0)})."
        )
        return line, opps, st
    except Exception:
        return None, [], None


def run_morning_digest(
    user_id: str = "",
    *,
    force: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Ensure pack quotidien + announce briefing."""
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not ACTIVE and not force:
        return {"ok": True, "skipped": True, "reason": "inactive", "kind": "morning"}

    pack: dict[str, Any] = {}
    try:
        from world.daily_objectives import ensure_daily_objectives

        pack = ensure_daily_objectives(uid, force=force)
    except Exception as exc:
        pack = {"ok": False, "error": str(exc)}

    briefing: dict[str, Any] = {}
    try:
        from world.briefing import announce_daily_pack
        from world.daily_objectives import (
            pack_goals_for,
            self_improve_goal_for,
            status as daily_status,
        )

        st = daily_status(uid)
        goals = list(pack.get("goals") or st.get("goals") or pack_goals_for())
        # Si ensure vient de seed + briefing déjà fait, announce dédupliquera.
        # Si pack déjà présent (dedup), on rejoue le briefing du jour.
        need_announce = bool(pack.get("deduplique")) or not (
            isinstance(pack.get("briefing"), dict) and pack["briefing"].get("ok")
        )
        if need_announce or force:
            briefing = announce_daily_pack(
                uid,
                goals=goals,
                self_improve=st.get("self_improve") or self_improve_goal_for(),
                veille_seeds=10 if st.get("veille_seeded") or pack.get("veille_seeded") else 0,
                open_plans=int(pack.get("open") or st.get("open") or 0),
                force=force,
            )
        else:
            briefing = pack.get("briefing") or {"ok": True, "skipped": True}
    except Exception as exc:
        briefing = {"ok": False, "error": str(exc)}

    text = ""
    if isinstance(briefing, dict):
        text = str(briefing.get("text") or "")
    if not text and isinstance(pack.get("briefing"), dict):
        text = str(pack["briefing"].get("text") or "")

    out = {
        "ok": bool(pack.get("ok", True)) and bool(
            briefing.get("ok", True) if isinstance(briefing, dict) else True
        ),
        "kind": "morning",
        "day": pack.get("day") or _today_local(),
        "user_id": uid,
        "pack": pack,
        "briefing": briefing,
        "text": text,
        "reply": text,
        "goals": pack.get("goals"),
        "plans": pack.get("plans"),
        "open": pack.get("open"),
    }
    if pack.get("error") and not out.get("error"):
        out["error"] = pack["error"]
    if isinstance(briefing, dict) and briefing.get("error") and not out.get("error"):
        out["error"] = briefing["error"]

    out["last"] = _record_run(uid, "morning", out)
    return out


def run_evening_digest(
    user_id: str = "",
    *,
    force: bool = False,
    **_extra,
) -> dict[str, Any]:
    """Résumé soir : plans ouverts + faits récents (best-effort)."""
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not ACTIVE and not force:
        return {"ok": True, "skipped": True, "reason": "inactive", "kind": "evening"}

    open_goals, open_n, plan_rows = _open_plans_summary(uid)
    pending_inv = _pending_invoice_sends(plan_rows)
    recent = _recent_facts_summary(uid, limit=5)
    dg_line, dg_opps, dg_status = _day_goal_evening(uid)
    predict_line = None
    predict_payload: dict[str, Any] | None = None
    try:
        from world.predict import predict_brief_line

        predict_payload = predict_brief_line(uid)
        if isinstance(predict_payload, dict):
            predict_line = predict_payload.get("line")
    except Exception:
        predict_payload = None
    text = compose_evening_text(
        open_goals=open_goals,
        open_n=open_n,
        recent_facts=recent,
        pending_invoices=pending_inv,
        predict_line=predict_line,
        day_goal_line=dg_line,
        day_goal_opps=dg_opps,
    )

    briefing: dict[str, Any] = {}
    try:
        from world.briefing import announce

        briefing = announce(
            uid,
            text,
            kind="evening",
            title="Résumé du soir",
            force=force,
        )
        if isinstance(briefing, dict) and briefing.get("text"):
            text = str(briefing["text"])
    except Exception as exc:
        briefing = {"ok": False, "error": str(exc)}

    out = {
        "ok": bool(briefing.get("ok", True)) if isinstance(briefing, dict) else True,
        "kind": "evening",
        "day": _today_local(),
        "user_id": uid,
        "text": text,
        "reply": text,
        "open": open_n,
        "open_goals": open_goals,
        "recent_facts": recent,
        "briefing": briefing,
        "plans": plan_rows or [{"goal": g} for g in open_goals],
        "pending_invoice_sends": pending_inv,
        "predict": predict_payload,
        "day_goal": dg_status,
        "day_goal_opportunities": dg_opps,
    }
    if isinstance(briefing, dict) and briefing.get("error"):
        out["error"] = briefing["error"]
        out["ok"] = False

    out["last"] = _record_run(uid, "evening", out)
    return out


def run_digest(
    kind: str,
    user_id: str = "",
    *,
    force: bool = False,
) -> dict[str, Any]:
    k = (kind or "").strip().casefold()
    if k in {"morning", "matin", "am"}:
        return run_morning_digest(user_id, force=force)
    if k in {"evening", "soir", "pm"}:
        return run_evening_digest(user_id, force=force)
    return {"ok": False, "error": f"kind inconnu: {kind!r} (morning|evening)"}


def run_pack(
    user_id: str = "",
    *,
    slot: str = "auto",
    force: bool = False,
) -> dict[str, Any]:
    """Point d'entrée unique (endpoint ``/assist/daily/run-pack``).

    slot:
      - ``morning`` / ``matin`` — ensure + briefing
      - ``evening`` / ``soir`` — résumé soir
      - ``auto`` — matin si heure < evening_hour, sinon soir
      - ``both`` — matin puis soir (force)
    """
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    s = (slot or "auto").strip().casefold()
    if s in {"both", "all", "pack"}:
        morning = run_morning_digest(uid, force=force)
        evening = run_evening_digest(uid, force=force)
        return {
            "ok": bool(morning.get("ok")) and bool(evening.get("ok")),
            "slot": "both",
            "user_id": uid,
            "morning": morning,
            "evening": evening,
        }
    if s in {"auto", ""}:
        hour = datetime.now(_tz()).hour
        s = "morning" if hour < EVENING_HOUR else "evening"
    if s in {"morning", "matin", "am", "daily", "pack-morning"}:
        out = run_morning_digest(uid, force=force)
        out["slot"] = "morning"
        return out
    if s in {"evening", "soir", "pm", "pack-evening"}:
        out = run_evening_digest(uid, force=force)
        out["slot"] = "evening"
        return out
    return {
        "ok": False,
        "error": f"slot inconnu: {slot!r} (morning|evening|auto|both)",
        "user_id": uid,
    }


def _already_fired(user_id: str, kind: str, day: str) -> bool:
    st = _load()
    u = (st.get("users") or {}).get(user_id) or {}
    return u.get(f"fired_{kind}") == day


def _scheduler_tick(user_id: str) -> None:
    now = datetime.now(_tz())
    day = now.date().isoformat()
    hour = now.hour
    if hour == MORNING_HOUR and not _already_fired(user_id, "morning", day):
        try:
            run_morning_digest(user_id)
        except Exception as exc:
            print(f"[digest] morning failed: {exc}")
    if hour == EVENING_HOUR and not _already_fired(user_id, "evening", day):
        try:
            run_evening_digest(user_id)
        except Exception as exc:
            print(f"[digest] evening failed: {exc}")


def _scheduler_loop() -> None:
    uid = DEFAULT_USER
    print(
        f"[digest] scheduler on tz={TZ_NAME} "
        f"morning={MORNING_HOUR}h evening={EVENING_HOUR}h user={uid}"
    )
    while not _stop.is_set():
        try:
            _scheduler_tick(uid)
        except Exception as exc:
            print(f"[digest] tick error: {exc}")
        _stop.wait(POLL_S)


def start_scheduler() -> bool:
    """Démarre le thread digest si DIGEST_SCHEDULER=1. Idempotent."""
    global _thread
    if not SCHEDULER_ON:
        return False
    if _thread is not None and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(
        target=_scheduler_loop, name="sindia-digest-scheduler", daemon=True
    )
    _thread.start()
    return True


def stop_scheduler() -> None:
    global _thread
    _stop.set()
    t = _thread
    _thread = None
    if t is not None and t.is_alive():
        t.join(timeout=2)
