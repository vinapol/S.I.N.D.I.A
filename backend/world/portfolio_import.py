"""Import GitHub / GitLab → projets portfolio (thèmes d'offre + compétences)."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.relations_store import norm_symbol
from world.portfolio_graph import THEMES, seed_portfolio_graph

CACHE_PATH = Path(
    os.getenv("PORTFOLIO_REPOS_CACHE")
    or (Path(__file__).resolve().parent.parent / "data" / "portfolio_repos.json")
)

_LANG_SKILL = {
    "python": "python",
    "typescript": "typescript",
    "javascript": "react",  # front JS fréquent
    "java": "apis_rest",
    "go": "apis_rest",
    "c++": "python",  # pas de skill dédié ; pont soft via data/simu
    "css": "html_css",
    "html": "html_css",
    "scss": "html_css",
    "dockerfile": "git",
}

# Motifs nom/description → thèmes d'offre
_NAME_THEME_PATTERNS: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"(?i)s\.?i\.?n\.?d\.?i\.?a|sindia|chatbot|rag|llm|hominid|ai\b"), [
        "intelligence_artificielle",
        "saas_b2b",
        "data",
        "application_web",
    ]),
    (re.compile(r"(?i)hominid|paleo|fossile"), [
        "paleontologie",
        "recherche_scientifique",
        "intelligence_artificielle",
    ]),
    (re.compile(r"(?i)argent.?bank|bank|finance"), [
        "finance",
        "banque",
        "fintech",
        "application_web",
    ]),
    (re.compile(r"(?i)booster|vaisseau|physique|simulateur|simulator|space|aero"), [
        "aerospatial",
        "aeronautique",
        "industrie",
    ]),
    (re.compile(r"(?i)mud|game|jeux"), ["jeux_video"]),
    (re.compile(r"(?i)kasa|ohmyfood|booki|portfolio|nina|sophie|print.?it|site.?offre|wordpress"), [
        "site_vitrine",
        "application_web",
        "e_commerce",
        "marketing_digital",
    ]),
    (re.compile(r"(?i)offre|freelance"), ["freelance", "marketing_digital", "site_vitrine"]),
    (re.compile(r"(?i)react|debuggez"), ["application_web"]),
]

_EXTRA_SKILL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)react"), "react"),
    (re.compile(r"(?i)typescript|\.tsx"), "typescript"),
    (re.compile(r"(?i)python|\.py"), "python"),
    (re.compile(r"(?i)node"), "nodejs"),
]


def _project_id(name: str, provider: str) -> str:
    raw = norm_symbol((name or "repo").replace(".", "_").replace("-", "_"))
    raw = re.sub(r"_+", "_", raw).strip("_") or "repo"
    # préfixe provider pour éviter collisions
    prefix = "gh" if provider == "github" else "gl"
    # ids spéciaux alignés sur le catalogue manuel
    aliases = {
        "s_i_n_d_i_a": "sindia",
        "sindia": "sindia",
        "site_offre": "site_offre",
        "chatbot_architectures_showcase": "sindia_showcase",
        "01_rag_knowledge_bot": "rag_knowledge_bot",
        "hominidai": "hominid_ai",
        "simulateur_physique_vaisseau": "simu_vaisseau",
        "booster_simulator": "booster_simulator",
        "argentbank": "argent_bank",
    }
    if raw in aliases:
        return aliases[raw]
    return f"{prefix}_{raw}"[:48]


def infer_themes_and_skills(repo: dict[str, Any]) -> tuple[list[str], list[str]]:
    blob = " ".join(
        [
            str(repo.get("name") or ""),
            str(repo.get("full_name") or ""),
            str(repo.get("description") or ""),
            " ".join(repo.get("topics") or []),
        ]
    )
    themes: list[str] = []
    for pat, ths in _NAME_THEME_PATTERNS:
        if pat.search(blob):
            themes.extend(ths)
    # topics GitHub directs
    for t in repo.get("topics") or []:
        nt = norm_symbol(str(t))
        if nt in THEMES:
            themes.append(nt)

    skills: list[str] = ["git"]
    lang = (repo.get("language") or "").strip().casefold()
    if lang in _LANG_SKILL:
        skills.append(_LANG_SKILL[lang])
    for lang_name in (repo.get("languages") or {}):
        key = str(lang_name).casefold()
        if key in _LANG_SKILL:
            skills.append(_LANG_SKILL[key])
    for pat, sk in _EXTRA_SKILL_PATTERNS:
        if pat.search(blob):
            skills.append(sk)

    # défauts web si HTML/CSS/JS
    if not themes:
        themes = ["application_web"]

    # dédup en gardant l'ordre
    def uniq(xs: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in xs:
            n = norm_symbol(x)
            if n in THEMES and n not in seen:
                seen.add(n)
                out.append(n)
            elif n not in THEMES and x in THEMES and x not in seen:
                seen.add(x)
                out.append(x)
        return out

    def uniq_sk(xs: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in xs:
            n = norm_symbol(x)
            if n and n not in seen:
                seen.add(n)
                out.append(n)
        return out

    return uniq(themes)[:8], uniq_sk(skills)[:10]


def repo_to_project(repo: dict[str, Any]) -> dict[str, Any]:
    provider = str(repo.get("provider") or "github")
    name = str(repo.get("name") or repo.get("full_name") or "repo")
    pid = _project_id(name, provider)
    themes, skills = infer_themes_and_skills(repo)
    desc = (repo.get("description") or "").strip()
    blurb = desc[:200] if desc else f"Repo {provider}: {repo.get('full_name') or name}"
    return {
        "id": pid,
        "sets": ["projet"],
        "org": None,
        "themes": themes,
        "skills": skills,
        "blurb": blurb,
        "url": repo.get("html_url"),
        "source": provider,
        "full_name": repo.get("full_name"),
        "language": repo.get("language"),
    }


def fetch_remote_repos(*, limit: int = 100) -> dict[str, Any]:
    from session.git_remote import list_repos

    github = list_repos("github", limit=limit)
    gitlab = list_repos("gitlab", limit=limit)
    repos: list[dict[str, Any]] = []
    if github.get("ok"):
        repos.extend(github.get("repos") or [])
    if gitlab.get("ok"):
        repos.extend(gitlab.get("repos") or [])
    return {
        "ok": bool(github.get("ok") or gitlab.get("ok")),
        "github": github,
        "gitlab": gitlab,
        "repos": repos,
        "count": len(repos),
    }


def enrich_languages(repos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ajoute ``languages`` via API GitHub si token dispo."""
    from session.git_remote import _http_json, _resolve_token

    tok = _resolve_token("github")
    if not tok:
        return repos
    out: list[dict[str, Any]] = []
    for r in repos:
        row = dict(r)
        if row.get("provider") != "github" or row.get("languages"):
            out.append(row)
            continue
        full = row.get("full_name")
        if not full:
            out.append(row)
            continue
        res = _http_json(
            f"https://api.github.com/repos/{full}/languages",
            headers={
                "Authorization": f"Bearer {tok}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "SINDIA-git",
            },
        )
        if res.get("ok") and isinstance(res.get("data"), dict):
            row["languages"] = res["data"]
        out.append(row)
    return out


