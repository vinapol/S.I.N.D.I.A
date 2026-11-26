"""GitHub REST — issues (liste / détail / recherche), token local."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

_REPO_RE = re.compile(r"^(?:https?://github\.com/)?([^/\s]+)/([^/\s#]+?)(?:\.git)?/?$")


def _token() -> str | None:
    env = (os.getenv("GITHUB_MCP_PAT") or os.getenv("GITHUB_TOKEN") or "").strip()
    if env:
        return env
    try:
        from session.git_remote import _load_tokens

        return ((_load_tokens().get("github") or {}).get("token") or "").strip() or None
    except Exception:
        return None


def _http(url: str, *, token: str | None, method: str = "GET", body: dict | None = None) -> dict[str, Any]:
    hdrs = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "SINDIA-github-rest",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return {"ok": True, "data": json.loads(raw) if raw else {}}
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="ignore")[:400]
        return {"ok": False, "error": f"HTTP {e.code}: {err}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _parse_repo(repo: str | None, query: str | None) -> tuple[str, str] | None:
    for raw in (repo, query):
        if not raw:
            continue
        m = _REPO_RE.match(raw.strip())
        if m:
            return m.group(1), m.group(2).rstrip("/")
        # "owner/repo issues" → take first token
        tok = raw.strip().split()[0]
        m2 = _REPO_RE.match(tok)
        if m2:
            return m2.group(1), m2.group(2).rstrip("/")
    return None


def github_rest(
    user_id: str,
    query: str | None = None,
    repo: str | None = None,
    action: str = "list_issues",
    state: str = "open",
    issue_number: int | None = None,
    max_results: int = 10,
) -> dict[str, Any]:
    """Actions : list_issues | get_issue | search_issues."""
    tok = _token()
    act = (action or "list_issues").strip().lower()
    n = max(1, min(int(max_results or 10), 50))

    if act == "search_issues":
        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "query de recherche requise"}
        url = "https://api.github.com/search/issues?" + urllib.parse.urlencode(
            {"q": q, "per_page": n}
        )
        res = _http(url, token=tok)
        if not res.get("ok"):
            return res
        items = (res["data"] or {}).get("items") or []
        rows = [
            {
                "title": it.get("title"),
                "number": it.get("number"),
                "state": it.get("state"),
                "url": it.get("html_url"),
                "repo": ((it.get("repository_url") or "").split("/")[-1]),
            }
            for it in items[:n]
        ]
        return {
            "ok": True,
            "tool": "github_rest",
            "action": act,
            "count": len(rows),
            "data": rows,
            "summary": f"{len(rows)} issue(s) pour « {q[:80]} »",
            "user_id": user_id,
        }

    parsed = _parse_repo(repo, query)
    if not parsed:
        return {
            "ok": False,
            "error": "repo requis (owner/name) — ex. microsoft/vscode",
        }
    owner, name = parsed

    if act == "get_issue":
        num = issue_number
        if num is None and query:
            m = re.search(r"#?(\d+)\s*$", query.strip())
            if m:
                num = int(m.group(1))
        if not num:
            return {"ok": False, "error": "issue_number requis"}
        res = _http(
            f"https://api.github.com/repos/{owner}/{name}/issues/{int(num)}",
            token=tok,
        )
        if not res.get("ok"):
            return res
        it = res["data"] or {}
        row = {
            "title": it.get("title"),
            "number": it.get("number"),
            "state": it.get("state"),
            "body": (it.get("body") or "")[:4000],
            "url": it.get("html_url"),
            "user": (it.get("user") or {}).get("login"),
        }
        return {
            "ok": True,
            "tool": "github_rest",
            "action": act,
            "repo": f"{owner}/{name}",
            "data": [row],
            "summary": f"#{row.get('number')} {row.get('title')}",
            "user_id": user_id,
        }

    # list_issues (défaut)
    st = state if state in ("open", "closed", "all") else "open"
    url = (
        f"https://api.github.com/repos/{owner}/{name}/issues?"
        + urllib.parse.urlencode({"state": st, "per_page": n})
    )
    res = _http(url, token=tok)
    if not res.get("ok"):
        return res
    items = res.get("data") or []
    if not isinstance(items, list):
        return {"ok": False, "error": "réponse GitHub inattendue"}
    # exclure les PRs (issues API les mélange)
    rows = []
    for it in items:
        if it.get("pull_request"):
            continue
        rows.append(
            {
                "title": it.get("title"),
                "number": it.get("number"),
                "state": it.get("state"),
                "url": it.get("html_url"),
                "user": (it.get("user") or {}).get("login"),
            }
        )
        if len(rows) >= n:
            break
    return {
        "ok": True,
        "tool": "github_rest",
        "action": "list_issues",
        "repo": f"{owner}/{name}",
        "count": len(rows),
        "data": rows,
        "summary": f"{len(rows)} issue(s) {st} sur {owner}/{name}",
        "user_id": user_id,
    }
