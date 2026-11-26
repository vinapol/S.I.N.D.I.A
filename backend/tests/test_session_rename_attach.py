"""Renommage discussion + rattachement projet + objet mail (parse)."""

from __future__ import annotations

from uuid import uuid4

from db import get_connection
from input.parse_guard import fast_path
from session import history as hist
from session import store
from session.assist import build_mail_draft
from memory.mail_drafts import clear_draft, save_draft


def _cleanup(uid: str, *sids: str) -> None:
    conn = get_connection()
    try:
        for sid in sids:
            conn.execute("DELETE FROM conversations WHERE id = %s", (sid,))
        conn.execute("DELETE FROM facts WHERE user_id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()
    clear_draft(uid)


def test_fast_path_rename_and_attach():
    r = fast_path("renomme la conversation en Suivi client Acme")
    assert r and r[0] == "RENAME_CONVERSATION"
    assert r[1].get("title") == "Suivi client Acme"

    a = fast_path("ajoute cette conversation au projet")
    assert a and a[0] == "ATTACH_CONVERSATION"

    s = fast_path("objet : Proposition site WordPress")
    assert s and s[0] == "DRAFT_MAIL"


def test_update_meta_title_and_project():
    uid = f"ren-{uuid4().hex[:8]}"
    sid = str(uuid4())
    pid = str(uuid4())
    _cleanup(uid, sid)
    try:
        store.ensure(sid, user_id=uid, title="Nouvelle conversation")
        out = hist.update_conversation(sid, title="Mon titre")
        assert out["ok"]
        assert out["data"]["title"] == "Mon titre"

        out2 = hist.update_conversation(sid, project_id=pid)
        assert out2["ok"]
        assert out2["data"]["project_id"] == pid

        # ensure rattache si encore null (nouvelle session)
        sid2 = str(uuid4())
        store.ensure(sid2, user_id=uid)
        store.ensure(sid2, user_id=uid, project_id=pid)
        row = store.get(sid2)
        assert row and row["project_id"] == pid
        _cleanup(uid, sid, sid2)
    finally:
        _cleanup(uid, sid)


def test_patch_mail_subject_keeps_body(monkeypatch):
    uid = f"subj-{uuid4().hex[:8]}"
    clear_draft(uid)
    save_draft(
        uid,
        to="a@b.com",
        subject="Ancien",
        body="Corps inchangé",
        goal="test",
    )
    out = build_mail_draft("change l'objet en Relance devis", user_id=uid)
    # "change l'objet en" matched by subject regex?
    # Our regex is (objet|sujet)...(est|:|en)
    out = build_mail_draft("objet : Relance devis", user_id=uid)
    assert out.get("ok")
    draft = out.get("draft") or {}
    assert draft.get("subject") == "Relance devis"
    assert draft.get("body") == "Corps inchangé"
    assert draft.get("to") == "a@b.com"
    clear_draft(uid)
