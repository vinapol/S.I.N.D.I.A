"""Wrappers agent → IdeService (jamais d'exception ; sorties non fiables)."""

from __future__ import annotations

from typing import Any

from core.identity import DEFAULT_USER_ID
from ide import config
from ide import effects
from ide.service import get_ide_service
from ide.types import error_result
from memory.trust import wrap_untrusted_data

_UNTRUSTED_KEYS = (
    "stdout",
    "stderr",
    "content",
    "patch",
    "logs",
    "text",
    "output",
)


def _svc():
    return get_ide_service()


def _strip_llm_bypass(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Ignore tout hitl_bypass / approved injecté via kwargs LLM."""
    kwargs.pop("hitl_bypass", None)
    kwargs.pop("approved", None)
    return kwargs


def _hitl_gate(op: str, *, extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Gate outil : si HITL requis, toujours needs_hitl (pas de bypass LLM).

    L'exécution post-approbation passe par IdeService / handlers serveur,
    pas via un flag ``approved`` injectable par le modèle.
    """
    if config.IDE_REQUIRE_HITL:
        payload = {
            "status": "needs_hitl",
            "exit_code": None,
            "stdout": f"{op} en attente d'approbation HITL",
            "stderr": "",
            "duration_ms": 0,
            "files_changed": [],
            "quota": {},
            "hitl_pending": True,
            "kind": op,
            "error": f"{op} requires HITL approval",
        }
        if extra:
            payload.update(extra)
        return payload
    return None


def _wrap_untrusted(result: dict[str, Any]) -> dict[str, Any]:
    out = dict(result or {})
    for key in _UNTRUSTED_KEYS:
        val = out.get(key)
        if isinstance(val, str) and val:
            out[key] = wrap_untrusted_data(val, source="ide")
    # entries / search hits : wrap text fields lightly
    hits = out.get("hits") or out.get("matches")
    if isinstance(hits, list):
        wrapped_hits = []
        for h in hits:
            if isinstance(h, dict) and isinstance(h.get("line"), str):
                hh = dict(h)
                hh["line"] = wrap_untrusted_data(hh["line"], source="ide")
                wrapped_hits.append(hh)
            elif isinstance(h, dict) and isinstance(h.get("text"), str):
                hh = dict(h)
                hh["text"] = wrap_untrusted_data(hh["text"], source="ide")
                wrapped_hits.append(hh)
            else:
                wrapped_hits.append(h)
        if "hits" in out:
            out["hits"] = wrapped_hits
        if "matches" in out:
            out["matches"] = wrapped_hits
    return out


def _safe(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        raw = fn(*args, **kwargs)
        if not isinstance(raw, dict):
            return error_result("réponse IDE invalide")
        return _wrap_untrusted(raw)
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc))


# ---------------------------------------------------------------------------
# Workspace
# ---------------------------------------------------------------------------


def ide_workspace_create(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().create_workspace, slug)


def ide_workspace_list(
    user_id: str = DEFAULT_USER_ID,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().list_workspaces)


