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


def test_extract_org_and_resolve_from_graph(monkeypatch):
    orgs = assist_mod.extract_org_candidates(
        "écris un brouillon de mail personnalisé pour Biolevate"
    )
    assert any(o.casefold() == "biolevate" for o in orgs)

    monkeypatch.setattr(
        assist_mod,
        "lookup_email_for_org",
        lambda _uid, org: "contact@biolevate.com"
        if "biolevate" in org.casefold()
        else None,
    )
    to, org = assist_mod.resolve_to_from_graph(
        "moise", "écris un brouillon de mail personnalisé pour Biolevate"
    )
    assert to == "contact@biolevate.com"
    assert org.casefold() == "biolevate"


def test_build_mail_remplit_to_depuis_graphe(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)
    monkeypatch.setattr(
        assist_mod,
        "lookup_email_for_org",
        lambda _uid, org: "contact@biolevate.com"
        if "biolevate" in (org or "").casefold()
        else None,
    )
    monkeypatch.setattr(
        assist_mod,
        "compose_mail_llm",
        lambda goal, to="", **kw: (
            "Proposition Biolevate",
            "Bonjour,\n\nTexte.\n\nBien cordialement,\nMoïse",
        ),
    )
    out = assist_mod.build_mail_draft(
        "écris un brouillon de mail personnalisé pour Biolevate",
        user_id="test-mail-graph",
    )
    assert out["draft"]["to"] == "contact@biolevate.com"
    assert "adresse manquante" not in out["reply"].lower()


def test_parse_mail_pour_org_ne_force_pas_objet():
    p = assist_mod.parse_mail_request(
        "écris un brouillon de mail personnalisé pour Biolevate"
    )
    # Ne doit plus coller le seul nom d'org comme objet
    assert (p.get("subject") or "").casefold() != "biolevate"


def test_fallback_mail_personnalise_org():
    subj, body = assist_mod._fallback_mail(
        "mail personnalisé pour Biolevate",
        org="Biolevate",
        org_ctx="- Biolevate —a_pour_produit→ evidence-grade AI platform",
    )
    assert "Biolevate" in subj
    assert subj.strip().casefold() != "biolevate"
    assert "proposition de site web" not in subj.casefold()
    assert "wordpress" not in body.casefold()
    assert "100" not in body or "500" not in body
    assert "Biolevate" in body
    assert "evidence-grade" in body.casefold() or "ai platform" in body.casefold()
    assert "pictaderm" not in body.casefold()
    assert (
        "github" in body.casefold()
        or "sindia" in body.casefold()
        or "wasto" in body.casefold()
        or "hominid" in body.casefold()
    )
    assert "kasa" not in body.casefold()
    assert "ohmyfood" not in body.casefold()


def test_build_mail_ne_ecrase_pas_objet_par_defaut_parse(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)
    monkeypatch.setattr(
        assist_mod,
        "lookup_email_for_org",
        lambda _uid, org: "contact@biolevate.com"
        if "biolevate" in (org or "").casefold()
        else None,
    )
    monkeypatch.setattr(
        assist_mod,
        "compose_mail_llm",
        lambda goal, to="", **kw: (
            "Échange produit avec Biolevate",
            "Bonjour,\n\nEn regardant Biolevate sur evidence.\n\nBien cordialement,\nMoïse",
        ),
    )
    out = assist_mod.build_mail_draft(
        "écris un brouillon de mail personnalisé pour Biolevate",
        user_id="test-mail-subj",
    )
    assert out["draft"]["subject"] == "Échange produit avec Biolevate"
    assert out["draft"]["subject"].casefold() != "proposition de site web"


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
    assert wp.detect_scenario("rédiger un mail de relance") == "organisation"

    def fake_llm(*_a, **_k):
        return [
            {
                "kind": "prospect_list",
                "label": "Lister les leads",
                "action": {"type": "mcp_prospect_list"},
            }
        ]

    steps, sim = wp.build_steps(
        "moise", "relancer les prospects", "llm", llm_call=fake_llm
    )
    assert steps
    assert steps[0]["action"]["type"] == "mcp_prospect_list"
    assert sim and sim.get("source") == "llm_plan:v1"


def test_themes_status():
    st = themes_status()
    assert st["ok"] is True
    assert "organisation" in st["sujets"]


def test_parse_mail_prospection_site_pas_objet_email():
    """Ne pas coller « pour un site… @mail » comme objet ; ancrer le fallback."""
    msg = (
        "je dois écrire un mail de prospection pour un site personnalisées "
        "à prospect@example.com, tu peux en écrire un?"
    )
    p = assist_mod.parse_mail_request(msg)
    assert p["to"] == "prospect@example.com"
    assert "@" not in p["subject"]
    assert "prospect" not in p["subject"].casefold()
    assert p["subject"] in {"Proposition de site web", "Échange autour de votre produit"} or (
        "site" in p["subject"].casefold() or "produit" in p["subject"].casefold()
    )
    subj, body = assist_mod._fallback_mail(msg)
    assert "sindia" in body.casefold() or "produit" in body.casefold()
    assert "wordpress" not in body.casefold()
    assert "meuble" not in body.casefold()
    assert "prospect@" not in body.casefold()
    assert "@" not in subj


def test_build_mail_ne_ecrase_pas_avec_consigne_pour(tmp_path, monkeypatch):
    from memory import mail_drafts as md

    monkeypatch.setattr(md, "_DIR", tmp_path)

    def fake_compose(goal, to="", **kw):
        return (
            "Échange autour de votre produit",
            "Bonjour,\n\nProduit SINDIA / Wast-O.\n\nBien cordialement,\nMoïse",
        )

    monkeypatch.setattr(assist_mod, "compose_mail_llm", fake_compose)
    out = assist_mod.build_mail_draft(
        "mail de prospection pour un site personnalisé à alice@x.com",
        user_id="test-mail",
    )
    assert out["draft"]["to"] == "alice@x.com"
    assert out["draft"]["subject"] == "Échange autour de votre produit"
    assert "alice@" not in out["draft"]["subject"]
    assert "meuble" not in out["draft"]["body"].casefold()
    assert "wordpress" not in out["draft"]["body"].casefold()
