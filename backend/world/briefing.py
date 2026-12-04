"""Briefing proactif local — toast + TTS + alerte UI + injection chat.

Déterministe : résume ce que les boucles ont fait (pack du jour, veille),
sans LLM. Kill switches BRIEFING_ACTIVE / BRIEFING_TTS.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("BRIEFING_ACTIVE", "1") not in ("", "0", "false", "False")
TTS_ON = os.getenv("BRIEFING_TTS", "1") not in ("", "0", "false", "False")
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

_STATE_PATH = Path(
    os.getenv("BRIEFING_STATE")
    or (Path(__file__).resolve().parent.parent / "data" / "briefing_state.json")
)


def _today() -> str:
    return date.today().isoformat()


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


def _play_local(path: Path) -> bool:
    """Lecture audio bureau (paplay / ffplay / aplay)."""
    if not path.is_file():
        return False
    candidates: list[list[str]] = []
    if shutil.which("paplay"):
        candidates.append(["paplay", str(path)])
    if shutil.which("ffplay"):
        candidates.append(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)]
        )
    if shutil.which("aplay") and path.suffix.lower() == ".wav":
        candidates.append(["aplay", "-q", str(path)])
    for cmd in candidates:
        try:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except Exception:
            continue
    return False


def _speak_async(text: str) -> None:
    if not TTS_ON:
        return

    def _run() -> None:
        try:
            from voice.tts import resolve_audio_path, speak

            out = speak(text)
            if not out.get("ok"):
                return
            name = out.get("audio") or ""
            if not name and out.get("audio_url"):
                name = str(out["audio_url"]).rsplit("/", 1)[-1]
            path = resolve_audio_path(str(name)) if name else None
            if path:
                _play_local(path)
        except Exception:
            pass

    threading.Thread(target=_run, name="sindia-briefing-tts", daemon=True).start()


def _notify(user_id: str, title: str, body: str, *, kind: str) -> None:
    try:
        from perception.channels import (
            _event_for_user,
            _load_state,
            _push_alert,
            _save_state,
        )

        st = _load_state()
        _push_alert(st, channel="briefing", title=title, body=body, ref=kind)
        _save_state(st)
        _event_for_user(user_id, f"[briefing] {title} — {body}", "briefing")
    except Exception:
        try:
            from perception.desktop_toast import show_desktop_alert

            show_desktop_alert(title=title, body=body, channel="briefing")
        except Exception:
            pass


def compose_daily_text(
    *,
    goals: list[str] | None = None,
    self_improve: str | None = None,
    veille_seeds: int = 0,
    open_plans: int = 0,
    top_move: str | None = None,
    hitl_created: int | None = None,
) -> str:
    """Phrase courte FR pour toast / TTS."""
    n = len(goals or [])
    parts = [
        f"Briefing du jour : {n} objectif{'s' if n != 1 else ''} en checklist."
    ]
    if top_move:
        parts.append(f"Priorité E[U] : {top_move}.")
    if self_improve:
        short = self_improve.split("(")[0].strip()
        parts.append(f"Auto-amélioration : {short}.")
    if veille_seeds:
        parts.append(f"Veille marché : {veille_seeds} pages en file.")
    if hitl_created is not None:
        if hitl_created > 0:
            parts.append(
                f"{hitl_created} plan{'s' if hitl_created != 1 else ''} HITL "
                "créé{'s' if hitl_created != 1 else ''} (travail détecté)."
            )
        else:
            parts.append("Aucun plan HITL — rien d'actionnable détecté.")
    elif open_plans:
        parts.append(f"{open_plans} plan{'s' if open_plans != 1 else ''} HITL ouverts.")
    else:
        parts.append("Checklist prête ; HITL seulement s'il y a du travail.")
    return " ".join(parts)


def compose_veille_done_text(*, pages: int, max_pages: int) -> str:
    return (
        f"Veille marché : plafond du jour atteint ({pages}/{max_pages} pages). "
        "Candidates en attente de revue HITL."
    )


def status(user_id: str | None = None) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _load()
    u = (st.get("users") or {}).get(uid) or {}
    return {
        "ok": True,
        "active": ACTIVE,
        "tts": TTS_ON,
        "user_id": uid,
        "last": u.get("last"),
        "pending_chat": u.get("pending_chat"),
        "announced_daily": u.get("announced_daily"),
        "announced_veille_done": u.get("announced_veille_done"),
    }


def consume_pending_for_chat(user_id: str | None = None) -> str | None:
    """Texte à injecter une fois dans le prochain CHITCHAT, puis clear."""
    if not ACTIVE:
        return None
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _load()
    users = dict(st.get("users") or {})
    u = dict(users.get(uid) or {})
    text = (u.get("pending_chat") or "").strip()
    if not text:
        return None
    u["pending_chat"] = None
    u["pending_consumed_at"] = datetime.now(timezone.utc).isoformat()
    users[uid] = u
    st["users"] = users
    _save(st)
    return text


def announce(
    user_id: str,
    text: str,
    *,
    kind: str = "daily",
    title: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Diffuse un briefing (toast + alerte + TTS + pending chat)."""
    if not ACTIVE and not force:
        return {"ok": True, "skipped": True, "reason": "inactive"}
    text = (text or "").strip()
    if len(text) < 8:
        return {"ok": False, "error": "texte trop court"}

    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    day = _today()
    st = _load()
    users = dict(st.get("users") or {})
    u = dict(users.get(uid) or {})

    key = f"announced_{kind}"
    if not force and u.get(key) == day:
        return {"ok": True, "deduplique": True, "kind": kind, "day": day}

    if not title:
        if kind == "daily":
            title = "Briefing S.I.N.D.I.A."
        elif kind == "evening":
            title = "Résumé du soir"
        else:
            title = "Veille marché"
    body = text[:480]
    _notify(uid, title, body, kind=kind)
    _speak_async(text[:500])

    u[key] = day
    u["last"] = {
        "kind": kind,
        "text": text,
        "at": datetime.now(timezone.utc).isoformat(),
        "day": day,
    }
    u["pending_chat"] = text
    users[uid] = u
    st["users"] = users
    _save(st)

    return {"ok": True, "kind": kind, "day": day, "text": text, "tts": TTS_ON}