def ide_workspace_delete(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    blocked = _hitl_gate("ide_workspace_delete", extra={"slug": slug})
    if blocked:
        return blocked
    return _safe(_svc().delete_workspace, slug, confirm=True)


# ---------------------------------------------------------------------------
# FS
# ---------------------------------------------------------------------------


def ide_fs_list(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    path: str = ".",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().list_dir, slug, path or ".")


def ide_fs_read(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    path: str = "",
    max_bytes: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    opts: dict[str, Any] = {}
    if max_bytes is not None:
        opts["max_bytes"] = max_bytes
    return _safe(_svc().read_file, slug, path, **opts)


def ide_fs_write(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    path: str = "",
    content: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    result = _safe(_svc().write_file, slug, path, content)
    if result.get("status") == "ok":
        effect = effects.verify_write(
            slug, path, expected_content=content
        )
        result = effects.attach_effect(result, effect)
    return result


def ide_fs_patch(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    diff: str = "",
    unified_diff: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    patch = unified_diff or diff or ""
    return _safe(_svc().apply_patch, slug, patch)


def ide_fs_search(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    pattern: str = "",
    path: str = ".",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id
    opts = {k: v for k, v in kwargs.items() if k in ("max_hits", "glob")}
    if path and path != ".":
        opts["path"] = path
    return _safe(_svc().search, slug, pattern, **opts)


# ---------------------------------------------------------------------------
# Exec / test / diagnostics / git
# ---------------------------------------------------------------------------


def ide_exec(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    argv: list[str] | None = None,
    cwd: str = ".",
    stdin: str | None = None,
    timeout_s: float | None = None,
    expect_exit: int = 0,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    result = _safe(
        _svc().exec,
        slug,
        list(argv or []),
        cwd=cwd,
        stdin=stdin,
        timeout_s=timeout_s,
    )
    if "exit_code" in result:
        result = effects.attach_effect(
            result, effects.verify_exec(result, expect_exit=int(expect_exit))
        )
    return result


def ide_test(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    extra_args: list[str] | None = None,
    timeout_s: float | None = None,
    expect_exit: int = 0,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    result = _safe(
        _svc().run_tests, slug, extra_args=extra_args, timeout_s=timeout_s
    )
    if "exit_code" in result:
        result = effects.attach_effect(
            result, effects.verify_exec(result, expect_exit=int(expect_exit))
        )
    return result


def ide_diagnostics(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    timeout_s: float | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().diagnostics, slug, timeout_s=timeout_s)


def ide_git(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    op: str = "status",
    args: list[str] | None = None,
    message: str | None = None,
    timeout_s: float | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    svc = _svc()
    before = None
    backend = None
    if (op or "").strip().lower() == "commit":
        try:
            backend = svc.get_backend()
            if backend is not None:
                before = effects.capture_head(backend, slug, timeout_s=timeout_s)
        except Exception:  # noqa: BLE001
            before = None
    result = _safe(
        svc.git, slug, op, args=args, message=message, timeout_s=timeout_s
    )
    if (op or "").strip().lower() == "commit" and result.get("status") == "ok" and backend:
        effect = effects.verify_git_head_changed(
            backend, slug, before_head=before, timeout_s=timeout_s
        )
        result = effects.attach_effect(result, effect)
    return result


# ---------------------------------------------------------------------------
# Proc
# ---------------------------------------------------------------------------


def ide_proc_start(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    argv: list[str] | None = None,
    cwd: str = ".",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    result = _safe(_svc().proc_start, slug, list(argv or []), cwd=cwd)
    result = effects.attach_effect(result, effects.verify_proc_started(result))
    return result


def ide_proc_stop(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    proc_id: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().proc_stop, slug, proc_id)


def ide_proc_list(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().proc_list, slug)


def ide_proc_logs(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    proc_id: str = "",
    max_bytes: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    return _safe(_svc().proc_logs, slug, proc_id, max_bytes=max_bytes)


# ---------------------------------------------------------------------------
# Install / export / clone (HITL)
# ---------------------------------------------------------------------------


def ide_install(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    manager: str = "pip",
    packages: list[str] | None = None,
    token: str | None = None,
    proposal_id: str | None = None,
    timeout_s: float | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    svc = _svc()
    # Jeton/proposal_id seuls ne suffisent pas depuis le LLM : install_ops
    # vérifie la proposition pending. Sans HITL off, install() → needs_hitl.
    if token or proposal_id:
        # Ne pas exécuter depuis le surface outil LLM ; renvoyer needs_hitl
        # sauf si IDE_REQUIRE_HITL est coupé (tests / mode avancé).
        if config.IDE_REQUIRE_HITL:
            result = _safe(
                svc.install, slug, manager, list(packages or []), timeout_s=timeout_s
            )
            return effects.attach_effect(
                result, effects.verify_install_proposal_or_ok(result)
            )
        result = _safe(
            svc.install_execute,
            slug,
            token,
            proposal_id=proposal_id,
            timeout_s=timeout_s,
        )
        return effects.attach_effect(
            result, effects.verify_install_proposal_or_ok(result)
        )
    result = _safe(
        svc.install, slug, manager, list(packages or []), timeout_s=timeout_s
    )
    return effects.attach_effect(
        result, effects.verify_install_proposal_or_ok(result)
    )


def ide_export_patch(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    paths: list[str] | None = None,
    staged: bool = False,
    copy_to: str | None = None,
    timeout_s: float | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    blocked = _hitl_gate(
        "ide_export_patch",
        extra={"slug": slug, "paths": list(paths or [])},
    )
    if blocked:
        return blocked
    return _safe(
        _svc().export_patch,
        slug,
        paths=paths,
        staged=staged,
        timeout_s=timeout_s,
        copy_to=copy_to,
    )


def ide_clone_repo(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    url: str | None = None,
    bundle: str | None = None,
    commit: str | None = None,
    timeout_s: float | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    _strip_llm_bypass(kwargs)
    del user_id, kwargs
    needs_net = bool((url or "").strip())
    blocked = _hitl_gate(
        "ide_clone_repo",
        extra={
            "slug": slug,
            "url": url,
            "bundle": bundle,
            "commit": commit,
            "network": needs_net,
        },
    )
    if blocked:
        return blocked
    # IDE_REQUIRE_HITL off : exécute directement
    return _safe(
        _svc().clone_repo,
        slug,
        url=url,
        bundle=bundle,
        commit=commit,
        approved=True,
        timeout_s=timeout_s,
    )
