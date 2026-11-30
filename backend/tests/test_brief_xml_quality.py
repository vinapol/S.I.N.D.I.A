"""Qualité XML depuis brief NL — helpers Senior #4 + anti-dump prompt."""

from __future__ import annotations

from xml.etree import ElementTree as ET

from documents.structured import (
    _extract_brief_actions,
    _extract_brief_decisions,
    _extract_brief_participants,
    _extract_brief_title,
    build_xml_from_brief,
    validate_document_xml,
)


_MEETING_BRIEF = (
    "Compte-rendu de réunion Titre « Point hebdo ». "
    "Participants : Moïse, Alice. "
    "Décision : valider le pipeline XML. "
    "due 2026-12-05 Relire le schéma. "
    "due 2026-12-02 Valider le pipeline."
)


def _section_text(xml: str, section_id: str) -> str:
    root = ET.fromstring(xml.strip())
    for sec in root:
        if sec.tag.endswith("section") and (sec.attrib.get("id") or "") == section_id:
            return " ".join("".join(sec.itertext()).split())
    return ""


def test_extract_brief_title():
    assert _extract_brief_title(_MEETING_BRIEF, "meeting-notes") == "Point hebdo"
    assert (
        _extract_brief_title("Brief titre « Lancement SINDIA ».", "brief")
        == "Lancement SINDIA"
    )


def test_extract_brief_participants():
    people = _extract_brief_participants(_MEETING_BRIEF)
    assert any("Alice" in p for p in people)
    assert any("Moïse" in p or "Moise" in p for p in people)


def test_extract_brief_actions_and_decisions():
    actions = _extract_brief_actions(_MEETING_BRIEF)
    dues = {a[0] for a in actions}
    labels = [a[2] for a in actions]
    assert "2026-12-05" in dues
    assert "2026-12-02" in dues
    assert any("Relire" in lab for lab in labels)
    decisions = _extract_brief_decisions(_MEETING_BRIEF)
    assert decisions
    assert any("pipeline" in d.lower() for d in decisions)


def test_build_xml_meeting_title_and_actions():
    xml = build_xml_from_brief(_MEETING_BRIEF)
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "meeting-notes"
    assert out["title"] == "Point hebdo"
    assert "2026-12-05" in xml
    assert "Relire le schéma" in xml
    assert "2026-12-02" in xml


def test_meeting_summary_not_prompt_dump():
    xml = build_xml_from_brief(_MEETING_BRIEF)
    summary = _section_text(xml, "summary")
    decisions = _section_text(xml, "decisions")
    assert "due 2026-12-05" not in summary
    assert "due 2026-12-05" not in decisions
    assert "Compte-rendu de réunion Titre" not in summary
    assert len(summary) < 200
    assert "pipeline" in decisions.lower()


def test_meeting_participants_in_meta():
    xml = build_xml_from_brief(_MEETING_BRIEF)
    assert "Alice" in xml
    root = ET.fromstring(xml.strip())
    people = [
        "".join(p.itertext()).strip()
        for meta in root
        if meta.tag.endswith("meta")
        for part in meta
        if part.tag.endswith("participants")
        for p in part
        if p.tag.endswith("person")
    ]
    assert "Alice" in people
    assert any(p in ("Moïse", "Moise") for p in people)


def test_build_xml_brief_type_valid():
    xml = build_xml_from_brief(
        "Brief titre « Lancement SINDIA ». Contexte atelier docs.",
        doc_type="brief",
    )
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "brief"
    assert out["title"] == "Lancement SINDIA"
    context = _section_text(xml, "context")
    assert "Brief titre « Lancement SINDIA »" not in context


def test_build_xml_presentation_from_brief():
    xml = build_xml_from_brief(
        "Présentation titre « Roadmap Q1 ». "
        "due 2026-12-10 Slide architecture. due 2026-12-12 Slide demo.",
    )
    out = validate_document_xml(xml)
    assert out["ok"] is True
    assert out["type"] == "presentation"
    assert "id=\"slides\"" in xml
    assert "<slide" in xml
