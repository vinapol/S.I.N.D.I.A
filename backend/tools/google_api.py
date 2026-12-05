"""Intégrations Google — Gmail + Agenda (tools `agenda_*`, `mail_*`).

OAuth « application de bureau » installé sur la machine :
  1. Google Cloud Console → créer un projet → activer Gmail API + Calendar API
  2. Écran de consentement (type Externe, mode test) → ajouter ton compte
  3. Identifiants → OAuth client ID → Application de bureau → télécharger le
     JSON → `backend/credentials.json` (ignoré par git)
  4. Autorisation une fois pour toutes :
       ../.venv/bin/python tools/google_oauth.py
     → navigateur → le token est caché dans backend/data/google_token.json

Env (backend/.env) :
  GOOGLE_INTEGRATIONS=1    0 pour couper sans désinstaller
  GOOGLE_CREDENTIALS_FILE  chemin du credentials.json
  GOOGLE_TOKEN_FILE        chemin du token (cache)
  GOOGLE_CALENDAR_ID       agenda ciblé (défaut : primary)
  GOOGLE_TZ                fuseau des événements (défaut : Europe/Paris)

Sans credentials.json ni token, les tools répondent ok=False avec un message
d'installation — ils n'interrompent jamais l'app.
"""

from __future__ import annotations

import base64
import os
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

GOOGLE_INTEGRATIONS = os.getenv("GOOGLE_INTEGRATIONS", "1") == "1"
CREDENTIALS_FILE = Path(
    os.getenv(
        "GOOGLE_CREDENTIALS_FILE",
        str(Path(__file__).parent.parent / "credentials.json"),
    )
)
TOKEN_FILE = Path(
    os.getenv(
        "GOOGLE_TOKEN_FILE",
        str(Path(__file__).parent.parent / "data" / "google_token.json"),
    )
)
CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")
TZ = os.getenv("GOOGLE_TZ", "Europe/Paris")

SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    # modify remplace readonly (lecture + labels / archive) ; send reste séparé
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

_SETUP = (
    "Google non configuré — suivre backend/tools/google_api.py : "
    "credentials.json dans backend/ puis ../.venv/bin/python tools/google_oauth.py"
)
_REAUTH = (
    "Autorisation Google expirée — relancer ../.venv/bin/python tools/google_oauth.py"
)

_services: dict[str, Any] = {}


def _friendly_google_error(exc: BaseException, *, what: str) -> str:
    """Message court pour le chat (pas le dump HttpError brut)."""
    text = str(exc)
    low = text.lower()
    if "accessnotconfigured" in low or "has not been used" in low or "is disabled" in low:
        if "calendar" in low:
            return (
                f"{what} : API Google Calendar désactivée sur le projet Cloud. "
                "Active-la ici puis réessaie : "
                "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com"
            )
        if "gmail" in low:
            return (
                f"{what} : API Gmail désactivée sur le projet Cloud. "
                "Active-la ici puis réessaie : "
                "https://console.cloud.google.com/apis/library/gmail.googleapis.com"
            )
        return (
            f"{what} : une API Google n'est pas activée sur le projet Cloud "
            "(Console → APIs et services → Bibliothèque)."
        )
    if "invalid_grant" in low or "token has been expired" in low or "revoked" in low:
        return f"{what} : {_REAUTH}"
    if "403" in text and "insufficient" in low:
        return (
            f"{what} : droits OAuth insuffisants — "
            "relancer ../.venv/bin/python tools/google_oauth.py"
        )
    # Tronque le reste (évite le pavé JSON dans le chat)
    short = text.replace("\n", " ").strip()
    if len(short) > 180:
        short = short[:177] + "…"
    return f"{what} : {short}"


