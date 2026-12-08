"""Façade IDE — vérifie IDE_ENABLED, sélectionne le backend, n'élève jamais.

Tous les ops prennent ``user_id`` et isolent le workspace sous ``ws/<user_id>/<slug>``.
"""

from __future__ import annotations

from typing import Any, Callable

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
from ide.paths import PathError, reset_active_user_id, set_active_user_id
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
            import os

            if not os.getenv("PYTEST_CURRENT_TEST") and self._forced_backend is None:
                # Fail-closed : fake interdit hors tests (sauf injection explicite)
                return None
            self._backend = FakeBackend()
        else:
            return None
        return self._backend

    def _guard(self) -> dict[str, Any] | None:
        if not self.enabled:
            return error_result("IDE désactivé (IDE_ENABLED=0)")
        return None

    def _run_as_user(self, user_id: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        try:
            token = set_active_user_id(user_id)
        except PathError as exc:
            return error_result(str(exc))
        try:
            blocked = self._guard()
            if blocked:
                return blocked
            return fn()
        except Exception as exc:  # noqa: BLE001
            return error_result(str(exc))
        finally:
            reset_active_user_id(token)

    def create_workspace(self, slug: str, *, user_id: str = "") -> dict[str, Any]:
        return self._run_as_user(
            user_id, lambda: workspace.create_workspace(slug, user_id=user_id)
        )

    def list_workspaces(self, *, user_id: str = "") -> dict[str, Any]:
        return self._run_as_user(
            user_id, lambda: workspace.list_workspaces(user_id=user_id)
        )

    def delete_workspace(
        self, slug: str, *, confirm: bool = False, user_id: str = ""
    ) -> dict[str, Any]:
        return self._run_as_user(
            user_id,
            lambda: workspace.delete_workspace(slug, confirm=confirm, user_id=user_id),
        )

    def list_dir(self, slug: str, rel: str = ".", *, user_id: str = "") -> dict[str, Any]:
        return self._run_as_user(user_id, lambda: fs_ops.list_dir(slug, rel))

    def read_file(self, slug: str, rel: str, *, user_id: str = "", **kwargs: Any) -> dict[str, Any]:
        return self._run_as_user(user_id, lambda: fs_ops.read_file(slug, rel, **kwargs))

    def write_file(
        self, slug: str, rel: str, content: str | bytes, *, user_id: str = "", **kwargs: Any
    ) -> dict[str, Any]:
        return self._run_as_user(
            user_id, lambda: fs_ops.write_file(slug, rel, content, **kwargs)
        )

    def apply_patch(
        self, slug: str, unified_diff: str, *, user_id: str = ""
    ) -> dict[str, Any]:
        return self._run_as_user(
            user_id, lambda: fs_ops.apply_patch(slug, unified_diff)
        )

    def search(self, slug: str, pattern: str, *, user_id: str = "", **kwargs: Any) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            return fs_ops.search(slug, pattern, backend=backend, **kwargs)

        return self._run_as_user(user_id, _do)

    def exec(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        stdin: str | None = None,
        timeout_s: float | None = None,
        env: dict[str, str] | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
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

        return self._run_as_user(user_id, _do)

    def detect_test_runner(self, slug: str, *, user_id: str = "") -> dict[str, Any]:
        return self._run_as_user(user_id, lambda: test_ops.detect_test_runner(slug))

    def run_tests(
        self,
        slug: str,
        *,
        extra_args: list[str] | None = None,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return test_ops.run_tests(
                backend, slug, extra_args=extra_args, timeout_s=timeout_s
            )

        return self._run_as_user(user_id, _do)

    def diagnostics(
        self,
        slug: str,
        *,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return diagnostics.run_diagnostics(backend, slug, timeout_s=timeout_s)

        return self._run_as_user(user_id, _do)

    def git(
        self,
        slug: str,
        op: str,
        *,
        args: list[str] | None = None,
        message: str | None = None,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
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

        return self._run_as_user(user_id, _do)

    def proc_start(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        env: dict[str, str] | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.start_proc(backend, slug, argv, cwd=cwd, env=env)

        return self._run_as_user(user_id, _do)

    def proc_stop(self, slug: str, proc_id: str, *, user_id: str = "") -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.stop_proc(backend, slug, proc_id)

        return self._run_as_user(user_id, _do)

    def proc_list(self, slug: str, *, user_id: str = "") -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.list_procs(backend, slug)

        return self._run_as_user(user_id, _do)

    def proc_logs(
        self,
        slug: str,
        proc_id: str,
        *,
        max_bytes: int | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return proc_ops.proc_logs(backend, slug, proc_id, max_bytes=max_bytes)

        return self._run_as_user(user_id, _do)

    def install(
        self,
        slug: str,
        manager: str,
        packages: list[str],
        *,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return install_ops.install(
                backend,
                slug,
                manager,
                packages,
                timeout_s=timeout_s,
                user_id=user_id,
            )

        return self._run_as_user(user_id, _do)

    def npm_ci(
        self,
        slug: str,
        *,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        """``npm ci`` lockfile — HITL, egress registry.npmjs.org seulement."""
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return install_ops.npm_ci(
                backend,
                slug,
                timeout_s=timeout_s,
                user_id=user_id,
            )

        return self._run_as_user(user_id, _do)

    def install_execute(
        self,
        slug: str,
        token: str | None = None,
        *,
        proposal_id: str | None = None,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        """Exécute une proposition d'install après acceptation HITL (jeton distinct)."""
        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return install_ops.install_execute_approved(
                backend,
                slug,
                token,
                proposal_id=proposal_id,
                timeout_s=timeout_s,
                user_id=user_id,
            )

        return self._run_as_user(user_id, _do)

    def approve_install(
        self,
        proposal_id: str,
        *,
        user_id: str = "",
    ) -> dict[str, Any]:
        """Canal humain uniquement — émet le jeton d'approbation (jamais via outil LLM)."""
        return self._run_as_user(
            user_id,
            lambda: install_ops.approve_install_proposal(proposal_id, user_id=user_id),
        )

    def export_patch(
        self,
        slug: str,
        *,
        paths: list[str] | None = None,
        staged: bool = False,
        timeout_s: float | None = None,
        copy_to: str | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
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

        return self._run_as_user(user_id, _do)

    def clone_repo(
        self,
        slug: str,
        *,
        url: str | None = None,
        bundle: str | None = None,
        commit: str | None = None,
        approved: bool = False,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        def _do() -> dict[str, Any]:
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

        return self._run_as_user(user_id, _do)

    def build_preview(
        self,
        slug: str,
        *,
        timeout_s: float | None = None,
        user_id: str = "",
        approved: bool = False,
    ) -> dict[str, Any]:
        """``npm run build`` — HITL + ``--network none``."""
        from ide import preview_ops

        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return preview_ops.build_preview(
                backend,
                slug,
                timeout_s=timeout_s,
                user_id=user_id,
                approved=approved,
            )

        return self._run_as_user(user_id, _do)

    def approve_preview_build(
        self, proposal_id: str, *, user_id: str = ""
    ) -> dict[str, Any]:
        from ide import preview_ops

        return self._run_as_user(
            user_id,
            lambda: preview_ops.approve_preview_build(proposal_id, user_id=user_id),
        )

    def execute_preview_build(
        self,
        slug: str,
        token: str,
        *,
        timeout_s: float | None = None,
        user_id: str = "",
    ) -> dict[str, Any]:
        from ide import preview_ops

        def _do() -> dict[str, Any]:
            backend = self.get_backend()
            if backend is None:
                return error_result("aucun backend IDE disponible")
            return preview_ops.execute_approved_preview_build(
                backend,
                slug,
                token,
                timeout_s=timeout_s,
                user_id=user_id,
            )

        return self._run_as_user(user_id, _do)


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
    try:
        from ide import preview_ops

        preview_ops.reset_preview_proposals_for_tests()
    except Exception:  # noqa: BLE001
        pass
