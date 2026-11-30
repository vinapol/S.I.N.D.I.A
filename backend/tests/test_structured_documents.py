"""Documents structurés XML → Markdown / HTML."""

from __future__ import annotations

from pathlib import Path

from documents.structured import (
    DOC_TYPES,
    apply_structured_document_actions,
    create_structured_document,
    list_structured_templates,
    render_document_xml,
    validate_document_xml,
)
from tools import registry

_TEMPLATES = Path(__file__).resolve().parents[1] / "documents" / "templates"


def test_templates_catalog():
    out = list_structured_templates(user_id="test")
    assert out["ok"] is True
    assert set(out["types"]) == set(DOC_TYPES)
    assert len(out["examples"]) >= len(DOC_TYPES)
    assert "catalog" in out
    assert "brief" in out["catalog"]


def test_validate_all_examples():
    for path in sorted(_TEMPLATES.glob("*.example.xml")):
        xml = path.read_text(encoding="utf-8")
        out = validate_document_xml(xml)
        assert out.get("ok") is True, f"{path.name}: {out}"
        assert out["type"] == path.name.split(".", 1)[0]


def test_validate_meeting_notes_example():
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "meeting-notes"
    assert out["title"]


def test_validate_spec_example():
    xml = (_TEMPLATES / "spec.example.xml").read_text(encoding="utf-8")
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "spec"


def test_reject_missing_section():
    xml = """
    <document type="meeting-notes">
      <meta><title>Test</title></meta>
      <section id="summary"><p>ok</p></section>
    </document>
    """
    out = validate_document_xml(xml)
    assert out["ok"] is False
    assert "manquantes" in (out.get("error") or "")


def test_reject_bad_xml():
    out = validate_document_xml("<document><meta>")
    assert out["ok"] is False


def test_render_markdown_contains_actions():
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = render_document_xml(xml, fmt="md")
    assert out["ok"] is True
    assert "# Point hebdo produit" in out["content"]
    assert "## Actions" in out["content"]
    assert "- [ ]" in out["content"]


def test_render_html():
    xml = (_TEMPLATES / "spec.example.xml").read_text(encoding="utf-8")
    out = render_document_xml(xml, fmt="html")
    assert out["ok"] is True
    assert "<h1>" in out["content"]
    assert "Documents structurés XML" in out["content"]


def test_create_structured_document_saves(monkeypatch):
    saved = []

    def fake_save(**kwargs):
        saved.append(kwargs)
        return {
            "ok": True,
            "data": {
                "id": f"id-{len(saved)}",
                "filename": kwargs["filename"],
            },
        }

    monkeypatch.setattr(
        "documents.structured.save_document",
        fake_save,
    )
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = create_structured_document(
        user_id="moise",
        xml=xml,
        formats="md,html",
    )
    assert out["ok"] is True
    formats = {s["format"] for s in out["saved"]}
    assert "md" in formats
    assert "html" in formats
    assert "xml-source" not in formats
    assert out.get("xml_source", {}).get("xml")
    assert len(saved) == 2
    assert len(out["actions"]) == 2


def test_schedule_actions_and_propose_plans(monkeypatch):
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: {"ok": True, "data": {"id": "x", "filename": kw["filename"]}},
    )
    agenda_calls = []
    plan_calls = []

    def fake_agenda(**kw):
        agenda_calls.append(kw)
        return {"ok": True, "id": f"evt-{len(agenda_calls)}"}

    def fake_plan(**kw):
        plan_calls.append(kw)
        return {"ok": True, "id": f"plan-{len(plan_calls)}"}

    monkeypatch.setattr("tools.google_api.agenda_create", fake_agenda)
    monkeypatch.setattr("tools.notify.ensure_world_plan", fake_plan)

    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = create_structured_document(
        user_id="moise",
        xml=xml,
        formats="md",
        schedule_actions=True,
        propose_plans=True,
    )
    assert out["ok"] is True
    assert len(agenda_calls) == 2
    assert len(plan_calls) == 2
    assert all(a.get("ok") for a in out["agenda"])
    assert all(p.get("ok") for p in out["plans"])
    assert "événement" in out["reply"]


def test_apply_actions_only(monkeypatch):
    agenda_calls = []

    def fake_agenda(**kw):
        agenda_calls.append(kw)
        return {"ok": True}

    monkeypatch.setattr("tools.google_api.agenda_create", fake_agenda)
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = apply_structured_document_actions(
        user_id="moise",
        xml=xml,
        schedule_actions=True,
        propose_plans=False,
    )
    assert out["ok"] is True
    assert len(agenda_calls) == 2
    assert len(out["actions"]) == 2