def _credentials():
    """Credentials valides (rafraîchis si possible), None sinon."""
    from google.oauth2.credentials import Credentials

    if not CREDENTIALS_FILE.is_file() or not TOKEN_FILE.is_file():
        return None, _SETUP
    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    except Exception:
        return None, _REAUTH
    if creds.valid:
        return creds, None
    if creds.refresh_token:
        try:
            from google.auth.transport.requests import Request

            creds.refresh(Request())
        except Exception:
            return None, _REAUTH
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json())
        return creds, None
    return None, _REAUTH


def _get_service(api: str, version: str):
    """Service Google API en cache, ou (None, message de configuration)."""
    key = f"{api}/{version}"
    if key in _services:
        return _services[key], None
    creds, err = _credentials()
    if creds is None:
        return None, err
    from googleapiclient.discovery import build

    try:
        service = build(api, version, credentials=creds, cache_discovery=False)
    except Exception as e:
        return None, f"connexion Google impossible : {e}"
    _services[key] = service
    return service, None


# ---------------------------------------------------------------------- agenda


def agenda_list(user_id: str, days: int = 1, from_date: str | None = None) -> dict:
    """Événements de l'agenda pour [from_date|maintenant, +days jours]."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("calendar", "v3")
    if service is None:
        return {"ok": False, "error": err}

    try:
        tz = ZoneInfo(TZ)
        if from_date:
            start = datetime.fromisoformat(str(from_date)).replace(tzinfo=tz)
        else:
            start = datetime.now(timezone.utc).astimezone(tz)
        span = max(1, min(int(days or 1), 30))
        end = start + timedelta(days=span)
        res = (
            service.events()
            .list(
                calendarId=CALENDAR_ID,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=50,
            )
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": _friendly_google_error(e, what="agenda inaccessible")}

    rows = [
        {
            "summary": it.get("summary") or "(sans titre)",
            "start": (it.get("start") or {}).get("dateTime")
            or (it.get("start") or {}).get("date"),
            "end": (it.get("end") or {}).get("dateTime")
            or (it.get("end") or {}).get("date"),
            "location": it.get("location") or "",
            "id": it.get("id") or "",
        }
        for it in res.get("items", [])
    ]
    return {"ok": True, "user_id": user_id, "count": len(rows), "data": rows}


def agenda_create(
    user_id: str,
    title: str,
    start: str,
    end: str | None = None,
    minutes: int = 60,
    location: str | None = None,
) -> dict:
    """Crée un événement. start/end : ISO (« 2026-11-21T15:00:00 ») ; date seule → journée."""
    from datetime import datetime, timedelta

    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("calendar", "v3")
    if service is None:
        return {"ok": False, "error": err}
    if not (title or "").strip():
        return {"ok": False, "error": "titre d'événement requis"}
    try:
        start_dt = datetime.fromisoformat(str(start))
    except ValueError:
        return {"ok": False, "error": "start doit être une date/heure ISO", "title": title}

    if len(str(start)) <= 10:  # 2026-11-21 → événement d'une journée
        body_event: dict[str, Any] = {
            "summary": title.strip(),
            "start": {"date": start_dt.date().isoformat(), "timeZone": TZ},
            "end": {"date": (start_dt + timedelta(days=1)).date().isoformat(), "timeZone": TZ},
        }
    else:
        end_dt = (
            datetime.fromisoformat(str(end))
            if end
            else start_dt + timedelta(minutes=max(5, int(minutes or 60)))
        )
        body_event = {
            "summary": title.strip(),
            "start": {"dateTime": start_dt.isoformat(), "timeZone": TZ},
            "end": {"dateTime": end_dt.isoformat(), "timeZone": TZ},
        }
    if location:
        body_event["location"] = location

    try:
        created = service.events().insert(calendarId=CALENDAR_ID, body=body_event).execute()
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_google_error(e, what="création agenda impossible"),
            "title": title,
        }

    created_start = (created.get("start") or {}).get("dateTime") or (created.get("start") or {}).get("date")
    return {
        "ok": True,
        "user_id": user_id,
        "id": created.get("id") or "",
        "title": created.get("summary") or title,
        "start": created_start,
        "link": created.get("htmlLink") or "",
    }


def agenda_get(user_id: str, event_id: str) -> dict:
    """Lit un événement par id. ``found`` est faux s'il n'est plus dans l'agenda."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    eid = (event_id or "").strip()
    if not eid:
        return {"ok": False, "error": "id d'événement requis"}
    service, err = _get_service("calendar", "v3")
    if service is None:
        return {"ok": False, "error": err}
    try:
        ev = service.events().get(calendarId=CALENDAR_ID, eventId=eid).execute()
    except Exception as e:
        text = str(e).lower()
        if "404" in text or "not found" in text or "notfound" in text:
            return {"ok": True, "user_id": user_id, "id": eid, "found": False}
        return {"ok": False, "error": _friendly_google_error(e, what="lecture agenda"), "id": eid}
    if (ev.get("status") or "") == "cancelled":
        return {"ok": True, "user_id": user_id, "id": eid, "found": False}
    start = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date") or ""
    return {
        "ok": True,
        "user_id": user_id,
        "found": True,
        "id": ev.get("id") or eid,
        "title": ev.get("summary") or "",
        "start": start,
    }


