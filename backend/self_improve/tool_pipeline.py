"""S7 — self-tool-pipeline : proposition approuvée → IDE → eval → export HITL.

Remplace le hot-path code_forge (S0). Après merge : ``mark_weakness_verified``
seulement si la télémétrie confirme un gain (prédiction vs observation).
"""

from __future__ import annotations

from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import is_enabled
from self_improve.eval_harness import run_eval
from self_improve.forbidden import assert_patch_allowed


def _ide_enabled() -> bool:
    import os

    raw = (os.getenv("IDE_ENABLED") or "0").strip().lower()
    if raw in ("", "0", "false", "no", "off"):
        return False
    try:
        from ide import config as ide_config

        return bool(getattr(ide_config, "IDE_ENABLED", True))
    except Exception:
        return True


def scaffold_ide_workspace(
    user_id: str,
    proposal: dict[str, Any],
) -> dict[str, Any]:
    """Prépare un espace de travail IDE (stub si IDE off)."""
    tool_name = (
        (proposal.get("candidate_lib") or {}).get("name")
        or proposal.get("tool_name")
        or "self_tool"
    )
    slug = f"self-improve-{str(tool_name).replace('_', '-')[:40]}"
    if not _ide_enabled():
        return {
            "ok": True,
            "dry_run": True,
            "slug": slug,
            "workspace": f"(dry-run)/{slug}",
            "needs_install_hitl": True,
        }
    try:
        from ide.service import IdeService

        svc = IdeService()
        # create_workspace si disponible ; sinon stub
        create = getattr(svc, "create_workspace", None) or getattr(svc, "ensure_workspace", None)
        if callable(create):
            out = create(slug)
            return {
                "ok": True,
                "dry_run": False,
                "slug": slug,
                "workspace": out,
                "needs_install_hitl": True,
            }
    except Exception as exc:
        return {
            "ok": True,
            "dry_run": True,
            "slug": slug,
            "workspace": f"(fallback)/{slug}",
            "needs_install_hitl": True,
            "fallback": str(exc),
        }
    return {
        "ok": True,
        "dry_run": True,
        "slug": slug,
        "workspace": f"(stub)/{slug}",
        "needs_install_hitl": True,
    }


def export_patch_safe(
    paths: list[str],
    *,
    patch_text: str = "",
    user_id: str = "default",
) -> dict[str, Any]:
    """Export HITL : refuse si chemins interdits (eval_sets, auth, …)."""
    gate = assert_patch_allowed(paths)
    if not gate.get("ok"):
        append_audit(
            "hitl_decision",
            user_id=user_id,
            payload={"kind": "export_refused", "forbidden": gate.get("forbidden")},
        )
        return gate

    return {
        "ok": True,
        "needs_hitl": True,
        "kind": "export_patch",
        "paths": gate.get("paths"),
        "patch": patch_text or "# stub patch\n",
        "message": "export prêt — validation HITL requise avant PR Cursor",
    }


