"""Tests des intégrations Google (agenda_*, mail_*) — services mockés, zéro réseau."""

from __future__ import annotations

import base64
from email import message_from_bytes

import tools.google_api as gapi
from core.replies import prepare_args
from core.route_task import route_task
from tools import registry


class Exec:
    def __init__(self, res):
        self._res = res

    def execute(self):
        return self._res


class FakeEvents:
    def __init__(self, list_res=None, insert_res=None):
        self.list_res = list_res or {"items": []}
        self.insert_res = insert_res or {}
        self.calls: list[dict] = []

    def list(self, **kw):
        self.calls.append({"op": "list", **kw})
        return Exec(self.list_res)

    def insert(self, calendarId, body):
        self.calls.append({"op": "insert", "calendarId": calendarId, "body": body})
        summary = body.get("summary")
        return Exec(
            {
                **self.insert_res,
                "summary": summary,
                "htmlLink": "https://calendar.google.com/evt1",
                "start": body["start"],
            }
        )


class FakeMessages:
    def __init__(self, list_res=None, send_res=None, get_res=None):
        self.list_res = list_res or {"messages": []}
        self.send_res = send_res or {"id": "sent1"}
        self.get_res = get_res or {}
        self.calls: list[dict] = []

    def list(self, **kw):
        self.calls.append({"op": "list", **kw})
        return Exec(self.list_res)

    def get(self, **kw):
        self.calls.append({"op": "get", **kw})
        return Exec(self.get_res)

    def send(self, **kw):
        self.calls.append({"op": "send", **kw})
        return Exec(self.send_res)


class FakeThreads:
    def __init__(self, get_res=None):
        self.get_res = get_res or {"messages": []}
        self.calls: list[dict] = []

    def get(self, **kw):
        self.calls.append({"op": "get", **kw})
        return Exec(self.get_res)


def _fake_service(events=None, messages=None, threads=None, profile=None):
    class FakeSvc:
        def events(self):
            return events

        def users(self):
            class U:
                def messages(self, **kw):
                    return messages

                def threads(self):
                    return threads

                def getProfile(self, **kw):
                    return Exec(profile or {"emailAddress": "me@test.local"})

            return U()

    return FakeSvc()


# ------------------------------------------------------------------ coupe globale

def test_google_cut(monkeypatch):
    monkeypatch.setattr(gapi, "GOOGLE_INTEGRATIONS", False)
    for fn in (gapi.agenda_list, gapi.mail_list):
        assert not fn("moise")["ok"]
    assert not gapi.mail_send("moise", "a@b.fr", "s", "b")["ok"]
    assert not gapi.agenda_create("moise", "t", "2026-11-21T10:00:00")["ok"]


def test_non_configure(monkeypatch, tmp_path):
    monkeypatch.setattr(gapi, "CREDENTIALS_FILE", tmp_path / "aucun.json")
    monkeypatch.setattr(gapi, "TOKEN_FILE", tmp_path / "aucun_token.json")
    out = gapi.agenda_list("moise")
    assert not out["ok"] and "non configuré" in out["error"]


# ------------------------------------------------------------------ agenda

def test_agenda_list_ok(monkeypatch):
    events = FakeEvents(
        list_res={
            "items": [
                {
                    "summary": "Revue",
                    "start": {"dateTime": "2026-11-23T10:00:00+01:00"},
                    "end": {"dateTime": "2026-11-23T11:00:00+01:00"},
                },
                {"summary": "", "start": {"date": "2026-12-25"}, "end": {"date": "2026-12-26"}},
            ]
        }
    )
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(events=events), None)
    )
    out = gapi.agenda_list("moise", days=2)
    assert out["ok"] and out["count"] == 2
    assert out["data"][0]["summary"] == "Revue"
    assert out["data"][1]["start"] == "2026-12-25"
    call = events.calls[0]
    assert call["op"] == "list" and "timeMin" in call and "timeMax" in call


