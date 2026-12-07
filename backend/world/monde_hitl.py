"""File HITL des actions imaginées.

``submit_action`` appelle ``imagine``. Si le successeur est possible, la
proposition reste ``pending`` jusqu'à un humain. Accepter rejoue les effets
symboliques par les écritures habituelles (donc le refus de contradiction).
Refuser n'écrit rien.

Persistance : table ``monde_proposals`` (migration 0028). Si Postgres n'est
pas joignable, la file reste en mémoire pour les tests hors-ligne.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from world.monde import Action, Atom, Monde, imagine

_pending: dict[str, dict[str, Any]] = {}
_history: list[dict[str, Any]] = []
_physical: list[dict[str, Any]] = []
# "auto" : Postgres, repli mémoire. "memory" : tests hors-ligne.
_backend = "auto"
_schema_ready = False

_ENSURE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS monde_proposals (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        statut TEXT NOT NULL DEFAULT 'pending'
            CHECK (statut IN ('pending', 'accepted', 'rejected')),
        name TEXT NOT NULL,
        preconditions JSONB NOT NULL DEFAULT '[]'::jsonb,
        add_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
        delete_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
        summary TEXT NOT NULL DEFAULT '',
        symbolic JSONB NOT NULL DEFAULT '{}'::jsonb,
        execution JSONB NOT NULL DEFAULT '{}'::jsonb,
        outcome JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        decided_at TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS monde_proposals_user_statut_idx
        ON monde_proposals (user_id, statut, created_at)
    """,
    """
    ALTER TABLE monde_proposals
        ADD COLUMN IF NOT EXISTS execution JSONB NOT NULL DEFAULT '{}'::jsonb
    """,
    """
    ALTER TABLE monde_proposals
        ADD COLUMN IF NOT EXISTS outcome JSONB
    """,
    """
    ALTER TABLE monde_proposals
        ADD COLUMN IF NOT EXISTS prediction JSONB
    """,
)

# Colonnes de ``monde_proposals``, dans l'ordre des SELECT et de l'INSERT.
# Les colonnes JSONB sont castées à l'écriture.
_COLS = (
    "id",
    "user_id",
    "statut",
    "name",
    "preconditions",
    "add_effects",
    "delete_effects",
    "summary",
    "symbolic",
    "execution",
    "outcome",
    "prediction",
    "created_at",
    "decided_at",
)
_JSON_COLS = frozenset(
    {"preconditions", "add_effects", "delete_effects", "symbolic", "execution", "outcome", "prediction"}
)
# Champs mis à jour quand une proposition déjà en file est réécrite.
_UPDATE_COLS = ("statut", "decided_at", "summary", "execution", "outcome", "prediction")
_SELECT = ", ".join(_COLS)
_INSERT_SQL = (
    f"INSERT INTO monde_proposals ({_SELECT}) VALUES ("
    + ", ".join("%s::jsonb" if c in _JSON_COLS else "%s" for c in _COLS)
    + ") ON CONFLICT (id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _UPDATE_COLS)
)

# Entrée Python ↔ colonne SQL quand les noms diffèrent.
_FIELD_OF = {"add_effects": "add", "delete_effects": "delete"}

_CMP_FR = {
    "eq": "=",
    "ne": "≠",
    "gt": ">",
    "ge": "≥",
    "lt": "<",
    "le": "≤",
    "range": "entre",
}


def set_queue_backend(mode: str) -> None:
    """``memory`` force le repli. ``auto`` tente Postgres."""
    global _backend, _schema_ready
    if mode not in {"auto", "memory"}:
        raise ValueError("backend ∈ {auto, memory}")
    _backend = mode
    _schema_ready = False


def queue_backend() -> str:
    return _backend


def clear_proposals() -> None:
    """Tests : vide la file mémoire (pas la table Postgres)."""
    _pending.clear()
    _history.clear()
    _physical.clear()


