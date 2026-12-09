"""P4 — cohérence Containerfile ↔ ide.spec.json (digest, paquets, non-root)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SPEC_PATH = BACKEND / "ide" / "ide.spec.json"
CONTAINERFILE = BACKEND / "ide" / "image" / "Containerfile"


@pytest.fixture(scope="module")
def spec() -> dict:
    assert SPEC_PATH.is_file(), f"spec manquante : {SPEC_PATH}"
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def containerfile_text() -> str:
    assert CONTAINERFILE.is_file(), f"Containerfile manquant : {CONTAINERFILE}"
    return CONTAINERFILE.read_text(encoding="utf-8")


def test_from_line_pins_sha256_digest(containerfile_text: str, spec: dict) -> None:
    from_lines = [
        ln.strip()
        for ln in containerfile_text.splitlines()
        if ln.strip().upper().startswith("FROM ")
    ]
    assert from_lines, "aucune directive FROM"
    from_line = from_lines[0]
    assert "@sha256:" in from_line, f"digest manquant dans FROM : {from_line}"
    m = re.search(r"@sha256:([0-9a-f]{64})", from_line)
    assert m, f"digest sha256 mal formé : {from_line}"
    digest = f"sha256:{m.group(1)}"
    expected = (spec.get("base_digest") or "").strip()
    if expected:
        assert digest == expected, f"digest Containerfile ({digest}) ≠ spec ({expected})"


def _parse_apt_packages(containerfile_text: str) -> list[str]:
    """Liste ordonnée des paquets ``apt-get install`` (I18 — pas de sous-chaîne)."""
    pkgs: list[str] = []
    in_install = False
    for ln in containerfile_text.splitlines():
        s = ln.strip()
        if "apt-get" in s and "install" in s:
            in_install = True
        if not in_install:
            continue
        # Fin du RUN (ligne sans \ de continuation après install)
        tokens = s.rstrip("\\").split()
        for tok in tokens:
            if tok.startswith("-") or tok in {
                "RUN",
                "apt-get",
                "install",
                "update",
                "&&",
                ";",
                "rm",
                "-rf",
                "/var/lib/apt/lists/*",
            }:
                continue
            if tok.endswith(".list") or "/" in tok:
                continue
            if re.fullmatch(r"[a-z0-9][a-z0-9+._-]+", tok):
                pkgs.append(tok)
        if in_install and not s.endswith("\\"):
            if "apt-get" not in s or "install" not in s:
                in_install = False
    return pkgs


def test_spec_system_packages_present_in_containerfile(
    containerfile_text: str, spec: dict
) -> None:
    packages = spec.get("packages") or {}
    system = list(packages.get("system") or [])
    assert system, "packages.system vide dans la spec"
    parsed = _parse_apt_packages(containerfile_text)
    missing = [pkg for pkg in system if pkg not in parsed]
    assert not missing, (
        f"paquets spec absents de apt-get install parsé : {missing} "
        f"(trouvés={parsed})"
    )


def test_spec_network_none_and_non_root_caps(spec: dict, containerfile_text: str) -> None:
    """I18 — réseau runtime none + caps drop ALL + USER non-root."""
    install = spec.get("install") or {}
    network = install.get("network") or {}
    assert network.get("runtime_default") == "none"
    caps = spec.get("caps") or {}
    assert "ALL" in (caps.get("drop") or [])
    assert re.search(r"(?im)^USER\s+1000", containerfile_text)
    assert "--network" not in containerfile_text or "none" in containerfile_text.lower()
    # Doc / notes : isolation réseau au runtime
    notes = " ".join((spec.get("packages") or {}).get("notes") or [])
    assert "network" in notes.lower() or network.get("runtime_default") == "none"


def test_linter_pins_aligned(containerfile_text: str, spec: dict) -> None:
    pins = (spec.get("packages") or {}).get("linters_pinned") or {}
    assert "ruff" in pins and "eslint" in pins
    assert f'ruff=={pins["ruff"]}' in containerfile_text or (
        f"ruff==${{RUFF_VERSION}}" in containerfile_text
        and f"RUFF_VERSION={pins['ruff']}" in containerfile_text
    )
    assert f"eslint@{pins['eslint']}" in containerfile_text or (
        f"eslint@${{ESLINT_VERSION}}" in containerfile_text
        and f"ESLINT_VERSION={pins['eslint']}" in containerfile_text
    )


def test_final_user_is_not_root(containerfile_text: str, spec: dict) -> None:
    """Le dernier USER effectif ne doit pas être root."""
    user_directives = []
    for ln in containerfile_text.splitlines():
        s = ln.strip()
        if s.upper().startswith("USER "):
            user_directives.append(s.split(None, 1)[1].strip())
    assert user_directives, "aucune directive USER"
    final = user_directives[-1]
    assert final not in {"root", "0", "0:0"}, f"USER final root interdit : {final}"
    # Spec recommande uid 1000
    expected_uid = str(spec.get("user") or "1000").split(":")[0]
    if expected_uid.isdigit():
        assert expected_uid in final or final.startswith(expected_uid), (
            f"USER final ({final}) n'aligne pas uid spec ({expected_uid})"
        )


def test_workdir_and_home(containerfile_text: str, spec: dict) -> None:
    workdir = (spec.get("workdir") or "/ws").rstrip("/") or "/ws"
    home = spec.get("home") or "/ws/.home"
    assert re.search(rf"(?im)^WORKDIR\s+{re.escape(workdir)}\s*$", containerfile_text)
    assert f"HOME={home}" in containerfile_text


def test_node22_tarball_pinned(containerfile_text: str, spec: dict) -> None:
    """Node vient du tarball officiel, pas du paquet apt bookworm (Node 18)."""
    node = (spec.get("packages") or {}).get("node") or {}
    version = node.get("version") or ""
    digest = node.get("sha256") or ""
    assert version.startswith("22."), version
    parts = [int(x) for x in version.split(".")[:3]]
    assert parts >= [20, 19, 0], f"node {version} < 20.19"
    assert len(digest) == 64
    assert f"NODE_VERSION={version}" in containerfile_text
    assert f"NODE_SHA256={digest}" in containerfile_text
    assert "nodejs.org/dist/" in containerfile_text
    assert "sha256sum -c" in containerfile_text
    # apt ne doit plus installer le nodejs distro
    apt_block = containerfile_text.split("apt-get install", 1)[-1].split("&&", 1)[0]
    assert "nodejs" not in apt_block.split()
    assert "\n        npm \\\n" not in containerfile_text


def test_no_registry_push_in_build_script() -> None:
    script = REPO / "scripts" / "ide-build-image.sh"
    assert script.is_file(), script
    text = script.read_text(encoding="utf-8")
    assert "podman push" not in text
    assert "docker push" not in text
    assert "aucun push" in text.lower() or "aucun registre" in text.lower()