def agenda_delete(user_id: str, event_id: str) -> dict:
    """Supprime un événement par id. Ne touche pas aux autres."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    eid = (event_id or "").strip()
    if not eid:
        return {"ok": False, "error": "id d'événement requis"}
    service, err = _get_service("calendar", "v3")
    if service is None:
        return {"ok": False, "error": err}
    try:
        service.events().delete(calendarId=CALENDAR_ID, eventId=eid).execute()
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_google_error(e, what="suppression agenda"),
            "id": eid,
        }
    return {"ok": True, "user_id": user_id, "id": eid}


# ------------------------------------------------------------------------ mail


def mail_list(user_id: str, query: str | None = None, max_results: int = 5) -> dict:
    """Derniers mails (Gmail). query : recherche Gmail (« from:x has:attachment »).

    Paginé jusqu'à ``max_results`` (plafond 500) — pour l'entraînement triage.
    """
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    n = max(1, min(int(max_results or 5), 500))

    try:
        rows = []
        page_token = None
        q = (query or "").strip() or None
        while len(rows) < n:
            batch = min(100, n - len(rows))  # Gmail list page size ≤ 100
            req = {
                "userId": "me",
                "q": q,
                "maxResults": batch,
            }
            if page_token:
                req["pageToken"] = page_token
            listed = service.users().messages().list(**req).execute() or {}
            msgs = listed.get("messages") or []
            if not msgs:
                break
            for msg in msgs:
                if len(rows) >= n:
                    break
                mid = (msg or {}).get("id")
                if not mid:
                    continue
                meta = (
                    service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=mid,
                        format="metadata",
                        metadataHeaders=[
                            "Subject",
                            "From",
                            "Date",
                            "List-Unsubscribe",
                            "Precedence",
                            "X-Mailer",
                        ],
                    )
                    .execute()
                )
                headers = {
                    h["name"]: h["value"]
                    for h in meta.get("payload", {}).get("headers", [])
                }
                rows.append(
                    {
                        "id": mid,
                        "thread_id": meta.get("threadId")
                        or (msg or {}).get("threadId")
                        or "",
                        "from": headers.get("From", ""),
                        "date": headers.get("Date", ""),
                        "title": headers.get("Subject", "(sans objet)"),
                        "snippet": (meta.get("snippet") or "")[:200],
                        "label_ids": list(meta.get("labelIds") or []),
                        "list_unsubscribe": headers.get("List-Unsubscribe", ""),
                        "precedence": headers.get("Precedence", ""),
                    }
                )
            page_token = listed.get("nextPageToken")
            if not page_token:
                break
    except Exception as e:
        return {"ok": False, "error": f"mail inaccessible : {_friendly_google_error(e, what='mail')}"}

    return {"ok": True, "user_id": user_id, "query": query or "", "count": len(rows), "data": rows}


def mail_ensure_label(name: str) -> dict:
    """Crée (si besoin) un label Gmail utilisateur ; retourne son id."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    label_name = (name or "").strip()
    if not label_name:
        return {"ok": False, "error": "nom de label requis"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}

    def _find() -> dict | None:
        listed = service.users().labels().list(userId="me").execute()
        want = label_name.casefold()
        for lab in listed.get("labels") or []:
            n = lab.get("name") or ""
            if n == label_name or n.casefold() == want:
                return {"ok": True, "id": lab.get("id"), "name": n, "created": False}
        return None

    try:
        hit = _find()
        if hit:
            return hit
        try:
            created = (
                service.users()
                .labels()
                .create(
                    userId="me",
                    body={
                        "name": label_name,
                        "labelListVisibility": "labelShow",
                        "messageListVisibility": "show",
                    },
                )
                .execute()
            )
            return {
                "ok": True,
                "id": created.get("id"),
                "name": label_name,
                "created": True,
            }
        except Exception as create_exc:
            # 409 « Label name exists or conflicts » → re-liste (race / casse)
            text = str(create_exc).lower()
            if "409" in text or "exists" in text or "conflict" in text:
                hit = _find()
                if hit:
                    return hit
            raise create_exc
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_google_error(e, what="label Gmail"),
        }


