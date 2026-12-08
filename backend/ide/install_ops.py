"""Installation de paquets IDE — HITL + proxy allowlist.

``ide.install(manager, packages)`` avec manager ∈ {pip, npm, cargo, apt, go}.

Politique :
- Refuse git+https, URL, chemins locaux, plages non épinglées si pins requis.
- Affiche noms + versions exacts pour le popup HITL.
- Si ``IDE_REQUIRE_HITL=1`` : n'installe pas ; retourne ``status=needs_hitl``
  avec une proposition (packages, versions, manager). Après acceptation :
  ``install_execute_approved(token)``.

Phase réseau (podman réel, hors stub) :
  conteneur dédié avec ``--network internal`` dont la seule sortie est un
  proxy HTTP(S) à liste blanche (voir ``proxy_allowlist``). Runtime normal :
  ``--network none``.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
import uuid
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.types import error_result, make_result

_LOG = logging.getLogger("sindia.ide.install")

MANAGERS: frozenset[str] = frozenset({"pip", "npm", "cargo", "apt", "go"})

# Propositions HITL en mémoire (tests / stub — pas de world_plans DB).
_proposals: dict[str, dict[str, Any]] = {}
# Jetons d'approbation distincts (jamais renvoyés à l'outil LLM).
_approval_tokens: dict[str, dict[str, Any]] = {}

DEFAULT_HITL_TTL_S = 3600.0

# Schémas / préfixes interdits (URLs, VCS, chemins).
_URL_SCHEME_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*)://", re.I)
_GIT_PLUS_RE = re.compile(r"^git\+", re.I)
_LOCAL_PATH_RE = re.compile(
    r"^(?:\./|\.\./|/|~[/\\]|file:|[a-zA-Z]:[\\/])",
)
_EXACT_SEMVER_RE = re.compile(
    r"^v?\d+(?:\.\d+){1,3}(?:[-+][A-Za-z0-9._-]+)?$"
)
_PIP_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def reset_install_proposals_for_tests() -> None:
    """Vide la file locale de propositions (tests)."""
    _proposals.clear()
    _approval_tokens.clear()


def install(
    backend: ExecBackend,
    slug: str,
    manager: str,
    packages: list[str],
    *,
    timeout_s: float | None = None,
    user_id: str = "",
) -> dict[str, Any]:
    """Propose ou exécute une installation selon ``IDE_REQUIRE_HITL``.

    En mode HITL : renvoie ``proposal_id`` **sans** jeton d'approbation
    (le jeton n'est émis que via ``approve_install_proposal`` canal humain).
    """
    t0 = time.monotonic()
    try:
        mgr = (manager or "").strip().lower()
        if mgr not in MANAGERS:
            return error_result(
                f"manager inconnu: {manager!r} (attendu: {sorted(MANAGERS)})",
                duration_ms=_ms(t0),
            )

        raw_pkgs = [str(p).strip() for p in (packages or []) if str(p).strip()]
        if not raw_pkgs:
            return error_result("liste de paquets vide", duration_ms=_ms(t0))

        parsed, err = validate_and_parse_packages(mgr, raw_pkgs)
        if err:
            return error_result(err, duration_ms=_ms(t0), rejected=True)

        display = [
            {"name": p["name"], "version": p["version"], "raw": p["raw"]}
            for p in parsed
        ]

        if config.IDE_REQUIRE_HITL:
            proposal_id = str(uuid.uuid4())
            uid = (user_id or "").strip()
            proposal = {
                "proposal_id": proposal_id,
                "kind": "ide_install",
                "status": "pending",
                "slug": slug,
                "user_id": uid,
                "manager": mgr,
                "packages": display,
                "versions": [p["version"] for p in display],
                "created_at": time.time(),
                "expires_at": time.time() + DEFAULT_HITL_TTL_S,
                "network": {
                    "mode": "internal_allowlist_proxy",
                    "note": (
                        "Phase install podman : --network internal + proxy HTTP(S) "
                        "à liste blanche (IDE_INSTALL_ALLOWLIST / proxy_allowlist). "
                        "Runtime hors install : --network none."
                    ),
                },
            }
            _proposals[proposal_id] = {
                **proposal,
                "backend_name": getattr(backend, "name", "unknown"),
            }
            # Pas de token dans la réponse outil — seulement proposal_id
            public = {k: v for k, v in proposal.items() if k != "backend_name"}
            return make_result(
                status="needs_hitl",
                exit_code=None,
                duration_ms=_ms(t0),
                proposal=public,
                proposal_id=proposal_id,
                manager=mgr,
                packages=display,
                hitl_pending=True,
                stdout=_format_hitl_summary(mgr, display),
            )

        return _execute_install(
            backend,
            slug,
            mgr,
            display,
            timeout_s=timeout_s,
            t0=t0,
            proposal_id=None,
        )
    except Exception as exc:  # noqa: BLE001
        _LOG.warning("install error: %s", type(exc).__name__)
        return error_result("install_failed", duration_ms=_ms(t0))


def npm_ci(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
    user_id: str = "",
) -> dict[str, Any]:
    """``npm ci`` depuis package-lock.json, HITL obligatoire si configuré.

    L'egress de cette phase est limité à ``registry.npmjs.org``.
    Le runtime hors install reste ``--network none``.
    """
    t0 = time.monotonic()
    try:
        from ide.paths import PathError, workspace_dir

        try:
            ws = workspace_dir(slug)
        except PathError as exc:
            return error_result(str(exc), duration_ms=_ms(t0))
        if not (ws / "package-lock.json").is_file():
            return error_result(
                "package-lock.json absent — npm ci refusé",
                duration_ms=_ms(t0),
                rejected=True,
            )
        display = [
            {
                "name": "(lockfile)",
                "version": "package-lock.json",
                "raw": "npm ci --ignore-scripts",
            }
        ]
        if config.IDE_REQUIRE_HITL:
            proposal_id = str(uuid.uuid4())
            uid = (user_id or "").strip()
            proposal = {
                "proposal_id": proposal_id,
                "kind": "ide_npm_ci",
                "status": "pending",
                "slug": slug,
                "user_id": uid,
                "manager": "npm_ci",
                "packages": display,
                "versions": ["package-lock.json"],
                "created_at": time.time(),
                "expires_at": time.time() + DEFAULT_HITL_TTL_S,
                "network": {
                    "mode": "npm_registry_proxy",
                    "egress": ["registry.npmjs.org"],
                    "runtime": "none",
                    "note": (
                        "npm ci via proxy limité à registry.npmjs.org. "
                        "Hors install : --network none."
                    ),
                },
            }
            _proposals[proposal_id] = {
                **proposal,
                "backend_name": getattr(backend, "name", "unknown"),
            }
            public = {k: v for k, v in proposal.items() if k != "backend_name"}
            return make_result(
                status="needs_hitl",
                exit_code=None,
                duration_ms=_ms(t0),
                proposal=public,
                proposal_id=proposal_id,
                manager="npm_ci",
                packages=display,
                hitl_pending=True,
                installed=False,
                stdout=_format_hitl_summary("npm_ci", display),
            )
        return _execute_npm_ci(
            backend, slug, timeout_s=timeout_s, t0=t0, proposal_id=None
        )
    except Exception as exc:  # noqa: BLE001
        _LOG.warning("npm_ci error: %s", type(exc).__name__)
        return error_result("npm_ci_failed", duration_ms=_ms(t0))


def approve_install_proposal(
    proposal_id: str,
    *,
    user_id: str = "",
    ttl_s: float = DEFAULT_HITL_TTL_S,
) -> dict[str, Any]:
    """Canal humain : passe pending → approved et émet un jeton one-shot.

    Ne doit jamais être exposé comme outil LLM.
    """
    t0 = time.monotonic()
    key = (proposal_id or "").strip()
    uid = (user_id or "").strip()
    if not key:
        return error_result("proposal_id requis", duration_ms=_ms(t0))
    if not uid:
        return error_result("user_id requis", duration_ms=_ms(t0))
    prop = _proposals.get(key)
    if prop is None:
        return error_result("proposition inconnue", duration_ms=_ms(t0))
    if prop.get("user_id") and prop.get("user_id") != uid:
        return error_result("user_mismatch", duration_ms=_ms(t0))
    if prop.get("status") != "pending":
        return error_result(
            f"proposition non approuvable (status={prop.get('status')})",
            duration_ms=_ms(t0),
        )
    now = time.time()
    if now > float(prop.get("expires_at") or 0):
        prop["status"] = "expired"
        return error_result("proposition expirée", duration_ms=_ms(t0))

    token = secrets.token_urlsafe(32)
    prop["status"] = "approved"
    prop["approved_at"] = now
    prop["user_id"] = uid
    _approval_tokens[token] = {
        "proposal_id": key,
        "user_id": uid,
        "created_at": now,
        "expires_at": now + max(1.0, float(ttl_s)),
        "consumed": False,
    }
    return make_result(
        status="ok",
        duration_ms=_ms(t0),
        proposal_id=key,
        approval_token=token,
        approved=True,
    )


def install_execute_approved(
    backend: ExecBackend,
    slug: str,
    token: str | None = None,
    *,
    proposal_id: str | None = None,
    timeout_s: float | None = None,
    user_id: str = "",
) -> dict[str, Any]:
    """Exécute une proposition après acceptation HITL (jeton distinct, one-shot).

    Refuse ``pending`` — il faut ``approve_install_proposal`` côté humain.
    """
    t0 = time.monotonic()
    try:
        approval = (token or "").strip()
        uid = (user_id or "").strip()
        if not approval:
            return error_result(
                "approval_token requis",
                duration_ms=_ms(t0),
            )
        tok = _approval_tokens.get(approval)
        if tok is None:
            return error_result("approval_token inconnu", duration_ms=_ms(t0))
        if tok.get("consumed"):
            return error_result("approval_token déjà consommé", duration_ms=_ms(t0))
        now = time.time()
        if now > float(tok.get("expires_at") or 0):
            return error_result("approval_token expiré", duration_ms=_ms(t0))
        if uid and tok.get("user_id") and tok["user_id"] != uid:
            return error_result("user_mismatch", duration_ms=_ms(t0))

        key = str(tok.get("proposal_id") or proposal_id or "").strip()
        prop = _proposals.get(key)
        if prop is None:
            return error_result("proposition inconnue", duration_ms=_ms(t0))
        if prop.get("status") == "pending":
            return error_result(
                "pending_not_executable — approbation humaine requise",
                duration_ms=_ms(t0),
                proposal_id=key,
            )
        if prop.get("status") == "executed":
            return error_result(
                "proposition déjà exécutée",
                duration_ms=_ms(t0),
                proposal_id=key,
            )
        if prop.get("status") != "approved":
            return error_result(
                f"proposition non exécutable (status={prop.get('status')})",
                duration_ms=_ms(t0),
                proposal_id=key,
            )
        if uid and prop.get("user_id") and prop["user_id"] != uid:
            return error_result("user_mismatch", duration_ms=_ms(t0))
        if slug and prop.get("slug") and slug != prop["slug"]:
            return error_result(
                f"slug mismatch: {slug!r} != {prop['slug']!r}",
                duration_ms=_ms(t0),
            )

        tok["consumed"] = True
        packages = list(prop.get("packages") or [])
        mgr = str(prop.get("manager") or "")
        ws_slug = str(prop.get("slug") or slug)

        if mgr == "npm_ci":
            result = _execute_npm_ci(
                backend,
                ws_slug,
                timeout_s=timeout_s,
                t0=t0,
                proposal_id=key,
            )
        else:
            result = _execute_install(
                backend,
                ws_slug,
                mgr,
                packages,
                timeout_s=timeout_s,
                t0=t0,
                proposal_id=key,
            )
        if result.get("status") == "ok":
            prop["status"] = "executed"
            prop["executed_at"] = time.time()
        result = dict(result)
        result["proposal_id"] = key
        result["approved"] = True
        return result
    except Exception as exc:  # noqa: BLE001
        _LOG.warning("install_execute error: %s", type(exc).__name__)
        return error_result("install_execute_failed", duration_ms=_ms(t0))


def validate_and_parse_packages(
    manager: str,
    packages: list[str],
) -> tuple[list[dict[str, str]] | None, str | None]:
    """Valide et normalise les specs. Retourne (parsed, error)."""
    require_pins = bool(getattr(config, "IDE_REQUIRE_PACKAGE_PINS", True))
    out: list[dict[str, str]] = []
    for raw in packages:
        bad = _reject_reason(raw)
        if bad:
            return None, f"paquet refusé ({bad}): {raw!r}"

        parsed = _parse_pinned(manager, raw)
        if parsed is None:
            if require_pins:
                return None, (
                    f"paquet non épinglé (policy pins): {raw!r} "
                    f"— utiliser name==version / name@version / name=version"
                )
            # Sans pins : name seul, version inconnue
            name = raw.strip()
            out.append({"name": name, "version": "", "raw": raw})
            continue

        name, version = parsed
        if require_pins and not version:
            return None, f"version manquante (policy pins): {raw!r}"
        if _looks_unpinned(raw, version):
            return None, f"plage de version refusée: {raw!r}"
        out.append({"name": name, "version": version, "raw": raw})
    return out, None


def get_proposal(proposal_id: str) -> dict[str, Any] | None:
    """Lecture test / debug d'une proposition locale."""
    prop = _proposals.get((proposal_id or "").strip())
    if prop is None:
        return None
    # Copie sans backend interne
    return {k: v for k, v in prop.items() if k != "backend_name"}


# ---------------------------------------------------------------------------
# Validation / parsing
# ---------------------------------------------------------------------------


def _reject_reason(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return "vide"
    if s.startswith("-"):
        return "option / leading dash"
    if _GIT_PLUS_RE.match(s) or "git+https" in s.lower() or "git+http" in s.lower():
        return "git+https / VCS"
    if _URL_SCHEME_RE.match(s):
        return "URL"
    if _LOCAL_PATH_RE.match(s):
        return "chemin local"
    if s.startswith("-e ") or s == "-e":
        return "editable / chemin local"
    lower = s.lower()
    if "git+" in lower:
        return "git+https / VCS"
    # Alias / URL / github / file / npm: n'importe où dans la version
    if "github:" in lower or "gist:" in lower or "bitbucket:" in lower:
        return "github/vcs alias"
    if "file:" in lower:
        return "file: alias"
    if "npm:" in lower:
        return "npm: alias"
    if "://" in s:
        return "URL"
    if "/@" in s or s.count("@") > 1 and not s.startswith("@"):
        # foo@https://… or foo@github:…
        after_at = s.rsplit("@", 1)[-1]
        if ":" in after_at or "/" in after_at and not after_at[0].isdigit():
            if any(x in after_at.lower() for x in ("http", "git", "file", "npm:", "github")):
                return "URL/alias version"
    return None


def _looks_unpinned(raw: str, version: str) -> bool:
    """Détecte ^ ~ * latest et opérateurs de plage ; exige pin exact."""
    ver = (version or "").strip()
    if not ver:
        return True
    if ver.lower() in ("latest", "next", "stable", "*"):
        return True
    if any(m in ver for m in ("^", "~", "*", ">", "<", "x", "X")):
        return True
    lowered = raw.replace("==", "\0").replace("@", "\0").replace("=", "\0", 1)
    for marker in (">=", "<=", "!=", "~=", ">", "<"):
        if marker in lowered:
            return True
    if "^" in raw or (raw.count("~") and "~=" not in raw):
        if re.search(r"[@=]\s*[\^~]", raw) or re.search(r"[\^~]\d", raw):
            return True
    # Exact pin: semver-like or pip pep440-ish without ranges
    if not (_EXACT_SEMVER_RE.match(ver) or _PIP_VERSION_RE.match(ver)):
        return True
    # Reject partial like "1" or "1.x"
    if re.fullmatch(r"v?\d+", ver):
        return True
    if re.search(r"\d+\.[xX*]", ver):
        return True
    return False


def _parse_pinned(manager: str, raw: str) -> tuple[str, str] | None:
    """Extrait (name, version) si format épinglé reconnu."""
    s = raw.strip()
    if manager == "pip":
        # name==version[+local][;markers] — on ignore extras [x]
        m = re.match(
            r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*==\s*([^\s;]+)",
            s,
        )
        if m:
            return m.group(1), m.group(2)
        return None

    if manager == "npm":
        # name@version — scoped @scope/name@version
        if s.startswith("@"):
            m = re.match(r"^(@[^@\s]+)\s*@\s*([^\s]+)$", s)
            if m:
                return m.group(1), m.group(2)
            return None
        m = re.match(r"^([^@\s]+)\s*@\s*([^\s]+)$", s)
        if m:
            return m.group(1), m.group(2)
        return None

    if manager == "cargo":
        # name@version ou name = "version"
        m = re.match(r"^([A-Za-z0-9_-]+)\s*@\s*([^\s]+)$", s)
        if m:
            return m.group(1), m.group(2)
        m = re.match(r'^([A-Za-z0-9_-]+)\s*=\s*"([^"]+)"\s*$', s)
        if m:
            return m.group(1), m.group(2)
        return None

    if manager == "apt":
        # name=version
        m = re.match(r"^([a-z0-9][a-z0-9+.-]*)\s*=\s*([^\s]+)$", s, re.I)
        if m:
            return m.group(1), m.group(2)
        return None

    if manager == "go":
        # module/path@v1.2.3
        m = re.match(r"^([^\s@]+)\s*@\s*(v?[^\s]+)$", s)
        if m:
            return m.group(1), m.group(2)
        return None

    return None


def _format_hitl_summary(manager: str, packages: list[dict[str, str]]) -> str:
    lines = [f"HITL install ({manager}):"]
    for p in packages:
        lines.append(f"  - {p['name']} @ {p['version']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Exécution (stub offline-safe)
# ---------------------------------------------------------------------------


def _npm_ci_argv() -> list[str]:
    return ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"]


def _npm_ci_env() -> dict[str, str]:
    return {
        "npm_config_registry": "https://registry.npmjs.org/",
        "NPM_CONFIG_REGISTRY": "https://registry.npmjs.org/",
        "npm_config_ignore_scripts": "true",
    }


def _node_modules_quota(slug: str) -> tuple[bool, dict[str, Any]]:
    """True si le workspace (dont node_modules) tient dans IDE_DISK_MB."""
    from ide.paths import workspace_dir
    from ide.quota import quota_snapshot

    ws = workspace_dir(slug)
    snap = quota_snapshot(ws)
    return (not bool(snap.get("over_soft"))), snap


def _execute_npm_ci(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None,
    t0: float,
    proposal_id: str | None,
) -> dict[str, Any]:
    """Exécute npm ci. Fake : marqueur local, aucun réseau."""
    argv = _npm_ci_argv()
    env = _npm_ci_env()
    backend_name = getattr(backend, "name", "")
    egress = ["registry.npmjs.org"]

    if backend_name == "fake":
        marker_rel = ".ide/npm-ci.json"
        payload = json.dumps(
            {
                "manager": "npm_ci",
                "argv": argv,
                "env_registry": env["npm_config_registry"],
                "egress": egress,
                "runtime_network": "none",
                "proposal_id": proposal_id,
            },
            ensure_ascii=False,
        )
        script = (
            "import pathlib, sys\n"
            f"p = pathlib.Path({marker_rel!r})\n"
            "p.parent.mkdir(parents=True, exist_ok=True)\n"
            "p.write_text(sys.stdin.read(), encoding='utf-8')\n"
            "nm = pathlib.Path('node_modules')\n"
            "nm.mkdir(exist_ok=True)\n"
            "(nm / '.installed').write_text('ok', encoding='utf-8')\n"
            "print(p.as_posix())\n"
        )
        result = backend.exec(
            slug,
            ["python3", "-c", script],
            cwd=".",
            stdin=payload,
            timeout_s=timeout_s,
        )
        out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
        fits, snap = _node_modules_quota(slug)
        out["node_modules_fits"] = fits
        out["quota"] = snap
        out["install_egress"] = egress
        out["network_runtime"] = "none"
        out["argv"] = argv
        out["manager"] = "npm_ci"
        if out.get("status") == "ok" and not fits:
            limit = snap.get("limit_mb")
            out["status"] = "error"
            out["error"] = (
                f"node_modules dépasse IDE_DISK_MB={limit}"
            )
        elif out.get("status") == "ok":
            out["installed"] = True
            out["files_changed"] = list(
                dict.fromkeys([*(out.get("files_changed") or []), marker_rel, "node_modules/.installed"])
            )
        out.setdefault("duration_ms", _ms(t0))
        return out

    runner = getattr(backend, "exec_npm_ci", None)
    if callable(runner):
        result = runner(slug, argv, env=env, timeout_s=timeout_s)
        out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
    else:
        out = make_result(
            status="ok",
            exit_code=0,
            stdout=(
                "npm ci non exécuté : backend sans phase proxy registry.npmjs.org. "
                "Runtime hors install : --network none."
            ),
            offline_stub=True,
            argv=argv,
        )
    fits, snap = _node_modules_quota(slug)
    out["node_modules_fits"] = fits
    out["quota"] = snap
    out["install_egress"] = egress
    out["network_runtime"] = "none"
    out["manager"] = "npm_ci"
    out["proposal_id"] = proposal_id
    if out.get("status") == "ok" and not fits:
        out["status"] = "error"
        out["error"] = f"node_modules dépasse IDE_DISK_MB={snap.get('limit_mb')}"
    out.setdefault("duration_ms", _ms(t0))
    return out


def _execute_install(
    backend: ExecBackend,
    slug: str,
    manager: str,
    packages: list[dict[str, str]],
    *,
    timeout_s: float | None,
    t0: float,
    proposal_id: str | None,
) -> dict[str, Any]:
    """Install offline-safe : fake écrit un marqueur ; autres backends : argv dry stub."""
    backend_name = getattr(backend, "name", "")

    if backend_name == "fake":
        # Écrit un manifeste local — aucun réseau.
        manifest = {
            "manager": manager,
            "packages": packages,
            "proposal_id": proposal_id,
            "offline_stub": True,
        }
        payload = json.dumps(manifest, ensure_ascii=False, indent=2)
        # Via exec echo/python pour rester dans le sandbox fake
        marker_rel = ".ide/installed.json"
        # Utilise un petit script python pour mkdir + write (portable)
        script = (
            "import json, pathlib, sys\n"
            f"p = pathlib.Path({marker_rel!r})\n"
            "p.parent.mkdir(parents=True, exist_ok=True)\n"
            "p.write_text(sys.stdin.read(), encoding='utf-8')\n"
            "print(p.as_posix())\n"
        )
        result = backend.exec(
            slug,
            ["python3", "-c", script],
            cwd=".",
            stdin=payload,
            timeout_s=timeout_s,
        )
        out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
        if out.get("status") == "ok":
            out["installed"] = packages
            out["manager"] = manager
            out["files_changed"] = list(
                dict.fromkeys([*(out.get("files_changed") or []), marker_rel])
            )
            out["offline_stub"] = True
            out["network"] = "none"
        out.setdefault("duration_ms", _ms(t0))
        return out

    # Podman / bwrap : pour l'instant stub documenté (pas de vrai réseau ici).
    # Construit l'argv attendu pour audit, sans l'exécuter si network phase absente.
    argv = _build_install_argv(manager, packages)
    note = (
        "Install réelle non exécutée dans ce stub : phase réseau podman "
        "(--network internal + proxy allowlist) non branchée. "
        "Utiliser backend fake pour tests offline."
    )
    return make_result(
        status="ok",
        exit_code=0,
        duration_ms=_ms(t0),
        stdout=note,
        installed=packages,
        manager=manager,
        argv=argv,
        offline_stub=True,
        network="deferred_internal_allowlist",
        proposal_id=proposal_id,
    )


def _build_install_argv(manager: str, packages: list[dict[str, str]]) -> list[str]:
    specs = [p.get("raw") or f"{p['name']}@{p['version']}" for p in packages]
    # ``--`` avant specs pour bloquer injection d'options
    if manager == "pip":
        return ["pip", "install", "--no-deps", "--disable-pip-version-check", "--", *specs]
    if manager == "npm":
        return ["npm", "install", "--ignore-scripts", "--no-fund", "--no-audit", "--", *specs]
    if manager == "cargo":
        return ["cargo", "add", "--", *[f"{p['name']}@{p['version']}" for p in packages]]
    if manager == "apt":
        return ["apt-get", "install", "-y", "--no-install-recommends", "--", *specs]
    if manager == "go":
        return ["go", "get", "--", *[f"{p['name']}@{p['version']}" for p in packages]]
    return ["false"]


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
