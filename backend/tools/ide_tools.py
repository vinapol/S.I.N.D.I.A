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
    "error",
)


def _svc():
    return get_ide_service()


def _strip_llm_bypass(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Ignore hitl_bypass / approved / user_id injectés via kwargs LLM."""
    kwargs.pop("hitl_bypass", None)
    kwargs.pop("approved", None)
    # Un user_id dans **kwargs (plan/LLM) ne doit jamais écraser le paramètre.
    kwargs.pop("user_id", None)
    return kwargs


class AuthIdentityError(ValueError):
    """Auth active sans uid lié au jeton — fail-closed."""


def _auth_user_id(claimed: str | None = None) -> str:
    """Identité depuis le contexte authentifié uniquement.

    Un ``user_id`` passé par le LLM (positional ou kwargs) est ignoré dès qu'un
    utilisateur est lié au jeton (``auth.bind_user``). Si l'auth est active et
    qu'aucun uid n'est lié : refuse (pas de repli ``DEFAULT_USER_ID``).
    Hors auth / tests : repli sur l'argument d'appel puis ``DEFAULT_USER_ID``.
    """
    bound = None
    try:
        import auth.bind_user as bu

        bound = bu._BOUND_UID.get()  # noqa: SLF001
        if bound:
            return str(bound).strip()
    except Exception:
        bound = None
    auth_on = False
    try:
        from auth.config import AUTH_ENABLED

        auth_on = bool(AUTH_ENABLED)
    except Exception:
        auth_on = False
    if auth_on and not bound:
        raise AuthIdentityError(
            "identité absente (AUTH_ENABLED sans uid lié au jeton)"
        )
    raw = (claimed or "").strip()
    return raw or DEFAULT_USER_ID


def _prepare_user(claimed: str, kwargs: dict[str, Any]) -> str:
    """Strip injections LLM puis résout l'utilisateur authentifié."""
    _strip_llm_bypass(kwargs)
    return _auth_user_id(claimed)


def _hitl_gate(
    op: str,
    user_id: str,
    *,
    slug: str = "",
    args: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Gate outil : met en file si HITL requis (pas de bypass LLM).

    L'exécution post-approbation passe par ``POST /ide/approvals/{id}/accept``
    → IdeService, jamais via un flag ``approved`` injectable par le modèle.
    """
    from ide import approvals

    args_payload = dict(args or {})
    if not approvals.needs_hitl(op, args_payload):
        return None
    queued = approvals.enqueue(user_id, op, slug=slug, args=args_payload)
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
        "approval_id": queued.get("id"),
        "error": f"{op} requires HITL approval",
    }
    if extra:
        payload.update(extra)
    return payload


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
    # listes de fichiers / entries
    for list_key in ("entries", "files", "workspaces", "argv"):
        items = out.get(list_key)
        if isinstance(items, list):
            wrapped_list = []
            for item in items:
                if isinstance(item, str):
                    wrapped_list.append(wrap_untrusted_data(item, source="ide"))
                elif isinstance(item, dict):
                    ii = dict(item)
                    for fk in ("name", "path", "slug", "line", "text"):
                        if isinstance(ii.get(fk), str) and ii[fk]:
                            ii[fk] = wrap_untrusted_data(ii[fk], source="ide")
                    wrapped_list.append(ii)
                else:
                    wrapped_list.append(item)
            out[list_key] = wrapped_list
    # diagnostics CLI : messages / chemins non fiables (F4)
    diags = out.get("diagnostics")
    if isinstance(diags, list):
        wrapped_diags = []
        for d in diags:
            if not isinstance(d, dict):
                wrapped_diags.append(d)
                continue
            dd = dict(d)
            for fk in ("message", "file"):
                if isinstance(dd.get(fk), str) and dd[fk]:
                    dd[fk] = wrap_untrusted_data(dd[fk], source="ide")
            dd["untrusted"] = True
            wrapped_diags.append(dd)
        out["diagnostics"] = wrapped_diags
    return out


def _safe(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        raw = fn(*args, **kwargs)
        if not isinstance(raw, dict):
            return error_result("réponse IDE invalide")
        return _wrap_untrusted(raw)
    except AuthIdentityError as exc:
        return error_result(str(exc))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc))


def _gate_user(claimed: str, kwargs: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    """Résout l'uid ou renvoie ``(None, error_result)`` si auth fail-closed."""
    try:
        return _prepare_user(claimed, kwargs), None
    except AuthIdentityError as exc:
        return None, error_result(str(exc))


# ---------------------------------------------------------------------------
# Workspace
# ---------------------------------------------------------------------------


def ide_workspace_create(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().create_workspace, slug, user_id=user_id)


def ide_workspace_list(
    user_id: str = DEFAULT_USER_ID,
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().list_workspaces, user_id=user_id)


def ide_workspace_delete(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    blocked = _hitl_gate(
        "ide_workspace_delete",
        user_id,
        slug=slug,
        args={"slug": slug},
        extra={"slug": slug},
    )
    if blocked:
        return blocked
    return _safe(_svc().delete_workspace, slug, confirm=True, user_id=user_id)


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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().list_dir, slug, path or ".", user_id=user_id)


def ide_fs_read(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    path: str = "",
    max_bytes: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    opts: dict[str, Any] = {"user_id": user_id}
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    gated = _hitl_gate(
        "ide_fs_write",
        user_id,
        slug=slug,
        args={"path": path, "content": content},
        extra={"slug": slug, "path": path},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    result = _safe(_svc().write_file, slug, path, content, user_id=user_id)
    if result.get("status") == "ok":
        effect = effects.verify_write(
            slug, path, expected_content=content, user_id=user_id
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    patch = unified_diff or diff or ""
    gated = _hitl_gate(
        "ide_fs_patch",
        user_id,
        slug=slug,
        args={"diff": patch, "unified_diff": patch},
        extra={"slug": slug},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    return _safe(_svc().apply_patch, slug, patch, user_id=user_id)


def ide_fs_search(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    pattern: str = "",
    path: str = ".",
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    opts = {k: v for k, v in kwargs.items() if k in ("max_hits", "glob")}
    opts["user_id"] = user_id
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    argv_list = list(argv or [])
    gated = _hitl_gate(
        "ide_exec",
        user_id,
        slug=slug,
        args={
            "argv": argv_list,
            "cwd": cwd,
            "stdin": stdin,
            "timeout_s": timeout_s,
            "expect_exit": expect_exit,
        },
        extra={"slug": slug, "argv": argv_list},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    result = _safe(
        _svc().exec,
        slug,
        argv_list,
        cwd=cwd,
        stdin=stdin,
        timeout_s=timeout_s,
        user_id=user_id,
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    gated = _hitl_gate(
        "ide_test",
        user_id,
        slug=slug,
        args={"extra_args": list(extra_args or []), "timeout_s": timeout_s},
        extra={"slug": slug},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    result = _safe(
        _svc().run_tests, slug, extra_args=extra_args, timeout_s=timeout_s, user_id=user_id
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().diagnostics, slug, timeout_s=timeout_s, user_id=user_id)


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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    op_norm = (op or "").strip().lower()
    if op_norm in {"commit", "init"}:
        gated = _hitl_gate(
            "ide_git",
            user_id,
            slug=slug,
            args={
                "op": op_norm,
                "args": list(args or []),
                "message": message,
                "timeout_s": timeout_s,
            },
            extra={"slug": slug, "op": op_norm},
        )
        if gated is not None:
            return _wrap_untrusted(gated)
    svc = _svc()
    before = None
    backend = None
    if op_norm == "commit":
        try:
            backend = svc.get_backend()
            if backend is not None:
                before = effects.capture_head(backend, slug, timeout_s=timeout_s)
        except Exception:  # noqa: BLE001
            before = None
    result = _safe(
        svc.git, slug, op, args=args, message=message, timeout_s=timeout_s, user_id=user_id
    )
    if op_norm == "commit" and result.get("status") == "ok" and backend:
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    argv_list = list(argv or [])
    proc_args: dict[str, Any] = {"argv": argv_list, "cwd": cwd}
    for key in ("publish", "ports", "host_port", "expose", "port", "env", "image"):
        if key in kwargs:
            proc_args[key] = kwargs[key]
    gated = _hitl_gate(
        "ide_proc_start",
        user_id,
        slug=slug,
        args=proc_args,
        extra={"slug": slug, "argv": argv_list},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    result = _safe(_svc().proc_start, slug, argv_list, cwd=cwd, user_id=user_id)
    result = effects.attach_effect(result, effects.verify_proc_started(result))
    return result


def ide_proc_stop(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    proc_id: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().proc_stop, slug, proc_id, user_id=user_id)


def ide_proc_list(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().proc_list, slug, user_id=user_id)


def ide_proc_logs(
    user_id: str = DEFAULT_USER_ID,
    *,
    slug: str = "",
    proc_id: str = "",
    max_bytes: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    return _safe(_svc().proc_logs, slug, proc_id, max_bytes=max_bytes, user_id=user_id)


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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    svc = _svc()
    pkgs = list(packages or [])
    # File d'approbation unifiée (popup IDE) — ignore token/proposal LLM.
    gated = _hitl_gate(
        "ide_install",
        user_id,
        slug=slug,
        args={"manager": manager, "packages": pkgs, "timeout_s": timeout_s},
        extra={"slug": slug, "manager": manager, "packages": pkgs},
    )
    if gated is not None:
        return _wrap_untrusted(gated)
    # Depuis l'outil LLM : jamais exécuter via token (canal humain seulement).
    if token or proposal_id:
        if config.IDE_REQUIRE_HITL:
            result = _safe(
                svc.install, slug, manager, pkgs,
                timeout_s=timeout_s, user_id=user_id,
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
            user_id=user_id,
        )
        return effects.attach_effect(
            result, effects.verify_install_proposal_or_ok(result)
        )
    result = _safe(
        svc.install, slug, manager, pkgs,
        timeout_s=timeout_s, user_id=user_id,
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    path_list = list(paths or [])
    # Calcule le patch à l'enqueue : badges + content_hash figés, re-vérifiés à l'accept.
    from ide.approvals import content_hash_of

    preview = _safe(
        _svc().export_patch,
        slug,
        paths=paths,
        staged=staged,
        timeout_s=timeout_s,
        copy_to=None,
        user_id=user_id,
    )
    patch_text = str(preview.get("patch") or preview.get("stdout") or "")
    args_payload = {
        "paths": path_list,
        "staged": staged,
        "copy_to": copy_to,
        "timeout_s": timeout_s,
        "patch": patch_text,
        "content_hash": content_hash_of(patch_text),
        "sensitive": preview.get("sensitive") or [],
    }
    blocked = _hitl_gate(
        "ide_export_patch",
        user_id,
        slug=slug,
        args=args_payload,
        extra={"slug": slug, "paths": path_list, "has_sensitive": bool(args_payload["sensitive"])},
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
        user_id=user_id,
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
    user_id, _auth_err = _gate_user(user_id, kwargs)
    if _auth_err:
        return _auth_err
    needs_net = bool((url or "").strip())
    blocked = _hitl_gate(
        "ide_clone_repo",
        user_id,
        slug=slug,
        args={
            "url": url,
            "bundle": bundle,
            "commit": commit,
            "timeout_s": timeout_s,
            "network": needs_net,
        },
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
    return _safe(
        _svc().clone_repo,
        slug,
        url=url,
        bundle=bundle,
        commit=commit,
        approved=True,
        timeout_s=timeout_s,
        user_id=user_id,
    )