def mail_modify(
    message_id: str,
    *,
    add_labels: list[str] | None = None,
    remove_labels: list[str] | None = None,
) -> dict:
    """Ajoute / retire des labels Gmail (archive = retirer INBOX)."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    mid = (message_id or "").strip()
    if not mid:
        return {"ok": False, "error": "message_id requis"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    body: dict[str, Any] = {
        "addLabelIds": list(add_labels or []),
        "removeLabelIds": list(remove_labels or []),
    }
    try:
        updated = (
            service.users()
            .messages()
            .modify(userId="me", id=mid, body=body)
            .execute()
        )
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_google_error(e, what="modification mail"),
            "id": mid,
            "hint": (
                "Si droits insuffisants : relancer "
                "../.venv/bin/python tools/google_oauth.py "
                "(scope gmail.modify)."
            ),
        }
    return {
        "ok": True,
        "id": mid,
        "label_ids": list(updated.get("labelIds") or []),
    }


def mail_archive(message_id: str, *, add_label_name: str | None = "SINDIA/Pub") -> dict:
    """Archive (retire INBOX) + label optionnel."""
    add_ids: list[str] = []
    if add_label_name:
        lab = mail_ensure_label(add_label_name)
        if not lab.get("ok"):
            return lab
        if lab.get("id"):
            add_ids.append(str(lab["id"]))
    return mail_modify(message_id, add_labels=add_ids or None, remove_labels=["INBOX"])


def mail_state(message_id: str) -> dict:
    """Lecture seule : ids et noms de labels d'un message. Ne crée rien."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    mid = (message_id or "").strip()
    if not mid:
        return {"ok": False, "error": "message_id requis"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    try:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=mid, format="minimal")
            .execute()
        )
        listed = service.users().labels().list(userId="me").execute()
        id_to_name = {
            lab.get("id"): lab.get("name") or ""
            for lab in (listed.get("labels") or [])
        }
        ids = list(msg.get("labelIds") or [])
        names = [id_to_name.get(i, i) for i in ids]
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_google_error(e, what="lecture mail"),
            "id": mid,
        }
    return {"ok": True, "id": mid, "label_ids": ids, "label_names": names}


def mail_mark_utile(message_id: str, *, label_name: str = "SINDIA/Utile") -> dict:
    """Garde en boîte + label utile."""
    lab = mail_ensure_label(label_name)
    if not lab.get("ok"):
        return lab
    return mail_modify(message_id, add_labels=[str(lab["id"])] if lab.get("id") else None)


