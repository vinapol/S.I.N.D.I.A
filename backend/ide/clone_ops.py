"""Clone git / bundle d'un commit dans un workspace IDE.

Chemin réseau (install-network) + HITL. Refuse toute copie hôte d'un
répertoire local (pas de ``cp -a`` / ``shutil.copytree`` depuis l'hôte).
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, ensure_workspace_dir, validate_slug, workspace_dir
from ide.types import error_result, make_result

_BUNDLE_SUFFIXES = (".bundle", ".gitbundle")
_GIT_URL_RE = re.compile(
    r"^(?:https?://|git://|ssh://|git@)[^\s]+$",
    re.I,
)
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$", re.I)
# F35 — hôtes non publics (SSRF / clone vers LAN).
_BLOCKED_HOST_RE = re.compile(
    r"(?i)^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|169\.254\.|::1$|"
    r"fc[0-9a-f]{2}:|fd[0-9a-f]{2}:|.*\.local$|"
    r"172\.(1[6-9]|2[0-9]|3[0-1])\.)"
)


def _validate_commit(commit: str | None) -> str | None:
    raw = (commit or "").strip()
    if not raw:
        return None
    if raw.startswith("-"):
        raise ValueError("commit refusant leading dash")
    if not _COMMIT_RE.match(raw):
        raise ValueError("commit invalide (attendu [0-9a-f]{7,40})")
    return raw


def _public_git_host(url: str) -> bool:
    """True si l'hôte semble public (pas loopback / RFC1918 / link-local)."""
    raw = (url or "").strip()
    host = ""
    if raw.startswith("git@"):
        # git@github.com:org/repo.git
        host = raw[4:].split(":", 1)[0]
    else:
        parsed = urlparse(raw)
        host = parsed.hostname or ""
    host = host.strip().strip("[]").lower()
    if not host:
        return False
    if _BLOCKED_HOST_RE.match(host):
        return False
    return True