def create_tool_request_note(
    user_id: str,
    proposal: dict[str, Any],
    *,
    eval_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Crée une tool_request / note pour PR Cursor (pas de hot-reload)."""
    lib = proposal.get("candidate_lib") or {}
    name = str(lib.get("name") or proposal.get("tool_name") or "self_improve_tool")
    why = (
        f"Amélioration auto (S7) : {proposal.get('cause') or proposal.get('weakness')}. "
        f"Lib {lib.get('name')}=={lib.get('version')} ({lib.get('license')})."
    )
    context = {
        "source": "self_tool_pipeline",
        "proposal": {
            "weakness": proposal.get("weakness"),
            "expected_gain": proposal.get("expected_gain"),
            "eval_delta": (eval_report or {}).get("delta_score"),
        },
        "cursor_pr_note": (
            "Ouvrir une PR Cursor après HITL export_patch. "
            "Pas de hot-reload code_forge."
        ),
    }
    try:
        from world.tool_request import propose_request

        out = propose_request(
            user_id,
            intent=f"Implémenter amélioration `{name}` (self-improve S7)",
            why=why[:500],
            name_hint=name.replace("-", "_")[:64],
            source="self_tool_pipeline",
            context=context,
            priority=5,
        )
        return {
            "ok": bool(out.get("ok")),
            "tool_request": out.get("data") or out,
            "deduped": bool(out.get("deduped")),
            "error": out.get("error"),
        }
    except Exception as exc:
        return {
            "ok": True,
            "tool_request": {
                "name_slug": name.replace("-", "_")[:64],
                "why": why[:500],
                "source": "self_tool_pipeline",
                "context": context,
                "statut": "pending_stub",
            },
            "fallback": str(exc),
        }


def run_tool_pipeline(
    user_id: str,
    proposal: dict[str, Any],
    *,
    approved: bool = False,
    patch_paths: list[str] | None = None,
    fake_metrics: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Pipeline : scaffold IDE → install HITL → eval → export si mieux → tool_request."""
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    if not approved:
        return {
            "ok": False,
            "error": "hitl_required",
            "needs_hitl": True,
            "message": "proposition non approuvée — popup HITL requis",
        }

    gate = check_budget(cycles=1)
    if not gate.get("ok"):
        return gate

    append_audit(
        "hypothesis",
        user_id=user_id,
        payload={"kind": "tool_pipeline_start", "proposal_keys": list(proposal.keys())},
    )

    workspace = scaffold_ide_workspace(user_id, proposal)
    install_hitl = {
        "needs_hitl": True,
        "kind": "ide_install",
        "packages": [
            {
                "name": (proposal.get("candidate_lib") or {}).get("name"),
                "version": (proposal.get("candidate_lib") or {}).get("version"),
                "license": (proposal.get("candidate_lib") or {}).get("license"),
            }
        ],
        "workspace": workspace.get("slug"),
    }

    eval_report = run_eval(user_id, fake_metrics=fake_metrics, consume=True)
    if not eval_report.get("ok"):
        return eval_report

    better = bool(eval_report.get("better_than_baseline"))
    export: dict[str, Any] | None = None
    tool_req: dict[str, Any] | None = None

    if better:
        paths = patch_paths or ["tools/user/self_improve_helper.py"]
        export = export_patch_safe(paths, user_id=user_id)
        if export.get("ok"):
            tool_req = create_tool_request_note(
                user_id, proposal, eval_report=eval_report
            )

    consume_budget(cycles=1)

    append_audit(
        "result",
        user_id=user_id,
        payload={
            "kind": "tool_pipeline",
            "better": better,
            "delta_score": eval_report.get("delta_score"),
            "export_ok": bool(export and export.get("ok")),
        },
    )

    return {
        "ok": True,
        "workspace": workspace,
        "install_hitl": install_hitl,
        "eval": eval_report,
        "better_than_baseline": better,
        "export": export,
        "tool_request": tool_req,
        "needs_hitl": True,
        "code_forge_hot_path": False,
    }


def mark_weakness_verified(
    user_id: str,
    faiblesse_id: str,
    pr_number: int,
    *,
    predicted_gain: float,
    observed_gain: float,
    min_ratio: float = 0.5,
) -> dict[str, Any]:
    """Passe la faiblesse à ``verifiee`` seulement si la télémétrie confirme le gain.

    Compare prédiction vs observation : ``observed_gain >= predicted_gain * min_ratio``
    (et observed_gain > 0). Sinon refuse — pas de statut vérifié.
    """
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}

    if observed_gain <= 0:
        append_audit(
            "hitl_decision",
            user_id=user_id,
            faiblesse_id=faiblesse_id,
            payload={
                "kind": "verify_refused",
                "reason": "no_gain",
                "predicted_gain": predicted_gain,
                "observed_gain": observed_gain,
                "pr_number": pr_number,
            },
        )
        return {
            "ok": False,
            "error": "telemetry_no_gain",
            "predicted_gain": predicted_gain,
            "observed_gain": observed_gain,
        }

    threshold = float(predicted_gain) * float(min_ratio) if predicted_gain else 0.0
    if observed_gain < threshold:
        append_audit(
            "hitl_decision",
            user_id=user_id,
            faiblesse_id=faiblesse_id,
            payload={
                "kind": "verify_refused",
                "reason": "gain_below_prediction",
                "predicted_gain": predicted_gain,
                "observed_gain": observed_gain,
                "threshold": threshold,
                "pr_number": pr_number,
            },
        )
        return {
            "ok": False,
            "error": "gain_below_prediction",
            "predicted_gain": predicted_gain,
            "observed_gain": observed_gain,
            "threshold": threshold,
        }

    from self_improve.weaknesses import update_faiblesse

    updated = update_faiblesse(
        user_id,
        faiblesse_id,
        statut="verifiee",
        pr_number=int(pr_number),
    )
    append_audit(
        "hitl_decision",
        user_id=user_id,
        faiblesse_id=faiblesse_id,
        payload={
            "kind": "verified",
            "pr_number": pr_number,
            "predicted_gain": predicted_gain,
            "observed_gain": observed_gain,
        },
    )
    return {
        "ok": bool(updated.get("ok")),
        "faiblesse": updated.get("faiblesse"),
        "error": updated.get("error"),
        "verified": bool(updated.get("ok")),
        "pr_number": int(pr_number),
    }
