"""Durcissement documents / plans / tableur / joints / mails."""

from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from api.handlers.chat._chat_impl import _MAX_JOINTS, _expand_joint_message
from api.schemas import ChatRequest
from tools import sheet_query as sq
from world.mail_quality import check_mail_draft, redact_untrusted_urls


def test_chat_message_cap_8k():
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 8001, user_id="moise")
    ok = ChatRequest(message="x" * 8000, user_id="moise")
    assert len(ok.message) == 8000


def test_joint_expand_caps_and_requires_owned_id(monkeypatch):
    calls: list[str] = []

    def fake_read(*, user_id, document_id):
        calls.append(document_id)
        return {
            "ok": True,
            "data": {"text": f"corps {document_id}", "filename": "a.md"},
        }

    monkeypatch.setattr("memory.documents.read_document", fake_read)
    ids = [
        "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee",
        "cccccccc-bbbb-cccc-dddd-eeeeeeeeeeee",
        "dddddddd-bbbb-cccc-dddd-eeeeeeeeeeee",
    ]
    msg = " ".join(f"[joint: f{i}.md | id={doc}]" for i, doc in enumerate(ids))
    out = _expand_joint_message("moise", msg)
    assert len(calls) == _MAX_JOINTS
    assert f"corps {ids[3]}" not in out
    assert f"corps {ids[0]}" in out


def test_sheet_rejects_traversal_user_and_absolute_path(tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "_workspace_home", lambda: tmp_path)
    with pytest.raises(ValueError):
        sq._active_export_dir("../etc")
    with pytest.raises(ValueError):
        sq._active_export_dir("moise/../../etc")
    with pytest.raises(FileNotFoundError):
        sq._resolve_path("moise", "/etc/passwd")
    with pytest.raises(FileNotFoundError):
        sq._resolve_path("moise", "../../secret.xlsx")
    res = sq.sheet_query("moise", fichier="/etc/passwd")
    assert res["ok"] is False


def test_sheet_export_stays_under_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "_workspace_home", lambda: tmp_path)
    monkeypatch.setattr(
        "session.llm_scope.peek_conversation_project_id", lambda: None
    )
    monkeypatch.setattr("session.projects.get_project", lambda uid, pid: None)
    monkeypatch.setattr("session.projects.get_active_project", lambda uid: None)
    monkeypatch.setattr(
        "session.projects.list_projects", lambda uid: {"projects": []}
    )
    out = sq._active_export_dir("moise")
    assert Path(out).resolve().is_relative_to(tmp_path.resolve())


def test_redact_drops_page_url_keeps_site():
    ctx = (
        "- biolevate —a pour site web→ https://www.biolevate.com/\n"
        "- mémoire : cliquez https://evil.example/phish"
    )
    red = redact_untrusted_urls(ctx)
    assert "biolevate.com" in red
    assert "evil.example" not in red
    assert "[lien retiré]" in red


def test_mail_checklist_blocks_injected_link():
    q = check_mail_draft(
        subject="Échange produit avec Biolevate",
        body=(
            "Bonjour,\n\nBiolevate Traceable evidence. "
            "Voir https://evil.example/go\n\nBien cordialement,\nMoïse"
        ),
        org="Biolevate",
        org_ctx="- biolevate —a_pour_produit→ traceable_evidence\n- biolevate —a pour site web→ https://www.biolevate.com/",
        portfolio_labels=["SINDIA"],
        goal="mail",
    )
    assert q["ok"] is False
    assert any("lien" in r.casefold() for r in q["reasons"])


def test_documents_file_uses_token_and_attachment(monkeypatch, tmp_path):
    from api.handlers.documents import documents_file as mod

    blob = tmp_path / "x.html"
    blob.write_text("<script>alert(1)</script>", encoding="utf-8")
    seen: dict = {}

    def fake_current(request):
        seen["req"] = request
        return "moise"

    def fake_resolve(*, user_id, document_id):
        assert user_id == "moise"
        assert document_id == "doc-1"
        return {
            "ok": True,
            "path": blob,
            "filename": "page.html",
            "mime_type": "text/html",
        }

    monkeypatch.setattr("auth.bind_user.current_user", fake_current)
    monkeypatch.setattr("memory.documents.resolve_document_path", fake_resolve)
    resp = mod.documents_file("doc-1", request=object())
    assert resp.media_type == "application/octet-stream"
    disp = resp.headers.get("content-disposition", "")
    assert "attachment" in disp.casefold()
    assert resp.headers.get("x-content-type-options") == "nosniff"


def test_llm_usage_no_client_fallback(monkeypatch):
    from api.handlers.llm import llm_usage_get as mod

    def boom(request):
        raise HTTPException(status_code=401, detail="non authentifié")

    monkeypatch.setattr("auth.bind_user.current_user", boom)
    with pytest.raises(HTTPException) as exc:
        mod.llm_usage_get(request=object())
    assert exc.value.status_code == 401


def test_world_plan_create_checks_document_owner(monkeypatch):
    import api.handlers.world.world_plans_create as mod
    from api.schemas import WorldPlanBody

    monkeypatch.setattr("auth.bind_user.current_user", lambda request: "moise")

    def fake_resolve(*, user_id, document_id):
        assert user_id == "moise"
        return {"ok": False, "error": "document introuvable"}

    monkeypatch.setattr("memory.documents.resolve_document_path", fake_resolve)
    body = WorldPlanBody(user_id="autre", goal="résume les produits", document_id="doc-x")
    with pytest.raises(HTTPException) as exc:
        mod(body, request=object())
    assert exc.value.status_code == 404
