"""Slack → filtre IT → pipeline Codeur/Texer (heuristiques hors réseau)."""

from __future__ import annotations

import world.slack_codeur as sc


def test_is_it_dev_with_codeur_url():
    text = (
        "Nouvelle mission : https://www.codeur.com/projects/493561-"
        "developpement-site-next-js"
    )
    assert sc.is_it_dev_message(text) is True
    meta = sc.extract_codeur_project(text)
    assert meta is not None
    assert meta["source_id"] == "493561"


def test_is_it_dev_react_mission():
    assert sc.is_it_dev_message(
        "Besoin d'un freelance React / Next.js pour une SaaS"
    )


def test_rejects_community_manager():
    assert (
        sc.is_it_dev_message(
            "Community manager freelance près de Marseille — réseaux sociaux"
        )
        is False
    )


def test_rejects_community_manager_even_with_codeur_url():
    text = (
        "Nouvelle offre Codeur — Community manager freelance près de Marseille "
        "Budget: Moins de 500 € Codeur: <https://www.codeur.com/projects/493551-x>"
    )
    assert sc.is_it_dev_message(text) is False


def test_extract_texer_id_from_cockpit_url():
    text = (
        "Codeur: <https://www.codeur.com/projects/493575-x> "
        "Texer: <https://cockpit.plateform.zot-si.fr/opportunities/cmwyvz7en0cvnmj01ctw8uf3z>"
    )
    assert sc.extract_texer_opportunity_id(text) == "cmwyvz7en0cvnmj01ctw8uf3z"
    assert "cockpit.plateform" in (sc.extract_texer_opportunity_url(text) or "")


def test_rejects_marketing_only():
    assert sc.is_it_dev_message("Digital marketing — campagne Meta Ads") is False


def test_rejects_google_ads_even_with_codeur_url():
    text = (
        "Nouvelle offre Codeur — parametrage campagne Google ADS "
        "Codeur: <https://www.codeur.com/projects/493578>"
    )
    assert sc.is_it_dev_message(text) is False


def test_rejects_apporteur_affaires_with_codeur_url():
    text = (
        "Nouvelle offre Codeur — Apporteurs d'affaires restauration Paris "
        "Codeur: <https://www.codeur.com/projects/493579-apporteurs-affaires>"
    )
    assert sc.is_it_dev_message(text) is False


def test_rejects_neutral_confidentiel_without_tech():
    text = (
        "Nouvelle offre Codeur — Projet confidentiel - CONFIDENTIEL "
        "Codeur: <https://www.codeur.com/projects/493575-projet-confidentiel>"
    )
    assert sc.is_it_dev_message(text) is False


def test_accepts_application_metier_with_codeur_url():
    text = (
        "Nouvelle offre Codeur — Application pour artisans "
        "Codeur: <https://www.codeur.com/projects/493577-application-artisans>"
    )
    assert sc.is_it_dev_message(text) is True


def test_mixed_prefers_tech_signal():
    # tech + com → IT si assez de signaux tech
    assert sc.is_it_dev_message(
        "Développement site WordPress + un peu de social media"
    )


def test_texer_url_template(monkeypatch):
    monkeypatch.setattr(
        sc, "URL_TMPL", "https://cockpit.plateform.zot-si.fr/opportunities/{id}"
    )
    assert sc.texer_opportunity_url("abc123") == (
        "https://cockpit.plateform.zot-si.fr/opportunities/abc123"
    )


def test_format_error_message_readable():
    assert sc.format_error_message(None).startswith("Erreur")
    assert sc.format_error_message({"error": "timeout MCP"}) == "timeout MCP"
    assert "Échec" in sc.format_error_message(
        "", fallback="Échec de la génération pitch Texer"
    )


def test_batch_does_not_wipe_suivi(monkeypatch, tmp_path):
    """Régression : _save_state final ne doit pas effacer codeur_suivi."""
    monkeypatch.setattr(sc, "ACTIVE", True)
    store: dict = {"codeur_pipeline_seen": [], "codeur_suivi": []}

    def load():
        return dict(store)

    def save(st):
        store.clear()
        store.update(st)

    def fake_process(text, *, ref=None):
        rows = list(store.get("codeur_suivi") or [])
        rows.append(
            {
                "id": "s1",
                "title": text[:40],
                "status": "ready",
                "statut": "open",
                "texer_url": "https://plateform.zot-si.fr/opportunities/x",
                "ref": ref,
            }
        )
        store["codeur_suivi"] = rows
        return {"ok": True, "suivi_id": "s1", "texer_url": rows[-1]["texer_url"]}

    import perception.channels as ch

    monkeypatch.setattr(ch, "_load_state", load)
    monkeypatch.setattr(ch, "_save_state", save)
    monkeypatch.setattr(sc, "process_slack_text", fake_process)

    text = "Dev React : https://www.codeur.com/projects/123-site"
    out = sc.process_slack_batch(
        [{"text": text, "channel": "C1", "ts": "1.0", "ref": "C1:1.0"}]
    )
    assert out.get("processed") == 1
    assert len(store.get("codeur_suivi") or []) == 1
    assert "C1:1.0" in (store.get("codeur_pipeline_seen") or [])


def test_process_skips_when_inactive(monkeypatch):
    monkeypatch.setattr(sc, "ACTIVE", False)
    out = sc.process_slack_text("React Next.js https://www.codeur.com/projects/1-x")
    assert out.get("skipped") is True


def test_process_skips_non_it(monkeypatch):
    monkeypatch.setattr(sc, "ACTIVE", True)
    out = sc.process_slack_text("Community manager Marseille")
    assert out.get("skipped") is True
    assert out.get("reason") == "hors IT/dev"


def test_process_records_sindia_suivi_without_texer_create(monkeypatch):
    """Suivi SINDIA seulement — pas de opportunity_create / crawl."""
    monkeypatch.setattr(sc, "ACTIVE", True)
    monkeypatch.setattr(sc, "GENERATE_PITCH", False)
    calls: list[tuple] = []

    def fake_mcp(tool, arguments=None):
        calls.append((tool, arguments or {}))
        return {"ok": True, "structured": {}}

    recorded: list[dict] = []

    monkeypatch.setattr(sc, "_mcp", fake_mcp)
    monkeypatch.setattr(sc, "_notify", lambda *a, **k: None)
    monkeypatch.setattr(sc, "_plan_reply", lambda *a, **k: None)
    monkeypatch.setattr(
        sc,
        "_record_suivi",
        lambda **kw: recorded.append(kw) or {"id": "s1", **kw},
    )
    text = (
        "Nouvelle offre Codeur — Site Next.js Budget: 1 000 € "
        "Codeur: <https://www.codeur.com/projects/493561-site> "
        "Texer: <https://cockpit.plateform.zot-si.fr/opportunities/cmabc1234567890123456789>"
    )
    out = sc.process_slack_text(text, ref="C1:1.0")
    assert out.get("ok") is True
    assert out.get("sindia_only") is True
    assert out.get("suivi_id") == "s1"
    assert recorded and recorded[0].get("status") == "ready"
    assert "cmabc1234567890123456789" in (recorded[0].get("texer_url") or "")
    assert recorded[0].get("codeur_url", "").startswith("https://www.codeur.com/")
    # Aucune création / crawl Texer
    assert not any(
        t in {"opportunity_create", "opportunity_crawl_codeur", "opportunity_bulk_generate_pitch"}
        for t, _ in calls
    )
