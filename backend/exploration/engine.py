"""Moteur d'errance et d'exploration autonome de code (Niveaux 1 & 2).

Niveau 1 : Parcourt les dépôts et documentations configurés, extrait les
structures de code (classes, héritage ⊆, méthodes, dépendances) et les
docstrings sous forme de faits sourcés et de candidates relation (pending).

Niveau 2 : Résout des challenges Python en boucle : génère un snippet via LLM,
l'exécute en sandbox, stocke en mémoire uniquement ce qui a passé les tests.
Désactivé par défaut — nécessite `LEVEL2_ENABLED=1` dans l'environnement.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from db import get_connection
from exploration.code_extractor import extract_code_knowledge
from memory.create_memory import create_memory

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR = _BACKEND_DIR / "data"
_STATE_FILE = _DATA_DIR / "exploration_state.json"

_IGNORED_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".pytest_cache",
    ".expo",
    "coverage",
}

_SUPPORTED_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".md"}

_DEFAULT_TARGETS = ["backend", "frontend/src"]


def _load_state() -> dict:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _STATE_FILE.exists():
        try:
            return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "active": False,
        "targets": _DEFAULT_TARGETS,
        "interval_s": int(os.getenv("EXPLORATION_INTERVAL_S", "30")),
        "explored_files": [],
        "facts_total": 0,
        "candidates_total": 0,
        "last_run": None,
        "history": [],
    }


def _save_state(state: dict) -> None:
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def discover_files(targets: list[str] | None = None) -> list[str]:
    """Liste tous les fichiers éligibles pour l'exploration."""
    targets = targets or _DEFAULT_TARGETS
    discovered: list[str] = []
    root = _BACKEND_DIR.parent  # sindia root

    for target in targets:
        target_path = Path(target)
        if not target_path.is_absolute():
            target_path = root / target_path

        if not target_path.exists():
            continue

        if target_path.is_file():
            if target_path.suffix.lower() in _SUPPORTED_EXTS:
                rel = str(target_path.relative_to(root))
                discovered.append(rel)
            continue

        for dirpath, dirnames, filenames in os.walk(target_path):
            dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
            for f in sorted(filenames):
                p = Path(dirpath) / f
                if p.suffix.lower() in _SUPPORTED_EXTS:
                    rel = str(p.relative_to(root))
                    discovered.append(rel)

    return sorted(list(dict.fromkeys(discovered)))


def is_active() -> bool:
    return bool(_load_state().get("active", False))


def start(targets: list[str] | None = None, interval_s: int | None = None) -> dict:
    state = _load_state()
    state["active"] = True
    if targets:
        state["targets"] = targets
    if interval_s and interval_s > 0:
        state["interval_s"] = interval_s
    _save_state(state)
    return status()


def stop() -> dict:
    state = _load_state()
    state["active"] = False
    _save_state(state)
    return status()


def reset() -> dict:
    state = _load_state()
    state["explored_files"] = []
    state["facts_total"] = 0
    state["candidates_total"] = 0
    state["history"] = []
    _save_state(state)
    return status()


def _done_challenges(state: dict | None = None) -> dict:
    st = state if state is not None else _load_state()
    done = st.get("done_challenges")
    return done if isinstance(done, dict) else {}


def status() -> dict:
    state = _load_state()
    all_files = discover_files(state.get("targets"))
    explored_set = set(state.get("explored_files", []))
    remaining = [f for f in all_files if f not in explored_set]

    return {
        "ok": True,
        "active": state.get("active", False),
        "targets": state.get("targets", _DEFAULT_TARGETS),
        "interval_s": state.get("interval_s", 30),
        "total_discovered": len(all_files),
        "total_explored": len(explored_set),
        "total_remaining": len(remaining),
        "facts_total": state.get("facts_total", 0),
        "candidates_total": state.get("candidates_total", 0),
        "last_run": state.get("last_run"),
        "recent_history": state.get("history", [])[-10:],
    }


