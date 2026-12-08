"""Tests ide.install — validation paquets, HITL, allowlist, execute after approve."""

from __future__ import annotations

import json

import pytest

from ide import config
from ide import install_ops, proxy_allowlist
from ide.backend_fake import FakeBackend
from ide.proxy_allowlist import DEFAULT_ALLOWLIST, is_redirect_chain_allowed, is_url_allowed
from ide.service import IdeService, reset_ide_service_for_tests

UID = "test-install"


@pytest.fixture()
def ide_root(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "1")
    monkeypatch.setenv("IDE_REQUIRE_PACKAGE_PINS", "1")
    monkeypatch.delenv("IDE_INSTALL_ALLOWLIST", raising=False)
    config.reload_from_env()
    reset_ide_service_for_tests()
    install_ops.reset_install_proposals_for_tests()
    yield root
    install_ops.reset_install_proposals_for_tests()
    reset_ide_service_for_tests()
    config.reload_from_env()


@pytest.fixture()
def svc(ide_root):
    backend = FakeBackend(root=ide_root)
    return IdeService(backend=backend, force_enabled=True)


# ---------------------------------------------------------------------------
# Reject bad packages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "manager,pkg",
    [
        ("pip", "git+https://github.com/x/y.git"),
        ("pip", "https://pypi.org/packages/foo.whl"),
        ("pip", "./localpkg"),
        ("pip", "../escape"),
        ("pip", "/abs/path"),
        ("pip", "requests>=2.0"),
        ("pip", "requests"),  # unpinned
        ("npm", "lodash@^4.17.0"),
        ("npm", "lodash"),
        ("cargo", "serde@^1.0"),
        ("apt", "curl"),  # unpinned
        ("go", "https://proxy.golang.org/x/sys"),
    ],
)
def test_reject_bad_packages(svc, manager, pkg):
    svc.create_workspace("badpkg", user_id=UID)
    out = svc.install("badpkg", manager, [pkg], user_id=UID)
    assert out["status"] == "error"
    err = (out.get("error") or "").lower()
    assert any(
        k in err
        for k in ("refusé", "refus", "épinglé", "plage", "url", "git+", "chemin", "version")
    )


def test_reject_unknown_manager(svc):
    svc.create_workspace("mgr", user_id=UID)
    out = svc.install("mgr", "yarn", ["lodash@1.0.0"], user_id=UID)
    assert out["status"] == "error"
    assert "manager" in (out.get("error") or "").lower()


# ---------------------------------------------------------------------------
# needs_hitl flow
# ---------------------------------------------------------------------------


def test_needs_hitl_flow(svc, ide_root):
    svc.create_workspace("hitlws", user_id=UID)
    out = svc.install("hitlws", "pip", ["requests==2.31.0", "httpx==0.27.0"], user_id=UID)
    assert out["status"] == "needs_hitl"
    assert out.get("hitl_pending") is True
    proposal = out.get("proposal") or {}
    assert proposal.get("manager") == "pip"
    pkgs = proposal.get("packages") or out.get("packages") or []
    assert len(pkgs) == 2
    assert pkgs[0]["name"] == "requests"
    assert pkgs[0]["version"] == "2.31.0"
    assert pkgs[1]["name"] == "httpx"
    assert out.get("proposal_id")
    # Pas de jeton d'approbation dans la réponse outil
    assert not out.get("token")
    assert "approval_token" not in out
    assert not (ide_root / "ws" / UID / "hitlws" / ".ide" / "installed.json").exists()


def test_pending_execute_refused(svc, ide_root):
    svc.create_workspace("pendws", user_id=UID)
    pending = svc.install("pendws", "npm", ["lodash@4.17.21"], user_id=UID)
    assert pending["status"] == "needs_hitl"
    # Tenter d'exécuter avec proposal_id / faux token → refuse
    bad = svc.install_execute("pendws", pending.get("proposal_id"), user_id=UID)
    assert bad["status"] == "error"


