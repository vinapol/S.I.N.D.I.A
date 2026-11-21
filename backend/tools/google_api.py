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
    "https://www.googleapis.com/auth/gmail.readonly",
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
        return {"ok": False, "error": f"agenda inaccessible : {e}"}

    rows = [
        {
            "summary": it.get("summary") or "(sans titre)",
            "start": (it.get("start") or {}).get("dateTime")
            or (it.get("start") or {}).get("date"),
            "end": (it.get("end") or {}).get("dateTime")
            or (it.get("end") or {}).get("date"),
            "location": it.get("location") or "",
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
        return {"ok": False, "error": f"création impossible : {e}", "title": title}

    created_start = (created.get("start") or {}).get("dateTime") or (created.get("start") or {}).get("date")
    return {
        "ok": True,
        "user_id": user_id,
        "title": created.get("summary") or title,
        "start": created_start,
        "link": created.get("htmlLink") or "",
    }


# ------------------------------------------------------------------------ mail


def mail_list(user_id: str, query: str | None = None, max_results: int = 5) -> dict:
    """Derniers mails (Gmail). query : recherche Gmail (« from:x has:attachment »)."""
    if not GOOGLE_INTEGRATIONS:
        return {"ok": False, "error": "intégrations Google coupées (GOOGLE_INTEGRATIONS=0)"}
    service, err = _get_service("gmail", "v1")
    if service is None:
        return {"ok": False, "error": err}
    n = max(1, min(int(max_results or 5), 15))

    try:
        listed = (
            service.users()
            .messages()
            .list(userId="me", q=(query or "").strip() or None, maxResults=n)
            .execute()
        )
        rows = []
        for msg in listed.get("messages", []):
            meta = (
                service.users()
                .messages()
                .get(userId="me", id=msg["id"], format="metadata",
                     metadataHeaders=["Subject", "From", "Date"])
                .execute()
            )
            headers = {h["name"]: h["value"] for h in meta.get("payload", {}).get("headers", [])}
            rows.append(
                {
                    "id": msg["id"],
                    "from": headers.get("From", ""),
                    "date": headers.get("Date", ""),
                    "title": headers.get("Subject", "(sans objet)"),
                    "snippet": (meta.get("snippet") or "")[:200],
                }
            )
    except Exception as e:
        return {"ok": False, "error": f"mail inaccessible : {e}"}

    return {"ok": True, "user_id": user_id, "query": query or "", "count": len(rows), "data": rows}


def mail_send(user_id: str, to: str, subject: str, body: str) -> dict:
    """Envoie un mail (Gmail). to/subject/body requis."""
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

    return {"ok": True, "user_id": user_id, "to": to, "subject": subject, "id": sent.get("id", "")}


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