def step(user_id: str = "moise") -> dict:
    """Effectue un cycle d'exploration sur le prochain fichier non encore exploré."""
    state = _load_state()
    all_files = discover_files(state.get("targets"))
    explored_set = set(state.get("explored_files", []))
    remaining = [f for f in all_files if f not in explored_set]

    if not remaining:
        # Plus rien à faire → coupe la boucle autonome N1
        if state.get("active"):
            state["active"] = False
            _save_state(state)
        return {
            "ok": True,
            "completed": True,
            "message": "Tous les fichiers ont été explorés.",
            "total_explored": len(explored_set),
            "active": False,
        }

    file_to_explore = remaining[0]
    root = _BACKEND_DIR.parent
    abs_path = root / file_to_explore

    knowledge = extract_code_knowledge(str(abs_path))
    if not knowledge.get("ok"):
        # Marquer comme vu pour ne pas bloquer la boucle
        state["explored_files"].append(file_to_explore)
        _save_state(state)
        return {
            "ok": False,
            "file": file_to_explore,
            "error": knowledge.get("error", "extraction échouée"),
        }

    source_tag = f"code:{file_to_explore}"
    facts_added = 0
    candidates_added = 0

    # 1. Insertion des faits déterministes (docstrings, signatures)
    for fact in knowledge.get("facts", []):
        res = create_memory(
            content=fact,
            tags=knowledge.get("tags", ["code"]),
            user_id=user_id,
            source=source_tag,
            confiance=1.0,
        )
        if res.get("ok"):
            facts_added += 1

    # 2. Insertion des candidates de relations (pending)
    conn = None
    try:
        conn = get_connection()
        for cand in knowledge.get("candidates", []):
            try:
                row = conn.execute(
                    """
                    INSERT INTO relation_candidates
                        (user_id, kind, gauche, rel, droite, fact_id, source, statut)
                    VALUES (%s, %s, %s, %s, %s, NULL, %s, 'pending')
                    ON CONFLICT (user_id, kind, gauche, rel, droite, statut)
                    DO NOTHING
                    RETURNING id
                    """,
                    (
                        user_id,
                        cand["kind"],
                        cand["gauche"],
                        cand.get("rel", ""),
                        cand["droite"],
                        source_tag,
                    ),
                ).fetchone()
                if row:
                    candidates_added += 1
            except Exception:
                continue
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    # Mise à jour de l'état
    now_iso = datetime.now().isoformat()
    state["explored_files"].append(file_to_explore)
    state["facts_total"] = state.get("facts_total", 0) + facts_added
    state["candidates_total"] = state.get("candidates_total", 0) + candidates_added
    state["last_run"] = now_iso

    history_entry = {
        "file": file_to_explore,
        "time": now_iso,
        "facts": facts_added,
        "candidates": candidates_added,
    }
    history = state.get("history", [])
    history.append(history_entry)
    state["history"] = history[-50:]  # Garder les 50 derniers

    _save_state(state)

    return {
        "ok": True,
        "file": file_to_explore,
        "facts_added": facts_added,
        "candidates_added": candidates_added,
        "remaining_count": len(remaining) - 1,
    }


# ---------------------------------------------------------------------------
# Niveau 2 — Errance active : génération, exécution, rétention de code
# ---------------------------------------------------------------------------

_MAX_RETRIES = int(os.getenv("CODE_CHALLENGES_RETRIES", "3"))
_CHALLENGES_MAX = int(os.getenv("CODE_CHALLENGES_MAX", "50"))


def _level2_enabled() -> bool:
    return os.getenv("LEVEL2_ENABLED", "0").strip() in ("1", "true", "yes", "on")


def is_level2_active() -> bool:
    """True si la boucle N2 tourne ET le kill switch env est ON."""
    return _level2_enabled() and bool(_load_state().get("level2_active", False))


def start_challenges() -> dict:
    """Démarre la boucle autonome Niveau 2 (nécessite LEVEL2_ENABLED=1)."""
    if not _level2_enabled():
        return {
            "ok": False,
            "skipped": True,
            "reason": "LEVEL2_ENABLED non actif. Ajoutez LEVEL2_ENABLED=1 dans .env.",
            **{k: v for k, v in challenges_status().items() if k != "ok"},
        }
    state = _load_state()
    state["level2_active"] = True
    _save_state(state)
    return challenges_status()


def stop_challenges() -> dict:
    state = _load_state()
    state["level2_active"] = False
    _save_state(state)
    return challenges_status()


def reset_challenges() -> dict:
    """Remet la file de challenges à zéro (sans toucher aux snippets SQL)."""
    state = _load_state()
    state["done_challenges"] = {}
    state["level2_history"] = []
    state["level2_active"] = False
    _save_state(state)
    return challenges_status()


