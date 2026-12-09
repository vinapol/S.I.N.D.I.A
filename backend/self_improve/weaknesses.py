"""S3 — registre des faiblesses + détection depuis stats / traces."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

import logging

from self_improve.config import UserIdRequired, is_enabled, require_user_id

_LOG = logging.getLogger("sindia.self_improve.weaknesses")

STATUTS = ("ouverte", "etudiee", "proposee", "corrigee", "verifiee", "rejetee")
# Transitions humaines autorisées via POST /self/weaknesses/{id}/statut
HUMAN_STATUTS = frozenset({"etudiee", "rejetee"})

_LOCK = threading.Lock()
_memory: dict[str, dict[str, Any]] = {}
_backend = "auto"
_schema_ready = False
_MEMORY_MAX = 2000
_MAX_SYMPTOM_CHARS = 240
_MAX_HYPOTHESIS_CHARS = 240


def _sanitize_free_text(text: str | None, *, limit: int = _MAX_SYMPTOM_CHARS) -> str:
    """F30 — tronque, retire contrôles, marque non fiable pour affichage chat."""
    raw = str(text or "")
    cleaned = "".join(ch for ch in raw if ch.isprintable() or ch in " \t")
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "…"
    return cleaned


def _display_untrusted(text: str) -> str:
    """Présente un symptôme comme donnée non fiable (F30)."""
    safe = _sanitize_free_text(text, limit=120)
    if not safe:
        return "(vide)"
    # Échapper caractères qui pourraient être lus comme consignes.
    safe = safe.replace("<", "‹").replace(">", "›")
    return f"[non_fiable] {safe}"
_ENSURE_SQL = """
CREATE TABLE IF NOT EXISTS faiblesses (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    module TEXT NOT NULL,
    symptom TEXT NOT NULL,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    frequency DOUBLE PRECISION NOT NULL DEFAULT 1,
    impact DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    hypothesis TEXT,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.4,
    statut TEXT NOT NULL DEFAULT 'ouverte'
        CHECK (statut IN ('ouverte', 'etudiee', 'proposee', 'corrigee', 'verifiee', 'rejetee')),
    pr_number INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS faiblesses_user_statut_idx
    ON faiblesses (user_id, statut);
CREATE INDEX IF NOT EXISTS faiblesses_user_module_idx
    ON faiblesses (user_id, module);
"""


def set_backend(mode: str) -> None:
    global _backend
    if mode not in ("auto", "memory"):
        raise ValueError(mode)
    _backend = mode


def backend() -> str:
    return _backend


def clear_memory() -> None:
    with _LOCK:
        _memory.clear()


def _use_memory() -> bool:
    if _backend == "memory":
        return True
    try:
        from world.monde_hitl import queue_backend

        return queue_backend() == "memory"
    except Exception:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pg():
    from db import get_connection

    return get_connection()


def _ensure(conn) -> None:
    global _schema_ready
    if _schema_ready:
        return
    conn.execute(_ENSURE_SQL)
    # Élargir le CHECK statut pour les bases déjà créées (rejetee).
    try:
        conn.execute(
            """
            ALTER TABLE faiblesses DROP CONSTRAINT IF EXISTS faiblesses_statut_check
            """
        )
        conn.execute(
            """
            ALTER TABLE faiblesses ADD CONSTRAINT faiblesses_statut_check
            CHECK (statut IN (
                'ouverte', 'etudiee', 'proposee', 'corrigee', 'verifiee', 'rejetee'
            ))
            """
        )
    except Exception:
        pass
    conn.commit()
    _schema_ready = True


def set_statut(user_id: str, faiblesse_id: str, statut: str) -> dict[str, Any]:
    """Transition humaine (étudiée / rejetée)."""
    st = (statut or "").strip().lower()
    # Accepte formes accentuées du brief
    aliases = {
        "étudiée": "etudiee",
        "etudiee": "etudiee",
        "rejetée": "rejetee",
        "rejetee": "rejetee",
    }
    st = aliases.get(st, st)
    if st not in HUMAN_STATUTS:
        return {
            "ok": False,
            "error": "statut_humain_invalide",
            "allowed": sorted(HUMAN_STATUTS),
        }
    return update_faiblesse(user_id, faiblesse_id, statut=st)


def _row_public(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if isinstance(out.get("id"), uuid.UUID):
        out["id"] = str(out["id"])
    evid = out.get("evidence")
    if isinstance(evid, str):
        try:
            out["evidence"] = json.loads(evid)
        except Exception:
            out["evidence"] = []
    return out


def create_faiblesse(
    user_id: str,
    *,
    module: str,
    symptom: str,
    evidence: list | dict | None = None,
    frequency: float = 1.0,
    impact: float = 0.5,
    hypothesis: str | None = None,
    confidence: float = 0.4,
    statut: str = "ouverte",
    pr_number: int | None = None,
) -> dict[str, Any]:
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    if statut not in STATUTS:
        return {"ok": False, "error": f"statut invalide: {statut}"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}
    now = _now()
    fid = str(uuid.uuid4())
    evid = evidence if evidence is not None else []
    clean_symptom = _sanitize_free_text(symptom, limit=_MAX_SYMPTOM_CHARS)
    clean_hyp = (
        _sanitize_free_text(hypothesis, limit=_MAX_HYPOTHESIS_CHARS)
        if hypothesis is not None
        else None
    )
    row = {
        "id": fid,
        "user_id": uid,
        "module": str(module or "unknown")[:64],
        "symptom": clean_symptom,
        "evidence": evid,
        "frequency": float(frequency),
        "impact": float(impact),
        "hypothesis": clean_hyp,
        "confidence": max(0.0, min(1.0, float(confidence))),
        "statut": statut,
        "pr_number": pr_number,
        "created_at": now,
        "updated_at": now,
    }

    if _use_memory():
        with _LOCK:
            _memory[fid] = dict(row)
            while len(_memory) > _MEMORY_MAX:
                _memory.pop(next(iter(_memory)))
        return {"ok": True, "faiblesse": _row_public(row), "store": "memory"}

    try:
        conn = _pg()
    except Exception as exc:
        _LOG.warning("postgres unavailable: %s", type(exc).__name__)
        with _LOCK:
            _memory[fid] = dict(row)
            while len(_memory) > _MEMORY_MAX:
                _memory.pop(next(iter(_memory)))
        return {"ok": True, "faiblesse": _row_public(row), "store": "memory", "error": "store_fallback_memory"}

    try:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO faiblesses (
                id, user_id, module, symptom, evidence, frequency, impact,
                hypothesis, confidence, statut, pr_number, created_at, updated_at
            ) VALUES (
                %s::uuid, %s, %s, %s, %s::jsonb, %s, %s,
                %s, %s, %s, %s, %s, %s
            )
            """,
            (
                fid, uid, row["module"], row["symptom"],
                json.dumps(evid, ensure_ascii=False),
                row["frequency"], row["impact"], clean_hyp,
                row["confidence"], statut, pr_number, now, now,
            ),
        )
        conn.commit()
        return {"ok": True, "faiblesse": _row_public(row), "store": "postgres"}
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        # F29 — type d'erreur seulement dans les logs.
        _LOG.warning("insert faiblesse failed: %s", type(exc).__name__)
        with _LOCK:
            _memory[fid] = dict(row)
            while len(_memory) > _MEMORY_MAX:
                _memory.pop(next(iter(_memory)))
        return {
            "ok": True,
            "faiblesse": _row_public(row),
            "store": "memory",
            "error": "store_fallback_memory",
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


def update_faiblesse(
    user_id: str,
    faiblesse_id: str,
    **fields: Any,
) -> dict[str, Any]:
    if not is_enabled():
        return {"ok": False, "error": "self_improve_disabled"}
    allowed = {
        "module", "symptom", "evidence", "frequency", "impact",
        "hypothesis", "confidence", "statut", "pr_number",
    }
    patch = {k: v for k, v in fields.items() if k in allowed}
    if "statut" in patch and patch["statut"] not in STATUTS:
        return {"ok": False, "error": f"statut invalide: {patch['statut']}"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "error": "user_id_required"}
    fid = str(faiblesse_id)

    with _LOCK:
        if fid in _memory and _memory[fid].get("user_id") == uid:
            row = dict(_memory[fid])
            row.update(patch)
            row["updated_at"] = _now()
            _memory[fid] = row
            if _use_memory():
                return {"ok": True, "faiblesse": _row_public(row), "store": "memory"}

    if _use_memory():
        return {"ok": False, "error": "not_found"}

    try:
        conn = _pg()
    except Exception:
        return {"ok": False, "error": "db_unavailable"}

    try:
        _ensure(conn)
        existing = conn.execute(
            "SELECT * FROM faiblesses WHERE id = %s::uuid AND user_id = %s",
            (fid, uid),
        ).fetchone()
        if not existing:
            return {"ok": False, "error": "not_found"}
        row = dict(existing)
        row.update(patch)
        row["updated_at"] = _now()
        conn.execute(
            """
            UPDATE faiblesses SET
                module = %s, symptom = %s, evidence = %s::jsonb,
                frequency = %s, impact = %s, hypothesis = %s,
                confidence = %s, statut = %s, pr_number = %s,
                updated_at = %s
            WHERE id = %s::uuid AND user_id = %s
            """,
            (
                row["module"], row["symptom"],
                json.dumps(row.get("evidence") or [], ensure_ascii=False)
                if not isinstance(row.get("evidence"), str)
                else row["evidence"],
                float(row["frequency"]), float(row["impact"]),
                row.get("hypothesis"), float(row["confidence"]),
                row["statut"], row.get("pr_number"), row["updated_at"],
                fid, uid,
            ),
        )
        conn.commit()
        return {"ok": True, "faiblesse": _row_public(row), "store": "postgres"}
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        _LOG.warning("update faiblesse failed: %s", type(exc).__name__)
        return {"ok": False, "error": "update_failed"}
    finally:
        conn.close()


def _known_static_limits(user_id: str | None = None) -> tuple[str, ...]:
    from core.lexicons import get_lexicon

    return get_lexicon("known_limits", user_id).group_list("static")


def __getattr__(name: str):
    if name == "KNOWN_STATIC_LIMITS":
        return _known_static_limits(None)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_CHAT_ACTIVE_STATUTS = frozenset({"ouverte", "etudiee", "proposee"})


def format_weaknesses_chat_reply(user_id: str, *, limit: int = 8) -> str:
    """Gabarit chat pour SELF_WEAKNESSES — jamais « aucune faiblesse »."""
    enabled = is_enabled()
    items: list[dict[str, Any]] = []
    if enabled:
        listed = list_faiblesses(user_id, limit=max(1, min(100, int(limit) * 3)))
        raw = listed.get("items") or []
        items = [it for it in raw if it.get("statut") in _CHAT_ACTIVE_STATUTS][
            : max(1, min(20, int(limit)))
        ]

    lines: list[str] = []
    if items:
        lines.append(f"Voici {len(items)} faiblesse(s) actives du registre :")
        for it in items:
            mod = _sanitize_free_text(str(it.get("module") or "?"), limit=40)
            sym = _display_untrusted(str(it.get("symptom") or "?"))
            freq = it.get("frequency")
            freq_s = f", freq={freq}" if freq is not None else ""
            lines.append(f"• [{mod}] {sym}{freq_s}")
        lines.append("Détails et preuves : écran Auto-amélioration.")
        return "\n".join(lines)

    # Registre vide ou auto-amélioration désactivée — pas de déni.
    lines.append(
        "Mon registre de faiblesses est vide "
        "(auto-amélioration désactivée ou aucun cycle lancé). "
        "Ça ne veut pas dire que je n'en ai pas."
    )
    lines.append("Limites connues (hors registre) :")
    for lim in _known_static_limits(user_id):
        lines.append(f"• {lim}")
    lines.append("Pour le détail et les preuves : ouvre l'écran Auto-amélioration.")
    return "\n".join(lines)


def list_faiblesses(
    user_id: str,
    *,
    statut: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "items": [], "error": "user_id_required"}
    lim = max(1, min(500, int(limit)))

    # Préférer Postgres quand dispo — ne pas ignorer la DB si mémoire non vide
    if _backend == "memory" or _use_memory():
        with _LOCK:
            rows = [r for r in _memory.values() if r.get("user_id") == uid]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        rows = sorted(rows, key=lambda r: r.get("updated_at") or _now(), reverse=True)
        return {"ok": True, "items": [_row_public(r) for r in rows[:lim]], "store": "memory"}

    try:
        conn = _pg()
    except Exception as exc:
        _LOG.warning("list_faiblesses db unavailable: %s", type(exc).__name__)
        with _LOCK:
            rows = [r for r in _memory.values() if r.get("user_id") == uid]
        if statut:
            rows = [r for r in rows if r.get("statut") == statut]
        return {
            "ok": True,
            "items": [_row_public(r) for r in rows[:lim]],
            "store": "memory",
            "error": "store_fallback_memory",
        }

    try:
        _ensure(conn)
        if statut:
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, module, symptom, evidence,
                       frequency, impact, hypothesis, confidence, statut,
                       pr_number, created_at, updated_at
                FROM faiblesses
                WHERE user_id = %s AND statut = %s
                ORDER BY updated_at DESC LIMIT %s
                """,
                (uid, statut, lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id::text AS id, user_id, module, symptom, evidence,
                       frequency, impact, hypothesis, confidence, statut,
                       pr_number, created_at, updated_at
                FROM faiblesses
                WHERE user_id = %s
                ORDER BY updated_at DESC LIMIT %s
                """,
                (uid, lim),
            ).fetchall()
        return {"ok": True, "items": [_row_public(dict(r)) for r in (rows or [])], "store": "postgres"}
    except Exception as exc:
        _LOG.warning("list_faiblesses query failed: %s", type(exc).__name__)
        return {"ok": True, "items": [], "store": "none", "error": "db_query_failed"}
    finally:
        conn.close()