def test_registry_wired():
    assert "create_structured_document" in registry.TOOL_FUNCS
    assert "apply_structured_document_actions" in registry.TOOL_FUNCS
    assert "approve_structured_document" in registry.TOOL_FUNCS
    assert "list_structured_templates" in registry.TOOL_FUNCS
    assert registry.TOOL_FUNCS["create_structured_document"].__name__ == (
        "create_structured_document"
    )


def test_hitl_structured_docs_flag_off_saves(monkeypatch):
    """HITL_STRUCTURED_DOCS=0 (défaut) : persistance immédiate inchangée."""
    monkeypatch.setattr("documents.structured.HITL_STRUCTURED_DOCS", False)
    saved = []

    def fake_save(**kwargs):
        saved.append(kwargs)
        return {
            "ok": True,
            "data": {"id": f"id-{len(saved)}", "filename": kwargs["filename"]},
        }

    monkeypatch.setattr("documents.structured.save_document", fake_save)
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = create_structured_document(user_id="moise", xml=xml, formats="md")
    assert out["ok"] is True
    assert not out.get("hitl_pending")
    assert len(saved) == 1
    assert out.get("saved")


def test_hitl_structured_docs_flag_on_defers(monkeypatch):
    """HITL_STRUCTURED_DOCS=1 : pas de save, world_plan pending avec XML."""
    import documents.structured as sd

    monkeypatch.setattr(sd, "HITL_STRUCTURED_DOCS", True)
    saved = []
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: saved.append(kw) or {"ok": True, "data": {"id": "x"}},
    )

    class _FakeConn:
        def execute(self, sql, params=None):
            class _R:
                def fetchone(self_inner):
                    return {"id": "plan-hitl-1", "created_at": "2026-01-01T00:00:00"}

            return _R()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr("db.get_connection", lambda: _FakeConn())
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = sd.create_structured_document(
        user_id="moise",
        xml=xml,
        formats="md,html",
        schedule_actions=True,
    )
    assert out["ok"] is True
    assert out.get("hitl_pending") is True
    assert out.get("plan_id") == "plan-hitl-1"
    assert saved == []
    assert out.get("saved") == []
    assert "Suivi→Plans" in (out.get("reply") or "")
    assert out.get("xml_source", {}).get("xml")


def test_hitl_execute_bypasses_gate(monkeypatch):
    """hitl_execute=True persiste même si le flag HITL est on."""
    monkeypatch.setattr("documents.structured.HITL_STRUCTURED_DOCS", True)
    saved = []
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: (
            saved.append(kw)
            or {"ok": True, "data": {"id": "y", "filename": kw["filename"]}}
        ),
    )
    xml = (_TEMPLATES / "meeting-notes.example.xml").read_text(encoding="utf-8")
    out = create_structured_document(
        user_id="moise",
        xml=xml,
        formats="md",
        hitl_execute=True,
    )
    assert out["ok"] is True
    assert not out.get("hitl_pending")
    assert len(saved) == 1


def test_approve_structured_document_calls_decide(monkeypatch):
    from documents.structured import approve_structured_document

    calls = []

    def fake_decide(user_id, plan_id, accept):
        calls.append((user_id, plan_id, accept))
        return {"ok": True, "data": {"id": plan_id, "statut": "executed"}}

    monkeypatch.setattr("world.plan.decide_plan", fake_decide)
    out = approve_structured_document(user_id="moise", plan_id="abc")
    assert out["ok"] is True
    assert calls == [("moise", "abc", True)]


def test_execute_accepted_create_structured_step(monkeypatch):
    """Accept plan → _execute_accepted_steps appelle create avec hitl_execute."""
    from world.plan import _execute_accepted_steps

    calls = []

    def fake_create(**kwargs):
        calls.append(kwargs)
        return {
            "ok": True,
            "title": kwargs.get("title") or "T",
            "saved": [{"format": "md", "document_id": "1"}],
            "reply": "ok",
        }

    monkeypatch.setattr(
        "documents.structured.create_structured_document",
        fake_create,
    )
    steps = [
        {
            "label": "Persister",
            "action": {
                "type": "create_structured_document",
                "xml": "<document type='note'><meta><title>T</title></meta>"
                "<section id='body'><p>x</p></section></document>",
                "formats": "md",
                "title": "T",
            },
        }
    ]
    out = _execute_accepted_steps("moise", "plan-1", steps)
    assert out and out.get("ok") is True
    assert calls and calls[0].get("hitl_execute") is True
    assert "Document" in (out.get("hint") or "")