def forget_memory() -> None:
    """Simule un redémarrage : seule la table Postgres doit rester."""
    _pending.clear()


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _json_load(value: Any, fallback: Any) -> Any:
    if value is None:
        return fallback
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return fallback
    return value


def _row_to_entry(row: dict) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "user_id": row["user_id"],
        "statut": row["statut"],
        "name": row["name"],
        "preconditions": _json_load(row.get("preconditions"), []),
        "add": _json_load(row.get("add_effects"), []),
        "delete": _json_load(row.get("delete_effects"), []),
        "summary": row.get("summary") or "",
        "symbolic": _json_load(row.get("symbolic"), {}),
        "execution": _json_load(row.get("execution"), {}),
        "outcome": _json_load(row.get("outcome"), None),
        "prediction": _json_load(row.get("prediction"), None),
        "created_at": _iso(row.get("created_at")) or "",
        "decided_at": _iso(row.get("decided_at")),
    }


def _ensure_schema(conn) -> None:
    global _schema_ready
    if _schema_ready:
        return
    for stmt in _ENSURE_SQL:
        conn.execute(stmt)
    conn.commit()
    _schema_ready = True


def _pg_conn():
    from db import get_connection

    conn = get_connection()
    _ensure_schema(conn)
    return conn


def _remember(entry: dict[str, Any]) -> None:
    _pending[entry["id"]] = entry


def _row_values(entry: dict[str, Any]) -> tuple:
    values: list[Any] = []
    for col in _COLS:
        value = entry.get(_FIELD_OF.get(col, col))
        if col in _JSON_COLS:
            if value is None and col in {"outcome", "prediction"}:
                values.append(None)
                continue
            if value is None:
                value = {} if col in {"symbolic", "execution"} else []
            values.append(json.dumps(value, ensure_ascii=False))
        else:
            values.append(value)
    return tuple(values)


def _persist(entry: dict[str, Any]) -> str:
    """Écrit la proposition. Retourne ``postgres`` ou ``memory``."""
    if _backend == "memory":
        _remember(entry)
        return "memory"
    try:
        conn = _pg_conn()
    except Exception:
        _remember(entry)
        return "memory"
    try:
        conn.execute(_INSERT_SQL, _row_values(entry))
        conn.commit()
        _pending.pop(entry["id"], None)
        return "postgres"
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        _remember(entry)
        return "memory"
    finally:
        conn.close()


def _fetch(proposal_id: str) -> dict[str, Any] | None:
    if _backend != "memory":
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                row = conn.execute(
                    f"SELECT {_SELECT} FROM monde_proposals WHERE id = %s",
                    (proposal_id,),
                ).fetchone()
                if row:
                    return _row_to_entry(dict(row))
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    return _pending.get(proposal_id)


def _list_rows(user_id: str, statut: str) -> list[dict[str, Any]]:
    if _backend != "memory":
        try:
            conn = _pg_conn()
        except Exception:
            conn = None
        if conn is not None:
            try:
                rows = conn.execute(
                    f"SELECT {_SELECT} FROM monde_proposals "
                    "WHERE user_id = %s AND statut = %s ORDER BY created_at",
                    (user_id, statut),
                ).fetchall()
                return [_row_to_entry(dict(r)) for r in rows or []]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
            finally:
                conn.close()
    rows = [
        e
        for e in _pending.values()
        if e.get("user_id") == user_id and e.get("statut") == statut
    ]
    rows.sort(key=lambda e: e.get("created_at") or "")
    return rows


def atom_to_dict(atom: Atom) -> dict[str, Any]:
    out = {
        "domain": atom.domain,
        "pred": atom.pred,
        "args": list(atom.args),
        "value": atom.value,
        "cmp": atom.cmp,
        "high": atom.high,
    }
    if atom.confidence is not None:
        out["confidence"] = atom.confidence
    return out


