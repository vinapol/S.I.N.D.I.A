"""Channels bureau : poll Gmail + Slack → alertes + événements.

État local (ids déjà vus) dans data/channel_watch_state.json.
Branché sur le tick perception via collect_mail_inbox / collect_slack.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_STATE_FILE = _BACKEND / "data" / "channel_watch_state.json"
_MAX_SEEN = 400
_MAX_ALERTS = 80

MAIL_QUERY = os.getenv("CHANNEL_MAIL_QUERY", "is:unread newer_than:2d")
MAIL_MAX = int(os.getenv("CHANNEL_MAIL_MAX", "8"))
SLACK_BOT_TOKEN = (os.getenv("SLACK_BOT_TOKEN") or "").strip()
SLACK_USER_TOKEN = (os.getenv("SLACK_USER_TOKEN") or "").strip()
# Compat : un seul token (user prioritaire pour DM personnels)
SLACK_TOKEN = SLACK_USER_TOKEN or SLACK_BOT_TOKEN
SLACK_CHANNELS = [
    c.strip()
    for c in (os.getenv("SLACK_WATCH_CHANNELS") or "").split(",")
    if c.strip()
]
CHANNELS_USER = os.getenv("CHANNEL_ALERTS_USER_ID", DEFAULT_USER_ID)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state() -> dict[str, Any]:
    if not _STATE_FILE.exists():
        return {"mail_seen": [], "slack_ts": {}, "alerts": []}
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"mail_seen": [], "slack_ts": {}, "alerts": []}
        data.setdefault("mail_seen", [])
        data.setdefault("slack_ts", {})
        data.setdefault("alerts", [])
        return data
    except Exception:
        return {"mail_seen": [], "slack_ts": {}, "alerts": []}


def _save_state(state: dict[str, Any]) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    # trim
    state["mail_seen"] = list(state.get("mail_seen") or [])[-_MAX_SEEN:]
    state["alerts"] = list(state.get("alerts") or [])[-_MAX_ALERTS:]
    _STATE_FILE.write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _push_alert(
    state: dict[str, Any],
    *,
    channel: str,
    title: str,
    body: str,
    ref: str | None = None,
) -> dict[str, Any]:
    alert = {
        "id": str(uuid.uuid4()),
        "channel": channel,
        "title": (title or "")[:200],
        "body": (body or "")[:500],
        "ref": ref,
        "at": _now_iso(),
        "acked": False,
    }
    alerts = list(state.get("alerts") or [])
    alerts.append(alert)
    state["alerts"] = alerts
    # Toast bureau always-on-top (logo) + notify-send
    try:
        from perception.desktop_toast import show_desktop_alert

        show_desktop_alert(
            title=alert["title"],
            body=alert["body"],
            channel=channel,
        )
    except Exception:
        pass
    return alert


def _event_for_user(user_id: str, contenu: str, channel: str) -> None:
    try:
        from memory.events import create_event

        create_event(
            contenu=contenu,
            user_id=user_id,
            source=f"channel:{channel}",
            tags=["channel", channel, "alerte"],
        )
    except Exception:
        pass


def list_alerts(
    *,
    include_acked: bool = False,
    limit: int = 30,
) -> dict[str, Any]:
    state = _load_state()
    alerts = list(state.get("alerts") or [])
    if not include_acked:
        alerts = [a for a in alerts if not a.get("acked")]
    alerts = list(reversed(alerts))[: max(1, int(limit))]
    return {
        "ok": True,
        "count": len(alerts),
        "unacked": sum(1 for a in (state.get("alerts") or []) if not a.get("acked")),
        "alerts": alerts,
        "slack_configured": bool(SLACK_TOKEN),
        "mail_query": MAIL_QUERY,
    }


def ack_alert(alert_id: str) -> dict[str, Any]:
    state = _load_state()
    found = False
    for a in state.get("alerts") or []:
        if a.get("id") == alert_id:
            a["acked"] = True
            found = True
            break
    if not found:
        return {"ok": False, "error": "alerte introuvable"}
    _save_state(state)
    return {"ok": True, "id": alert_id}


def ack_all() -> dict[str, Any]:
    state = _load_state()
    n = 0
    for a in state.get("alerts") or []:
        if not a.get("acked"):
            a["acked"] = True
            n += 1
    _save_state(state)
    return {"ok": True, "acked": n}


def collect_mail_inbox(
    user_id: str,
    capteur: str = "mail_inbox",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Poll Gmail (non lus récents) → alertes pour les nouveaux ids."""
    del seuils, snapshot_fn
    from perception.sensors import _persist

    try:
        from tools.google_api import mail_list

        listed = mail_list(user_id, query=MAIL_QUERY, max_results=MAIL_MAX)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if not listed.get("ok"):
        return {"ok": False, "error": listed.get("error") or "mail_list échoué"}

    state = _load_state()
    seen = set(state.get("mail_seen") or [])
    new_rows = []
    for row in listed.get("data") or []:
        mid = str(row.get("id") or "")
        if not mid or mid in seen:
            continue
        seen.add(mid)
        new_rows.append(row)
        title = row.get("title") or "(sans objet)"
        frm = row.get("from") or "?"
        alert = _push_alert(
            state,
            channel="mail",
            title=f"Mail : {title}",
            body=f"De {frm} — {(row.get('snippet') or '')[:200]}",
            ref=mid,
        )
        _event_for_user(
            user_id,
            f"[mail] {title} — de {frm}",
            "mail",
        )
        del alert

    state["mail_seen"] = list(seen)[-_MAX_SEEN:]
    state["mail_last_poll"] = _now_iso()
    _save_state(state)

    n_new = float(len(new_rows))
    lignes = [
        {
            "metrique": "mail_inbox_checked",
            "valeur": float(listed.get("count") or 0),
            "unite": "",
            "anomalie": False,
        },
        {
            "metrique": "mail_inbox_new",
            "valeur": n_new,
            "unite": "",
            "anomalie": n_new > 0,
        },
    ]
    out = _persist(user_id, capteur, lignes)
    out["new"] = [
        {"id": r.get("id"), "title": r.get("title"), "from": r.get("from")}
        for r in new_rows
    ]
    return out