def import_and_seed(
    user_id: str = "moise",
    *,
    person: str = "moise",
    limit: int = 100,
    include_forks: bool = False,
) -> dict[str, Any]:
    """Fetch remotes → projets → seed graphe (merge avec catalogue manuel)."""
    from world import portfolio_graph as pg

    fetched = fetch_remote_repos(limit=limit)
    repos = list(fetched.get("repos") or [])
    if not include_forks:
        repos = [r for r in repos if not r.get("fork")]
    repos = enrich_languages(repos)

    imported = [repo_to_project(r) for r in repos]
    # Merge : manuels d'abord, puis import (skip id déjà présent)
    manual_ids = {p["id"] for p in pg.PROJECTS}
    # Map aliases : site_offre github → site_offre manuel
    merged = list(pg.PROJECTS)
    added: list[str] = []
    for proj in imported:
        if proj["id"] in manual_ids:
            # enrichir thèmes/skills du manuel
            for m in merged:
                if m["id"] != proj["id"]:
                    continue
                th = list(dict.fromkeys((m.get("themes") or []) + (proj.get("themes") or [])))
                sk = list(dict.fromkeys((m.get("skills") or []) + (proj.get("skills") or [])))
                m["themes"] = th
                m["skills"] = sk
                if proj.get("url") and not m.get("url"):
                    m["url"] = proj["url"]
                break
            continue
        merged.append(proj)
        added.append(proj["id"])
        manual_ids.add(proj["id"])

    # Patch runtime catalogue pour match_offer
    pg.PROJECTS[:] = merged

    cache = {
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "repos": repos,
        "projects": imported,
        "added_ids": added,
        "github_ok": bool((fetched.get("github") or {}).get("ok")),
        "gitlab_ok": bool((fetched.get("gitlab") or {}).get("ok")),
        "gitlab_error": (fetched.get("gitlab") or {}).get("error"),
    }
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    seeded = seed_portfolio_graph(user_id, person=person)
    return {
        "ok": bool(seeded.get("ok")) and bool(fetched.get("ok")),
        "fetched": {
            "github_ok": cache["github_ok"],
            "gitlab_ok": cache["gitlab_ok"],
            "gitlab_error": cache["gitlab_error"],
            "n_repos": len(repos),
        },
        "imported": len(imported),
        "added_ids": added,
        "n_projects_total": len(merged),
        "seed": seeded,
        "sample": [
            {
                "id": p["id"],
                "themes": p.get("themes"),
                "skills": p.get("skills"),
                "full_name": p.get("full_name"),
                "blurb": (p.get("blurb") or "")[:80],
            }
            for p in imported[:12]
        ],
    }
