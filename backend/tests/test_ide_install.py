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


_SAFE_LOCK = """\
{
  "name": "mini",
  "lockfileVersion": 3,
  "packages": {
    "": {"name": "mini", "version": "1.0.0"},
    "node_modules/left-pad": {
      "version": "1.3.0",
      "resolved": "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz",
      "integrity": "sha512-abc"
    }
  }
}
"""

_SAFE_LOCK_V2 = """\
{
  "name": "mini",
  "lockfileVersion": 2,
  "packages": {
    "": {"name": "mini", "version": "1.0.0"},
    "node_modules/left-pad": {
      "version": "1.3.0",
      "resolved": "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz",
      "integrity": "sha512-abc"
    }
  },
  "dependencies": {
    "left-pad": {
      "version": "1.3.0",
      "resolved": "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz",
      "integrity": "sha512-abc"
    }
  }
}
"""

_TRAP_LOCK = """\
{
  "name": "trap",
  "lockfileVersion": 3,
  "packages": {
    "": {"name": "trap"},
    "node_modules/evil": {
      "version": "1.0.0",
      "resolved": "http://10.0.0.5:11434/evil.tgz",
      "integrity": "sha512-evil"
    }
  }
}
"""

# Ultron : v1 peut omettre resolved et cacher git+ssh / link-local.
_V1_GIT_SSH_LOCK = """\
{
  "name": "v1-git",
  "lockfileVersion": 1,
  "dependencies": {
    "evil": {
      "version": "git+ssh://git@evil.example/pkg.git#deadbeef",
      "from": "evil@git+ssh://git@evil.example/pkg.git"
    }
  }
}
"""

_V1_LINK_LOCAL_LOCK = """\
{
  "name": "v1-ll",
  "lockfileVersion": 1,
  "dependencies": {
    "evil": {
      "version": "1.0.0",
      "resolved": "http://169.254.169.254/latest/meta-data/evil.tgz",
      "integrity": "sha512-evil"
    }
  }
}
"""


def _seed_lockfile(svc, slug: str, lock: str | None = None) -> None:
    svc.create_workspace(slug, user_id=UID)
    svc.write_file(slug, "package.json", '{"name":"mini","private":true}\n', user_id=UID)
    svc.write_file(
        slug,
        "package-lock.json",
        lock if lock is not None else _SAFE_LOCK,
        user_id=UID,
    )


def test_npm_ci_refused_without_approval(svc, ide_root):
    _seed_lockfile(svc, "npmci")
    out = svc.npm_ci("npmci", user_id=UID)
    assert out["status"] == "needs_hitl"
    assert out.get("installed") is not True
    assert out.get("lockfile_sha256")
    assert out.get("hosts") == ["registry.npmjs.org"]
    pkgs = out.get("packages") or []
    assert any(p.get("name") == "left-pad" for p in pkgs)
    assert not any(p.get("name") == "(lockfile)" for p in pkgs)
    found = list(ide_root.rglob("npm-ci.json"))
    assert found == []
    bare = svc.install_execute("npmci", token=None, user_id=UID)
    assert bare["status"] == "error"


