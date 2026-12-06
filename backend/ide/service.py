"""Façade IDE — vérifie IDE_ENABLED, sélectionne le backend, n'élève jamais."""

from __future__ import annotations

from typing import Any

from ide import config
from ide import (
    clone_ops,
    diagnostics,
    exec_ops,
    export_ops,
    fs_ops,
    git_ops,
    install_ops,
    probe,
    proc_ops,
    test_ops,
    workspace,
)
from ide.backend_base import ExecBackend
from ide.backend_bwrap import BwrapBackend
from ide.backend_fake import FakeBackend
from ide.backend_podman import PodmanBackend
from ide.types import error_result, make_result


class IdeService:
    def __init__(
        self,
        *,
        backend: ExecBackend | None = None,
        force_enabled: bool | None = None,
    ) -> None:
        self._forced_backend = backend
        self._force_enabled = force_enabled
        self._backend: ExecBackend | None = backend

    @property
    def enabled(self) -> bool:
        if self._force_enabled is not None:
            return bool(self._force_enabled)
        return bool(config.IDE_ENABLED)

    def status(self) -> dict[str, Any]:
        try:
            probed = probe.probe_all()
            # Pas de secrets — root path ok (local), pas de clés
            return make_result(
                status="ok",
                probe=probed,
                enabled=self.enabled,
                backend=self._resolve_backend_name(probed),
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def _resolve_backend_name(self, probed: dict[str, Any] | None = None) -> str:
        if self._forced_backend is not None:
            return self._forced_backend.name
        data = probed or probe.probe_all()
        if not self.enabled:
            return "disabled"
        return str(data.get("selected") or "disabled")

    def get_backend(self) -> ExecBackend | None:
        if not self.enabled:
            return None
        if self._forced_backend is not None:
            return self._forced_backend
        if self._backend is not None:
            return self._backend
        name = self._resolve_backend_name()
        if name == "podman":
            self._backend = PodmanBackend()
        elif name == "bwrap":
            self._backend = BwrapBackend()
        elif name == "fake":
            self._backend = FakeBackend()
        else:
            return None
        return self._backend

    def _guard(self) -> dict[str, Any] | None:
        if not self.enabled:
            return error_result("IDE désactivé (IDE_ENABLED=0)")
        return None

    def create_workspace(self, slug: str) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return workspace.create_workspace(slug)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def list_workspaces(self) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return workspace.list_workspaces()
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def delete_workspace(self, slug: str, *, confirm: bool = False) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return workspace.delete_workspace(slug, confirm=confirm)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def list_dir(self, slug: str, rel: str = ".") -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return fs_ops.list_dir(slug, rel)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def read_file(self, slug: str, rel: str, **kwargs: Any) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return fs_ops.read_file(slug, rel, **kwargs)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def write_file(self, slug: str, rel: str, content: str | bytes, **kwargs: Any) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return fs_ops.write_file(slug, rel, content, **kwargs)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def apply_patch(self, slug: str, unified_diff: str) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return fs_ops.apply_patch(slug, unified_diff)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def search(self, slug: str, pattern: str, **kwargs: Any) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            return fs_ops.search(slug, pattern, backend=backend, **kwargs)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def exec(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        stdin: str | None = None,
        timeout_s: float | None = None,
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return exec_ops.exec_argv(
                backend,
                slug,
                argv,
                cwd=cwd,
                stdin=stdin,
                timeout_s=timeout_s,
                env=env,
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    # --- Dev tools (tests / diagnostics / git / proc) ---

    def detect_test_runner(self, slug: str) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return test_ops.detect_test_runner(slug)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def run_tests(
        self,
        slug: str,
        *,
        extra_args: list[str] | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return test_ops.run_tests(
                backend, slug, extra_args=extra_args, timeout_s=timeout_s
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def diagnostics(
        self,
        slug: str,
        *,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return diagnostics.run_diagnostics(backend, slug, timeout_s=timeout_s)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def git(
        self,
        slug: str,
        op: str,
        *,
        args: list[str] | None = None,
        message: str | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return git_ops.git_op(
                backend,
                slug,
                op,
                args=args,
                message=message,
                timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def proc_start(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.start_proc(backend, slug, argv, cwd=cwd, env=env)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def proc_stop(self, slug: str, proc_id: str) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.stop_proc(backend, slug, proc_id)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def proc_list(self, slug: str) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.list_procs(backend, slug)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def proc_logs(
        self,
        slug: str,
        proc_id: str,
        *,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.proc_logs(backend, slug, proc_id, max_bytes=max_bytes)
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    # --- Install (HITL + allowlist proxy) ---

    def install(
        self,
        slug: str,
        manager: str,
        packages: list[str],
        *,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return install_ops.install(
                backend, slug, manager, packages, timeout_s=timeout_s
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def install_execute(
        self,
        slug: str,
        token: str | None = None,
        *,
        proposal_id: str | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        """Exécute une proposition d'install après acceptation HITL."""
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return install_ops.install_execute_approved(
                backend,
                slug,
                token,
                proposal_id=proposal_id,
                timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    # --- Export patch / clone ---

    def export_patch(
        self,
        slug: str,
        *,
        paths: list[str] | None = None,
        staged: bool = False,
        timeout_s: float | None = None,
        copy_to: str | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return export_ops.export_patch(
                backend,
                slug,
                paths=paths,
                staged=staged,
                timeout_s=timeout_s,
                copy_to=copy_to,
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))

    def clone_repo(
        self,
        slug: str,
        *,
        url: str | None = None,
        bundle: str | None = None,
        commit: str | None = None,
        approved: bool = False,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return clone_ops.clone_repo(
                backend,
                slug,
                url=url,
                bundle=bundle,
                commit=commit,
                approved=approved,
                timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))


_SERVICE: IdeService | None = None


def get_ide_service() -> IdeService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = IdeService()
    return _SERVICE


def reset_ide_service_for_tests() -> None:
    global _SERVICE
    _SERVICE = None
    try:
        proc_ops.reset_procs_for_tests()
    except Exception:  # noqa: BLE001
        pass
    try:
        install_ops.reset_install_proposals_for_tests()
    except Exception:  # noqa: BLE001
        pass