def test_fake_execute_after_approve(svc, ide_root):
    svc.create_workspace("execws", user_id=UID)
    pending = svc.install("execws", "npm", ["lodash@4.17.21"], user_id=UID)
    assert pending["status"] == "needs_hitl"
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    assert approved["status"] == "ok"
    token = approved["approval_token"]

    done = svc.install_execute("execws", token, user_id=UID)
    assert done["status"] == "ok"
    assert done.get("approved") is True
    assert done.get("offline_stub") is True
    installed = done.get("installed") or []
    assert installed[0]["name"] == "lodash"
    assert installed[0]["version"] == "4.17.21"

    marker = ide_root / "ws" / UID / "execws" / ".ide" / "installed.json"
    assert marker.is_file()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["manager"] == "npm"
    assert data["offline_stub"] is True

    again = svc.install_execute("execws", token, user_id=UID)
    assert again["status"] == "error"


def test_install_without_hitl_runs_stub(svc, monkeypatch, ide_root):
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    config.reload_from_env()
    svc.create_workspace("direct", user_id=UID)
    out = svc.install("direct", "pip", ["rich==13.7.0"], user_id=UID)
    assert out["status"] == "ok"
    assert out.get("offline_stub") is True
    assert (ide_root / "ws" / UID / "direct" / ".ide" / "installed.json").is_file()


# ---------------------------------------------------------------------------
# Allowlist unit tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://pypi.org/simple/requests/",
        "https://files.pythonhosted.org/packages/x/y.whl",
        "https://registry.npmjs.org/lodash",
        "https://crates.io/api/v1/crates/serde",
        "https://static.crates.io/crates/serde/serde-1.0.0.crate",
        "https://proxy.golang.org/golang.org/x/sys/@v/list",
        "https://sum.golang.org/lookup/golang.org/x/sys",
        "http://deb.debian.org/debian/pool/main/c/curl/",
        "https://security.debian.org/debian-security/",
    ],
)
def test_allowlist_allows_default_hosts(url):
    assert is_url_allowed(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.com/pkg",
        "https://127.0.0.1/pypi",
        "https://10.0.0.5/secret",
        "https://192.168.1.1/",
        "https://172.16.0.1/",
        "https://169.254.1.1/",
        "https://host.containers.internal:5433/",
        "https://localhost/admin",
        "http://[::1]/",
        "https://8.8.8.8/",  # IP littérale publique
        "file:///etc/passwd",
        "git+https://github.com/x/y",
        "",
        "not-a-url",
    ],
)
def test_allowlist_denies_bad(url):
    assert is_url_allowed(url) is False


def test_allowlist_extra_from_env(monkeypatch):
    monkeypatch.setenv("IDE_INSTALL_ALLOWLIST", "mirror.example.org, cdn.pkgs.test")
    config.reload_from_env()
    assert "mirror.example.org" in proxy_allowlist.effective_allowlist()
    assert is_url_allowed("https://mirror.example.org/foo") is True
    assert is_url_allowed("https://cdn.pkgs.test/bar") is True
    # defaults still there
    assert DEFAULT_ALLOWLIST <= proxy_allowlist.effective_allowlist()
    monkeypatch.delenv("IDE_INSTALL_ALLOWLIST", raising=False)
    config.reload_from_env()


def test_redirect_chain_rejects_off_list():
    assert is_redirect_chain_allowed(
        [
            "https://pypi.org/simple/x/",
            "https://files.pythonhosted.org/packages/x.whl",
        ]
    )
    assert not is_redirect_chain_allowed(
        [
            "https://pypi.org/simple/x/",
            "https://evil.example.com/steal",
        ]
    )


def test_parse_go_and_cargo_ok(svc):
    svc.create_workspace("poly", user_id=UID)
    go = svc.install("poly", "go", ["golang.org/x/sys@v0.15.0"], user_id=UID)
    assert go["status"] == "needs_hitl"
    assert go["packages"][0]["name"] == "golang.org/x/sys"

    cargo = svc.install("poly", "cargo", ['serde@1.0.193'], user_id=UID)
    assert cargo["status"] == "needs_hitl"
    assert cargo["packages"][0]["version"] == "1.0.193"