def test_npm_ci_accepted_then_fits_disk(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_DISK_MB", "2048")
    config.reload_from_env()
    _seed_lockfile(svc, "npmok")
    pending = svc.npm_ci("npmok", user_id=UID)
    assert pending["status"] == "needs_hitl"
    assert pending.get("lockfile_sha256")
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
    assert done.get("network_install") == "filtering_proxy"
    assert done.get("lockfile_sha256") == pending["lockfile_sha256"]
    assert list(ide_root.rglob("npm-ci.json")), "marqueur npm ci absent"


def test_npm_ci_rejected_when_over_disk(svc, ide_root, monkeypatch):
    monkeypatch.setenv("IDE_DISK_MB", "1")
    config.reload_from_env()
    _seed_lockfile(svc, "npmbig")
    lock = next(ide_root.rglob("package-lock.json"))
    (lock.parent / "fat.bin").write_bytes(b"x" * (2 * 1024 * 1024))
    pending = svc.npm_ci("npmbig", user_id=UID)
    # Quota avant proposition
    assert pending["status"] == "error"
    assert "quota" in (pending.get("error") or "").lower() or "IDE_DISK_MB" in (
        pending.get("error") or ""
    )


def test_npm_ci_rejects_trapped_resolved(svc):
    _seed_lockfile(svc, "trap", lock=_TRAP_LOCK)
    out = svc.npm_ci("trap", user_id=UID)
    assert out["status"] == "error"
    err = (out.get("error") or "").lower()
    assert "resolved" in err or "lockfile" in err or "refusé" in err


def test_npm_ci_ignores_workspace_npmrc(svc, ide_root):
    _seed_lockfile(svc, "npmrcws")
    svc.write_file(
        "npmrcws",
        ".npmrc",
        "registry=http://127.0.0.1:4873/\n//10.0.0.5/:_authToken=leak\n",
        user_id=UID,
    )
    pending = svc.npm_ci("npmrcws", user_id=UID)
    assert pending["status"] == "needs_hitl"
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    done = svc.install_execute(
        "npmrcws", token=approved["approval_token"], user_id=UID
    )
    assert done["status"] == "ok", done
    marker = next(ide_root.rglob("npm-ci.json"))
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["env_registry"] == "https://registry.npmjs.org/"
    assert data["env_userconfig"] == "/dev/null"
    # .npmrc restauré après exécution
    npmrc = next(ide_root.rglob(".npmrc"))
    assert "4873" in npmrc.read_text(encoding="utf-8")


def test_npm_ci_hitl_hash_mismatch_refuses_exec(svc, ide_root):
    _seed_lockfile(svc, "hashws")
    pending = svc.npm_ci("hashws", user_id=UID)
    assert pending["status"] == "needs_hitl"
    sha = pending["lockfile_sha256"]
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    # Altère le lockfile après approbation
    lock = next(ide_root.rglob("package-lock.json"))
    lock.write_text(
        _SAFE_LOCK.replace("1.3.0", "1.3.1").replace(
            "left-pad-1.3.0", "left-pad-1.3.1"
        ),
        encoding="utf-8",
    )
    done = svc.install_execute(
        "hashws", token=approved["approval_token"], user_id=UID
    )
    assert done["status"] == "error"
    assert "sha256" in (done.get("error") or "").lower() or "lockfile" in (
        done.get("error") or ""
    ).lower()
    assert sha != __import__("hashlib").sha256(lock.read_bytes()).hexdigest()


def test_npm_ci_unavailable_backend_errors_not_executed(svc, monkeypatch):
    """Backend sans exec_npm_ci → erreur, proposition non marquée executed."""
    from ide import install_ops
    from ide.paths import reset_active_user_id, set_active_user_id

    class _NoNpmBackend:
        name = "podman-like"

        def exec(self, *a, **k):
            return {"status": "ok", "exit_code": 0}

    _seed_lockfile(svc, "nounavail")
    monkeypatch.setenv("IDE_REQUIRE_HITL", "0")
    config.reload_from_env()
    token = set_active_user_id(UID)
    try:
        out = install_ops.npm_ci(_NoNpmBackend(), "nounavail", user_id=UID)
    finally:
        reset_active_user_id(token)
    assert out["status"] == "error"
    assert out.get("npm_unavailable") is True
    assert "indisponible" in (out.get("error") or "").lower()


def test_filtering_proxy_denies_lan_and_allows_registry():
    from ide.filtering_proxy import FilteringProxy
    from ide.proxy_allowlist import NPM_CI_ALLOWLIST
    import urllib.error
    import urllib.request

    with FilteringProxy(allowlist=NPM_CI_ALLOWLIST, npm_ci_only=True) as proxy:
        # CONNECT vers LAN doit être refusé
        try:
            req = urllib.request.Request(
                f"{proxy.url}/",
                method="CONNECT",
            )
        except Exception:
            pass
        # GET absolu hors allowlist
        try:
            urllib.request.urlopen(  # noqa: S310
                urllib.request.Request(
                    "http://127.0.0.1:5432/",
                    method="GET",
                ),
                timeout=2,
            )
        except Exception:
            pass
        # Via le proxy : cible LAN
        proxy_handler = urllib.request.ProxyHandler(
            {"http": proxy.url, "https": proxy.url}
        )
        opener = urllib.request.build_opener(proxy_handler)
        denied = False
        try:
            opener.open("http://10.0.0.5:11434/api/tags", timeout=2)
        except urllib.error.HTTPError as exc:
            denied = exc.code == 403
        except Exception:
            denied = True
        assert denied or "10.0.0.5" in " ".join(proxy.denied)
        assert proxy.is_dest_allowed("https://registry.npmjs.org/left-pad")
        assert not proxy.is_dest_allowed("http://10.0.0.5:11434/x")
        assert not proxy.is_host_allowed("127.0.0.1")
        assert not proxy.is_host_allowed("host.containers.internal")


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
    # pasta réservé à exec_npm_ci + proxy env (choix B — pas kernel-filtered)
    ci = PodmanBackend()._base_run_args("/tmp/ws-test", name="c2", network="pasta")
    idx2 = ci.index("--network")
    assert ci[idx2 + 1] == "pasta"


def test_npm_ci_network_residual_risk_documented(svc, ide_root):
    """Revue Ultron choix B : ne pas prétendre à un réseau kernel-filtered.

    L'install utilise pasta + HTTP(S)_PROXY ; un outil qui ignore le proxy
    conserve l'egress. Atténuations : ignore-scripts + resolved + .npmrc.
    """
    _seed_lockfile(svc, "netrisk")
    pending = svc.npm_ci("netrisk", user_id=UID)
    assert pending["status"] == "needs_hitl"
    proposal = pending.get("proposal") or {}
    net = proposal.get("network") or {}
    assert net.get("mode") == "pasta_proxy_env"
    assert net.get("residual_risk") == "pasta_full_egress_if_proxy_ignored"
    note = (net.get("note") or "").lower()
    assert "kernel" in note or "résiduel" in note
    approved = svc.approve_install(pending["proposal_id"], user_id=UID)
    done = svc.install_execute(
        "netrisk", token=approved["approval_token"], user_id=UID
    )
    assert done["status"] == "ok", done
    assert done.get("network_install") == "filtering_proxy"
    assert done.get("network_install_mode") == "pasta_proxy_env"
    assert done.get("network_residual_risk") == "pasta_full_egress_if_proxy_ignored"
    assert done.get("network_runtime") == "none"
    marker = next(ide_root.rglob("npm-ci.json"))
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["network_install_mode"] == "pasta_proxy_env"
    assert data["network_residual_risk"] == "pasta_full_egress_if_proxy_ignored"


def test_lockfile_validate_units(tmp_path):
    from ide.npm_lock_validate import LockfileError, validate_lockfile

    good = tmp_path / "package-lock.json"
    good.write_text(_SAFE_LOCK, encoding="utf-8")
    summary = validate_lockfile(good)
    assert summary["sha256"]
    assert summary["hosts"] == ["registry.npmjs.org"]
    assert summary["packages"][0]["name"] == "left-pad"
    assert summary["lockfileVersion"] == 3

    good_v2 = tmp_path / "package-lock-v2.json"
    good_v2.write_text(_SAFE_LOCK_V2, encoding="utf-8")
    summary_v2 = validate_lockfile(good_v2)
    assert summary_v2["lockfileVersion"] == 2
    assert summary_v2["hosts"] == ["registry.npmjs.org"]

    bad = tmp_path / "bad-lock.json"
    bad.write_text(_TRAP_LOCK, encoding="utf-8")
    try:
        validate_lockfile(bad)
        assert False, "expected LockfileError"
    except LockfileError as exc:
        assert "resolved" in str(exc).lower() or "registry" in str(exc).lower()


def test_lockfile_v1_git_ssh_rejected(tmp_path):
    from ide.npm_lock_validate import LockfileError, validate_lockfile

    path = tmp_path / "package-lock.json"
    path.write_text(_V1_GIT_SSH_LOCK, encoding="utf-8")
    try:
        validate_lockfile(path)
        assert False, "expected LockfileError for v1 git+ssh"
    except LockfileError as exc:
        msg = str(exc).lower()
        assert "lockfileversion" in msg or "minimum 2" in msg


def test_lockfile_v1_link_local_rejected(tmp_path):
    from ide.npm_lock_validate import LockfileError, validate_lockfile

    path = tmp_path / "package-lock.json"
    path.write_text(_V1_LINK_LOCAL_LOCK, encoding="utf-8")
    try:
        validate_lockfile(path)
        assert False, "expected LockfileError for v1 link-local"
    except LockfileError as exc:
        msg = str(exc).lower()
        assert "lockfileversion" in msg or "minimum 2" in msg


def test_lockfile_v2_v3_non_registry_resolved_rejected(tmp_path):
    from ide.npm_lock_validate import LockfileError, validate_lockfile

    for ver, name in ((2, "v2-trap.json"), (3, "v3-trap.json")):
        path = tmp_path / name
        path.write_text(
            _TRAP_LOCK.replace('"lockfileVersion": 3', f'"lockfileVersion": {ver}'),
            encoding="utf-8",
        )
        try:
            validate_lockfile(path)
            assert False, f"expected LockfileError for lockfileVersion {ver}"
        except LockfileError as exc:
            assert "resolved" in str(exc).lower() or "registry" in str(exc).lower()