def server_atom_confidence(
    raw: dict[str, Any] | Atom,
    *,
    action: str | None = None,
    stats: dict | None = None,
    execution: dict | None = None,
    effect: str = "add",
) -> float | None:
    """Confiance serveur (prior / ``action_stats``). Ignore toute valeur client.

    Même logique que ``prediction.predict`` / ``conf_for`` : prior catalogue,
    remplacé par ``model_mean`` si ``n_model ≥ STATS_MIN_N``, éventuellement
    affiné par effet ``add|delete:domain:pred``.
    """
    if not action:
        return None
    try:
        from world.prediction import MACHINE_ACTIONS, STATS_MIN_N, prior_for
    except Exception:
        return None

    if isinstance(raw, Atom):
        domain, pred = raw.domain, raw.pred
    else:
        domain = str(raw.get("domain") or "")
        pred = str(raw.get("pred") or "")

    plan = execution or {}
    model_only = (
        action in MACHINE_ACTIONS
        or bool(plan.get("model_only"))
        or (bool(plan) and plan.get("real") is False)
    )
    base = prior_for(action, execution)
    top = ((stats or {}).get("action_stats") or {}) if not model_only else {}
    effects = ((stats or {}).get("effects") or {}) if not model_only else {}
    if float(top.get("n_model") or 0) >= STATS_MIN_N:
        base = float(top["model_mean"])
    row = effects.get(f"{effect}:{domain}:{pred}") or {}
    if float(row.get("n_model") or 0) >= STATS_MIN_N:
        return max(0.0, min(1.0, float(row["model_mean"])))
    return max(0.0, min(1.0, float(base)))


def atom_from_dict(
    raw: dict[str, Any],
    *,
    action: str | None = None,
    stats: dict | None = None,
    execution: dict | None = None,
    effect: str = "add",
    confidence: float | None = None,
) -> Atom:
    """Reconstruit un ``Atom``. La ``confidence`` du dict client est **ignorée**.

    Passer ``confidence=`` (serveur) ou ``action`` / ``stats`` / ``execution``
    pour recalculer via ``server_atom_confidence``.
    """
    # Indice client éventuel : jamais utilisé pour un seuil.
    _ = raw.get("confidence")
    if confidence is not None:
        try:
            conf: float | None = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError):
            conf = None
    else:
        conf = server_atom_confidence(
            raw,
            action=action,
            stats=stats,
            execution=execution,
            effect=effect,
        )
    return Atom(
        str(raw.get("domain") or "symbolic"),
        str(raw.get("pred") or ""),
        tuple(str(a) for a in (raw.get("args") or ())),
        None if raw.get("value") is None else str(raw.get("value")),
        None if not raw.get("cmp") else str(raw.get("cmp")),
        None if raw.get("high") is None else str(raw.get("high")),
        confidence=conf,
    )


def _resolve_uid(user_id: str | None) -> str:
    from auth.bind_user import resolve_user_id

    return resolve_user_id(user_id)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def describe_atom(raw: dict[str, Any]) -> str:
    """Phrase courte pour le popup."""
    pred = str(raw.get("pred") or "")
    args = [str(a) for a in (raw.get("args") or [])]
    domain = str(raw.get("domain") or "")
    if domain == "symbolic" and pred == "in" and len(args) == 2:
        text = f"{args[0]} ∈ {args[1]}"
    elif domain == "symbolic" and pred == "subset" and len(args) == 2:
        text = f"{args[0]} ⊆ {args[1]}"
    elif domain == "symbolic" and pred == "link" and len(args) == 3:
        text = f"({args[1]}, {args[2]}) ∈ {args[0]}"
    elif domain == "symbolic" and pred == "not_in" and len(args) == 2:
        text = f"{args[0]} ∉ {args[1]}"
    elif domain == "symbolic" and pred == "not_subset" and len(args) == 2:
        text = f"{args[0]} ⊄ {args[1]}"
    elif domain == "symbolic" and pred == "equiv":
        text = " ≡ ".join(args)
    elif pred == "slot" and args:
        text = args[0]
    elif pred == "file" and args:
        text = f"fichier {args[0]}"
    elif pred == "mail" and args:
        text = f"mail {args[0]}"
    elif pred == "event" and args:
        text = f"événement {args[0]}"
    elif pred == "report" and args:
        text = f"rapport {args[0]}"
    elif pred == "threshold" and len(args) >= 2:
        text = f"seuil {args[0]}.{args[1]}"
    else:
        text = f"{pred}({', '.join(args)})" if args else pred
    cmp = raw.get("cmp")
    if cmp and str(cmp) not in {"", "eq"}:
        op = _CMP_FR.get(str(cmp), str(cmp))
        if str(cmp) == "range":
            return f"{text} {op} {raw.get('value')} et {raw.get('high')}"
        return f"{text} {op} {raw.get('value')}"
    if raw.get("value") is not None and (
        pred in {"slot", "file", "mail", "event", "report"} or domain == "symbolic"
    ):
        return f"{text} = {raw.get('value')}"
    return text