def test_agenda_list_jours_bornes(monkeypatch):
    events = FakeEvents()
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(events=events), None)
    )
    gapi.agenda_list("moise", days=999)
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    call = events.calls[0]
    tmin = datetime.fromisoformat(call["timeMin"])
    tmax = datetime.fromisoformat(call["timeMax"])
    assert (tmax - tmin).days == 30  # max 30 jours d'un coup


def test_agenda_create_branche_datetime(monkeypatch):
    events = FakeEvents(insert_res={"id": "e1"})
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(events=events), None)
    )
    out = gapi.agenda_create("moise", "Revue", "2026-11-23T14:00:00", minutes=45)
    assert out["ok"]
    body = events.calls[0]["body"]
    assert body["summary"] == "Revue"
    assert body["start"]["dateTime"] == "2026-11-23T14:00:00"
    assert body["end"]["dateTime"] == "2026-11-23T14:45:00"
    assert body["start"]["timeZone"] == gapi.TZ


def test_agenda_create_journee_et_erreurs(monkeypatch):
    events = FakeEvents(insert_res={"id": "e1"})
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(events=events), None)
    )
    out = gapi.agenda_create("moise", "Vacances", "2026-12-25")
    assert out["ok"]
    body = events.calls[0]["body"]
    assert body["start"] == {"date": "2026-12-25", "timeZone": gapi.TZ}
    assert body["end"] == {"date": "2026-12-26", "timeZone": gapi.TZ}

    assert not gapi.agenda_create("moise", "  ", "2026-12-25")["ok"]
    bad = gapi.agenda_create("moise", "X", "pas une date")
    assert not bad["ok"] and "ISO" in bad["error"]


# ------------------------------------------------------------------ mail

_FAKE_META = {
    "id": "m1",
    "snippet": "Sinda test",
    "payload": {
        "headers": [
            {"name": "Subject", "value": "Objet test"},
            {"name": "From", "value": "Marc <marc@ex.fr>"},
            {"name": "Date", "value": "Fri, 21 Nov 2026 08:00:00 +0000"},
        ]
    },
}


def test_mail_list_ok(monkeypatch):
    messages = FakeMessages(
        list_res={"messages": [{"id": "m1"}, {"id": "m2"}]},
        get_res=_FAKE_META,
    )
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(messages=messages), None)
    )
    out = gapi.mail_list("moise", query="from:marc")
    assert out["ok"] and out["count"] == 2
    row = out["data"][0]
    assert row["title"] == "Objet test" and row["from"] == "Marc <marc@ex.fr>"
    assert row["snippet"] == "Sinda test"
    list_call = messages.calls[0]
    assert list_call["q"] == "from:marc"
    get_call = messages.calls[1]
    assert get_call["format"] == "metadata"


def test_mail_send_construit_mime(monkeypatch):
    messages = FakeMessages(send_res={"id": "sent1", "threadId": "thr1"})
    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (_fake_service(messages=messages), None)
    )
    out = gapi.mail_send("moise", "alex@example.com", "Retard", "Je serai en retard.")
    assert out["ok"]
    assert out.get("thread_id") == "thr1"
    raw = messages.calls[0]["body"]["raw"]
    msg = message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "alex@example.com"
    assert msg["Subject"] == "Retard"
    assert "en retard" in msg.get_payload()

    assert not gapi.mail_send("moise", "sans-arobase", "s", "b")["ok"]
    assert not gapi.mail_send("moise", "a@b.fr", "  ", "b")["ok"]


