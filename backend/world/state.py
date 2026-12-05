"""Phase 14 — état unifié monde / machine / code (lecture seule).

Fusionne graphe, faits, mesures et snippets en une vue structurée.
Aucun WRITE. Sert aussi à annoter le recall par provenance.
"""

from __future__ import annotations

import os
from typing import Any

from db import get_connection
from core.identity import DEFAULT_USER_ID

SYSTEM_USER = os.getenv("PERCEPTION_SYSTEM_USER_ID", "sindia-system")
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)


def provenance_of(source: str | None, tags: list | None = None) -> str:
    """Classe une source en provenance lisible."""
    tagset = {str(t).casefold() for t in (tags or [])}
    if "moise.pro" in tagset or "brand:moise.pro" in tagset:
        return "moise.pro"
    s = (source or "").strip().casefold()
    if not s:
        return "user"
    if "moise.pro" in s or "site-offre" in s:
        return "moise.pro"
    if s.startswith("code:") or s.startswith("exploration"):
        return "code"
    if s.startswith("capteur:") or s == SYSTEM_USER.casefold():
        return "machine"
    if s.startswith("web:") or s.startswith("plan_next:"):
        return "web"
    if s in {"web", "external", "untrusted"}:
        return "web"
    if s.startswith("doc:"):
        return "doc"
    # Triage / envois / boucle mail → pas des souvenirs perso (« Moi »)
    if s.startswith("mail:") or s.startswith("loop:mail"):
        return "mail"
    if s.startswith("loop:"):
        return "machine"
    if s.startswith("learn:") or s.startswith("inference:"):
        return "causal"
    if s in {"graphe", "graph", "sql"}:
        return "graphe" if s != "sql" else "memoire"
    if s.startswith("consolidation:"):
        return "consolidation"
    return "user"


def annotate_provenances(rows: list[dict]) -> list[dict]:
    """Ajoute `provenance` à chaque ligne (in-place + return)."""
    for r in rows:
        r["provenance"] = provenance_of(
            str(r.get("source") or ""),
            list(r.get("tags") or []),
        )
    return rows


def group_by_provenance(rows: list[dict]) -> dict[str, list[dict]]:
    annotate_provenances(rows)
    out: dict[str, list[dict]] = {}
    for r in rows:
        key = str(r.get("provenance") or "user")
        out.setdefault(key, []).append(r)
    return out


