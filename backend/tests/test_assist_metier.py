"""Assistante métier : mail HITL, scénarios plan, thèmes."""

from __future__ import annotations

from input.parse_guard import fast_path
from session import assist as assist_mod
from session.themes import themes_status
from world import plan as wp


def test_fast_path_draft_mail():
    i, p = fast_path("rédige un mail à alice@x.com pour confirmer le RDV")
    assert i == "DRAFT_MAIL"


def test_fast_path_confirm_mail():
    i, _ = fast_path("envoie")
    assert i == "CONFIRM_MAIL"


def test_fast_path_agenda():
    i, p = fast_path("qu'est-ce que j'ai cette semaine ?")
    assert i == "LIST_AGENDA"
    assert p.get("days") == 7


def test_fast_path_prospect():
    i, _ = fast_path("liste les opportunités du pipeline")
    assert i == "PROSPECT"


def test_build_mail_draft_and_confirm_sans_adresse_valide(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)
    monkeypatch.setattr(
        assist_mod,
        "compose_mail_llm",
        lambda goal, to="", **kw: (
            "Bonjour",
            "Bonjour,\n\nJe voulais simplement te dire bonjour.\n\nBien cordialement,\nMoïse",
        ),
    )

    out = assist_mod.build_mail_draft(
        "rédige un mail à bob pour dire bonjour", user_id="test-mail"
    )
    assert out["ok"] is True
    assert "Brouillon" in out["reply"]
    assert "adresse manquante" in out["reply"].lower() or "gmail est ok" in out["reply"].lower()
    assert "proposer un texte" not in (out["draft"].get("body") or "").casefold()
    assert not (out["draft"].get("to") or "").endswith("@example.com")
    bad = assist_mod.confirm_mail_send(user_id="test-mail")
    assert bad["ok"] is False


def test_patch_destinataire_puis_pret(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)
    monkeypatch.setattr(
        assist_mod,
        "compose_mail_llm",
        lambda goal, to="", **kw: (
            "Bonjour",
            "Bonjour,\n\nHello.\n\nBien cordialement,\nMoïse",
        ),
    )
    assist_mod.build_mail_draft(
        "rédige un mail pour dire bonjour", user_id="test-mail"
    )
    patched = assist_mod.build_mail_draft(
        "le destinataire est alice@domaine.com", user_id="test-mail"
    )
    assert patched["draft"]["to"] == "alice@domaine.com"
    assert "adresse manquante" not in patched["reply"].lower()


def test_fast_path_destinataire():
    i, _ = fast_path("le destinataire est alice@domaine.com")
    assert i == "DRAFT_MAIL"


def test_fast_path_prospection_texte_est_draft():
    i, _ = fast_path(
        "de la prospection a envoyer tu peux me proposer un texte?"
    )
    assert i == "DRAFT_MAIL"


def test_parse_draft_panel():
    p = assist_mod.parse_draft_panel(
        "À : alice@domaine.com\nObjet : Hello\n\nBonjour,\n\nTest.\n\nBien cordialement,\nMoïse"
    )
    assert p["to"] == "alice@domaine.com"
    assert p["subject"] == "Hello"
    assert "Bonjour" in p["body"]


def test_confirm_avec_panel_edite(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)
    monkeypatch.setattr(
        assist_mod,
        "compose_mail_llm",
        lambda goal, to="", **kw: ("Old", "Old body"),
    )
    assist_mod.build_mail_draft("rédige un mail", user_id="test-mail")

    sent = {}

    def fake_send(**kwargs):
        sent.update(kwargs)
        return {"ok": True, "id": "x"}

    monkeypatch.setattr(
        "tools.google_api.mail_send",
        fake_send,
    )
    out = assist_mod.confirm_mail_send(
        user_id="test-mail",
        to="bob@domaine.com",
        subject="Nouveau",
        body="Corps édité",
    )
    assert out["ok"] is True
    assert sent["to"] == "bob@domaine.com"
    assert sent["subject"] == "Nouveau"
    assert sent["body"] == "Corps édité"


def test_meta_pas_dans_le_corps(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)

    def fake_compose(goal, to="", **kw):
        assert "proposer" in goal.casefold() or "prospection" in goal.casefold()
        return (
            "Prise de contact",
            "Bonjour,\n\nJe me permets de vous contacter.\n\nBien cordialement,\nMoïse",
        )

    monkeypatch.setattr(assist_mod, "compose_mail_llm", fake_compose)
    out = assist_mod.build_mail_draft(
        "rédige un mail pour de la prospection a envoyer tu peux me proposer un texte?",
        user_id="test-mail",
    )
    body = out["draft"]["body"]
    assert "proposer un texte" not in body.casefold()
    assert "Prise de contact" in out["draft"]["subject"]
    assert "Bonjour" in body


def test_plan_scenarios_metier():
    assert wp.detect_scenario("organiser ma semaine") == "organisation"
    assert wp.detect_scenario("rédiger un mail de relance") == "mail"
    steps, _ = wp.build_steps("moise", "relancer les prospects", "prospection")
    assert steps
    assert steps[0]["kind"] in {"prospect_list", "prospect_message"}


def test_themes_status():
    st = themes_status()
    assert st["ok"] is True
    assert "organisation" in st["sujets"]


def test_parse_mail_prospection_site_pas_objet_email():
    """Ne pas coller « pour un site… @mail » comme objet ; ancrer le fallback."""
    msg = (
        "je dois écrire un mail de prospection pour un site personnalisées "
        "à teckvinapol@gmail.com, tu peux en écrire un?"
    )
    p = assist_mod.parse_mail_request(msg)
    assert p["to"] == "teckvinapol@gmail.com"
    assert "@" not in p["subject"]
    assert "teckvinapol" not in p["subject"].casefold()
    assert "site" in p["subject"].casefold() or p["subject"] == "Proposition de site web"
    subj, body = assist_mod._fallback_mail(msg)
    assert "WordPress" in body or "site" in body.casefold()
    assert "meuble" not in body.casefold()
    assert "teck" not in body.casefold()
    assert "@" not in subj


def test_build_mail_ne_ecrase_pas_avec_consigne_pour(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)

    def fake_compose(goal, to="", **kw):
        return (
            "Proposition de site web",
            "Bonjour,\n\nSite WordPress 100-500 €.\n\nBien cordialement,\nMoïse",
        )

    monkeypatch.setattr(assist_mod, "compose_mail_llm", fake_compose)
    out = assist_mod.build_mail_draft(
        "mail de prospection pour un site personnalisé à alice@x.com",
        user_id="test-mail",
    )
    assert out["draft"]["to"] == "alice@x.com"
    assert out["draft"]["subject"] == "Proposition de site web"
    assert "alice@" not in out["draft"]["subject"]
    assert "meuble" not in out["draft"]["body"].casefold()