def mail_send(
    user_id: str,
    to: str,
    subject: str,
    body: str,
    hitl_bypass: bool = False,
    **_extra,
) -> dict:
    """Envoie un mail (Gmail). to/subject/body requis.

    HITL obligatoire sauf confirmation serveur (``hitl_bypass=True`` via
    confirm_mail_send / acceptation de plan). Fail-closed si la passerelle
    HITL plante (H2).
    """
    del _extra
    if not hitl_bypass:
        try:
            from documents.hitl_gate import mail_hitl_enabled, propose_mail_hitl

            if mail_hitl_enabled():
                return propose_mail_hitl(
                    user_id, to=to, subject=subject or "", body=body or ""
                )
        except Exception as exc:
            return {
                "ok": False,
                "sent": False,
                "error": f"HITL mail indisponible : {exc}",
                "hitl_required": True,
            }
        return {
            "ok": False,
            "sent": False,
            "error": "HITL mail requis — envoi refusé",
            "hitl_required": True,
        }
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    if not (to or "").strip() or "@" not in to:
        return {"ok": False, "error": "adresse destinataire invalide", "to": to}
    if not (subject or "").strip():
        return {"ok": False, "error": "objet requis", "to": to}

    message = EmailMessage()
    message["To"] = to.strip()
    message["Subject"] = subject.strip()
    message.set_content(body or "")
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

    try:
        sent = (
            service.users().messages().send(userId="me", body={"raw": raw}).execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"envoi impossible : {e}", "to": to}

    return {
        "ok": True,
        "user_id": user_id,
        "to": to,
        "subject": subject,
        "id": sent.get("id", ""),
        "thread_id": sent.get("threadId", ""),
    }


