"""Phase 11 — capteurs logiciels (sans hardware IoT).

Chaque collect_* écrit dans `mesures` via `enregistrer_metriques` et retourne
le même shape que `collect_machine` pour le tick perception.
"""

from __future__ import annotations

import os
import socket
import time
import urllib.request
from datetime import datetime, timezone

from db import get_connection
from core.identity import DEFAULT_USER_ID

# Évite l'import circulaire avec perception.engine (tick enregistre ces capteurs).
SYSTEM_USER_ID = os.getenv("PERCEPTION_SYSTEM_USER_ID", "sindia-system")
METEO_ENABLED = os.getenv("METEO_SENSOR_ENABLED", "0") in ("1", "true", "yes", "on")
RESEAU_TARGET = os.getenv("RESEAU_SENSOR_URL", "https://1.1.1.1")
RESEAU_TIMEOUT_S = float(os.getenv("RESEAU_SENSOR_TIMEOUT_S", "2.5"))


def enregistrer_metriques(
    conn,
    user_id: str,
    capteur: str,
    lignes: list[dict],
) -> int:
    """Insère des mesures arbitraires [{metrique, valeur, unite, anomalie}]."""
    n = 0
    for L in lignes:
        conn.execute(
            """
            INSERT INTO mesures (user_id, capteur, metrique, valeur, unite, anomalie)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                capteur,
                L["metrique"],
                float(L["valeur"]),
                L.get("unite") or "",
                bool(L.get("anomalie")),
            ),
        )
        n += 1
    from perception.engine import purge_mesures

    purge_mesures(conn, user_id)
    return n


def _seuils_map(seuils: dict | None) -> dict:
    return dict(seuils or {})


def _flag(valeur: float, metrique: str, seuils: dict, sens: str = ">") -> bool:
    if metrique not in seuils:
        return False
    s = float(seuils[metrique])
    v = float(valeur)
    if sens == ">":
        return v > s
    if sens == ">=":
        return v >= s
    if sens == "<":
        return v < s
    return False


def collect_horloge(
    user_id: str,
    capteur: str = "horloge",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Métriques civiles 0/1 : nuit, weekend, heure_bureau."""
    now = datetime.now().astimezone()
    heure = now.hour
    weekday = now.weekday()  # 0=lundi
    nuit = 1.0 if heure < 6 or heure >= 22 else 0.0
    weekend = 1.0 if weekday >= 5 else 0.0
    bureau = 1.0 if (9 <= heure < 18 and weekday < 5) else 0.0
    seuils = _seuils_map(seuils)
    lignes = [
        {"metrique": "nuit", "valeur": nuit, "unite": "bool", "anomalie": False},
        {"metrique": "weekend", "valeur": weekend, "unite": "bool", "anomalie": False},
        {
            "metrique": "heure_bureau",
            "valeur": bureau,
            "unite": "bool",
            # seuil job 0 → bureau=1 déclenche le pack quotidien
            "anomalie": _flag(bureau, "heure_bureau", seuils)
            or (bureau > 0 and "heure_bureau" not in seuils),
        },
        {
            "metrique": "heure",
            "valeur": float(heure),
            "unite": "h",
            "anomalie": _flag(heure, "heure", seuils),
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_sindia(
    user_id: str,
    capteur: str = "sindia",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Méta-monde interne SINDIA (files, faits, snippets, règles)."""
    seuils = _seuils_map(seuils)
    owner = user_id if user_id != SYSTEM_USER_ID else os.getenv(
        "CONSOLIDATION_USER_ID", DEFAULT_USER_ID
    )
    conn = get_connection()
    try:
        pending = _scalar(
            conn,
            "SELECT COUNT(*) FROM relation_candidates WHERE user_id=%s AND statut='pending'",
            (owner,),
        )
        faits_h = _scalar(
            conn,
            """
            SELECT COUNT(*) FROM facts
            WHERE user_id=%s AND created_at >= CURRENT_TIMESTAMP - interval '1 hour'
            """,
            (owner,),
        )
        snippets = _scalar(
            conn,
            "SELECT COUNT(*) FROM code_snippets WHERE user_id=%s AND verdict='passed'",
            (owner,),
        )
        consol_pending = _scalar(
            conn,
            """
            SELECT COUNT(*) FROM consolidation_proposals
            WHERE user_id=%s AND statut='pending'
            """,
            (owner,),
        )
        conf_moy = _scalar(
            conn,
            """
            SELECT COALESCE(AVG(confiance), 0) FROM causal_rules
            WHERE user_id=%s AND active
            """,
            (owner,),
        )
        # Phase 5 — mails utiles en attente de triage HITL
        try:
            mail_utile = _scalar(
                conn,
                """
                SELECT COUNT(*) FROM mail_triage
                WHERE user_id=%s AND statut='pending' AND guess='utile'
                """,
                (owner,),
            )
        except Exception:
            mail_utile = 0.0
        try:
            from world.daily_objectives import count_open_plans

            daily_open = float(count_open_plans(owner))
        except Exception:
            daily_open = 0.0
    finally:
        conn.close()

    lignes = [
        {
            "metrique": "candidates_pending",
            "valeur": float(pending),
            "unite": "",
            "anomalie": _flag(pending, "candidates_pending", seuils),
        },
        {
            "metrique": "faits_par_heure",
            "valeur": float(faits_h),
            "unite": "",
            "anomalie": _flag(faits_h, "faits_par_heure", seuils),
        },
        {
            "metrique": "snippets_passed",
            "valeur": float(snippets),
            "unite": "",
            "anomalie": False,
        },
        {
            "metrique": "consol_pending",
            "valeur": float(consol_pending),
            "unite": "",
            "anomalie": _flag(consol_pending, "consol_pending", seuils),
        },
        {
            "metrique": "confiance_regles_moy",
            "valeur": round(float(conf_moy), 3),
            "unite": "",
            "anomalie": _flag(conf_moy, "confiance_regles_moy", seuils, sens="<"),
        },
        {
            "metrique": "mail_utile_pending",
            "valeur": float(mail_utile),
            "unite": "",
            # seuil job défaut 0 → toute file utile déclenche
            "anomalie": _flag(mail_utile, "mail_utile_pending", seuils)
            or (mail_utile > 0 and "mail_utile_pending" not in seuils),
        },
        {
            "metrique": "daily_objectives_open",
            "valeur": float(daily_open),
            "unite": "",
            "anomalie": _flag(daily_open, "daily_objectives_open", seuils)
            or (daily_open > 0 and "daily_objectives_open" not in seuils),
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_session(
    user_id: str,
    capteur: str = "session",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Activité chat récente (messages / 10 min)."""
    seuils = _seuils_map(seuils)
    owner = user_id if user_id != SYSTEM_USER_ID else os.getenv(
        "CONSOLIDATION_USER_ID", DEFAULT_USER_ID
    )
    conn = get_connection()
    try:
        # turns est un JSONB dans conversations (pas de table turns séparée).
        rows = conn.execute(
            """
            SELECT turns FROM conversations
            WHERE user_id = %s
              AND updated_at >= CURRENT_TIMESTAMP - interval '10 minutes'
            """,
            (owner,),
        ).fetchall()
    finally:
        conn.close()

    import json

    msgs = 0
    chitchat = 0
    for r in rows or []:
        turns = r["turns"] if isinstance(r, dict) else r[0]
        if isinstance(turns, str):
            try:
                turns = json.loads(turns)
            except Exception:
                turns = []
        for t in turns or []:
            msgs += 1
            intent = (t.get("intent") if isinstance(t, dict) else None) or ""
            if intent in ("", "CHITCHAT"):
                chitchat += 1

    lignes = [
        {
            "metrique": "messages_10m",
            "valeur": float(msgs),
            "unite": "",
            "anomalie": _flag(msgs, "messages_10m", seuils),
        },
        {
            "metrique": "chitchat_10m",
            "valeur": float(chitchat),
            "unite": "",
            "anomalie": False,
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_reseau(
    user_id: str,
    capteur: str = "reseau",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Sonde HTTP : latence_ms + reachable (0/1)."""
    seuils = _seuils_map(seuils)
    latence = -1.0
    reachable = 0.0
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(RESEAU_TARGET, method="HEAD")
        with urllib.request.urlopen(req, timeout=RESEAU_TIMEOUT_S) as resp:
            _ = resp.status
        latence = round((time.monotonic() - t0) * 1000.0, 1)
        reachable = 1.0
    except Exception:
        try:
            # Fallback TCP DNS Cloudflare
            t0 = time.monotonic()
            sock = socket.create_connection(("1.1.1.1", 53), timeout=RESEAU_TIMEOUT_S)
            sock.close()
            latence = round((time.monotonic() - t0) * 1000.0, 1)
            reachable = 1.0
        except Exception:
            latence = round(RESEAU_TIMEOUT_S * 1000.0, 1)
            reachable = 0.0

    lignes = [
        {
            "metrique": "latence_ms",
            "valeur": latence,
            "unite": "ms",
            "anomalie": reachable == 0.0
            or _flag(latence, "latence_ms", seuils),
        },
        {
            "metrique": "reachable",
            "valeur": reachable,
            "unite": "bool",
            "anomalie": reachable < 0.5,
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_meteo(
    user_id: str,
    capteur: str = "meteo",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Open-Meteo (kill-switch METEO_SENSOR_ENABLED=1)."""
    if not METEO_ENABLED:
        return {"ok": False, "error": "METEO_SENSOR_ENABLED non actif", "skipped": True}

    import json

    seuils = _seuils_map(seuils)
    lat = os.getenv("METEO_LAT", "48.8566")
    lon = os.getenv("METEO_LON", "2.3522")
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,precipitation"
    )
    try:
        with urllib.request.urlopen(url, timeout=4.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cur = data.get("current") or {}
        temp = float(cur.get("temperature_2m") or 0.0)
        precip = float(cur.get("precipitation") or 0.0)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    lignes = [
        {
            "metrique": "temperature_c",
            "valeur": temp,
            "unite": "C",
            "anomalie": _flag(temp, "temperature_c", seuils),
        },
        {
            "metrique": "precipitation_mm",
            "valeur": precip,
            "unite": "mm",
            "anomalie": _flag(precip, "precipitation_mm", seuils),
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_agenda(
    user_id: str,
    capteur: str = "agenda",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Agenda du jour + événements dans les 2 prochaines heures."""
    del snapshot_fn
    seuils = _seuils_map(seuils)
    owner = user_id if user_id != SYSTEM_USER_ID else os.getenv(
        "CONSOLIDATION_USER_ID", DEFAULT_USER_ID
    )
    today = 0.0
    soon = 0.0
    try:
        from datetime import datetime, timedelta, timezone
        from zoneinfo import ZoneInfo

        from tools.google_api import agenda_list

        listed = agenda_list(owner, days=1)
        if listed.get("ok"):
            rows = listed.get("data") or []
            today = float(len(rows))
            tz = ZoneInfo(os.getenv("GOOGLE_TZ", "Europe/Paris"))
            now = datetime.now(timezone.utc).astimezone(tz)
            horizon = now + timedelta(hours=2)
            for it in rows:
                raw = it.get("start") or ""
                try:
                    if len(str(raw)) <= 10:
                        # journée entière → compte comme « bientôt » le matin
                        start = datetime.fromisoformat(str(raw)).replace(
                            hour=9, minute=0, tzinfo=tz
                        )
                    else:
                        start = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                        if start.tzinfo is None:
                            start = start.replace(tzinfo=tz)
                        start = start.astimezone(tz)
                    if now <= start <= horizon:
                        soon += 1.0
                except Exception:
                    continue
        elif listed.get("error"):
            # Pas d'OAuth / Google off → métriques à 0, pas d'échec dur
            pass
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    lignes = [
        {
            "metrique": "agenda_events_today",
            "valeur": today,
            "unite": "",
            "anomalie": _flag(today, "agenda_events_today", seuils)
            or (today > 0 and "agenda_events_today" not in seuils),
        },
        {
            "metrique": "agenda_soon_h",
            "valeur": soon,
            "unite": "",
            "anomalie": _flag(soon, "agenda_soon_h", seuils)
            or (soon > 0 and "agenda_soon_h" not in seuils),
        },
    ]
    return _persist(user_id, capteur, lignes)


def collect_mail_replies(
    user_id: str,
    capteur: str = "mail_replies",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Sync Gmail : marque les fils suivis dès qu'une réponse arrive."""
    del seuils, snapshot_fn  # signature uniforme des capteurs
    try:
        from memory.mail_threads import sync_replies

        sync = sync_replies(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if not sync.get("ok"):
        return {"ok": False, "error": sync.get("error") or "sync impossible"}

    replied = float(sync.get("replied") or 0)
    checked = float(sync.get("checked") or 0)
    lignes = [
        {
            "metrique": "mail_threads_checked",
            "valeur": checked,
            "unite": "",
            "anomalie": False,
        },
        {
            "metrique": "mail_replies_found",
            "valeur": replied,
            "unite": "",
            # Anomalie informative si au moins une réponse (signale le journal)
            "anomalie": replied > 0,
        },
    ]
    out = _persist(user_id, capteur, lignes)
    out["sync"] = {
        "checked": sync.get("checked"),
        "replied": sync.get("replied"),
        "data": sync.get("data") or [],
    }
    # Alerte channel si nouvelles réponses sur fils suivis
    if replied > 0:
        try:
            from perception.channels import _load_state, _push_alert, _save_state, _event_for_user

            state = _load_state()
            for row in sync.get("data") or []:
                subj = row.get("subject") or row.get("title") or "réponse mail"
                _push_alert(
                    state,
                    channel="mail",
                    title=f"Réponse : {subj}",
                    body=str(row.get("snippet") or row.get("from") or "")[:300],
                    ref=str(row.get("id") or row.get("thread_id") or ""),
                )
                _event_for_user(user_id, f"[mail] réponse — {subj}", "mail")
            _save_state(state)
        except Exception:
            pass
    return out


def _scalar(conn, sql: str, params: tuple) -> float:
    row = conn.execute(sql, params).fetchone()
    if not row:
        return 0.0
    if isinstance(row, dict):
        return float(next(iter(row.values())))
    return float(row[0])


def _persist(user_id: str, capteur: str, lignes: list[dict]) -> dict:
    from perception.engine import anomalie_nouvelle

    anomalies = [L for L in lignes if L.get("anomalie")]
    evenements: list[str] = []
    conn = get_connection()
    try:
        nouvelles = [
            a
            for a in anomalies
            if anomalie_nouvelle(conn, user_id, capteur, a["metrique"])
        ]
        n = enregistrer_metriques(conn, user_id, capteur, lignes)
        conn.commit()
        if nouvelles:
            from memory.events import create_event

            for a in nouvelles:
                rep = create_event(
                    contenu=(
                        f"anomalie {capteur} : {a['metrique']} = {a['valeur']}"
                        f" {a.get('unite') or ''}".rstrip()
                    ),
                    user_id=SYSTEM_USER_ID,
                    source=f"capteur:{capteur}",
                    tags=["perception", capteur],
                    metrique=a["metrique"],
                    valeur=a["valeur"],
                    unite=a.get("unite") or "",
                    conn=conn,
                )
                if rep.get("ok"):
                    evenements.append(rep["data"]["id"])
            conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()

    return {
        "ok": True,
        "capteur": capteur,
        "mesures": len(lignes),
        "anomalies": anomalies,
        "evenements": evenements,
        "at": datetime.now(timezone.utc).isoformat(),
    }