def announce_daily_pack(
    user_id: str,
    *,
    goals: list[str] | None = None,
    self_improve: str | None = None,
    veille_seeds: int = 0,
    open_plans: int = 0,
    hitl_created: int | None = None,
    force: bool = False,
) -> dict[str, Any]:
    top_move = None
    decision: dict[str, Any] | None = None
    try:
        from world.decision import propose_top_action

        # Pas de create_plan : le pack matin a déjà seedé les HITL utiles.
        # On annonce seulement la priorité E[U] sans doubler les plans.
        decision = propose_top_action(user_id, create_plan=False)
        if decision.get("chosen"):
            top_move = str(
                decision.get("summary")
                or decision["chosen"].get("title")
                or ""
            )[:160]
    except Exception as exc:
        decision = {"ok": False, "error": str(exc)}

    text = compose_daily_text(
        goals=goals,
        self_improve=self_improve,
        veille_seeds=veille_seeds,
        open_plans=open_plans,
        top_move=top_move,
        hitl_created=hitl_created,
    )
    out = announce(
        user_id,
        text,
        kind="daily",
        title="Objectifs du jour",
        force=force,
    )
    if isinstance(out, dict):
        out["decision"] = decision
    return out


def announce_veille_done(
    user_id: str,
    *,
    pages: int,
    max_pages: int,
    force: bool = False,
) -> dict[str, Any]:
    text = compose_veille_done_text(pages=pages, max_pages=max_pages)
    return announce(
        user_id,
        text,
        kind="veille_done",
        title="Veille marché",
        force=force,
    )