def _slack_api(method: str, token: str, params: dict | None = None) -> dict[str, Any]:
    q = urllib.parse.urlencode(params or {})
    url = f"https://slack.com/api/{method}" + (f"?{q}" if q else "")
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "SINDIA-channels",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="ignore")[:300]
        return {"ok": False, "error": f"HTTP {e.code}: {err}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if not data.get("ok"):
        return {"ok": False, "error": data.get("error") or "slack api error", "raw": data}
    return data


def _slack_list_targets(
    token: str,
    *,
    include_channels: bool,
    include_dms: bool,
) -> tuple[list[dict[str, str]], str | None]:
    """Liste des cibles {id, kind, token}. kind = channel|dm|group_dm."""
    if not token:
        return [], "token vide"

    errors: list[str] = []
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(cid: str, kind: str) -> None:
        if not cid or cid in seen:
            return
        seen.add(cid)
        found.append({"id": cid, "kind": kind, "token": token})

    if SLACK_CHANNELS and include_channels:
        for cid in SLACK_CHANNELS:
            _add(cid, "channel")
        return found, None

    types: list[str] = []
    if include_channels:
        types.extend(["public_channel", "private_channel"])
    if include_dms:
        types.extend(["im", "mpim"])
    if not types:
        return [], None

    type_str = ",".join(types)

    # users.conversations = ce dont le token est membre (DM inclus)
    data = _slack_api(
        "users.conversations",
        token,
        {
            "types": type_str,
            "exclude_archived": "true",
            "limit": "100",
        },
    )
    if data.get("ok"):
        for c in data.get("channels") or []:
            cid = str(c.get("id") or "")
            if c.get("is_im"):
                _add(cid, "dm")
            elif c.get("is_mpim"):
                _add(cid, "group_dm")
            elif include_channels and c.get("is_member"):
                _add(cid, "channel")
    else:
        errors.append(f"users.conversations:{data.get('error') or 'fail'}")

    # Fallback canaux : uniquement ceux où le bot est membre
    if include_channels and not any(t["kind"] == "channel" for t in found):
        data = _slack_api(
            "conversations.list",
            token,
            {
                "types": "public_channel,private_channel",
                "exclude_archived": "true",
                "limit": "100",
            },
        )
        if data.get("ok"):
            for c in data.get("channels") or []:
                if c.get("is_member"):
                    _add(str(c.get("id") or ""), "channel")
        else:
            errors.append(f"conversations.list:{data.get('error') or 'fail'}")

    if found:
        return found[:40], None

    err = "; ".join(errors) if errors else "aucune conversation"
    if "missing_scope" in err:
        err += (
            " — scopes bot: channels:read/history, groups:*, im:*, mpim:* ; "
            "pour tes DM perso: User Token OAuth (xoxp) + mêmes scopes User"
        )
    return [], err


def _slack_discover_all() -> tuple[list[dict[str, str]], str | None]:
    """Bot = salons (+ DM au bot) ; User token = DM personnels."""
    targets: list[dict[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()

    def _merge(items: list[dict[str, str]]) -> None:
        for t in items:
            cid = t["id"]
            if cid in seen:
                continue
            seen.add(cid)
            targets.append(t)

    if SLACK_BOT_TOKEN:
        bot_t, bot_err = _slack_list_targets(
            SLACK_BOT_TOKEN, include_channels=True, include_dms=True
        )
        if bot_err:
            errors.append(f"bot:{bot_err}")
        _merge(bot_t)

    if SLACK_USER_TOKEN:
        # DM / MPIM du compte Moïse (messages qui lui sont adressés en direct)
        user_t, user_err = _slack_list_targets(
            SLACK_USER_TOKEN, include_channels=False, include_dms=True
        )
        if user_err:
            errors.append(f"user:{user_err}")
        _merge(user_t)
    elif not SLACK_BOT_TOKEN and SLACK_TOKEN:
        t, err = _slack_list_targets(
            SLACK_TOKEN, include_channels=True, include_dms=True
        )
        if err:
            errors.append(err)
        _merge(t)

    if targets:
        return targets, None
    return [], "; ".join(errors) if errors else "aucun canal Slack accessible"


def collect_slack(
    user_id: str,
    capteur: str = "slack",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Poll Slack (salons + DM) → alertes."""
    del seuils, snapshot_fn
    from perception.sensors import _persist

    if not SLACK_TOKEN:
        return {
            "ok": False,
            "skipped": True,
            "error": "SLACK_BOT_TOKEN / SLACK_USER_TOKEN absent (.env)",
        }

    targets, discover_err = _slack_discover_all()
    state = _load_state()
    slack_ts: dict[str, str] = dict(state.get("slack_ts") or {})
    new_count = 0
    samples: list[dict] = []
    hist_errors: list[str] = []
    channel_ids = [t["id"] for t in targets]

    if not targets:
        lignes = [
            {
                "metrique": "slack_channels",
                "valeur": 0.0,
                "unite": "",
                "anomalie": False,
            },
            {
                "metrique": "slack_new",
                "valeur": 0.0,
                "unite": "",
                "anomalie": False,
            },
            {
                "metrique": "codeur_offers_new",
                "valeur": 0.0,
                "unite": "",
                "anomalie": False,
            },
        ]
        try:
            out = _persist(user_id, capteur, lignes)
        except Exception as exc:
            out = {"ok": False, "error": f"persist: {exc}"}
        out["ok"] = False
        out["error"] = discover_err or out.get("error") or "aucun canal Slack accessible"
        out["new"] = []
        return out

    for t in targets:
        cid = t["id"]
        token = t["token"]
        kind = t.get("kind") or "channel"
        params: dict[str, str] = {"channel": cid, "limit": "5"}
        oldest = slack_ts.get(cid)
        if oldest:
            params["oldest"] = oldest
        hist = _slack_api("conversations.history", token, params)
        if not hist.get("ok"):
            hist_errors.append(f"{cid}:{hist.get('error') or 'fail'}")
            continue
        msgs = hist.get("messages") or []
        msgs_sorted = sorted(msgs, key=lambda m: float(m.get("ts") or 0))
        max_ts = slack_ts.get(cid) or "0"
        for m in msgs_sorted:
            ts = str(m.get("ts") or "")
            if not ts:
                continue
            if oldest and float(ts) <= float(oldest) + 1e-6:
                continue
            text = (m.get("text") or "").strip()
            if not text:
                continue
            if float(ts) > float(max_ts):
                max_ts = ts
            if not oldest:
                continue
            new_count += 1
            user = m.get("user") or m.get("username") or "?"
            if kind in ("dm", "group_dm"):
                title = "Slack · message direct"
            else:
                title = f"Slack #{cid[:8]}…"
            _push_alert(
                state,
                channel="slack",
                title=title,
                body=f"{user}: {text[:240]}",
                ref=f"{cid}:{ts}",
            )
            _event_for_user(user_id, f"[slack] {user}: {text[:180]}", "slack")
            samples.append(
                {
                    "channel": cid,
                    "kind": kind,
                    "ts": ts,
                    "text": text[:120],
                    "ref": f"{cid}:{ts}",
                    "full_text": text,
                }
            )
        slack_ts[cid] = max_ts

    state["slack_ts"] = slack_ts
    state["slack_last_poll"] = _now_iso()
    _save_state(state)

    # Pipeline Codeur IT : Slack → Texer pitch → notif lien (opt-in)
    codeur_pipe: dict[str, Any] | None = None
    try:
        from world.slack_codeur import ACTIVE as _CODEUR_ON
        from world.slack_codeur import process_slack_batch

        if _CODEUR_ON and samples:
            codeur_pipe = process_slack_batch(
                [
                    {
                        "text": s.get("full_text") or s.get("text") or "",
                        "channel": s.get("channel"),
                        "ts": s.get("ts"),
                        "ref": s.get("ref"),
                    }
                    for s in samples
                ]
            )
    except Exception as exc:
        codeur_pipe = {"ok": False, "error": str(exc)}

    n_offers = 0
    if isinstance(codeur_pipe, dict):
        n_offers = int(codeur_pipe.get("processed") or 0)

    lignes = [
        {
            "metrique": "slack_channels",
            "valeur": float(len(channel_ids)),
            "unite": "",
            "anomalie": False,
        },
        {
            "metrique": "slack_new",
            "valeur": float(new_count),
            "unite": "",
            "anomalie": new_count > 0,
        },
        {
            "metrique": "codeur_offers_new",
            "valeur": float(n_offers),
            "unite": "",
            "anomalie": n_offers > 0,
        },
    ]
    try:
        out = _persist(user_id, capteur, lignes)
    except Exception as exc:
        # Ne pas perdre le pipeline Codeur si Postgres est down
        out = {
            "ok": True,
            "persist_error": str(exc)[:240],
            "n": len(lignes),
        }
    out["new"] = [
        {k: v for k, v in s.items() if k != "full_text"} for s in samples[:10]
    ]
    out["channels"] = channel_ids
    if codeur_pipe is not None:
        out["codeur_pipeline"] = codeur_pipe
    # Erreurs partielles (ex. salon sans invite) : OK si au moins une cible a marché
    ok_targets = len(channel_ids) - len(hist_errors)
    if hist_errors:
        out["history_errors"] = hist_errors[:8]
    if ok_targets <= 0 and hist_errors:
        out["ok"] = False
        out["error"] = "; ".join(hist_errors[:3])
    return out