def _latest_mesures(user_id: str, limit: int = 64) -> list[dict]:
    """Dernière valeur par métrique pour un user (plafond large : ~30 métriques)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT ON (metrique)
                metrique, valeur, unite, anomalie, mesure_at, capteur
            FROM mesures
            WHERE user_id = %s
            ORDER BY metrique, mesure_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()
        out = []
        for r in rows or []:
            r = dict(r)
            # Alias historique : projecteurs DigitalState lisent `source`
            if "source" not in r:
                r["source"] = r.get("capteur")
            if r.get("mesure_at") is not None and hasattr(r["mesure_at"], "isoformat"):
                r["mesure_at"] = r["mesure_at"].isoformat()
            out.append(r)
        return out
    except Exception:
        return []
    finally:
        conn.close()


def _merge_latest_mesures(*batches: list[dict]) -> list[dict]:
    """Fusionne plusieurs lots (user + system) : 1 ligne / métrique, la plus récente."""
    best: dict[str, dict] = {}
    for batch in batches:
        for row in batch or []:
            key = str(row.get("metrique") or "")
            if not key:
                continue
            prev = best.get(key)
            if prev is None:
                best[key] = row
                continue
            a = str(row.get("mesure_at") or "")
            b = str(prev.get("mesure_at") or "")
            if a >= b:
                best[key] = row
    return list(best.values())


def _facts_sample(user_id: str, limit: int = 8) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id::text AS id, content, source, confiance, created_at
            FROM facts
            WHERE user_id = %s
              AND valid_from <= CURRENT_TIMESTAMP
              AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()
        out = []
        for r in rows or []:
            r = dict(r)
            r["provenance"] = provenance_of(r.get("source"))
            if r.get("created_at") is not None and hasattr(r["created_at"], "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
            out.append(r)
        return out
    except Exception:
        return []
    finally:
        conn.close()


def _graph_counts(user_id: str) -> dict[str, Any]:
    counts: dict[str, Any] = {
        "backend": os.getenv("RELATIONS_BACKEND", "neo4j"),
        "subsets": 0,
        "instances": 0,
        "pairs": 0,
    }
    # Compteurs PG (si tables encore présentes) — best-effort
    conn = get_connection()
    try:
        for table, key in (
            ("relation_subsets", "subsets"),
            ("relation_instances", "instances"),
            ("relation_pairs", "pairs"),
        ):
            try:
                row = conn.execute(
                    f"SELECT COUNT(*) AS n FROM {table} WHERE user_id = %s",
                    (user_id,),
                ).fetchone()
                counts[key] = int(
                    row["n"] if isinstance(row, dict) else (row[0] if row else 0)
                )
            except Exception:
                continue
    finally:
        conn.close()
    return counts


def _snippets_sample(user_id: str, limit: int = 5) -> list[dict]:
    try:
        from exploration.snippet_store import list_snippets

        res = list_snippets(user_id=user_id, verdict="passed", limit=limit)
        if not res.get("ok"):
            return []
        out = []
        for s in res.get("snippets") or res.get("data") or []:
            out.append(
                {
                    "id": s.get("id"),
                    "sujet": s.get("sujet") or s.get("challenge_id"),
                    "verdict": s.get("verdict"),
                    "source": s.get("source") or "exploration:level2",
                    "provenance": "code",
                }
            )
        return out
    except Exception:
        return []


def _exploration_brief() -> dict[str, Any]:
    try:
        from exploration import engine

        st = engine.status()
        return {
            "active": bool(st.get("active")),
            "sujets": st.get("sujets") or [],
            "files_remaining": st.get("total_remaining"),
            "facts_total": st.get("facts_total"),
            "web": st.get("web") or {},
        }
    except Exception:
        return {}


def _causal_brief(user_id: str) -> dict[str, Any]:
    try:
        from causality.engine import list_regles

        res = list_regles(user_id)
        regles = [r for r in (res.get("data") or []) if r.get("active")]
        return {
            "active_rules": len(regles),
            "sample": [
                {
                    "id": r.get("id"),
                    "metrique": r.get("metrique"),
                    "action_kind": r.get("action_kind"),
                    "confiance": r.get("confiance"),
                }
                for r in regles[:5]
            ],
        }
    except Exception:
        return {"active_rules": 0, "sample": []}


def build_legacy_world_state(user_id: str | None = None) -> dict[str, Any]:
    """Snapshot Phase 14 (facettes) — lecture seule, sans DigitalState."""
    uid = user_id or DEFAULT_USER
    # Les jobs perception écrivent les mesures sous le user_id du job (moise),
    # tandis que les faits d'anomalie restent cloisonnés sous SYSTEM_USER.
    # On fusionne les deux pour remplir machine/time/agenda/network.
    machine_mesures = _merge_latest_mesures(
        _latest_mesures(uid),
        _latest_mesures(SYSTEM_USER),
    )
    facts = _facts_sample(uid)
    by_prov = group_by_provenance(list(facts))
    mail_brief: dict[str, Any] = {}
    try:
        from session.mail_triage import brief as mail_triage_brief

        mail_brief = mail_triage_brief(uid)
    except Exception:
        mail_brief = {}

    return {
        "ok": True,
        "user_id": uid,
        "machine": {
            "user_id": SYSTEM_USER,
            "mesures": machine_mesures,
            "anomalies": [m for m in machine_mesures if m.get("anomalie")],
            "causal": _causal_brief(uid),
        },
        "memoire": {
            "faits_recents": facts,
            "par_provenance": {k: len(v) for k, v in by_prov.items()},
        },
        "code": {
            "snippets_passed": _snippets_sample(uid),
            "exploration": _exploration_brief(),
        },
        "mail": mail_brief,
        "graphe": _graph_counts(uid),
    }


def get_world_state(user_id: str | None = None) -> dict[str, Any]:
    """État monde unifié : legacy (facettes) + DigitalState v1 si flag ON.

    Shape stable pour le chat / recall :
    - clés top-level Phase 14 (`machine`, `memoire`, `code`, `mail`, `graphe`)
    - `legacy` : même payload facettes (contrat explicite)
    - `state` : s_t versionné (`schema_version` + slots) ou null si flag OFF

    Aucun WRITE snapshot. Feature flag : DIGITAL_STATE_V1 (défaut ON).
    """
    from world.digital_state import build_digital_state, digital_state_enabled

    legacy = build_legacy_world_state(user_id)
    out = dict(legacy)
    out["legacy"] = {
        "machine": legacy.get("machine"),
        "memoire": legacy.get("memoire"),
        "code": legacy.get("code"),
        "mail": legacy.get("mail"),
        "graphe": legacy.get("graphe"),
    }
    if digital_state_enabled():
        out["state"] = build_digital_state(
            legacy.get("user_id"),
            legacy=legacy,
        )
        out["digital_state_v1"] = True
    else:
        out["state"] = None
        out["digital_state_v1"] = False
    return out


def context_lines_for_recall(user_id: str, query: str | None) -> list[dict]:
    """Lignes contextuelles machine/code à injecter dans un recall / chitchat."""
    q = (query or "").casefold()
    lines: list[dict] = []
    want_machine = any(
        t in q
        for t in (
            "cpu",
            "ram",
            "disque",
            "machine",
            "serveur",
            "anomalie",
            "charge",
            "mémoire",
            "memoire",
        )
    )
    want_code = any(
        t in q
        for t in (
            "code",
            "fonction",
            "snippet",
            "python",
            "typescript",
            "challenge",
            "algorithme",
            "errance",
        )
    )
    if not (want_machine or want_code):
        # Toujours un soupçon des deux si query vide (état général)
        if not q.strip():
            want_machine = want_code = True
        else:
            return lines

    st = get_world_state(user_id)
    if want_machine:
        for m in (st.get("machine") or {}).get("mesures") or []:
            flag = " ⚠" if m.get("anomalie") else ""
            lines.append(
                {
                    "content": (
                        f"[machine] {m.get('metrique')} = {m.get('valeur')}"
                        f" {m.get('unite') or ''}{flag}"
                    ).strip(),
                    "source": f"capteur:{m.get('metrique')}",
                    "provenance": "machine",
                    "score": 0.4,
                }
            )
        for r in ((st.get("machine") or {}).get("causal") or {}).get("sample") or []:
            lines.append(
                {
                    "content": (
                        f"[causal] règle active sur {r.get('metrique')} "
                        f"({r.get('action_kind')}, conf {r.get('confiance')})"
                    ),
                    "source": "inference:regle",
                    "provenance": "causal",
                    "score": 0.35,
                }
            )
    if want_code:
        for s in (st.get("code") or {}).get("snippets_passed") or []:
            lines.append(
                {
                    "content": f"[code] snippet passé : {s.get('sujet')}",
                    "source": s.get("source") or "exploration:level2",
                    "provenance": "code",
                    "score": 0.45,
                }
            )
        expl = (st.get("code") or {}).get("exploration") or {}
        if expl:
            sujets = ", ".join(expl.get("sujets") or []) or "—"
            lines.append(
                {
                    "content": (
                        f"[code] errance sujets={sujets} ; "
                        f"restant fichiers={expl.get('files_remaining')}"
                    ),
                    "source": "exploration:status",
                    "provenance": "code",
                    "score": 0.3,
                }
            )
    return lines
