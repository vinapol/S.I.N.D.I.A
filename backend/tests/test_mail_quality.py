"""Checklist qualité brouillon mail + exemples."""

from world.mail_quality import (
    MAIL_EXAMPLES,
    check_mail_draft,
    examples_prompt_block,
    format_quality_banner,
    portfolio_labels_from_context,
)


def test_examples_prompt_has_structure():
    block = examples_prompt_block(limit=2)
    assert "EXEMPLES" in block
    assert "Bien cordialement" in block
    assert len(MAIL_EXAMPLES) >= 2


def test_checklist_ok_grounded():
    org_ctx = "- biolevate —a_pour_produit→ traceable_evidence"
    body = (
        "Bonjour,\n\n"
        "Chez Biolevate, Traceable evidence m’intéresse.\n\n"
        "De mon côté j’ai construit SINDIA (assistant déterministe).\n\n"
        "15 min si utile.\n\n"
        "Bien cordialement,\nMoïse"
    )
    q = check_mail_draft(
        subject="Échange autour de Traceable evidence",
        body=body,
        org="Biolevate",
        org_ctx=org_ctx,
        portfolio_labels=["SINDIA", "Wasto", "Kasa"],
        goal="mail pour Biolevate",
    )
    assert q["ok"] is True
    assert not q["reasons"]


def test_checklist_fails_invented_meeting_and_generic_subject():
    q = check_mail_draft(
        subject="Biolevate : Une solution innovante pour votre entreprise",
        body=(
            "Bonjour,\n\n"
            "Lors de notre réunion du 15 janvier, j’ai découvert Biolevate.\n\n"
            "Bien cordialement,\nMoïse"
        ),
        org="Biolevate",
        org_ctx="- biolevate —a_pour_produit→ traceable_evidence",
        portfolio_labels=["SINDIA"],
        goal="mail pour Biolevate",
    )
    assert q["ok"] is False
    blob = " ".join(q["reasons"]).casefold()
    assert "générique" in blob or "innovante" in blob or "objet" in blob
    assert "rencontre" in blob or "date" in blob or "réunion" in blob


def test_checklist_fails_missing_graph_fact():
    q = check_mail_draft(
        subject="Échange produit avec Biolevate",
        body=(
            "Bonjour,\n\n"
            "Biolevate est une belle startup IA à Paris.\n\n"
            "Bien cordialement,\nMoïse"
        ),
        org="Biolevate",
        org_ctx="- biolevate —a_pour_produit→ traceable_evidence",
        portfolio_labels=["SINDIA"],
        goal="mail Biolevate",
    )
    assert q["ok"] is False
    assert any("fait" in r.casefold() for r in q["reasons"])


def test_checklist_fails_forbidden_proof():
    q = check_mail_draft(
        subject="Échange Biolevate",
        body=(
            "Bonjour,\n\n"
            "Biolevate Traceable evidence — j’ai fait Pictaderm.\n\n"
            "Bien cordialement,\nMoïse"
        ),
        org="Biolevate",
        org_ctx="- biolevate —a_pour_produit→ traceable_evidence",
        portfolio_labels=["SINDIA"],
        goal="mail",
    )
    assert q["ok"] is False
    assert any("interdit" in r.casefold() or "pictaderm" in r.casefold() for r in q["reasons"])


def test_checklist_fails_catalogue():
    labels = ["SINDIA", "Wasto", "Hominid AI", "mi koz", "Kasa"]
    body = (
        "Bonjour,\n\nBiolevate Traceable evidence. "
        "J’ai SINDIA, Wasto, Hominid AI et mi koz.\n\n"
        "Bien cordialement,\nMoïse"
    )
    q = check_mail_draft(
        subject="Échange Biolevate",
        body=body,
        org="Biolevate",
        org_ctx="- biolevate —a_pour_produit→ traceable_evidence",
        portfolio_labels=labels,
        goal="mail",
    )
    assert q["ok"] is False
    assert any("trop de preuves" in r.casefold() for r in q["reasons"])


def test_banner_and_portfolio_labels():
    assert "À CORRIGER" in format_quality_banner(
        {"ok": False, "reasons": ["objet trop générique"]}
    )
    assert "OK" in format_quality_banner({"ok": True, "reasons": [], "warnings": []})
    ctx = (
        "- Réalisations GitHub / portfolio Moïse :\n"
        "  • sindia — Assistant déterministe\n"
        "  • wasto — Déchets\n"
    )
    labs = portfolio_labels_from_context(ctx)
    assert any("sindia" in x.casefold() for x in labs)
