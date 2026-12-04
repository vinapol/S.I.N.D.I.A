"""Registre d'exécuteurs réels pour les actions du monde commun.

Chaque exécuteur décrit, avant approbation, ce qui sera fait (processus,
mails, commande). ``run`` n'est appelé qu'après Approuver. Ensuite on relit
l'état réel et on le compare aux atomes ``add``. En cas d'écart, le monde
retient la valeur observée.

Aucun exécuteur ne tue un processus. Sans geste sûr, l'action reste
``model_only``.
"""

from __future__ import annotations

import gc
import os
from typing import Any, Callable

from core.compare import holds_number

_FORBIDDEN_NAMES = frozenset({"systemd", "init", "kthreadd", "ksoftirqd"})
_REDUCTION_SLOTS = frozenset(
    {"machine.cpu_pct", "machine.ram_pct", "mail.utile_pending"}
)


def _model_only(name: str, steps: list[str], *, why: str) -> dict[str, Any]:
    return {
        "executor": name,
        "real": False,
        "model_only": True,
        "reversible": False,
        "why": why,
        "steps": steps,
        "targets": [],
        "before": {},
    }


def pick_cpu_target() -> dict[str, Any] | None:
    """Processus le plus gourmand en CPU, hors pid 1 et hors SINDIA."""
    import psutil

    me = os.getpid()
    best: tuple[float, dict[str, Any]] | None = None
    for proc in psutil.process_iter(["pid", "name"]):
        info = proc.info or {}
        pid = int(info.get("pid") or 0)
        name = str(info.get("name") or "?")
        if pid <= 1 or pid == me or name in _FORBIDDEN_NAMES:
            continue
        try:
            cpu = float(proc.cpu_percent(interval=None) or 0.0)
            nice = int(proc.nice())
        except Exception:
            continue
        row = {
            "pid": pid,
            "name": name[:40],
            "cpu": round(cpu, 1),
            "nice": nice,
            "new_nice": min(19, nice + 5),
        }
        if best is None or cpu > best[0]:
            best = (cpu, row)
    return None if best is None else best[1]


def apply_renice(target: dict[str, Any]) -> dict[str, Any]:
    """Baisse le nice de 5, plafonné à 19. Ne termine jamais le processus."""
    import psutil

    pid = int(target["pid"])
    if pid <= 1 or pid == os.getpid():
        raise RuntimeError(f"pid refusé : {pid}")
    proc = psutil.Process(pid)
    name = str(proc.name())
    if name in _FORBIDDEN_NAMES:
        raise RuntimeError(f"processus protégé : {name}")
    old = int(proc.nice())
    new = min(19, old + 5)
    proc.nice(new)
    return {"pid": pid, "name": name[:40], "old_nice": old, "new_nice": new}


def read_sysmon() -> dict[str, Any]:
    from tools.sysmon import system_snapshot

    snap = system_snapshot()
    return {
        "machine.cpu_pct": snap.get("cpu_pct"),
        "machine.ram_pct": snap.get("ram_pct"),
    }


def _preview_cpu(user_id: str) -> dict[str, Any]:
    del user_id
    target = pick_cpu_target()
    before = read_sysmon()
    if not target:
        return _model_only(
            "reduire_cpu",
            ["Aucune cible CPU sûre (pid 1 et SINDIA exclus). Aucun renice, aucun kill."],
            why="pas de processus éligible",
        )
    step = (
        f"renice +5 sur {target['name']} pid {target['pid']} "
        f"(nice {target['nice']} → {target['new_nice']}). "
        "Aucun processus n'est tué. Réversible : remettre l'ancien nice."
    )
    return {
        "executor": "reduire_cpu",
        "real": True,
        "model_only": False,
        "reversible": True,
        "steps": [step],
        "targets": [target],
        "before": before,
    }


def _run_cpu(plan: dict[str, Any]) -> dict[str, Any]:
    targets = plan.get("targets") or []
    if not targets:
        return {"ok": False, "error": "aucune cible"}
    done = apply_renice(targets[0])
    return {"ok": True, "renice": done, "killed": False}


def _preview_ram(user_id: str) -> dict[str, Any]:
    del user_id
    return {
        "executor": "reduire_ram",
        "real": True,
        "model_only": False,
        "reversible": False,
        "steps": [
            f"gc.collect() dans le processus SINDIA pid {os.getpid()} seulement. "
            "Aucun autre processus n'est touché. Aucun kill."
        ],
        "targets": [{"pid": os.getpid(), "name": "sindia"}],
        "before": read_sysmon(),
    }


