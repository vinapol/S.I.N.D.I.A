"""Vérification d'effets post-opération IDE (re-lecture hash, exit, HEAD)."""

from __future__ import annotations

import hashlib
from typing import Any

from ide import fs_ops
from ide.backend_base import ExecBackend
from ide.types import error_result, make_result


def content_sha256(content: str | bytes) -> str:
    raw = content if isinstance(content, bytes) else str(content).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_write(
    slug: str,
    rel: str,
    *,
    expected_sha256: str | None = None,
    expected_content: str | bytes | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Re-lit le fichier et compare le hash."""
    from ide.paths import PathError, reset_active_user_id, set_active_user_id

    token = None
    try:
        if user_id:
            token = set_active_user_id(user_id)
        want = expected_sha256
        if want is None and expected_content is not None:
            want = content_sha256(expected_content)
        if not want:
            return error_result("expected_sha256 ou expected_content requis")

        read = fs_ops.read_file(slug, rel)
        if read.get("status") != "ok":
            return make_result(
                status="error",
                error=read.get("error") or "re-lecture échouée",
                verified=False,
                path=rel,
            )
        body = read.get("content")
        if body is None:
            body = read.get("stdout") or ""
        got = content_sha256(str(body))
        ok = got == want
        return make_result(
            status="ok" if ok else "error",
            verified=ok,
            path=rel,
            expected_sha256=want,
            actual_sha256=got,
            error=None if ok else "hash mismatch après écriture",
        )
    except PathError as exc:
        return error_result(str(exc), verified=False)
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), verified=False)
    finally:
        if token is not None:
            reset_active_user_id(token)


def verify_exec(result: dict[str, Any], *, expect_exit: int = 0) -> dict[str, Any]:
    """Vérifie le code de sortie d'un exec/test."""
    try:
        code = result.get("exit_code")
        ok = code == expect_exit
        return make_result(
            status="ok" if ok else "error",
            verified=ok,
            expected_exit=expect_exit,
            actual_exit=code,
            error=None if ok else f"exit_code {code!r} ≠ {expect_exit}",
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), verified=False)


def verify_git_head_changed(
    backend: ExecBackend,
    slug: str,
    *,
    before_head: str | None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Confirme que HEAD a bougé après un commit."""
    try:
        after = _rev_parse(backend, slug, timeout_s=timeout_s)
        if after.get("status") != "ok":
            return make_result(
                status="error",
                verified=False,
                error=after.get("error") or "rev-parse échoué",
                before_head=before_head,
            )
        head = str(after.get("head") or "")
        changed = bool(head) and head != (before_head or "")
        return make_result(
            status="ok" if changed else "error",
            verified=changed,
            before_head=before_head,
            after_head=head,
            error=None if changed else "HEAD inchangé",
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), verified=False)


def capture_head(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
) -> str | None:
    out = _rev_parse(backend, slug, timeout_s=timeout_s)
    if out.get("status") == "ok":
        return str(out.get("head") or "") or None
    return None


def verify_proc_started(result: dict[str, Any]) -> dict[str, Any]:
    try:
        proc_id = result.get("proc_id") or (result.get("proc") or {}).get("id")
        ok = result.get("status") == "ok" and bool(proc_id)
        return make_result(
            status="ok" if ok else "error",
            verified=ok,
            proc_id=proc_id,
            error=None if ok else "proc_start sans proc_id",
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), verified=False)


def verify_install_proposal_or_ok(result: dict[str, Any]) -> dict[str, Any]:
    """Install OK ou needs_hitl comptent comme effets cohérents."""
    st = result.get("status")
    ok = st in ("ok", "needs_hitl")
    return make_result(
        status="ok" if ok else "error",
        verified=ok,
        effect_status=st,
        error=None if ok else f"install status inattendu: {st!r}",
    )


def attach_effect(result: dict[str, Any], effect: dict[str, Any]) -> dict[str, Any]:
    """Attache ``effect`` au résultat d'outil (copie shallow)."""
    out = dict(result or {})
    out["effect"] = effect
    if effect.get("verified") is False and out.get("status") == "ok":
        # Ne downgrade pas forcément le status ops ; expose l'échec de vérif
        out["effect_ok"] = False
    else:
        out["effect_ok"] = bool(effect.get("verified"))
    return out


def _rev_parse(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    # git_ops interdit rev-parse comme op nommée — backend.exec direct
    result = backend.exec(
        slug, ["git", "rev-parse", "HEAD"], cwd=".", timeout_s=timeout_s
    )
    if not isinstance(result, dict):
        return error_result("rev-parse: réponse invalide")
    if result.get("exit_code") not in (0, None):
        return error_result(
            result.get("error") or "rev-parse échoué",
            exit_code=result.get("exit_code"),
            stderr=str(result.get("stderr") or ""),
        )
    head = (result.get("stdout") or "").strip().splitlines()
    return make_result(status="ok", head=head[0] if head else "")