def count_by_statut(user_id: str) -> dict[str, int]:
    listed = list_faiblesses(user_id, limit=500)
    counts = {s: 0 for s in STATUTS}
    for item in listed.get("items") or []:
        st = item.get("statut")
        if st in counts:
            counts[st] += 1
    return counts


def _known_actions(user_id: str) -> list[str]:
    """Actions présentes dans le store mémoire d'action_stats."""
    try:
        import world.action_stats as st

        actions: set[str] = set()
        with st._LOCK:  # noqa: SLF001 — lecture contrôlée pour détection
            for uid, action, effect_key in st._memory:
                if uid == user_id and effect_key == "":
                    actions.add(action)
        return sorted(actions)
    except Exception:
        return []


def detect_from_action_stats(
    user_id: str,
    *,
    min_n: float = 2.0,
    contradicted_ratio: float = 0.35,
    partial_ratio: float = 0.5,
    persist: bool = True,
) -> dict[str, Any]:
    """Détecte faiblesses depuis ``k_contradicted`` / ``k_partial`` récurrents."""
    if not is_enabled():
        return {"ok": True, "detected": [], "why": "self_improve_disabled"}

    import world.action_stats as st

    detected: list[dict[str, Any]] = []
    for action in _known_actions(user_id):
        stats = st.action_stats(user_id, action)
        top = stats.get("action_stats") or {}
        n = float(top.get("n_model") or 0.0)
        if n < min_n:
            continue
        k_c = float(top.get("k_contradicted") or 0.0)
        k_p = float(top.get("k_partial") or 0.0)
        ratio_c = k_c / n if n else 0.0
        ratio_p = k_p / n if n else 0.0
        symptom = None
        impact = 0.5
        if ratio_c >= contradicted_ratio:
            symptom = f"prédictions contredites récurrentes sur « {action} »"
            impact = min(1.0, 0.4 + ratio_c)
        elif ratio_p >= partial_ratio:
            symptom = f"conformité partielle récurrente sur « {action} »"
            impact = min(0.85, 0.3 + ratio_p)
        if not symptom:
            continue
        evid = [{
            "kind": "action_stats",
            "action": action,
            "n_model": n,
            "k_contradicted": k_c,
            "k_partial": k_p,
            "ratio_contradicted": round(ratio_c, 3),
            "ratio_partial": round(ratio_p, 3),
        }]
        item = {
            "module": f"executors:{action}",
            "symptom": symptom,
            "evidence": evid,
            "frequency": n,
            "impact": round(impact, 3),
            "hypothesis": f"modèle ou exécuteur faible pour l'action {action}",
            "confidence": 0.55,
        }
        detected.append(item)
        if persist:
            create_faiblesse(user_id, **item)

    return {"ok": True, "detected": detected, "n": len(detected)}