def _summary(name: str, pre: list[dict], add: list[dict], delete: list[dict]) -> str:
    lines = [f"Action : {name}", "", "Préconditions"]
    lines += [f"• {describe_atom(a)}" for a in pre] or ["• (aucune)"]
    lines += ["", "Effets"]
    if not add and not delete:
        lines.append("• (aucun)")
    for a in add:
        lines.append(f"+ {describe_atom(a)}")
    for a in delete:
        lines.append(f"− {describe_atom(a)}")
    return "\n".join(lines)


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry["id"],
        "user_id": entry["user_id"],
        "statut": entry["statut"],
        "name": entry["name"],
        "preconditions": entry["preconditions"],
        "add": entry["add"],
        "delete": entry["delete"],
        "summary": entry["summary"],
        "execution": entry.get("execution") or {},
        "outcome": entry.get("outcome"),
        "prediction": entry.get("prediction"),
        "created_at": entry["created_at"],
    }


def _sets(symbolic: dict | None) -> dict[str, set]:
    src = symbolic or {}
    out: dict[str, set] = {}
    for key in (
        "subsets",
        "instances",
        "set_ops",
        "decls",
        "pairs",
        "rules",
        "negatives",
    ):
        out[key] = {tuple(row) for row in (src.get(key) or ())}
    return out


def _change(atom: dict[str, Any]) -> tuple | None:
    if str(atom.get("domain") or "") != "symbolic":
        return None
    pred = str(atom.get("pred") or "")
    args = [str(a) for a in (atom.get("args") or [])]
    if pred == "in" and len(args) == 2:
        return ("instance", args[0], args[1])
    if pred == "subset" and len(args) == 2:
        return ("subset", args[0], args[1])
    if pred == "link" and len(args) == 3:
        return ("pair", args[0], args[1], args[2])
    if pred == "not_in" and len(args) == 2:
        return ("negative", "not_instance", args[0], args[1])
    if pred == "not_subset" and len(args) == 2:
        return ("negative", "not_subset", args[0], args[1])
    return None


def _drop(graph: dict[str, set], change: tuple) -> None:
    kind = change[0]
    if kind == "instance":
        graph["instances"].discard((change[1], change[2]))
    elif kind == "subset":
        graph["subsets"].discard((change[1], change[2]))
    elif kind == "pair":
        graph["pairs"].discard((change[1], change[2], change[3]))
    elif kind == "negative":
        graph["negatives"].discard((change[1], change[2], change[3]))


def _preflight(graph: dict[str, set], adds: list[dict], deletes: list[dict]) -> dict | None:
    from core.write_guard import _apply, assess_write

    current = {k: set(v) for k, v in graph.items()}
    for atom in deletes:
        change = _change(atom)
        if change:
            _drop(current, change)
    for atom in adds:
        change = _change(atom)
        if not change:
            continue
        refused = assess_write(current, change)
        if refused:
            return refused
        current = _apply(current, change)
    return None