def _run_ram(plan: dict[str, Any]) -> dict[str, Any]:
    del plan
    collected = gc.collect()
    return {"ok": True, "collected": collected, "pid": os.getpid(), "killed": False}


def _list_utiles(user_id: str) -> dict[str, Any]:
    from session.mail_triage import list_pending

    return list_pending(user_id, limit=8)


def _mark_utile(gmail_id: str) -> dict[str, Any]:
    from tools.google_api import mail_mark_utile

    return mail_mark_utile(gmail_id)


def _mail_brief(user_id: str) -> dict[str, Any]:
    from session.mail_triage import brief

    return brief(user_id)


def _preview_mail(user_id: str) -> dict[str, Any]:
    pending = _list_utiles(user_id)
    if not pending.get("ok") and pending.get("error"):
        return _model_only(
            "traiter_mails",
            ["File mail illisible. Aucun appel Gmail. Effet modèle seulement."],
            why=str(pending.get("error")),
        )
    utiles = [
        {
            "gmail_id": i.get("gmail_id"),
            "from": i.get("from_addr") or "",
            "subject": i.get("subject") or "(sans objet)",
        }
        for i in (pending.get("data") or [])
        if i.get("guess") == "utile" and i.get("gmail_id")
    ]
    if not utiles:
        return _model_only(
            "traiter_mails",
            ["Aucun mail classé « utile » en attente. Aucun appel Gmail."],
            why="rien à étiqueter",
        )
    steps = [
        f"Label SINDIA/Utile (reste en boîte, pas d'archive) : {row['from']} — {row['subject']} (id {row['gmail_id']})"
        for row in utiles
    ]
    before = {}
    try:
        brief = _mail_brief(user_id)
        before["mail.utile_pending"] = brief.get("utile")
    except Exception:
        pass
    return {
        "executor": "traiter_mails",
        "real": True,
        "model_only": False,
        "reversible": False,
        "steps": steps,
        "targets": utiles,
        "before": before,
    }


def _run_mail(plan: dict[str, Any]) -> dict[str, Any]:
    labeled = []
    errors = []
    for row in plan.get("targets") or []:
        mid = str(row.get("gmail_id") or "")
        if not mid:
            continue
        res = _mark_utile(mid)
        if res.get("ok"):
            labeled.append(mid)
        else:
            errors.append(f"{mid}: {res.get('error')}")
    return {"ok": not errors, "labeled": labeled, "errors": errors, "killed": False}


def _observe_mail(plan: dict[str, Any]) -> dict[str, Any]:
    user_id = str(plan.get("user_id") or "default")
    try:
        brief = _mail_brief(user_id)
        return {"mail.utile_pending": brief.get("utile")}
    except Exception:
        return {}


def _explore_status() -> dict[str, Any]:
    from exploration.engine import status

    return status()


def _explore_start(targets: list[str] | None) -> dict[str, Any]:
    from exploration.engine import start

    return start(targets=targets)


def _preview_code(user_id: str) -> dict[str, Any]:
    del user_id
    targets: list[str] = []
    try:
        st = _explore_status()
        targets = list(st.get("targets") or [])
    except Exception:
        st = {}
    shown = ", ".join(targets[:4]) or "périmètre courant de l'exploration"
    return {
        "executor": "explorer_code",
        "real": True,
        "model_only": False,
        "reversible": True,
        "steps": [
            f"exploration.engine.start() sur {shown}. "
            "Réversible : exploration.engine.stop(). Aucun fichier n'est supprimé."
        ],
        "targets": targets,
        "before": {"code.exploration_active": "1" if st.get("active") else "0"},
    }


def _run_code(plan: dict[str, Any]) -> dict[str, Any]:
    targets = plan.get("targets") or None
    res = _explore_start(targets if targets else None)
    return {"ok": bool(res.get("ok", True)), "status": res, "killed": False}


def _observe_code(plan: dict[str, Any]) -> dict[str, Any]:
    del plan
    try:
        st = _explore_status()
    except Exception:
        return {}
    return {"code.exploration_active": "1" if st.get("active") else "0"}


def _preview_battery(user_id: str) -> dict[str, Any]:
    del user_id
    return _model_only(
        "verifier_batterie",
        [
            "Aucun capteur batterie : sysmon n'expose pas battery_pct. "
            "Aucune commande. Effet modèle seulement."
        ],
        why="pas de capteur batterie",
    )


def _observe_sysmon(plan: dict[str, Any]) -> dict[str, Any]:
    del plan
    try:
        return read_sysmon()
    except Exception:
        return {}


