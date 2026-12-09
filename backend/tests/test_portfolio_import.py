"""Import GitHub → thèmes d'offre."""

from __future__ import annotations

from world.portfolio_import import infer_themes_and_skills, repo_to_project


def test_infer_argent_bank_finance():
    th, sk = infer_themes_and_skills(
        {
            "name": "ArgentBank",
            "description": "Banking app",
            "language": "JavaScript",
            "topics": [],
        }
    )
    assert "finance" in th or "banque" in th or "fintech" in th
    assert "react" in sk or "html_css" in sk


def test_infer_hominid_paleontologie():
    th, sk = infer_themes_and_skills(
        {"name": "HominidAi", "description": "", "language": "Python", "topics": []}
    )
    assert "paleontologie" in th
    assert "python" in sk


def test_infer_simu_vaisseau_aero():
    th, _ = infer_themes_and_skills(
        {
            "name": "Simulateur-Physique-Vaisseau",
            "description": "simu",
            "language": "TypeScript",
            "topics": [],
        }
    )
    assert "aerospatial" in th or "aeronautique" in th


def test_repo_to_project_ids():
    p = repo_to_project(
        {
            "provider": "github",
            "name": "ArgentBank",
            "full_name": "vinapol/ArgentBank",
            "description": "Banking",
            "language": "JavaScript",
            "html_url": "https://github.com/vinapol/ArgentBank",
        }
    )
    assert p["id"] == "argent_bank"
    assert p["source"] == "github"


def test_openclassrooms_detection():
    from world.portfolio_import import is_openclassrooms_project

    assert is_openclassrooms_project("gh_booki")
    assert is_openclassrooms_project("argent_bank")
    assert is_openclassrooms_project(name="ohmyfood_")
    assert is_openclassrooms_project(name="kasa-project")
    assert not is_openclassrooms_project("sindia")
    assert not is_openclassrooms_project("hominid_ai")
    assert not is_openclassrooms_project(name="Booster-Simulator")