def default_writers() -> dict[str, Callable]:
    from core.relations_ops import add_pair
    from core.relations_store import add_instance, add_negative, add_subset
    from memory.relations_manage import delete_instance, delete_pair, delete_subset

    return {
        "add_instance": add_instance,
        "add_subset": add_subset,
        "add_negative": add_negative,
        "add_pair": add_pair,
        "delete_instance": delete_instance,
        "delete_subset": delete_subset,
        "delete_pair": delete_pair,
    }


def _commit(user_id: str, atom: dict[str, Any], *, remove: bool, writers: dict[str, Callable]) -> dict:
    change = _change(atom)
    if change is None:
        if str(atom.get("domain")) == "symbolic":
            return {
                "ok": False,
                "error": f"effet symbolique non écrit : {atom.get('pred')}",
            }
        return {"ok": True}
    kind = change[0]
    if remove:
        if kind == "instance":
            return writers["delete_instance"](user_id, change[1], change[2])
        if kind == "subset":
            return writers["delete_subset"](user_id, change[1], change[2])
        if kind == "pair":
            return writers["delete_pair"](user_id, change[1], change[2], change[3])
        return {"ok": False, "error": f"retrait non supporté : {kind}"}
    if kind == "instance":
        return writers["add_instance"](user_id, change[1], change[2])
    if kind == "subset":
        return writers["add_subset"](user_id, change[1], change[2])
    if kind == "pair":
        return writers["add_pair"](user_id, change[1], change[2], change[3])
    if kind == "negative":
        return writers["add_negative"](user_id, change[1], change[2], change[3])
    return {"ok": False, "error": f"écriture inconnue : {kind}"}


def _reject_threshold(user_id: str, entry: dict[str, Any]) -> None:
    """Refus d'``ajuster_seuil`` : préférence seule, valeur active inchangée."""
    try:
        from world.threshold_learning import reject_param
    except Exception:
        return
    detail = (entry.get("execution") or {}).get("threshold") or {}
    payload = (entry.get("execution") or {}).get("payload") or {}
    action = str(detail.get("action") or payload.get("action") or "")
    tunable_key = str(
        detail.get("tunable_key") or payload.get("tunable") or payload.get("tunable_key") or ""
    )
    slot = str(detail.get("slot") or payload.get("slot") or "")
    cmp = str(detail.get("cmp") or payload.get("cmp") or "lt")
    raw = detail.get("new", payload.get("new"))
    if not action or not tunable_key or raw is None:
        for atom in entry.get("add") or []:
            if str(atom.get("pred") or "") != "threshold":
                continue
            args = [str(a) for a in (atom.get("args") or [])]
            if len(args) >= 2:
                action, tunable_key = args[0], args[1]
                cmp = str(atom.get("cmp") or cmp)
                raw = atom.get("value")
            break
    if not action or not tunable_key or raw is None:
        return
    try:
        reject_param(
            user_id,
            action,
            tunable_key,
            slot=slot,
            cmp=cmp,
            value=float(raw),
            source_proposal_id=str(entry.get("id") or "") or None,
        )
    except Exception:
        return


def _prediction_text(prediction: dict | None) -> str:
    if not prediction:
        return ""
    from world.prediction import describe

    lines = describe(prediction, describe_atom)
    return "\n\nJe m'attends à\n" + "\n".join(lines) if lines else ""


def _stats_for(user_id: str, name: str, execution: dict | None) -> dict | None:
    try:
        from world.action_stats import action_stats

        return action_stats(user_id, name, execution=execution)
    except Exception:
        return None


