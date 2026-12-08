"""Validation package-lock.json pour ``npm ci`` (Ultron).

- Refuse ``lockfileVersion`` < 2 (v1 peut omettre ``resolved`` et cacher
  ``git+ssh://…`` / HTTP link-local dans ``version`` / ``from``)
- SHA-256 du lockfile (proposition HITL + revérif avant exec)
- Chaque ``resolved`` doit être ``https://registry.npmjs.org/…``
- Extraction paquets + hôtes pour l'affichage HITL (pas « (lockfile) »)
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ide.proxy_allowlist import NPM_CI_ALLOWLIST, is_npm_ci_url_allowed

_REGISTRY_PREFIX = "https://registry.npmjs.org/"
_SCOPED_NAME_RE = re.compile(r"^(@[^/]+/[^@/]+)$")
_NAME_RE = re.compile(r"^([^@/]+)$")


class LockfileError(ValueError):
    """Lockfile invalide ou ``resolved`` hors allowlist."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_lockfile(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise LockfileError("package-lock.json absent ou symlink")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LockfileError(f"package-lock.json illisible: {exc}") from exc
    if not isinstance(data, dict):
        raise LockfileError("package-lock.json racine non-objet")
    return data


def validate_lockfile(path: Path) -> dict[str, Any]:
    """Valide le lockfile et retourne résumé HITL.

    Clés : ``sha256``, ``packages`` (name/version/resolved/host), ``hosts``.
    """
    data = load_lockfile(path)
    _require_lockfile_version(data)
    digest = sha256_file(path)
    packages, hosts = _extract_packages_and_hosts(data)
    return {
        "sha256": digest,
        "packages": packages,
        "hosts": sorted(hosts),
        "package_count": len(packages),
        "lockfileVersion": int(data["lockfileVersion"]),
    }


def _require_lockfile_version(data: dict[str, Any]) -> None:
    """Refuse tout lockfile npm format 1 (et absents / non-entiers).

    En v1, une dépendance peut n'avoir que ``version`` / ``from``
    (``git+ssh://…``, ``http://169.254.169.254/…``) sans ``resolved`` —
    le walk ne la verrait pas et ``npm ci`` l'installerait quand même.
    """
    raw = data.get("lockfileVersion")
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise LockfileError(
            f"lockfileVersion invalide ou absent: {raw!r} (minimum 2)"
        )
    if raw < 2:
        raise LockfileError(
            f"lockfileVersion {raw} refusé (minimum 2 ; format v1 contourne "
            "la validation des resolved)"
        )


def assert_lockfile_unchanged(path: Path, expected_sha256: str) -> dict[str, Any]:
    """Revérifie hash + resolved ; lève ``LockfileError`` si altéré."""
    summary = validate_lockfile(path)
    want = (expected_sha256 or "").strip().lower()
    got = str(summary["sha256"]).lower()
    if not want or want != got:
        raise LockfileError(
            f"lockfile_sha256 mismatch (attendu {want[:12]}…, obtenu {got[:12]}…)"
        )
    return summary


def assert_package_json_unchanged(path: Path, expected_sha256: str) -> str:
    """Revérifie le hash de ``package.json`` ; lève ``LockfileError`` si altéré."""
    if not path.is_file() or path.is_symlink():
        raise LockfileError("package.json absent ou symlink")
    got = sha256_file(path)
    want = (expected_sha256 or "").strip().lower()
    if not want or want != got.lower():
        raise LockfileError(
            f"package_json_sha256 mismatch (attendu {(want or '')[:12]}…, "
            f"obtenu {got[:12]}…)"
        )
    return got


def _extract_packages_and_hosts(
    data: dict[str, Any],
) -> tuple[list[dict[str, str]], set[str]]:
    packages: list[dict[str, str]] = []
    hosts: set[str] = set()
    seen: set[tuple[str, str]] = set()

    # lockfileVersion ≥ 2 : packages{"":…, "node_modules/x":…}
    # (v1 déjà refusé par _require_lockfile_version — pas de walk dependencies)
    pkgs = data.get("packages")
    if not isinstance(pkgs, dict):
        # Lock v2/v3 sans clé packages : refuse (fail-closed).
        raise LockfileError("lockfile v2+ sans objet packages")

    for key, meta in pkgs.items():
        if not isinstance(meta, dict):
            continue
        if key in ("", ".") or not str(key).startswith("node_modules/"):
            # Racine : pas de resolved attendu
            if meta.get("resolved"):
                _check_resolved(str(meta["resolved"]), hosts)
            continue
        name = _name_from_node_modules_key(str(key))
        version = str(meta.get("version") or "").strip()
        resolved = meta.get("resolved")
        if resolved is None:
            # Lien workspace / bundled sans resolved : ignore (pas d'egress).
            if meta.get("link") or meta.get("extraneous"):
                continue
            raise LockfileError(
                f"entrée sans resolved refusée: {key!r}"
            )
        host = _check_resolved(str(resolved), hosts)
        if name:
            item_key = (name, version)
            if item_key not in seen:
                seen.add(item_key)
                packages.append(
                    {
                        "name": name,
                        "version": version or "?",
                        "resolved": str(resolved),
                        "host": host,
                        "raw": f"{name}@{version}" if version else name,
                    }
                )

    return packages, hosts


def _name_from_node_modules_key(key: str) -> str:
    # node_modules/lodash → lodash
    # node_modules/@scope/pkg → @scope/pkg
    # node_modules/a/node_modules/b → b
    parts = key.split("node_modules/")
    tail = parts[-1] if parts else key
    if tail.startswith("@"):
        bits = tail.split("/")
        if len(bits) >= 2:
            return f"{bits[0]}/{bits[1]}"
        return tail
    return tail.split("/")[0]


def _check_resolved(resolved: str, hosts: set[str]) -> str:
    raw = (resolved or "").strip()
    if not raw:
        raise LockfileError("resolved vide")
    if not raw.startswith(_REGISTRY_PREFIX):
        # Accepte aussi http? Non — HTTPS only + préfixe exact.
        raise LockfileError(
            f"resolved hors registry.npmjs.org refusé: {raw!r}"
        )
    if not is_npm_ci_url_allowed(raw):
        raise LockfileError(f"resolved non autorisé: {raw!r}")
    parsed = urlparse(raw)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in NPM_CI_ALLOWLIST:
        raise LockfileError(f"hôte resolved refusé: {host!r}")
    hosts.add(host)
    return host
