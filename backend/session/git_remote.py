"""GitHub + GitLab — clone / branche / PR-MR (HITL). Tokens hors mémoire faits."""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_SECRETS = _BACKEND / "data" / "git_tokens.json"


def _load_tokens() -> dict[str, Any]:
    if not _SECRETS.exists():
        return {}
    try:
        return json.loads(_SECRETS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_tokens(data: dict[str, Any]) -> None:
    _SECRETS.parent.mkdir(parents=True, exist_ok=True)
    _SECRETS.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(_SECRETS, 0o600)
    except Exception:
        pass


def set_token(provider: str, token: str) -> dict[str, Any]:
    if provider not in ("github", "gitlab"):
        return {"ok": False, "error": "provider invalide"}
    data = _load_tokens()
    data[provider] = {"token": token.strip()}
    if provider == "gitlab":
        data[provider]["base_url"] = os.getenv(
            "GITLAB_BASE_URL", "https://gitlab.com"
        ).rstrip("/")
    _save_tokens(data)
    return {"ok": True, "provider": provider}


def token_status() -> dict[str, Any]:
    data = _load_tokens()
    return {
        "ok": True,
        "github": bool((data.get("github") or {}).get("token")),
        "gitlab": bool((data.get("gitlab") or {}).get("token")),
        "gitlab_base": (data.get("gitlab") or {}).get("base_url")
        or os.getenv("GITLAB_BASE_URL", "https://gitlab.com"),
    }


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    data = None
    hdrs = {"Accept": "application/json", "User-Agent": "SINDIA-git"}
    if headers:
        hdrs.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return {"ok": True, "data": json.loads(raw) if raw else {}}
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="ignore")[:500]
        return {"ok": False, "error": f"HTTP {e.code}: {err}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def list_repos(provider: str, *, limit: int = 30) -> dict[str, Any]:
    tokens = _load_tokens()
    tok = (tokens.get(provider) or {}).get("token")
    if not tok:
        return {
            "ok": False,
            "error": f"Token {provider} manquant. POST /assist/git/token",
        }
    if provider == "github":
        res = _http_json(
            f"https://api.github.com/user/repos?per_page={limit}&sort=updated",
            headers={"Authorization": f"Bearer {tok}"},
        )
        if not res.get("ok"):
            return res
        repos = [
            {
                "id": r.get("full_name"),
                "name": r.get("name"),
                "full_name": r.get("full_name"),
                "clone_url": r.get("clone_url"),
                "ssh_url": r.get("ssh_url"),
                "default_branch": r.get("default_branch") or "main",
                "private": r.get("private"),
            }
            for r in (res.get("data") or [])
        ]
        return {"ok": True, "provider": "github", "repos": repos}

    base = (tokens.get("gitlab") or {}).get("base_url") or "https://gitlab.com"
    res = _http_json(
        f"{base}/api/v4/projects?membership=true&simple=true&per_page={limit}&order_by=last_activity_at",
        headers={"PRIVATE-TOKEN": tok},
    )
    if not res.get("ok"):
        return res
    repos = [
        {
            "id": r.get("id"),
            "name": r.get("name"),
            "full_name": r.get("path_with_namespace"),
            "clone_url": r.get("http_url_to_repo"),
            "ssh_url": r.get("ssh_url_to_repo"),
            "default_branch": r.get("default_branch") or "main",
            "private": r.get("visibility") != "public",
        }
        for r in (res.get("data") or [])
    ]
    return {"ok": True, "provider": "gitlab", "repos": repos}


def clone_repo(
    provider: str,
    *,
    clone_url: str,
    name: str | None = None,
    user_id: str = DEFAULT_USER_ID,
    dest_parent: str | None = None,
    default_branch: str = "main",
    activate: bool = True,
) -> dict[str, Any]:
    """Clone dans un workspace local et enregistre code_projects."""
    tokens = _load_tokens()
    tok = (tokens.get(provider) or {}).get("token")
    parent = Path(
        dest_parent
        or os.getenv("SINDIA_WORKSPACES", str(_BACKEND.parent.parent / "workspaces"))
    ).expanduser()
    parent.mkdir(parents=True, exist_ok=True)
    repo_name = name or clone_url.rstrip("/").split("/")[-1].replace(".git", "")
    dest = parent / repo_name
    if dest.exists():
        # pull
        try:
            subprocess.run(
                ["git", "-C", str(dest), "pull", "--ff-only"],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    else:
        url = clone_url
        if tok and clone_url.startswith("https://"):
            # inject token for HTTPS
            if provider == "github":
                url = clone_url.replace(
                    "https://", f"https://x-access-token:{tok}@", 1
                )
            else:
                url = clone_url.replace("https://", f"https://oauth2:{tok}@", 1)
        try:
            r = subprocess.run(
                ["git", "clone", "--branch", default_branch, url, str(dest)],
                capture_output=True,
                text=True,
                timeout=300,
            )
            if r.returncode != 0:
                # retry without branch
                r = subprocess.run(
                    ["git", "clone", url, str(dest)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
            if r.returncode != 0:
                return {"ok": False, "error": r.stderr[-800:] or "clone failed"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    from session.projects import create_project, list_projects, update_project

    stack = "fullstack"
    if (dest / "package.json").exists() and not (dest / "pyproject.toml").exists():
        stack = "react"
    elif any((dest / p).exists() for p in ("pyproject.toml", "requirements.txt", "setup.py")):
        stack = "python" if not (dest / "package.json").exists() else "fullstack"

    existing = list_projects(user_id)
    for p in existing.get("projects") or []:
        if Path(p["root_path"]).resolve() == dest.resolve():
            update_project(
                user_id,
                p["id"],
                remote_provider=provider,
                remote_url=clone_url,
                default_branch=default_branch,
                clone_path=str(dest),
            )
            if activate:
                from session.projects import activate_project

                activate_project(user_id, p["id"])
            return {"ok": True, "project": p, "path": str(dest), "cloned": False}

    created = create_project(
        user_id=user_id,
        name=repo_name,
        root_path=str(dest),
        stack=stack,
        remote_provider=provider,
        remote_url=clone_url,
        default_branch=default_branch,
        clone_path=str(dest),
        activate=activate,
    )
    created["path"] = str(dest)
    created["cloned"] = True
    return created


def create_branch_commit_push(
    user_id: str,
    *,
    branch: str,
    commit_message: str,
    push: bool = False,
) -> dict[str, Any]:
    """Crée une branche + commit local ; push seulement si push=True (HITL)."""
    from session.projects import get_active_project

    proj = get_active_project(user_id)
    if not proj:
        return {"ok": False, "error": "aucun projet actif"}
    root = Path(proj["root_path"])
    if not (root / ".git").exists():
        return {"ok": False, "error": "pas un dépôt git"}

    def run(args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            args, cwd=str(root), capture_output=True, text=True, timeout=60
        )

    run(["git", "checkout", "-B", branch])
    run(["git", "add", "-A"])
    st = run(["git", "status", "--porcelain"])
    if not (st.stdout or "").strip():
        return {"ok": True, "branch": branch, "committed": False, "message": "rien à committer"}
    c = run(["git", "commit", "-m", commit_message])
    if c.returncode != 0:
        return {"ok": False, "error": c.stderr or c.stdout}
    out: dict[str, Any] = {
        "ok": True,
        "branch": branch,
        "committed": True,
        "pushed": False,
    }
    if push:
        p = run(["git", "push", "-u", "origin", branch])
        out["pushed"] = p.returncode == 0
        if p.returncode != 0:
            out["ok"] = False
            out["error"] = p.stderr or p.stdout
    return out


def open_merge_request(
    user_id: str,
    *,
    title: str,
    body: str = "",
    head_branch: str,
    base_branch: str | None = None,
) -> dict[str, Any]:
    """Ouvre une PR GitHub ou MR GitLab pour le projet actif (HITL confirmé)."""
    from session.projects import get_active_project

    proj = get_active_project(user_id)
    if not proj:
        return {"ok": False, "error": "aucun projet actif"}
    provider = proj.get("remote_provider")
    remote_url = proj.get("remote_url") or ""
    if not provider or not remote_url:
        return {"ok": False, "error": "projet sans remote_provider/url"}
    base = base_branch or proj.get("default_branch") or "main"
    tokens = _load_tokens()
    tok = (tokens.get(provider) or {}).get("token")
    if not tok:
        return {"ok": False, "error": f"token {provider} manquant"}

    if provider == "github":
        # extract owner/repo
        m = remote_url.rstrip("/").replace(".git", "")
        parts = m.split("github.com/")[-1].split("/")
        if len(parts) < 2:
            return {"ok": False, "error": "URL GitHub invalide"}
        owner, repo = parts[0], parts[1]
        res = _http_json(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            method="POST",
            headers={"Authorization": f"Bearer {tok}"},
            body={
                "title": title,
                "body": body,
                "head": head_branch,
                "base": base,
            },
        )
        if not res.get("ok"):
            return res
        data = res.get("data") or {}
        return {
            "ok": True,
            "provider": "github",
            "url": data.get("html_url"),
            "number": data.get("number"),
        }

    base_url = (tokens.get("gitlab") or {}).get("base_url") or "https://gitlab.com"
    # path_with_namespace from URL
    path = remote_url.rstrip("/").replace(".git", "").split(base_url.replace("https://", "").split("/")[0])
    # simpler: use project id if numeric stored in remote, else encode path
    full = proj.get("name")
    # parse path_with_namespace
    if "gitlab" in remote_url:
        ns = remote_url.split("gitlab")[-1]
        ns = ns.split("://")[-1] if "://" in remote_url else remote_url
        # https://gitlab.com/group/proj.git
        after = remote_url.split("/", 3)[-1].replace(".git", "")
        if "gitlab.com/" in remote_url:
            after = remote_url.split("gitlab.com/", 1)[1].replace(".git", "")
        encoded = urllib.parse.quote(after, safe="")
    else:
        encoded = urllib.parse.quote(str(full), safe="")
    res = _http_json(
        f"{base_url}/api/v4/projects/{encoded}/merge_requests",
        method="POST",
        headers={"PRIVATE-TOKEN": tok},
        body={
            "source_branch": head_branch,
            "target_branch": base,
            "title": title,
            "description": body,
        },
    )
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    return {
        "ok": True,
        "provider": "gitlab",
        "url": data.get("web_url"),
        "number": data.get("iid"),
    }
