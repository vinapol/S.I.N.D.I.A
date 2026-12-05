"""Assistance code HITL — propositions de patch sous le projet actif."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_PENDING: dict[str, dict[str, Any]] = {}


def _safe_under_root(root: Path, rel: str) -> Path | None:
    rel = rel.lstrip("/").replace("\\", "/")
    if "\x00" in rel or ".." in rel.split("/"):
        return None
    try:
        target = (root / rel).resolve()
        target.relative_to(root.resolve())
    except (OSError, ValueError):
        return None
    return target


def _confine(user_id: str, root: Path, rel: str) -> tuple[Path | None, str | None]:
    """Chemin sous le projet ET accepté par le garde file_ops."""
    target = _safe_under_root(root, rel)
    if target is None:
        return None, "chemin hors projet"
    from tools.file_ops import _guard

    try:
        err = _guard(target, user_id)
    except (OSError, ValueError):
        return None, "chemin invalide"
    if err:
        return None, err
    return target, None


def propose_edit(
    user_id: str,
    message: str,
    *,
    path: str | None = None,
    content: str | None = None,
) -> dict[str, Any]:
    """Construit une proposition HITL (diff / fichier)."""
    from session.projects import get_active_project
    from exploration.snippet_store import find_matching_snippets

    proj = get_active_project(user_id)
    if not proj:
        return {
            "ok": False,
            "error": "Aucun projet actif. Enregistre un projet via /assist/projects.",
        }
    root = Path(proj["root_path"])
    snippets = find_matching_snippets(user_id, message, limit=2, min_score=1)
    snippet_hint = ""
    if snippets:
        snippet_hint = (
            f"\n\nSnippet prouvé proche ({snippets[0].get('sujet')}) :\n"
            f"```{snippets[0].get('langage') or 'python'}\n"
            f"{snippets[0].get('code') or ''}\n```"
        )

    # Si content+path fournis (UI), proposition directe
    if path and content is not None:
        target, err = _confine(user_id, root, path)
        if err or target is None:
            return {"ok": False, "error": err or "chemin hors projet"}
        from tools.file_ops import read_checked

        old, read_err = read_checked(user_id, target)
        if read_err:
            return {"ok": False, "error": read_err}
        proposal = {
            "user_id": user_id,
            "project_id": proj["id"],
            "root_path": str(root),
            "path": path,
            "old_content": old,
            "new_content": content,
            "message": message,
        }
        _PENDING[user_id] = proposal
        return {
            "ok": True,
            "hitl": True,
            "reply": _format_proposal_reply(path, content, snippet_hint),
            "proposal": {
                "path": path,
                "project": proj["name"],
                "has_old": bool(old),
            },
        }

    # Sinon : chercher un fichier candidat via carte mémoire / message
    cand_path = path or _guess_path(message, root)
    existing = ""
    if cand_path:
        t, confine_err = _confine(user_id, root, cand_path)
        if confine_err:
            return {"ok": False, "error": confine_err}
        if t and t.exists():
            from tools.file_ops import read_checked

            existing_raw, read_err = read_checked(user_id, t)
            if read_err:
                return {"ok": False, "error": read_err}
            existing = (existing_raw or "")[:8000]

    draft = content
    if draft is None:
        draft = _llm_draft(
            message, cand_path, existing, snippets, user_id=user_id
        )

    if not cand_path:
        cand_path = "PATCH.md"
    proposal = {
        "user_id": user_id,
        "project_id": proj["id"],
        "root_path": str(root),
        "path": cand_path,
        "old_content": existing,
        "new_content": draft or "",
        "message": message,
    }
    _PENDING[user_id] = proposal
    return {
        "ok": True,
        "hitl": True,
        "reply": _format_proposal_reply(cand_path, draft or "", snippet_hint),
        "proposal": {
            "path": cand_path,
            "project": proj["name"],
            "has_old": bool(existing),
        },
        "deterministic": False,
    }


def _format_proposal_reply(path: str, content: str, hint: str = "") -> str:
    ext = Path(path).suffix.lstrip(".") or "text"
    lang = {"py": "python", "ts": "typescript", "tsx": "tsx", "js": "javascript"}.get(
        ext, ext
    )
    return (
        f"Proposition HITL — fichier `{path}` (valide avec « applique le patch » "
        f"ou Envoyer sur /assist/code/apply).\n\n"
        f"```{lang}\n{content}\n```"
        f"{hint}"
    )


def _guess_path(message: str, root: Path) -> str | None:
    m = re.search(
        r"([\w./\-]+\.(?:py|ts|tsx|js|jsx|md|css|json))",
        message or "",
    )
    if m:
        return m.group(1)
    # premier fichier python/ts sous src/backend
    for sub in ("backend", "frontend/src", "src"):
        p = root / sub
        if p.is_dir():
            for f in sorted(p.rglob("*.py"))[:1]:
                return str(f.relative_to(root))
            for f in sorted(p.rglob("*.tsx"))[:1]:
                return str(f.relative_to(root))
    return None


def _llm_draft(
    message: str,
    path: str | None,
    existing: str,
    snippets: list[dict],
    *,
    user_id: str = DEFAULT_USER_ID,
) -> str:
    try:
        from openai import OpenAI
        from input.ollama_runtime import ensure_mode

        ensure_mode("code")
        model = (
            os.getenv("CODER_MODEL")
            or os.getenv("LLM_MODEL_CODE")
            or "qwen2.5-coder:7b"
        )
        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            api_key=os.getenv("LLM_API_KEY", "ollama"),
        )
        snip_txt = ""
        if snippets:
            snip_txt = snippets[0].get("code") or ""
        prior_block = ""
        try:
            from world.code_prior import build_code_prior, prior_prompt_block

            prior_block = prior_prompt_block(
                build_code_prior(user_id, message), max_chars=2000
            )
        except Exception:
            prior_block = ""
        prompt = (
            "Tu es un assistant code. Produis UNIQUEMENT le contenu complet du fichier demandé.\n"
            f"Demande : {message}\n"
            f"Fichier : {path or 'nouveau'}\n"
            f"Contenu actuel (extrait) :\n```\n{existing[:3000]}\n```\n"
            f"Snippet prouvé utile :\n```\n{snip_txt[:1500]}\n```\n"
        )
        if prior_block:
            prompt += f"\nContexte / leçons / briques :\n{prior_block}\n"
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2000,
            timeout=25,
        )
        raw = resp.choices[0].message.content or ""
        m = re.search(r"```(?:\w+)?\s*\n(.*?)```", raw, re.S)
        return (m.group(1) if m else raw).strip()
    except Exception as exc:
        return f"# Erreur génération : {exc}\n"


def apply_pending(
    user_id: str,
    *,
    skip_learn: bool = False,
) -> dict[str, Any]:
    prop = _PENDING.get(user_id)
    if not prop:
        return {"ok": False, "error": "aucune proposition en attente"}
    root = Path(prop["root_path"])
    target, err = _confine(user_id, root, prop["path"])
    if err or target is None:
        return {"ok": False, "error": err or "chemin invalide"}
    from tools.file_ops import write_checked

    write_err = write_checked(user_id, target, prop["new_content"])
    if write_err:
        return {"ok": False, "error": write_err}
    nbytes = len(prop["new_content"].encode("utf-8"))
    _PENDING.pop(user_id, None)
    out = {
        "ok": True,
        "path": prop["path"],
        "project_id": prop.get("project_id"),
        "bytes": nbytes,
    }
    if not skip_learn:
        try:
            from world.graph_feed import feed_from_code_apply
            from session.projects import get_active_project

            proj = get_active_project(user_id) or {}
            feed_from_code_apply(
                user_id,
                path=prop.get("path"),
                project_name=proj.get("name") or prop.get("project_id"),
                project_id=prop.get("project_id"),
            )
        except Exception:
            pass
        try:
            from world.code_learn import learn_from_context
            from session.projects import get_active_project

            proj = get_active_project(user_id) or {}
            learn_from_context(
                user_id,
                ok=True,
                message=str(prop.get("message") or ""),
                path=prop.get("path"),
                project_name=proj.get("name") or prop.get("project_id"),
            )
        except Exception:
            pass
        try:
            from world.compose_graph import learn_recipe

            learn_recipe(
                user_id,
                ok=True,
                glue=str(prop.get("new_content") or ""),
                hypothesis=str(prop.get("message") or ""),
                langage="python",
            )
        except Exception:
            pass
        try:
            from world.loop_learn import record_outcome

            record_outcome(
                user_id,
                "code",
                {
                    "ok": True,
                    "action": "patch appliqué",
                    "path": prop["path"],
                    "note": f"{nbytes} octets",
                },
                project_id=prop.get("project_id"),
            )
        except Exception:
            pass
    return out


def discard_pending(user_id: str) -> dict[str, Any]:
    prop = _PENDING.pop(user_id, None)
    if prop:
        try:
            from world.code_learn import learn_from_context
            from session.projects import get_active_project

            proj = get_active_project(user_id) or {}
            learn_from_context(
                user_id,
                ok=False,
                message=str(prop.get("message") or ""),
                path=prop.get("path"),
                project_name=proj.get("name") or prop.get("project_id"),
            )
        except Exception:
            pass
        try:
            from world.compose_graph import learn_recipe

            learn_recipe(
                user_id,
                ok=False,
                glue=str(prop.get("new_content") or ""),
                hypothesis=str(prop.get("message") or ""),
                langage="python",
            )
        except Exception:
            pass
        try:
            from world.tool_request import note_code_failure

            note_code_failure(
                user_id,
                message=str(prop.get("message") or ""),
                path=prop.get("path"),
                error="discard",
                kind="discard",
            )
        except Exception:
            pass
    return {"ok": True}


def run_project_tests(user_id: str) -> dict[str, Any]:
    from session.projects import get_active_project

    proj = get_active_project(user_id)
    if not proj:
        return {"ok": False, "error": "aucun projet actif"}
    cmd = proj.get("test_cmd")
    if not cmd:
        return {"ok": False, "error": "test_cmd non configuré pour ce projet"}
    root = Path(proj["root_path"])
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=120,
        )
        return {
            "ok": result.returncode == 0,
            "returncode": result.returncode,
            "stdout": result.stdout[-4000:],
            "stderr": result.stderr[-4000:],
            "cmd": cmd,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def is_code_assist_utterance(message: str) -> bool:
    m = (message or "").casefold()
    keys = (
        "modifie le fichier",
        "édite ",
        "edite ",
        "patch ",
        "refactor",
        "ajoute une fonction",
        "crée un composant",
        "cree un composant",
        "applique le patch",
        "applique et teste",
        "lance les tests",
        "run tests",
        "fix le code",
        "dans le projet",
        "réessaie l'assemblage",
        "reessaie l'assemblage",
    )
    if any(k in m for k in keys):
        return True
    try:
        from session.code_compose import is_compose_utterance

        return is_compose_utterance(message)
    except Exception:
        return False


def handle_code_assist(user_id: str, message: str) -> dict[str, Any]:
    m = (message or "").casefold()

    # Assemblage snippets (plan → briques → squelette)
    try:
        from session.code_compose import handle_compose, is_compose_utterance

        if (
            is_compose_utterance(message)
            or "réessaie l'assemblage" in m
            or "reessaie l'assemblage" in m
            or "applique et teste" in m
        ):
            return handle_compose(user_id, message)
    except Exception:
        pass

    if "applique le patch" in m or "applique la proposition" in m:
        res = apply_pending(user_id)
        if res.get("ok"):
            return {
                "ok": True,
                "reply": f"Patch appliqué : `{res.get('path')}` ({res.get('bytes')} octets).",
                "source": "assist:code",
            }
        return {"ok": False, "reply": res.get("error") or "échec apply", "source": "assist:code"}
    if "lance les tests" in m or "run tests" in m:
        res = run_project_tests(user_id)
        # garder stderr pour un éventuel retry compose
        if not res.get("ok"):
            prev = _PENDING.get(user_id) or {}
            prev["last_test_error"] = (
                res.get("stderr") or res.get("stdout") or res.get("error") or ""
            )
            _PENDING[user_id] = prev
        if res.get("ok"):
            return {
                "ok": True,
                "reply": f"Tests OK.\n```\n{res.get('stdout') or '(vide)'}\n```",
                "source": "assist:code",
            }
        return {
            "ok": False,
            "reply": (
                f"Tests échoués (code {res.get('returncode')}).\n"
                f"```\n{res.get('stderr') or res.get('error') or res.get('stdout')}\n```\n"
                "Tu peux dire « réessaie l'assemblage » pour corriger avec cette erreur."
            ),
            "source": "assist:code",
        }
    return propose_edit(user_id, message)