def test_fast_path_compte_rendu_not_prospect():
    from input.parse_guard import fast_path

    msg = (
        "Rédige un compte-rendu de réunion en document structuré XML (meeting-notes). "
        "Titre « Point test ». Deux actions : une due 2026-12-05 « Relire le schéma », "
        "une due 2026-12-02 « Valider le pipeline ». Enregistre en md+html, "
        "et planifie les actions dans l'agenda."
    )
    intent, payload = fast_path(msg)
    assert intent == "CREATE_STRUCTURED_DOCUMENT"
    assert payload.get("schedule_actions") is True
    assert "html" in (payload.get("formats") or "")
    assert payload.get("title") == "Point test"


def test_build_xml_from_brief_actions():
    from documents.structured import build_xml_from_brief, extract_actions
    from xml.etree import ElementTree as ET

    xml = build_xml_from_brief(
        "Titre « Point test ». due 2026-12-05 Relire le schéma. "
        "due 2026-12-02 Valider le pipeline."
    )
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "todo-list"  # actions datées → promotion depuis generic
    assert out["title"] == "Point test"
    actions = extract_actions(ET.fromstring(xml))
    assert len(actions) >= 2
    assert any("Relire" in a["text"] for a in actions)


def test_build_xml_from_brief_meeting_notes_no_prompt_dump():
    """Le brief NL ne doit pas être recopié brut dans summary/decisions."""
    from documents.structured import build_xml_from_brief, extract_actions
    from xml.etree import ElementTree as ET

    brief = (
        "Rédige un compte-rendu de réunion en document structuré XML (meeting-notes). "
        "Titre « Point test ». Participants : Alice, Bob. "
        "Décisions : Adopter le pipeline XML. "
        "Deux actions : une due 2026-12-05 « Relire le schéma », "
        "une due 2026-12-02 « Valider le pipeline ». Enregistre en md+html, "
        "et planifie les actions dans l'agenda."
    )
    xml = build_xml_from_brief(brief)
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "meeting-notes"
    assert out["title"] == "Point test"

    root = ET.fromstring(xml)
    summary = ""
    decisions = []
    for section in root.findall("section"):
        sid = section.attrib.get("id")
        if sid == "summary":
            summary = "".join(section.itertext())
        elif sid == "decisions":
            decisions = [
                "".join(item.itertext()).strip() for item in section.findall("item")
            ]

    # Pas de dump du prompt d'instruction
    assert "Rédige un compte-rendu" not in summary
    assert "meeting-notes" not in summary
    assert "Enregistre en md" not in summary
    assert "planifie les actions" not in summary
    assert "Rédige" not in " ".join(decisions)
    assert "Enregistre" not in " ".join(decisions)

    assert decisions == ["Adopter le pipeline XML"]
    assert "Alice" in xml and "Bob" in xml

    actions = extract_actions(root)
    assert len(actions) == 2
    assert {a["due"] for a in actions} == {"2026-12-05", "2026-12-02"}
    assert any("Relire" in a["text"] for a in actions)
    assert any("Valider" in a["text"] for a in actions)
    # résumé synthétique court
    assert len(summary) < 200
    assert "Point test" in summary


def test_detect_doc_type_meeting_over_decisions_word():
    from documents.structured import _detect_doc_type

    assert (
        _detect_doc_type(
            "Compte-rendu avec décisions et actions due 2026-12-01 « Ship »"
        )
        == "meeting-notes"
    )
    assert _detect_doc_type("Journal de décisions projet Alpha") == "decision-log"


def test_create_from_content_brief(monkeypatch):
    monkeypatch.setattr(
        "documents.structured.save_document",
        lambda **kw: {"ok": True, "data": {"id": "y", "filename": kw["filename"]}},
    )
    agenda_calls = []
    monkeypatch.setattr(
        "tools.google_api.agenda_create",
        lambda **kw: agenda_calls.append(kw) or {"ok": True},
    )
    out = create_structured_document(
        user_id="moise",
        content=(
            "Compte-rendu Titre « Point test ». "
            "due 2026-12-05 Relire le schéma. due 2026-12-02 Valider le pipeline."
        ),
        formats="md,html",
        schedule_actions=True,
    )
    assert out["ok"] is True
    assert out["title"] == "Point test"
    assert len(agenda_calls) == 2
    xml = (out.get("xml_source") or {}).get("xml") or ""
    summary_chunk = xml.split('<section id="summary">', 1)[1].split("</section>", 1)[0]
    assert "Compte-rendu Titre" not in summary_chunk
    assert "due 2026-12-05" not in summary_chunk
    assert "Relire le schéma" in xml
