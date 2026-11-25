"""Boucle d'apprentissage multi-domaines.

tâche exécutée → résultat → synthèse (descriptif) → mémoire → prior → prochaine tâche

Domaines : mail | code | plan | prospection | organisation
Jamais de corps brut (mail, fichier entier) dans les faits — seulement une synthèse.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from db import get_connection

_BACKEND = Path(__file__).resolve().parent.parent
_STATE_FILE = _BACKEND / "data" / "loop_learn_state.json"

DOMAINS = frozenset(
    {"mail", "code", "plan", "prospection", "organisation", "world"}
)

_SOURCE = {
    "mail": "loop:mail",
    "code": "loop:code",
    "plan": "loop:plan",
    "prospection": "loop:prospection",
    "organisation": "loop:organisation",
    "world": "loop:world",
}


def _load_state() -> dict[str, Any]:
    if not _STATE_FILE.exists():
        return {"by_user": {}}
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"by_user": {}}
    except Exception:
        return {"by_user": {}}


def _save_state(state: dict[str, Any]) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def synthesize(domain: str, outcome: dict[str, Any]) -> str:
    """Produit un descriptif court à partir du résultat d'exécution."""
    domain = (domain or "world").casefold()
    ok = bool(outcome.get("ok", True))
    at = time.strftime("%Y-%m-%d %H:%M")
    status = "réussi" if ok else "échoué"

    if domain == "mail":
        kind = outcome.get("kind") or "action"
        if kind == "triage":
            n_p = int(outcome.get("archived") or 0)
            n_u = int(outcome.get("labeled_utile") or 0)
            detail = outcome.get("summary") or (
                f"{n_p} pub(s) archivée(s), {n_u} utile(s) marqué(s)"
            )
            return f"[{at}] Triage mail {status} — {detail}."
        if kind == "sent":
            theme = outcome.get("theme") or "suivi"
            domain_to = outcome.get("to_domain") or "contact"
            return (
                f"[{at}] Mail envoyé ({status}) vers {domain_to} — "
                f"thème : {theme}."
            )
        return f"[{at}] Action mail {status}."

    if domain == "code":
        path = outcome.get("path") or outcome.get("rel_path") or "fichier"
        # jamais coller le contenu
        name = Path(str(path)).name
        action = outcome.get("action") or "écriture"
        note = outcome.get("note") or ""
        bits = [f"[{at}] Code {status} — {action} `{name}`"]
        if outcome.get("tests_ok") is True:
            bits.append("tests OK")
        elif outcome.get("tests_ok") is False:
            bits.append("tests en échec")
        if note:
            bits.append(str(note)[:120])
        return " — ".join(bits) + "."

    if domain in {"plan", "organisation", "prospection"}:
        goal = re.sub(r"\s+", " ", str(outcome.get("goal") or "")).strip()[:80]
        scenario = outcome.get("scenario") or domain
        n_steps = outcome.get("steps_done") or outcome.get("steps") or 0
        return (
            f"[{at}] Plan « {scenario} » {status}"
            + (f" — objectif : {goal}" if goal else "")
            + (f" ({n_steps} pas)" if n_steps else "")
            + "."
        )

    return f"[{at}] Tâche {domain} {status}."


def record_outcome(
    user_id: str,
    domain: str,
    outcome: dict[str, Any],
    *,
    project_id: str | None = None,
    summary: str | None = None,
    source: str | None = None,
    extra_tags: list[str] | None = None,
) -> dict[str, Any]:
    """Synthétise + mémorise + met à jour le last_result du domaine."""
    domain = (domain or "world").casefold()
    if domain not in DOMAINS:
        domain = "world"
    text = (summary or "").strip() or synthesize(domain, outcome)
    # garde-fou : pas de blocs code / corps mail longs
    if "```" in text:
        text = re.sub(r"```.*?```", "…", text, flags=re.S)
    if len(text) > 500:
        text = text[:500].rstrip() + "…"

    tags = ["loop", domain, "world-loop"]
    if project_id:
        tags.append(f"project:{project_id}")
    if outcome.get("ok") is False:
        tags.append("échec")
    else:
        tags.append("succès")
    for t in extra_tags or []:
        if t and t not in tags:
            tags.append(str(t))

    mem_ok = False
    try:
        from memory.create_memory import create_memory

        res = create_memory(
            content=text,
            tags=tags,
            user_id=user_id,
            source=source or _SOURCE.get(domain, "loop:world"),
            confiance=0.88 if outcome.get("ok", True) else 0.7,
        )
        mem_ok = bool(res.get("ok"))
    except Exception as exc:
        return {"ok": False, "error": str(exc), "summary": text}

    try:
        state = _load_state()
        by = state.setdefault("by_user", {})
        u = by.setdefault(user_id, {})
        u[domain] = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "summary": text,
            "ok": bool(outcome.get("ok", True)),
            "project_id": project_id,
            "meta": {
                k: outcome[k]
                for k in (
                    "path",
                    "archived",
                    "labeled_utile",
                    "theme",
                    "scenario",
                    "goal",
                    "tests_ok",
                )
                if k in outcome
            },
        }
        _save_state(state)
    except Exception:
        pass

    return {"ok": mem_ok, "summary": text, "domain": domain}


def load_prior(
    user_id: str,
    domain: str,
    *,
    limit: int = 20,
) -> dict[str, Any]:
    """Charge les synthèses récentes pour améliorer la prochaine tâche."""
    domain = (domain or "world").casefold()
    source = _SOURCE.get(domain, "loop:world")
    facts: list[str] = []
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT content, tags, source, created_at
            FROM facts
            WHERE user_id = %s
              AND (
                source = %s
                OR source LIKE 'loop:%%'
                OR tags && ARRAY['loop', %s]::text[]
              )
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, source, domain, limit),
        ).fetchall()
        for r in rows or []:
            c = str(r.get("content") or "").strip()
            if c:
                facts.append(c)
    except Exception:
        pass
    finally:
        conn.close()

    last = None
    try:
        state = _load_state()
        last = (state.get("by_user") or {}).get(user_id, {}).get(domain)
    except Exception:
        last = None

    return {
        "domain": domain,
        "facts": facts,
        "last": last,
        "count": len(facts),
    }


def prior_hint(prior: dict[str, Any] | None, *, max_items: int = 5) -> str:
    """Bloc texte injectable dans un prompt / contexte chat."""
    if not prior or not prior.get("facts"):
        last = (prior or {}).get("last") or {}
        if last.get("summary"):
            return f"Leçon récente ({prior.get('domain')}) : {last['summary']}"
        return ""
    lines = [f"Leçons récentes ({prior.get('domain')}) :"]
    for f in (prior.get("facts") or [])[:max_items]:
        lines.append(f"- {f}")
    return "\n".join(lines)