def clone_repo(
    backend: ExecBackend,
    slug: str,
    *,
    url: str | None = None,
    bundle: str | None = None,
    commit: str | None = None,
    approved: bool = False,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Clone une URL distante ou un bundle *déjà dans* le workspace.

    - ``url`` : https/git/ssh — nécessite HITL si ``IDE_REQUIRE_HITL``.
    - ``bundle`` : chemin relatif workspace vers un ``.bundle`` (pas un dir hôte).
    - ``commit`` : checkout optionnel après clone.
    """
    t0 = time.monotonic()
    try:
        safe = validate_slug(slug)
        ensure_workspace_dir(safe)

        src_url = (url or "").strip() or None
        src_bundle = (bundle or "").strip() or None
        if bool(src_url) == bool(src_bundle):
            return error_result(
                "fournir exactement une source: url=… ou bundle=…",
                duration_ms=_ms(t0),
            )

        # Refuse copie hôte de répertoire
        refused = _refuse_host_directory(src_url, src_bundle)
        if refused:
            return error_result(refused, duration_ms=_ms(t0), rejected=True)

        needs_network = bool(src_url)
        if needs_network or config.IDE_REQUIRE_HITL:
            if config.IDE_REQUIRE_HITL and not approved:
                return make_result(
                    status="needs_hitl",
                    exit_code=None,
                    duration_ms=_ms(t0),
                    hitl_pending=True,
                    kind="ide_clone",
                    slug=safe,
                    url=src_url,
                    bundle=src_bundle,
                    commit=(commit or "").strip() or None,
                    network=needs_network,
                    stdout=(
                        f"Clone IDE en attente HITL "
                        f"(source={'url' if src_url else 'bundle'}, "
                        f"network={needs_network})"
                    ),
                )

        if src_url:
            return _clone_from_url(
                backend, safe, src_url, commit=commit, timeout_s=timeout_s, t0=t0
            )
        return _clone_from_bundle(
            backend, safe, src_bundle or "", commit=commit, timeout_s=timeout_s, t0=t0
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _refuse_host_directory(url: str | None, bundle: str | None) -> str | None:
    """Bloque si la source pointe vers un répertoire de l'hôte à copier."""
    candidates = [c for c in (url, bundle) if c]
    for raw in candidates:
        # URL distante OK
        if _GIT_URL_RE.match(raw):
            continue
        parsed = urlparse(raw)
        if parsed.scheme in ("http", "https", "git", "ssh"):
            continue
        # file:// ou chemin nu
        local = raw
        if parsed.scheme == "file":
            local = parsed.path or ""
        path = Path(local).expanduser()
        try:
            if path.exists() and path.is_dir():
                return (
                    "copie hôte d'un répertoire refusée — "
                    "utiliser une URL distante ou un bundle .bundle dans le workspace"
                )
            if path.exists() and path.is_file():
                # Fichier hors workspace = refuse (pas de lecture hôte arbitraire)
                # Exception : on n'accepte que bundle *relatif* workspace (géré après)
                if path.suffix.lower() in _BUNDLE_SUFFIXES or raw.endswith(
                    _BUNDLE_SUFFIXES
                ):
                    # Chemin absolu hôte vers bundle : refuse aussi (pas de host read)
                    if path.is_absolute():
                        return (
                            "bundle hôte absolu refusé — placez le .bundle "
                            "dans le workspace et passez un chemin relatif"
                        )
                else:
                    return "source locale non-bundle refusée"
        except OSError:
            continue
    return None


def _clone_from_url(
    backend: ExecBackend,
    slug: str,
    url: str,
    *,
    commit: str | None,
    timeout_s: float | None,
    t0: float,
) -> dict[str, Any]:
    if not _GIT_URL_RE.match(url) and urlparse(url).scheme not in (
        "http",
        "https",
        "git",
        "ssh",
    ):
        return error_result("URL git invalide", duration_ms=_ms(t0), rejected=True)

    # Clone dans un sous-dossier temporaire puis move content — ici : clone .
    # Workspace doit être vide (hors .home)
    ws = workspace_dir(slug)
    non_home = [p for p in ws.iterdir() if p.name != ".home"]
    if non_home:
        return error_result(
            "workspace non vide — clone refusé",
            duration_ms=_ms(t0),
        )

    if (url or "").startswith("-"):
        return error_result("URL refusant leading dash", duration_ms=_ms(t0), rejected=True)
    if not _public_git_host(url):
        return error_result(
            "hôte git non public refusé",
            duration_ms=_ms(t0),
            rejected=True,
        )
    try:
        safe_commit = _validate_commit(commit)
    except ValueError as exc:
        return error_result(str(exc), duration_ms=_ms(t0), rejected=True)

    argv = ["git", "clone", "--depth", "1", "--", url, "."]
    # depth 1 puis checkout commit si fourni (fetch deepen si besoin)
    result = backend.exec(
        slug,
        argv,
        cwd=".",
        timeout_s=timeout_s,
        env={"GIT_TERMINAL_PROMPT": "0"},
    )
    if not isinstance(result, dict):
        return error_result("réponse backend invalide", duration_ms=_ms(t0))
    if result.get("status") == "error" or (
        result.get("exit_code") not in (0, None) and result.get("exit_code") != 0
    ):
        return make_result(
            status="error",
            exit_code=result.get("exit_code"),
            stdout=str(result.get("stdout") or ""),
            stderr=str(result.get("stderr") or ""),
            duration_ms=_ms(t0),
            error=result.get("error") or "git clone échoué",
            network=True,
        )

    if safe_commit:
        co = backend.exec(
            slug,
            ["git", "checkout", "--", safe_commit],
            cwd=".",
            timeout_s=timeout_s,
        )
        if isinstance(co, dict) and (
            co.get("status") == "error" or co.get("exit_code") not in (0, None)
        ):
            return make_result(
                status="error",
                exit_code=co.get("exit_code"),
                stdout=str(co.get("stdout") or ""),
                stderr=str(co.get("stderr") or ""),
                duration_ms=_ms(t0),
                error=co.get("error") or "git checkout commit échoué",
                network=True,
            )

    return make_result(
        status="ok",
        exit_code=0,
        stdout=str(result.get("stdout") or ""),
        stderr=str(result.get("stderr") or ""),
        duration_ms=_ms(t0),
        slug=slug,
        url=url,
        commit=safe_commit,
        network=True,
        cloned=True,
    )


def _clone_from_bundle(
    backend: ExecBackend,
    slug: str,
    bundle_rel: str,
    *,
    commit: str | None,
    timeout_s: float | None,
    t0: float,
) -> dict[str, Any]:
    rel = (bundle_rel or "").strip()
    if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        return error_result(
            "bundle doit être un chemin relatif workspace",
            duration_ms=_ms(t0),
            rejected=True,
        )
    if rel.startswith("-"):
        return error_result(
            "bundle refusant leading dash",
            duration_ms=_ms(t0),
            rejected=True,
        )
    lower = rel.lower()
    if not any(lower.endswith(s) for s in _BUNDLE_SUFFIXES):
        return error_result(
            "bundle invalide (extension .bundle attendue)",
            duration_ms=_ms(t0),
            rejected=True,
        )
    try:
        safe_commit = _validate_commit(commit)
    except ValueError as exc:
        return error_result(str(exc), duration_ms=_ms(t0), rejected=True)

    dest = "_cloned"
    result = backend.exec(
        slug,
        ["git", "clone", "--", rel, dest],
        cwd=".",
        timeout_s=timeout_s,
    )
    if not isinstance(result, dict):
        return error_result("réponse backend invalide", duration_ms=_ms(t0))
    if result.get("exit_code") not in (0, None):
        return make_result(
            status="error",
            exit_code=result.get("exit_code"),
            stdout=str(result.get("stdout") or ""),
            stderr=str(result.get("stderr") or ""),
            duration_ms=_ms(t0),
            error=result.get("error") or "git clone bundle échoué",
        )

    if safe_commit:
        co = backend.exec(
            slug,
            ["git", "checkout", "--", safe_commit],
            cwd=dest,
            timeout_s=timeout_s,
        )
        if isinstance(co, dict) and co.get("exit_code") not in (0, None):
            return make_result(
                status="error",
                exit_code=co.get("exit_code"),
                stdout=str(co.get("stdout") or ""),
                stderr=str(co.get("stderr") or ""),
                duration_ms=_ms(t0),
                error=co.get("error") or "git checkout commit échoué",
            )

    # Déplace le contenu vers la racine workspace (hors .home / bundle)
    backend.exec(
        slug,
        [
            "bash",
            "-lc",
            (
                f'for f in "{dest}"/* "{dest}"/.[!.]* "{dest}"/..?*; do '
                f'[ -e "$f" ] || continue; '
                f'base=$(basename "$f"); '
                f'[ "$base" = "." ] || [ "$base" = ".." ] && continue; '
                f'mv "$f" .; done; rmdir "{dest}" 2>/dev/null || rm -rf "{dest}"'
            ),
        ],
        cwd=".",
        timeout_s=timeout_s,
    )

    return make_result(
        status="ok",
        exit_code=0,
        stdout=str(result.get("stdout") or ""),
        stderr=str(result.get("stderr") or ""),
        duration_ms=_ms(t0),
        slug=slug,
        bundle=rel,
        commit=(commit or "").strip() or None,
        network=False,
        cloned=True,
    )


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