def mail_profile_email() -> dict:
    """Adresse Gmail du compte connecté (pour distinguer nos envois des réponses)."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    try:
        profile = service.users().getProfile(userId="me").execute()
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {
        "ok": True,
        "email": (profile.get("emailAddress") or "").strip().lower(),
    }


def mail_inspect_thread(thread_id: str) -> dict:
    """Messages d'un fil Gmail (métadonnées) pour détecter une réponse."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    tid = (thread_id or "").strip()
    if not tid:
        return {"ok": False, "error": "thread_id requis"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    try:
        thr = (
            service.users()
            .threads()
            .get(
                userId="me",
                id=tid,
                format="metadata",
                metadataHeaders=["From", "Date", "Subject", "To"],
            )
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"fil inaccessible : {e}", "thread_id": tid}

    rows = []
    for msg in thr.get("messages") or []:
        headers = {
            h["name"]: h["value"]
            for h in (msg.get("payload") or {}).get("headers") or []
        }
        rows.append(
            {
                "id": msg.get("id") or "",
                "from": headers.get("From", ""),
                "to": headers.get("To", ""),
                "date": headers.get("Date", ""),
                "subject": headers.get("Subject", ""),
                "snippet": (msg.get("snippet") or "")[:240],
                "label_ids": list(msg.get("labelIds") or []),
                "internal_date": msg.get("internalDate"),
            }
        )
    return {
        "ok": True,
        "thread_id": tid,
        "count": len(rows),
        "data": rows,
    }


def mail_detect_reply(
    thread_id: str,
    *,
    our_message_id: str | None = None,
    our_email: str | None = None,
) -> dict:
    """True s'il existe un message du fil qui n'est pas de nous.

    - ignore notre message d'origine (gmail_id)
    - ignore From contenant notre adresse
    """
    inspected = mail_inspect_thread(thread_id)
    if not inspected.get("ok"):
        return inspected
    me = (our_email or "").strip().lower()
    if not me:
        prof = mail_profile_email()
        me = (prof.get("email") or "") if prof.get("ok") else ""
    ours = (our_message_id or "").strip()
    replies = []
    for row in inspected.get("data") or []:
        mid = row.get("id") or ""
        if ours and mid == ours:
            continue
        frm = (row.get("from") or "").lower()
        if me and me in frm:
            continue
        # Message sans From utilisable → ignorer
        if not frm.strip():
            continue
        replies.append(row)
    hit = replies[0] if replies else None
    return {
        "ok": True,
        "thread_id": thread_id,
        "replied": bool(hit),
        "reply": hit,
        "messages": inspected.get("count") or 0,
        "our_email": me or None,
    }


# ---------------------------------------------------------------------- drive


def drive_list(
    user_id: str, query: str | None = None, max_results: int = 20
) -> dict:
    """Fichiers du Drive (nom, type, date, lien). query : syntaxe Drive
    (« name contains 'rapport' », « mimeType = 'application/vnd.google-apps.spreadsheet' »)."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("drive", "v3")
    if service is None:
        return {"ok": False, "error": err}
    n = max(1, min(int(max_results or 20), 50))

    try:
        res = (
            service.files()
            .list(
                q=(query or "").strip() or None,
                pageSize=n,
                orderBy="modifiedByMeTime desc, modifiedTime desc",
                fields="files(id, name, mimeType, modifiedTime, size, webViewLink)",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"drive inaccessible : {e}"}

    rows = [
        {
            "id": f.get("id", ""),
            "name": f.get("name", ""),
            "mimeType": f.get("mimeType", ""),
            "date": f.get("modifiedTime", ""),
            "web_link": f.get("webViewLink", ""),
        }
        for f in res.get("files", [])
    ]
    return {"ok": True, "user_id": user_id, "query": query or "", "count": len(rows), "data": rows}


# ---------------------------------------------------------------------- sheets


def sheets_read(user_id: str, sheet_id: str, range_name: str = "A1:Z100") -> dict:
    """Lit une plage d'une feuille Google Sheets.

    sheet_id : l'identifiant long dans l'URL du classeur
    (docs.google.com/spreadsheets/d/<sheet_id>/edit).
    """
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("sheets", "v4")
    if service is None:
        return {"ok": False, "error": err}
    sheet_id = (sheet_id or "").strip()
    if not sheet_id:
        return {"ok": False, "error": "sheet_id requis (l'ID d'URL du classeur)"}

    try:
        meta = service.spreadsheets().get(spreadsheetId=sheet_id).execute()
        values = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=sheet_id, range=range_name or "A1:Z100")
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"feuille inaccessible : {e}", "sheet_id": sheet_id}

    return {
        "ok": True,
        "user_id": user_id,
        "sheet_id": sheet_id,
        "title": meta.get("properties", {}).get("title", ""),
        "tabs": [s.get("properties", {}).get("title", "") for s in meta.get("sheets", [])][:10],
        "range": values.get("range", ""),
        "count": len(values.get("values", [])),
        "data": [
            {"row": i + 1, "values": row}
            for i, row in list(enumerate(values.get("values", [])))[:50]
        ],
    }


def sheets_append(user_id: str, sheet_id: str, values: list, range_name: str = "A1") -> dict:
    """Ajoute une ou plusieurs lignes en fin de feuille.

    values : liste de lignes, chaque ligne = liste de valeurs (ex. [["dupont", "35"]]).
    """
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("sheets", "v4")
    if service is None:
        return {"ok": False, "error": err}
    sheet_id = (sheet_id or "").strip()
    if not sheet_id or not isinstance(values, list) or not values:
        return {"ok": False, "error": "sheet_id et values (liste de lignes) requis"}

    try:
        res = (
            service.spreadsheets()
            .values()
            .append(
                spreadsheetId=sheet_id,
                range=(range_name or "A1"),
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": values},
            )
            .execute()
        )
    except Exception as e:
        return {"ok": False, "error": f"écriture impossible : {e}", "sheet_id": sheet_id}

    return {
        "ok": True,
        "user_id": user_id,
        "sheet_id": sheet_id,
        "updated_cells": res.get("updates", {}).get("updatedCells", 0),
        "updated_rows": res.get("updates", {}).get("updatedRows", 0),
        "range": res.get("updates", {}).get("updatedRange", ""),
    }