def challenges_status(user_id: str = "moise") -> dict:
    """Retourne l'état du Niveau 2 (challenges + snippets)."""
    import exploration.code_challenges as _cc
    import exploration.snippet_store as _ss

    all_c = _cc.get_all_challenges()
    done = _done_challenges()
    pending = [c for c in all_c if c["id"] not in done]
    db_stats = _ss.get_challenge_stats(user_id)
    state = _load_state()
    return {
        "ok": True,
        "level2_enabled": _level2_enabled(),
        "active": bool(state.get("level2_active", False)) and _level2_enabled(),
        "challenges": {
            "total": len(all_c),
            "pending": len(pending),
            "done": len(done),
        },
        "snippets": db_stats,
        "recent_history": state.get("level2_history", [])[-10:],
    }


def step_challenge(user_id: str = "moise", challenge_id: str | None = None) -> dict:
    """Résout un challenge Python : génère, exécute, stocke en mémoire."""
    if not _level2_enabled():
        return {
            "ok": False,
            "skipped": True,
            "reason": "LEVEL2_ENABLED non active. Ajoutez LEVEL2_ENABLED=1 dans .env.",
        }

    import exploration.code_challenges as _cc
    import exploration.code_generator as _cg
    import exploration.code_runner as _cr
    import exploration.snippet_store as _ss

    def _auto_stop_level2(extra: dict | None = None) -> dict:
        state = _load_state()
        if state.get("level2_active"):
            state["level2_active"] = False
            _save_state(state)
        out = {"active": False}
        if extra:
            out.update(extra)
        return out

    db_stats = _ss.get_challenge_stats(user_id)
    total_done = db_stats.get("passed", 0) + db_stats.get("failed", 0) + db_stats.get("skipped", 0)
    if total_done >= _CHALLENGES_MAX:
        return {
            "ok": False,
            "skipped": True,
            "reason": f"Plafond atteint ({_CHALLENGES_MAX} challenges).",
            **_auto_stop_level2(),
        }

    all_challenges = _cc.get_all_challenges()
    by_id = {c["id"]: c for c in all_challenges}
    done = _done_challenges()

    if challenge_id:
        challenge = by_id.get(challenge_id)
        if not challenge:
            return {"ok": False, "error": f"Challenge {challenge_id!r} introuvable."}
    else:
        pending = [c for c in all_challenges if c["id"] not in done]
        if not pending:
            return {
                "ok": True,
                "completed": True,
                "message": "Tous les challenges traités.",
                **_auto_stop_level2(),
            }
        challenge = pending[0]

    description = challenge["description"]
    assertions = challenge["assertions"]
    sujet = challenge["sujet"]

    last_error: str | None = None
    final_verdict = "failed"
    final_code = ""
    attempts = 0

    for attempt in range(1, _MAX_RETRIES + 1):
        attempts = attempt
        gen_result = _cg.generate_code(description, assertions, previous_error=last_error)
        if not gen_result["ok"] or not gen_result["code"]:
            last_error = gen_result.get("error", "generation echouee")
            continue
        code = gen_result["code"]
        run_result = _cr.run_snippet(code, assertions)
        final_code = code
        if run_result["verdict"] == "passed":
            final_verdict = "passed"
            break
        last_error = run_result["stderr"] or run_result["stdout"] or "erreur inconnue"

    verdict_to_store = final_verdict if attempts < _MAX_RETRIES or final_verdict == "passed" else "skipped"
    save_result = _ss.save_snippet(
        user_id=user_id,
        sujet=sujet,
        description=description,
        code=final_code,
        verdict=verdict_to_store,
        erreur=last_error if verdict_to_store != "passed" else None,
        tentatives=attempts,
    )

    now_iso = datetime.now().isoformat()
    state = _load_state()
    done_map = _done_challenges(state)
    done_map[challenge["id"]] = verdict_to_store
    state["done_challenges"] = done_map
    history = state.get("level2_history", [])
    history.append(
        {
            "challenge_id": challenge["id"],
            "sujet": sujet,
            "verdict": verdict_to_store,
            "tentatives": attempts,
            "time": now_iso,
        }
    )
    state["level2_history"] = history[-50:]

    # Dernier challenge de la file → arrêt autonome
    still_pending = [c for c in all_challenges if c["id"] not in done_map]
    completed = not challenge_id and len(still_pending) == 0
    if completed:
        state["level2_active"] = False
    _save_state(state)

    return {
        "ok": True,
        "challenge_id": challenge["id"],
        "sujet": sujet,
        "description": description,
        "verdict": verdict_to_store,
        "tentatives": attempts,
        "snippet_id": save_result.get("id"),
        "db_ok": save_result.get("ok", False),
        "last_error": last_error if verdict_to_store != "passed" else None,
        "completed": completed,
        "active": bool(state.get("level2_active", False)),
    }