_PREVIEW: dict[str, Callable[[str], dict[str, Any]]] = {
    "reduire_cpu": _preview_cpu,
    "reduire_ram": _preview_ram,
    "traiter_mails": _preview_mail,
    "explorer_code": _preview_code,
    "verifier_batterie": _preview_battery,
}
_RUN: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "reduire_cpu": _run_cpu,
    "reduire_ram": _run_ram,
    "traiter_mails": _run_mail,
    "explorer_code": _run_code,
}
_OBSERVE: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "reduire_cpu": _observe_sysmon,
    "reduire_ram": _observe_sysmon,
    "traiter_mails": _observe_mail,
    "explorer_code": _observe_code,
}


def register_executor(
    name: str,
    *,
    preview: Callable[[str], dict[str, Any]],
    run: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    observe: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> None:
    """Point d'extension (futures actions, domaine physique)."""
    _PREVIEW[name] = preview
    if run is not None:
        _RUN[name] = run
    if observe is not None:
        _OBSERVE[name] = observe


def known_executors() -> list[str]:
    return sorted(_PREVIEW)


def preview_for(name: str, user_id: str) -> dict[str, Any]:
    fn = _PREVIEW.get(name)
    if fn is None:
        return _model_only(
            name,
            [f"Pas d'exécuteur pour {name}. Effet modèle seulement."],
            why="exécuteur absent",
        )
    plan = fn(user_id)
    plan["user_id"] = user_id
    return plan


def _judge(add: list[dict], observed: dict[str, Any], before: dict[str, Any]) -> list[dict]:
    checks = []
    for atom in add:
        if str(atom.get("domain") or "") != "digital" or str(atom.get("pred")) != "slot":
            continue
        args = atom.get("args") or []
        if not args:
            continue
        slot = str(args[0])
        op = str(atom.get("cmp") or "eq")
        if op == "eq" and slot in _REDUCTION_SLOTS:
            op = "le"
        raw = observed.get(slot)
        ok = raw is not None and holds_number(raw, op, atom.get("value"), atom.get("high"))
        improved = False
        if not ok and slot in _REDUCTION_SLOTS and raw is not None and before.get(slot) is not None:
            try:
                improved = float(raw) < float(before[slot])
            except (TypeError, ValueError):
                improved = False
        checks.append(
            {
                "slot": slot,
                "expected": atom.get("value"),
                "observed": None if raw is None else str(raw),
                "cmp": op,
                "ok": bool(ok),
                "improved": improved,
            }
        )
    return checks


def _status_of(checks: list[dict], *, model_only: bool) -> str:
    if model_only:
        return "model_only"
    if not checks:
        return "failed"
    if all(c["ok"] for c in checks):
        return "success"
    if any(c["ok"] or c.get("improved") for c in checks):
        return "partial"
    return "failed"


def execute_and_verify(entry: dict[str, Any]) -> dict[str, Any]:
    """Appelé seulement après Approuver."""
    plan = dict(entry.get("execution") or {})
    name = str(plan.get("executor") or entry.get("name") or "")
    plan["user_id"] = entry.get("user_id")
    if plan.get("model_only") or not plan.get("real"):
        return {
            "status": "model_only",
            "real": False,
            "checks": _judge(entry.get("add") or [], {}, plan.get("before") or {}),
            "notes": list(plan.get("steps") or []),
            "applied_observed": [],
            "run": None,
        }
    runner = _RUN.get(name)
    if runner is None:
        return {
            "status": "model_only",
            "real": False,
            "checks": [],
            "notes": ["exécuteur réel absent"],
            "applied_observed": [],
            "run": None,
        }
    try:
        run = runner(plan)
    except Exception as exc:
        run = {"ok": False, "error": str(exc), "killed": False}
    observed = {}
    observer = _OBSERVE.get(name)
    if observer is not None:
        try:
            observed = observer(plan) or {}
        except Exception:
            observed = {}
    checks = _judge(entry.get("add") or [], observed, plan.get("before") or {})
    status = _status_of(checks, model_only=False)
    if run.get("killed"):
        status = "failed"
    applied = [
        {"slot": key, "value": None if val is None else str(val)}
        for key, val in observed.items()
    ]
    notes = list(plan.get("steps") or [])
    if run.get("error"):
        notes.append(str(run["error"]))
    if run.get("renice"):
        done = run["renice"]
        notes.append(
            f"nice {done.get('old_nice')} → {done.get('new_nice')} "
            f"sur {done.get('name')} pid {done.get('pid')}"
        )
    return {
        "status": status,
        "real": True,
        "checks": checks,
        "notes": notes,
        "applied_observed": applied,
        "run": {k: v for k, v in run.items() if k != "status"},
    }