def test_mail_detect_reply(monkeypatch):
    thr = FakeThreads(
        get_res={
            "messages": [
                {
                    "id": "sent1",
                    "snippet": "notre envoi",
                    "labelIds": ["SENT"],
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "Moi <me@test.local>"},
                            {"name": "Date", "value": "Mon, 24 Nov 2026 10:00:00 +0100"},
                        ]
                    },
                },
                {
                    "id": "reply1",
                    "snippet": "merci pour ton message",
                    "labelIds": ["INBOX"],
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "Alice <alice@x.com>"},
                            {"name": "Date", "value": "Mon, 24 Nov 2026 12:00:00 +0100"},
                        ]
                    },
                },
            ]
        }
    )
    monkeypatch.setattr(
        gapi,
        "_get_service",
        lambda api, version: (
            _fake_service(threads=thr, profile={"emailAddress": "me@test.local"}),
            None,
        ),
    )
    out = gapi.mail_detect_reply("thr1", our_message_id="sent1")
    assert out["ok"] and out["replied"] is True
    assert "alice@x.com" in (out["reply"]["from"] or "").lower()

    # Sans réponse tierce
    thr2 = FakeThreads(
        get_res={
            "messages": [
                {
                    "id": "sent1",
                    "snippet": "seul",
                    "payload": {
                        "headers": [{"name": "From", "value": "Moi <me@test.local>"}]
                    },
                }
            ]
        }
    )
    monkeypatch.setattr(
        gapi,
        "_get_service",
        lambda api, version: (
            _fake_service(threads=thr2, profile={"emailAddress": "me@test.local"}),
            None,
        ),
    )
    alone = gapi.mail_detect_reply("thr1", our_message_id="sent1")
    assert alone["ok"] and alone["replied"] is False


# ------------------------------------------------------------------ câblage

def test_cablage():
    for tool in ("agenda_list", "agenda_create", "mail_list", "mail_send"):
        assert tool in registry.TOOL_FUNCS and registry.TOOL_META[tool]
    assert route_task("LIST_AGENDA", {"user_id": "moise"})["task"] == "agenda_list"
    assert route_task("LIST_MAIL", {"user_id": "moise"})["task"] == "mail_list"
    ok = route_task(
        "CREATE_EVENT",
        {"user_id": "moise", "title": "t", "start": "2026-11-23T09:00:00"},
    )
    assert ok["task"] == "agenda_create"
    missing = route_task("SEND_MAIL", {"user_id": "moise", "to": "a@b.fr"})
    assert not missing["ok"] and "subject" in missing["message"]


def test_prepare_args_google():
    a = prepare_args("agenda_create", {"user_id": "m", "title": "t", "start": "2026-01-01T08:00:00"})
    assert a["minutes"] == 60 and a["end"] is None
    a = prepare_args("agenda_list", {"user_id": "m", "days": "3"})
    assert a["days"] == 3
    a = prepare_args("mail_send", {"user_id": "m", "to": "a@b.fr", "subject": "s", "body": None})
    assert a["body"] == ""


# ------------------------------------------------------------------ drive / sheets


class FakeFiles:
    def __init__(self, list_res=None):
        self.list_res = list_res or {"files": []}
        self.calls: list[dict] = []

    def list(self, **kw):
        self.calls.append({"op": "list", **kw})
        return Exec(self.list_res)


class FakeSheets:
    def __init__(self, meta_res=None, get_res=None, append_res=None):
        self.meta_res = meta_res or {}
        self.get_res = get_res or {}
        self.append_res = append_res or {}
        self.calls: list[dict] = []

    def get(self, **kw):
        self.calls.append({"op": "get", **kw})
        return Exec(self.meta_res)

    def values(self):
        return self

    def get_values(self, **kw):  # non utilisé : values() renvoie self
        raise AssertionError

    def append(self, **kw):
        self.calls.append({"op": "append", **kw})
        return Exec(self.append_res)


def _fake_sheets_service(meta=None, get_res=None, append_res=None):
    class FakeValues:
        def __init__(self):
            self.get_res = get_res or {}
            self.append_res = append_res or {}
            self.calls: list[dict] = []

        def get(self, **kw):
            return Exec(self.get_res)

        def append(self, **kw):
            return Exec(self.append_res)

    vals = FakeValues()

    class FakeSvc:
        def __init__(self):
            self.calls = []
            self._vals = vals

        def spreadsheets(self):
            self.calls.append("spreadsheets")
            return self

        def values(self):
            return self._vals

        def get(self, **kw):
            return Exec(meta or {})

    svc = FakeSvc()
    svc._vals_calls = vals
    return svc, vals