def detect_from_traces(
    user_id: str,
    *,
    min_cluster: int = 3,
    persist: bool = True,
) -> dict[str, Any]:
    """Grappes d'échecs : même module + même outcome_class."""
    if not is_enabled():
        return {"ok": True, "detected": [], "why": "self_improve_disabled"}

    from self_improve.telemetry import list_traces

    traces = list_traces(user_id, limit=400)
    clusters: dict[tuple[str, str], list[dict]] = {}
    for tr in traces:
        klass = str(tr.get("outcome_class") or "")
        if klass not in {"contradicted", "partial", "run_failed", "exception"}:
            continue
        mod = str(tr.get("module") or "unknown")
        clusters.setdefault((mod, klass), []).append(tr)

    detected: list[dict[str, Any]] = []
    for (mod, klass), group in sorted(clusters.items()):
        if len(group) < min_cluster:
            continue
        item = {
            "module": mod,
            "symptom": f"grappe {klass} ×{len(group)} sur module {mod}",
            "evidence": [{
                "kind": "trace_cluster",
                "module": mod,
                "outcome_class": klass,
                "n": len(group),
                "trace_ids": [g.get("id") for g in group[:10]],
            }],
            "frequency": float(len(group)),
            "impact": min(1.0, 0.3 + 0.1 * len(group)),
            "hypothesis": f"défaillance récurrente ({klass}) dans {mod}",
            "confidence": 0.5,
        }
        detected.append(item)
        if persist:
            create_faiblesse(user_id, **item)
    return {"ok": True, "detected": detected, "n": len(detected)}


def detect_all(user_id: str, *, persist: bool = True) -> dict[str, Any]:
    if not is_enabled():
        return {"ok": True, "detected": [], "why": "self_improve_disabled"}
    a = detect_from_action_stats(user_id, persist=persist)
    b = detect_from_traces(user_id, persist=persist)
    all_d = list(a.get("detected") or []) + list(b.get("detected") or [])
    return {"ok": True, "detected": all_d, "n": len(all_d)}