def _passive_for(user_id: str, monde, action, horizon: int):
    """Callable ``(ref, horizon_s, current) → expected_change`` pour ``predict``."""
    try:
        from world import passive_transitions as pt

        uid = str(user_id or "").strip()
        if not uid:
            return None

        def lookup(ref, horizon_s, current):
            return pt.expected_change(uid, ref, horizon_s, current)

        return lookup
    except Exception:
        return None


def _passive_explains_for(user_id: str):
    """Callable ``explains`` pour ``compare`` / ``execute_and_verify``."""
    try:
        from world import passive_transitions as pt

        uid = str(user_id or "").strip()
        if not uid:
            return None

        def explain(before_atom, after_atom, dt_s):
            return pt.explains(uid, before_atom, after_atom, dt_s)

        return explain
    except Exception:
        return None


def _learn(
    user_id: str,
    name: str,
    *,
    accepted: bool,
    outcome: dict | None = None,
    prediction: dict | None = None,
) -> None:
    """Statistiques : préférence (Approuver/Refuser) et, si exécuté, modèle + exécution.

    Puis apprentissage de seuils (jamais bloquant ; jamais sur ``ajuster_seuil``).
    """
    try:
        from world.action_stats import record_decision, record_outcome

        record_decision(user_id, name, accepted=accepted)
        if accepted and outcome:
            record_outcome(user_id, name, outcome)
    except Exception:
        pass
    if name == "ajuster_seuil":
        return
    if not (accepted and outcome):
        return
    try:
        from world.threshold_learning import maybe_propose_thresholds

        maybe_propose_thresholds(
            user_id,
            name,
            outcome=outcome,
            prediction=prediction,
        )
    except Exception:
        return


def _observe_world(user_id: str) -> Monde | None:
    """Monde observé (avant / après exécution). Rien en mode mémoire (tests)."""
    if _backend == "memory":
        return None
    try:
        from world.monde import assemble_observed

        return assemble_observed(user_id)
    except Exception:
        return None


def submit_action(user_id: str, action: Action, monde: Monde) -> dict[str, Any]:
    """Imagine puis, si c'est possible, met la proposition en attente."""
    try:
        uid = _resolve_uid(user_id)
    except ValueError as exc:
        return {"ok": False, "queued": False, "error": str(exc)}
    imagined = imagine(monde, action)
    if not imagined.get("ok"):
        out = dict(imagined)
        out["queued"] = False
        return out
    pre = [atom_to_dict(a) for a in action.preconditions]
    add = [atom_to_dict(a) for a in action.add]
    delete = [atom_to_dict(a) for a in action.delete]
    try:
        from world.executors import preview_for

        execution = preview_for(
            action.name,
            uid,
            {"add": add, "delete": delete, "preconditions": pre},
        )
        if execution.get("bound_add"):
            add = list(execution["bound_add"])
    except Exception as exc:
        execution = {
            "executor": action.name,
            "real": False,
            "model_only": True,
            "steps": [f"aperçu indisponible : {exc}"],
            "targets": [],
            "before": {},
        }
    prediction = None
    try:
        from world.prediction import predict

        stats = _stats_for(uid, action.name, execution)
        bound = Action(
            action.name,
            preconditions=action.preconditions,
            add=tuple(
                atom_from_dict(
                    a,
                    action=action.name,
                    stats=stats,
                    execution=execution,
                    effect="add",
                )
                for a in add
            ),
            delete=action.delete,
        )
        from world.prediction import DEFAULT_HORIZON_S, HORIZON_S

        horizon = int(HORIZON_S.get(action.name, DEFAULT_HORIZON_S))
        passive = _passive_for(uid, monde, bound, horizon)
        prediction = predict(
            monde, bound, execution=execution, stats=stats, passive=passive
        )
        if prediction is None and bound != action:
            prediction = predict(
                monde, action, execution=execution, stats=stats, passive=passive
            )
    except Exception:
        prediction = None
    pid = uuid.uuid4().hex
    entry = {
        "id": pid,
        "user_id": uid,
        "statut": "pending",
        "name": action.name,
        "preconditions": pre,
        "add": add,
        "delete": delete,
        "summary": _summary(action.name, pre, add, delete)
        + "\n\nCe qui sera fait\n"
        + "\n".join(f"• {step}" for step in (execution.get("steps") or ["(rien)"]))
        + _prediction_text(prediction),
        "execution": execution,
        "prediction": prediction,
        "symbolic": {
            key: [list(row) for row in rows]
            for key, rows in monde.symbolic.items()
        },
        "created_at": _now(),
    }
    store = _persist(entry)
    out = {"ok": True, "queued": True, "statut": "pending", "store": store, "proposal": _public(entry)}
    return out


