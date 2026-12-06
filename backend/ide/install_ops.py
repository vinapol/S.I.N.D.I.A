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
import re
import time
import uuid
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.types import error_result, make_result

MANAGERS: frozenset[str] = frozenset({"pip", "npm", "cargo", "apt", "go"})

# Propositions HITL en mémoire (tests / stub — pas de world_plans DB).
_proposals: dict[str, dict[str, Any]] = {}

# Schémas / préfixes interdits (URLs, VCS, chemins).
_URL_SCHEME_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*)://", re.I)
_GIT_PLUS_RE = re.compile(r"^git\+", re.I)
_LOCAL_PATH_RE = re.compile(
    r"^(?:\./|\.\./|/|~[/\\]|file:|[a-zA-Z]:[\\/])",
)

def reset_install_proposals_for_tests() -> None:
    """Vide la file locale de propositions (tests)."""
    _proposals.clear()


def install(
    backend: ExecBackend,
    slug: str,
    manager: str,
    packages: list[str],
    *,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Propose ou exécute une installation selon ``IDE_REQUIRE_HITL``.

    Retourne ``needs_hitl`` + payload proposition si HITL obligatoire.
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
            token = proposal_id  # jeton = id (simple, local)
            proposal = {
                "proposal_id": proposal_id,
                "token": token,
                "kind": "ide_install",
                "status": "pending",
                "slug": slug,
                "manager": mgr,
                "packages": display,
                "versions": [p["version"] for p in display],
                "network": {
                    "mode": "internal_allowlist_proxy",
                    "note": (
                        "Phase install podman : --network internal + proxy HTTP(S) "
                        "à liste blanche (IDE_INSTALL_ALLOWLIST / proxy_allowlist). "
                        "Runtime hors install : --network none."
                    ),
                },
                "created_at": time.time(),
            }
            _proposals[proposal_id] = {
                **proposal,
                "backend_name": getattr(backend, "name", "unknown"),
            }
            return make_result(
                status="needs_hitl",
                exit_code=None,
                duration_ms=_ms(t0),
                proposal=proposal,
                proposal_id=proposal_id,
                token=token,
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
        return error_result(str(exc), duration_ms=_ms(t0))


def install_execute_approved(
    backend: ExecBackend,
    slug: str,
    token: str | None = None,
    *,
    proposal_id: str | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Exécute une proposition après acceptation HITL.

    Stub : enregistre l'approbation + install offline-safe sur fake backend
    (écriture d'un marqueur workspace, pas de réseau).
    """
    t0 = time.monotonic()
    try:
        key = (proposal_id or token or "").strip()
        if not key:
            return error_result(
                "token ou proposal_id requis",
                duration_ms=_ms(t0),
            )
        prop = _proposals.get(key)
        if prop is None:
            return error_result(
                f"proposition inconnue: {key}",
                duration_ms=_ms(t0),
            )
        if prop.get("status") == "executed":
            return error_result(
                "proposition déjà exécutée",
                duration_ms=_ms(t0),
                proposal_id=key,
            )
        if prop.get("status") not in ("pending", "approved"):
            return error_result(
                f"proposition non exécutable (status={prop.get('status')})",
                duration_ms=_ms(t0),
                proposal_id=key,
            )

        # Cohérence slug
        if slug and prop.get("slug") and slug != prop["slug"]:
            return error_result(
                f"slug mismatch: {slug!r} != {prop['slug']!r}",
                duration_ms=_ms(t0),
            )

        prop["status"] = "approved"
        prop["approved_at"] = time.time()

        packages = list(prop.get("packages") or [])
        mgr = str(prop.get("manager") or "")
        ws_slug = str(prop.get("slug") or slug)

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
        return error_result(str(exc), duration_ms=_ms(t0))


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
    if _GIT_PLUS_RE.match(s) or "git+https" in s.lower() or "git+http" in s.lower():
        return "git+https / VCS"
    if _URL_SCHEME_RE.match(s):
        return "URL"
    if _LOCAL_PATH_RE.match(s):
        return "chemin local"
    # Path-like mid-string (pip -e ./pkg)
    if s.startswith("-e ") or s == "-e":
        return "editable / chemin local"
    lower = s.lower()
    if "git+" in lower:
        return "git+https / VCS"
    return None


def _looks_unpinned(raw: str, version: str) -> bool:
    """Détecte ^ ~ * et opérateurs de plage dans la spec."""
    # Version déjà extraite : si elle contient des opérateurs de plage
    ver = version or ""
    if any(m in ver for m in ("^", "~", "*", ">", "<")):
        return True
    # Spec brute (hors sépareurs name/version)
    lowered = raw.replace("==", "\0").replace("@", "\0").replace("=", "\0", 1)
    for marker in (">=", "<=", "!=", "~=", ">", "<"):
        if marker in lowered:
            return True
    if "^" in raw or (raw.count("~") and "~=" not in raw):
        # cargo/npm caret / tilde
        if re.search(r"[@=]\s*[\^~]", raw) or re.search(r"[\^~]\d", raw):
            return True
    if "*" in ver or ver.strip() == "*":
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
    if manager == "pip":
        return ["pip", "install", "--no-deps", "--disable-pip-version-check", *specs]
    if manager == "npm":
        return ["npm", "install", "--ignore-scripts", "--no-fund", "--no-audit", *specs]
    if manager == "cargo":
        # cargo add name@version …
        return ["cargo", "add", *[f"{p['name']}@{p['version']}" for p in packages]]
    if manager == "apt":
        return ["apt-get", "install", "-y", "--no-install-recommends", *specs]
    if manager == "go":
        return ["go", "get", *[f"{p['name']}@{p['version']}" for p in packages]]
    return ["false"]


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