@pytest.mark.parametrize(
    "pkg",
    [
        "foo@https://evil/x.tgz",
        "foo@github:att/repo",
        "foo@file:../../x",
        "lodash@npm:evil-pkg@1.0.0",
        "-toolexec=/ws/x@1.0.0",
        "lodash@latest",
        "lodash@1.x",
    ],
)
def test_reject_npm_aliases_and_ranges(svc, pkg):
    svc.create_workspace("alias", user_id=UID)
    out = svc.install("alias", "npm", [pkg], user_id=UID)
    assert out["status"] == "error"


def _seed_lockfile(svc, slug: str) -> None:
    svc.create_workspace(slug, user_id=UID)
    svc.write_file(slug, "package.json", '{"name":"mini","private":true}\n', user_id=UID)
    svc.write_file(
        slug,
        "package-lock.json",
        '{"name":"mini","lockfileVersion":3,"packages":{}}\n',
        user_id=UID,
    )


def test_npm_ci_refused_without_approval(svc, ide_root):
    _seed_lockfile(svc, "npmci")
    out = svc.npm_ci("npmci", user_id=UID)
    assert out["status"] == "needs_hitl"
    assert out.get("installed") is not True
    marker = ide_root / "npmci" / ".ide" / "npm-ci.json"
    # workspace layout may nest under user id — search
    found = list(ide_root.rglob("npm-ci.json"))
    assert found == []
    assert marker.exists() is False or not marker.is_file()
    bare = svc.install_execute("npmci", token=None, user_id=UID)
    assert bare["status"] == "error"


def test_npm_ci_accepted_then_fits_disk(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_DISK_MB", "2048")
    config.reload_from_env()
    _seed_lockfile(svc, "npmok")
    pending = svc.npm_ci("npmok", user_id=UID)
    assert pending["status"] == "needs_hitl"
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    assert approved["status"] == "ok"
    done = svc.install_execute(
        "npmok", token=approved["approval_token"], user_id=UID
    )
    assert done["status"] == "ok", done
    assert done.get("installed") is True
    assert done.get("node_modules_fits") is True
    assert done.get("quota", {}).get("limit_mb") == 2048
    assert done.get("install_egress") == ["registry.npmjs.org"]
    assert done.get("network_runtime") == "none"
    assert list(ide_root.rglob("npm-ci.json")), "marqueur npm ci absent"


def test_npm_ci_rejected_when_over_disk(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_DISK_MB", "1")
    config.reload_from_env()
    _seed_lockfile(svc, "npmbig")
    lock = next(ide_root.rglob("package-lock.json"))
    (lock.parent / "fat.bin").write_bytes(b"x" * (2 * 1024 * 1024))
    pending = svc.npm_ci("npmbig", user_id=UID)
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    done = svc.install_execute(
        "npmbig", token=approved["approval_token"], user_id=UID
    )
    assert done["status"] == "error"
    assert "IDE_DISK_MB" in (done.get("error") or "")


def test_npm_ci_allowlist_is_registry_only():
    from ide.proxy_allowlist import is_npm_ci_url_allowed

    assert is_npm_ci_url_allowed("https://registry.npmjs.org/react")
    assert not is_npm_ci_url_allowed("https://pypi.org/simple/requests/")
    assert not is_npm_ci_url_allowed("https://registry.npmjs.org.evil.test/x")
    assert not is_npm_ci_url_allowed("http://127.0.0.1/registry.npmjs.org")


def test_podman_runtime_stays_network_none():
    from ide.backend_podman import PodmanBackend

    args = PodmanBackend()._base_run_args("/tmp/ws-test", name="c1")
    idx = args.index("--network")
    assert args[idx + 1] == "none"
    ci = PodmanBackend()._base_run_args("/tmp/ws-test", name="c2", network="pasta")
    idx2 = ci.index("--network")
    assert ci[idx2 + 1] == "pasta"