def list_proposals(user_id: str, *, statut: str = "pending") -> dict[str, Any]:
    try:
        uid = _resolve_uid(user_id)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "data": [], "count": 0}
    rows = [_public(e) for e in _list_rows(uid, statut)]
    return {"ok": True, "user_id": uid, "data": rows, "count": len(rows)}


def decide_proposal(
    user_id: str,
    proposal_id: str,
    *,
    accept: bool,
    writers: dict[str, Callable] | None = None,
) -> dict[str, Any]:
    try:
        uid = _resolve_uid(user_id)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    entry = _fetch(proposal_id)
    if not entry or entry.get("user_id") != uid:
        return {"ok": False, "error": "proposition introuvable"}
    if entry.get("statut") != "pending":
        return {"ok": False, "error": f"déjà tranchée ({entry.get('statut')})"}
    if not accept:
        entry["statut"] = "rejected"
        entry["decided_at"] = _now()
        if entry.get("name") == "ajuster_seuil":
            _reject_threshold(uid, entry)
        _history.append(dict(entry))
        _persist(entry)
        _learn(uid, entry["name"], accepted=False, prediction=entry.get("prediction"))
        return {"ok": True, "statut": "rejected", "proposal": _public(entry)}

    graph = _sets(entry.get("symbolic"))
    try:
        from core.relations_graph import get_full_graph

        live = get_full_graph(uid)
        if isinstance(live, dict) and live.get("instances") is not None:
            graph = _sets(live)
    except Exception:
        pass
    refused = _preflight(graph, entry["add"], entry["delete"])
    if refused:
        refused = dict(refused)
        refused["statut"] = "pending"
        refused["proposal_id"] = proposal_id
        return refused
    return _commit_all(uid, entry, writers or default_writers())


def _apply_digital(user_id: str, atom: dict[str, Any]) -> None:
    """Pose un slot dans le cache DigitalState s'il est joignable."""
    args = [str(a) for a in (atom.get("args") or [])]
    if str(atom.get("pred") or "") != "slot" or not args:
        return
    if atom.get("cmp") not in (None, "", "eq"):
        return
    try:
        import world.continuous as cont
        from world.ops import apply_op

        base = None
        try:
            base = cont.get_cached_state(user_id)
        except Exception:
            base = None
        if not isinstance(base, dict) or "slots" not in base:
            base = {"slots": {}, "slot_order": []}
        raw = atom.get("value")
        op = {
            "slot_id": args[0],
            "kind": "set",
            "value": None if raw is None else float(str(raw).replace(",", ".")),
            "source": "monde:hitl",
        }
        new_state = apply_op(base, op)
        cache = getattr(cont, "_cache", None)
        if isinstance(cache, dict):
            cache[user_id] = new_state
    except Exception:
        return


def _predicted_expiry(prediction: dict | None, atom: dict) -> float | None:
    """Un fait physique prédit expire avec l'horizon de la prédiction."""
    from world.prediction import atom_ref

    for row in (prediction or {}).get("expected_add") or []:
        if isinstance(row, dict) and atom_ref(row) == atom_ref(atom):
            exp = row.get("expires_at")
            return float(exp) if exp is not None else None
    return None