def test_drive_list_ok(monkeypatch):
    files = FakeFiles(
        list_res={
            "files": [
                {
                    "id": "f1",
                    "name": "budget",
                    "mimeType": "application/vnd.google-apps.spreadsheet",
                    "modifiedTime": "2026-11-21T10:00:00Z",
                    "webViewLink": "https://docs.google.com/d/f1",
                }
            ]
        }
    )

    class FakeSvc:
        def files(self):
            return files

    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (FakeSvc(), None)
    )
    out = gapi.drive_list("moise", query="name contains 'budget'")
    assert out["ok"] and out["count"] == 1
    row = out["data"][0]
    assert row["name"] == "budget" and row["web_link"].endswith("f1")
    call = files.calls[0]
    assert call["q"] == "name contains 'budget'" and call["pageSize"] == 20


def test_drive_list_cap(monkeypatch):
    files = FakeFiles()

    class FakeSvc:
        def files(self):
            return files

    monkeypatch.setattr(
        gapi, "_get_service", lambda api, version: (FakeSvc(), None)
    )
    out = gapi.drive_list("moise", max_results=500)
    assert out["ok"] and files.calls[0]["pageSize"] == 50


def test_sheets_read_ok(monkeypatch):
    meta = {
        "properties": {"title": "Notes"},
        "sheets": [{"properties": {"title": "Feuille1"}}],
    }
    svc, vals = _fake_sheets_service(meta=meta, get_res={"values": [["nom", "age"], ["dupont", 35]], "range": "Feuille1!A1:B2"})
    monkeypatch.setattr(gapi, "_get_service", lambda api, version: (svc, None))
    out = gapi.sheets_read("moise", "SID123", "Feuille1!A1:B2")
    assert out["ok"] and out["title"] == "Notes" and out["count"] == 2
    assert out["data"][1] == {"row": 2, "values": ["dupont", 35]}
    assert out["tabs"] == ["Feuille1"]


def test_sheets_read_sans_id(monkeypatch):
    svc, _ = _fake_sheets_service()
    monkeypatch.setattr(gapi, "_get_service", lambda api, version: (svc, None))
    out = gapi.sheets_read("moise", "")
    assert not out["ok"] and "sheet_id" in out["error"]


def test_sheets_append_ok(monkeypatch):
    svc, vals = _fake_sheets_service(append_res={"updates": {"updatedCells": 2, "updatedRows": 1, "updatedRange": "Feuille1!A3:B3"}})
    monkeypatch.setattr(gapi, "_get_service", lambda api, version: (svc, None))
    out = gapi.sheets_append("moise", "SID123", [["dupont", 35]], range_name="Feuille1!A1")
    assert out["ok"] and out["updated_cells"] == 2 and out["updated_rows"] == 1
    assert not vals.calls


def test_sheets_append_sans_valeurs(monkeypatch):
    svc, _ = _fake_sheets_service()
    monkeypatch.setattr(gapi, "_get_service", lambda api, version: (svc, None))
    out = gapi.sheets_append("moise", "SID123", [])
    assert not out["ok"] and "values" in out["error"]


def test_cablage_drive_sheets():
    for tool in ("drive_list", "sheets_read", "sheets_append"):
        assert tool in registry.TOOL_FUNCS and registry.TOOL_META[tool]
    assert route_task("DRIVE_LIST", {"user_id": "moise"})["task"] == "drive_list"
    ok = route_task(
        "SHEETS_READ", {"user_id": "moise", "sheet_id": "SID123"}
    )["task"] == "sheets_read"
    assert ok
    missing = route_task("SHEETS_APPEND", {"user_id": "moise", "sheet_id": "SID123"})
    assert not missing["ok"] and "values" in missing["message"]


def test_prepare_args_drive_sheets():
    a = prepare_args("sheets_read", {"user_id": "m", "sheet_id": "SID", "range_name": None})
    assert a["range_name"] == "A1:Z100"
    a = prepare_args("sheets_append", {"user_id": "m", "sheet_id": "SID", "values": [["a", 1]], "range_name": None})
    assert a["range_name"] == "A1" and a["values"] == [["a", 1]]
    a = prepare_args("drive_list", {"user_id": "m", "query": None, "max_results": "5"})
    assert a["max_results"] == 5