def _commit_all(user_id: str, entry: dict, writers: dict[str, Callable]) -> dict[str, Any]:
    """Écrit vraiment. Appelé seulement après le pré-contrôle."""
    results: list[dict] = []
    real_exec = bool((entry.get("execution") or {}).get("executor"))
    before = _observe_world(user_id) if real_exec else None
    for atom in entry["delete"]:
        res = _commit(user_id, atom, remove=True, writers=writers)
        if not res.get("ok"):
            return {
                "ok": False,
                "error": res.get("error") or "retrait refusé",
                "statut": "pending",
                "proposal_id": entry["id"],
                "partial": results,
            }
        results.append(res)
    for atom in entry["add"]:
        domain = str(atom.get("domain") or "")
        if domain == "physical":
            row = {"user_id": user_id, "atom": atom, "at": _now()}
            expires = _predicted_expiry(entry.get("prediction"), atom)
            if expires is not None:
                row["expires_at"] = expires
            _physical.append(row)
            results.append({"ok": True, "physical": True})
            continue
        if domain == "symbolic" and (entry.get("execution") or {}).get("delegate_graph"):
            # L'exécuteur appelle assert_* (source comprise, refus de contradiction).
            continue
        if domain == "digital" and real_exec:
            # La valeur prédite n'est pas écrite : on posera l'état observé.
            continue
        if domain == "digital":
            _apply_digital(user_id, atom)
            results.append({"ok": True, "digital": True, "atom": atom})
            continue
        res = _commit(user_id, atom, remove=False, writers=writers)
        if not res.get("ok"):
            out = {
                "ok": False,
                "error": res.get("error") or "écriture refusée",
                "statut": "pending",
                "proposal_id": entry["id"],
                "partial": results,
            }
            if res.get("refused"):
                out["refused"] = True
                out["contradictions"] = res.get("contradictions")
            return out
        results.append(res)
    outcome = None
    if real_exec:
        from world.action_stats import now_ts
        from world.executors import execute_and_verify

        started = now_ts()
        outcome = execute_and_verify(
            entry,
            before=before,
            observe_world=_observe_world if before is not None else None,
            passive=_passive_explains_for(user_id),
            started_at=started,
        )
        for observed in outcome.get("applied_observed") or []:
            _apply_digital(
                user_id,
                {
                    "domain": "digital",
                    "pred": "slot",
                    "args": [observed.get("slot")],
                    "value": observed.get("value"),
                },
            )
        entry["outcome"] = outcome
    entry["statut"] = "accepted"
    entry["decided_at"] = _now()
    entry["applied"] = results
    _learn(
        user_id,
        entry["name"],
        accepted=True,
        outcome=outcome,
        prediction=entry.get("prediction"),
    )
    _history.append(dict(entry))
    _persist(entry)
    out = {
        "ok": True,
        "statut": "accepted",
        "proposal": _public(entry),
        "applied": results,
    }
    if entry.get("outcome"):
        out["outcome"] = entry["outcome"]
        undo = entry["outcome"].get("undo") if isinstance(entry["outcome"], dict) else None
        if entry["outcome"].get("status") == "success" and isinstance(undo, dict):
            inverse = _enqueue_inverse_move(user_id, undo)
            if inverse and inverse.get("queued"):
                out["undo_proposal"] = inverse.get("proposal")
    return out


def _enqueue_inverse_move(user_id: str, undo: dict) -> dict[str, Any] | None:
    """Met le déplacement inverse en attente, pour un clic d'annulation."""
    src_rel = str(undo.get("src_rel") or "").strip()
    dest_rel = str(undo.get("dest_rel") or "").strip()
    if not src_rel or not dest_rel:
        return None
    from world.monde import assemble

    action = Action(
        "deplacer_fichier",
        add=(Atom("digital", "file", (dest_rel,), f"from:{src_rel}", high="undo"),),
    )
    try:
        return submit_action(user_id, action, assemble())
    except Exception:
        return None
