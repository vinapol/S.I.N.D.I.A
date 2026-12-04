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
from exploration import web_wander
from memory.create_memory import create_memory
from core.identity import DEFAULT_USER_ID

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
        "sujets": [],  # sujets désignés (filtres N1 chemin/contenu + N2 challenges)
        "interval_s": int(os.getenv("EXPLORATION_INTERVAL_S", "30")),
        "explored_files": [],
        "facts_total": 0,
        "candidates_total": 0,
        "last_run": None,
        "history": [],
        "web_links": [],  # file d'errance web [{url, statut, …}]
        "web_history": [],
        "web_facts_total": 0,
    }


def _save_state(state: dict) -> None:
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _norm_sujets(sujets: list[str] | None) -> list[str]:
    out: list[str] = []
    for s in sujets or []:
        t = " ".join(str(s).strip().casefold().split())
        if t and t not in out:
            out.append(t)
    return out


def _file_matches_sujets(rel_path: str, abs_path: Path, sujets: list[str]) -> bool:
    """True si le chemin ou un extrait du contenu mentionne un sujet désigné."""
    if not sujets:
        return True
    path_cf = rel_path.casefold()
    for s in sujets:
        if s in path_cf:
            return True
    try:
        # Échantillon limité — déterministe, pas de LLM
        text = abs_path.read_text(encoding="utf-8", errors="ignore")[:12000].casefold()
    except Exception:
        return False
    return any(s in text for s in sujets)


def _project_root_and_targets(
    targets: list[str] | None = None,
    user_id: str = DEFAULT_USER_ID,
) -> tuple[Path, list[str], str | None]:
    """Racine projet actif + targets + project_id (fallback SINDIA)."""
    try:
        from session.projects import exploration_targets_for_user

        pid, proj_targets, root = exploration_targets_for_user(user_id)
        if root is not None:
            return root, (targets or proj_targets or _DEFAULT_TARGETS), pid
    except Exception:
        pass
    return _BACKEND_DIR.parent, (targets or _DEFAULT_TARGETS), None


def discover_files(
    targets: list[str] | None = None,
    sujets: list[str] | None = None,
    *,
    user_id: str = DEFAULT_USER_ID,
    root: Path | None = None,
) -> list[str]:
    """Liste les fichiers éligibles ; filtre optionnel par sujets désignés."""
    sujets_n = _norm_sujets(sujets)
    discovered: list[str] = []
    if root is None:
        root, targets, _pid = _project_root_and_targets(targets, user_id=user_id)
    else:
        targets = targets or _DEFAULT_TARGETS

    for target in targets:
        target_path = Path(target)
        if not target_path.is_absolute():
            target_path = root / target_path

        if not target_path.exists():
            continue

        if target_path.is_file():
            if target_path.suffix.lower() in _SUPPORTED_EXTS:
                try:
                    rel = str(target_path.relative_to(root))
                except ValueError:
                    rel = str(target_path)
                if _file_matches_sujets(rel, target_path, sujets_n):
                    discovered.append(rel)
            continue

        for dirpath, dirnames, filenames in os.walk(target_path):
            dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
            for f in sorted(filenames):
                p = Path(dirpath) / f
                if p.suffix.lower() in _SUPPORTED_EXTS:
                    try:
                        rel = str(p.relative_to(root))
                    except ValueError:
                        continue
                    if _file_matches_sujets(rel, p, sujets_n):
                        discovered.append(rel)

    return sorted(list(dict.fromkeys(discovered)))


def is_active() -> bool:
    return bool(_load_state().get("active", False))


def start(
    targets: list[str] | None = None,
    interval_s: int | None = None,
    sujets: list[str] | None = None,
) -> dict:
    state = _load_state()
    state["active"] = True
    if targets:
        state["targets"] = targets
    if sujets is not None:
        state["sujets"] = _norm_sujets(sujets)
    if interval_s and interval_s > 0:
        state["interval_s"] = interval_s
    _save_state(state)
    return status()


def set_sujets(sujets: list[str] | None) -> dict:
    """Remplace la liste des sujets désignés (filtre N1 + N2)."""
    state = _load_state()
    state["sujets"] = _norm_sujets(sujets)
    # Nouvelle focale → on ne marque pas les fichiers comme déjà vus hors sujet
    _save_state(state)
    return status()


def focus_day_goal(sujets: list[str] | None) -> dict:
    """Recentre l'errance sur un DayGoal : sujets, file pending vidée, budget jour reset."""
    state = _load_state()
    state["active"] = True
    state["sujets"] = _norm_sujets(sujets)
    # Libère la file : les seeds veille bloquaient le seed DayGoal (queue_full)
    links = list(state.get("web_links") or [])
    state["web_links"] = [e for e in links if e.get("statut") != "pending"][-40:]
    today = datetime.now().date().isoformat()
    state["web_day"] = {"date": today, "done": 0}
    seed = state.get("search_seed") if isinstance(state.get("search_seed"), dict) else {}
    seed = dict(seed)
    seed["last_run"] = None  # prochain tick immédiat
    state["search_seed"] = seed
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
    state["web_links"] = []
    state["web_history"] = []
    state["web_facts_total"] = 0
    state["search_seed"] = {
        "queries": 0,
        "hits": 0,
        "retained": 0,
        "dropped": 0,
        "last_run": None,
        "last_queries": [],
        "history": [],
    }
    _save_state(state)
    return status()


def _done_challenges(state: dict | None = None) -> dict:
    st = state if state is not None else _load_state()
    done = st.get("done_challenges")
    return done if isinstance(done, dict) else {}


def status() -> dict:
    state = _load_state()
    sujets = _norm_sujets(state.get("sujets"))
    root, targets, project_id = _project_root_and_targets(
        state.get("targets"), user_id=DEFAULT_USER_ID
    )
    all_files = discover_files(
        targets, sujets=sujets, user_id=DEFAULT_USER_ID, root=root
    )
    explored_set = set(state.get("explored_files", []))
    # Comptage explorés restreint au périmètre courant (sujets inclus)
    explored_in_scope = [f for f in all_files if f in explored_set]
    remaining = [f for f in all_files if f not in explored_set]

    web = web_wander.web_stats(state)
    links = list(state.get("web_links") or [])
    seed = state.get("search_seed") if isinstance(state.get("search_seed"), dict) else {}
    return {
        "ok": True,
        "active": state.get("active", False),
        "targets": targets,
        "sujets": sujets,
        "interval_s": state.get("interval_s", 30),
        "total_discovered": len(all_files),
        "total_explored": len(explored_in_scope),
        "total_remaining": len(remaining),
        "facts_total": state.get("facts_total", 0),
        "candidates_total": state.get("candidates_total", 0),
        "last_run": state.get("last_run"),
        "recent_history": state.get("history", [])[-10:],
        "web": web,
        "web_facts_total": int(state.get("web_facts_total") or 0),
        "web_history": (state.get("web_history") or [])[-8:],
        "web_links": links[-15:],
        "active_project_id": project_id,
        "project_root": str(root),
        "search_seed": {
            "queries": int(seed.get("queries") or 0),
            "hits": int(seed.get("hits") or 0),
            "retained": int(seed.get("retained") or 0),
            "dropped": int(seed.get("dropped") or 0),
            "last_run": seed.get("last_run"),
            "last_error": seed.get("last_error"),
            "history": list(state.get("search_seed_history") or [])[-5:],
        },
    }


def add_web_links(urls: list[str], *, start_if_idle: bool = True) -> dict:
    """Ajoute des liens à la file d'errance web (seeds utilisateur)."""
    state = _load_state()
    added = web_wander.enqueue_links(state, urls, seed=True)
    if start_if_idle and added and not state.get("active"):
        state["active"] = True
    _save_state(state)
    st = status()
    st["links_added"] = added
    return st


def step_web(user_id: str = DEFAULT_USER_ID) -> dict:
    """Un tour d'errance web (prochain lien pending)."""
    state = _load_state()
    sujets = _norm_sujets(state.get("sujets"))
    res = web_wander.step_web(state, user_id=user_id, sujets=sujets)
    state["last_run"] = datetime.now().isoformat()
    # Auto-stop si plus de fichiers NI liens
    all_files = discover_files(state.get("targets"), sujets=sujets)
    remaining_files = [f for f in all_files if f not in set(state.get("explored_files", []))]
    web = web_wander.web_stats(state)
    if (
        state.get("active")
        and not remaining_files
        and web.get("pending", 0) == 0
        and res.get("completed")
    ):
        # DayGoal actif → rester allumé (search_seed rechargera la file)
        keep = False
        try:
            from world.day_goal import get_day_goal

            keep = bool(get_day_goal(user_id).get("active"))
        except Exception:
            keep = False
        if not keep:
            state["active"] = False
            res["active"] = False
    _save_state(state)
    return res


def step(user_id: str = DEFAULT_USER_ID) -> dict:
    """Effectue un cycle d'exploration sur le prochain fichier non encore exploré."""
    state = _load_state()
    sujets = _norm_sujets(state.get("sujets"))
    root, targets, project_id = _project_root_and_targets(
        state.get("targets"), user_id=user_id
    )
    if project_id:
        state["active_project_id"] = project_id
    all_files = discover_files(
        targets, sujets=sujets, user_id=user_id, root=root
    )
    explored_set = set(state.get("explored_files", []))
    remaining = [f for f in all_files if f not in explored_set]

    if not remaining:
        web = web_wander.web_stats(state)
        # Fichiers OK mais liens web pending → bascule sur errance web
        if web.get("pending", 0) > 0:
            return step_web(user_id=user_id)
        # DayGoal : rester actif pour le prochain tick seed (sinon boucle morte)
        keep_day = False
        try:
            from world.day_goal import get_day_goal

            keep_day = bool(get_day_goal(user_id).get("active"))
        except Exception:
            keep_day = False
        if state.get("active") and not keep_day:
            state["active"] = False
            _save_state(state)
        return {
            "ok": True,
            "completed": not keep_day,
            "message": (
                "Mandat actif — en attente du prochain seed web."
                if keep_day
                else "Tous les fichiers ont été explorés."
            ),
            "total_explored": len(explored_set),
            "active": bool(state.get("active")),
            "web": web,
        }

    file_to_explore = remaining[0]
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
    base_tags = list(knowledge.get("tags", ["code"]))
    if project_id:
        base_tags.append(f"project:{project_id}")

    # 1. Insertion des faits déterministes (docstrings, signatures)
    for fact in knowledge.get("facts", []):
        res = create_memory(
            content=fact,
            tags=base_tags,
            user_id=user_id,
            source=source_tag,
            confiance=1.0,
        )
        if res.get("ok"):
            facts_added += 1

    # 2. Candidates HITL — uniquement schéma métier (pas AST importe/définit_*).
    # L'exploration code produisait des milliers de pending inutiles en UI.
    conn = None
    try:
        from world.graph_feed import is_ast_noise_candidate, is_allowed_candidate

        conn = get_connection()
        for cand in knowledge.get("candidates", []):
            try:
                kind = cand.get("kind") or "pair"
                gauche = cand.get("gauche") or ""
                rel = cand.get("rel") or ""
                droite = cand.get("droite") or ""
                if is_ast_noise_candidate(kind, gauche, rel, droite):
                    continue
                # Héritage de classes (subset Court ⊆ Parent) : utile.
                # Pairs métier : whitelist graph_feed. AST importe/définit_* déjà exclus.
                if kind == "subset":
                    if len(gauche) > 64 or len(droite) > 64:
                        continue
                elif not is_allowed_candidate(kind, gauche, rel, droite):
                    continue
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
                        kind,
                        gauche,
                        rel,
                        droite,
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
_CHALLENGES_MAX = int(os.getenv("CODE_CHALLENGES_MAX", "500"))
_CHALLENGES_DAILY_MAX = int(os.getenv("CODE_CHALLENGES_DAILY_MAX", "80"))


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
    import exploration.code_challenges as _cc

    _cc.seed_curriculum()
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
    """Remet la file SQL à pending (sans toucher aux snippets)."""
    import exploration.code_challenges as _cc

    _cc.reset_challenge_statuses()
    state = _load_state()
    state["done_challenges"] = {}
    state["level2_history"] = []
    state["level2_active"] = False
    _save_state(state)
    return challenges_status()


def _challenges_for_sujets(all_c: list[dict], sujets: list[str]) -> list[dict]:
    """Si des sujets sont désignés, ne garde que les challenges dont le sujet matche."""
    if not sujets:
        return list(all_c)
    out = []
    for c in all_c:
        s = str(c.get("sujet") or "").casefold()
        desc = str(c.get("description") or "").casefold()
        pack = str(c.get("pack") or "").casefold()
        lang = str(c.get("langage") or "").casefold()
        if any(t in s or t in desc or t in pack or t in lang for t in sujets):
            out.append(c)
    return out


def _n2_sujets_filter(sujets: list[str]) -> list[str]:
    """N2 n'utilise les sujets que s'ils ciblent du code (sinon curriculum complet).

    Les playbooks métier (organisation/mail/prospection) ne doivent pas
    réduire la file à 0–1 challenge hors sujet.
    """
    if not sujets:
        return []
    codeish = {
        "python", "typescript", "react", "algorithmique", "texte", "structures",
        "utils", "async", "dates", "typing", "derived", "code",
    }
    kept = [s for s in sujets if s in codeish or s.startswith("lang:")]
    return kept


def challenges_status(user_id: str = DEFAULT_USER_ID) -> dict:
    """Retourne l'état du Niveau 2 (challenges + snippets)."""
    import exploration.code_challenges as _cc
    import exploration.snippet_store as _ss

    state = _load_state()
    sujets = _norm_sujets(state.get("sujets"))
    n2_sujets = _n2_sujets_filter(sujets)
    try:
        _cc.seed_curriculum()
    except Exception:
        pass
    all_c = _challenges_for_sujets(_cc.get_all_challenges(), n2_sujets)
    pending = [c for c in all_c if c.get("statut") == "pending"]
    done_n = len(all_c) - len(pending)
    db_stats = _ss.get_challenge_stats(user_id)
    summary = _cc.challenges_summary()
    return {
        "ok": True,
        "level2_enabled": _level2_enabled(),
        "active": bool(state.get("level2_active", False)) and _level2_enabled(),
        "sujets": sujets,
        "n2_sujets": n2_sujets,
        "challenges": {
            "total": len(all_c),
            "pending": len(pending),
            "done": done_n,
            "passed": summary.get("passed", 0),
            "max_difficulte": summary.get("max_difficulte", 1),
        },
        "daily": {
            "count": _cc.get_daily_count(user_id),
            "max": _CHALLENGES_DAILY_MAX,
        },
        "lifetime_max": _CHALLENGES_MAX,
        "snippets": db_stats,
        "recent_history": state.get("level2_history", [])[-10:],
    }


def step_challenge(user_id: str = DEFAULT_USER_ID, challenge_id: str | None = None) -> dict:
    """Résout un challenge : génère, exécute, stocke en mémoire."""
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

    daily = _cc.get_daily_count(user_id)
    if daily >= _CHALLENGES_DAILY_MAX:
        return {
            "ok": False,
            "skipped": True,
            "reason": f"Plafond journalier atteint ({_CHALLENGES_DAILY_MAX}).",
            **_auto_stop_level2(),
        }

    db_stats = _ss.get_challenge_stats(user_id)
    total_done = db_stats.get("passed", 0) + db_stats.get("failed", 0) + db_stats.get("skipped", 0)
    if total_done >= _CHALLENGES_MAX:
        return {
            "ok": False,
            "skipped": True,
            "reason": f"Plafond lifetime atteint ({_CHALLENGES_MAX} challenges).",
            **_auto_stop_level2(),
        }

    sujets = _n2_sujets_filter(_norm_sujets(_load_state().get("sujets")))
    max_d = _cc.current_max_difficulte()
    all_challenges = _challenges_for_sujets(_cc.get_all_challenges(), sujets)
    by_id = {c["id"]: c for c in all_challenges}

    if challenge_id:
        challenge = by_id.get(challenge_id)
        if not challenge:
            # retry by slug
            for c in all_challenges:
                if c.get("slug") == challenge_id:
                    challenge = c
                    break
        if not challenge:
            return {"ok": False, "error": f"Challenge {challenge_id!r} introuvable."}
    else:
        pending = [
            c
            for c in all_challenges
            if c.get("statut") == "pending" and c.get("difficulte", 1) <= max_d
        ]
        if not pending:
            pending = [c for c in all_challenges if c.get("statut") == "pending"]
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
    langage = challenge.get("langage") or "python"
    difficulte = int(challenge.get("difficulte") or 1)

    last_error: str | None = None
    final_verdict = "failed"
    final_code = ""
    attempts = 0

    for attempt in range(1, _MAX_RETRIES + 1):
        attempts = attempt
        gen_result = _cg.generate_code(
            description, assertions, previous_error=last_error, langage=langage
        )
        if not gen_result["ok"] or not gen_result["code"]:
            last_error = gen_result.get("error", "generation echouee")
            continue
        code = gen_result["code"]
        run_result = _cr.run_challenge(
            langage, code, assertions, difficulte=difficulte
        )
        final_code = code
        if run_result["verdict"] == "passed":
            final_verdict = "passed"
            break
        last_error = run_result["stderr"] or run_result["stdout"] or "erreur inconnue"

    verdict_to_store = (
        final_verdict if attempts < _MAX_RETRIES or final_verdict == "passed" else "skipped"
    )
    save_result = _ss.save_snippet(
        user_id=user_id,
        sujet=sujet,
        description=description,
        code=final_code,
        verdict=verdict_to_store,
        erreur=last_error if verdict_to_store != "passed" else None,
        tentatives=attempts,
        langage=langage,
    )
    _cc.mark_challenge(
        challenge["id"],
        statut=verdict_to_store,
        tentatives=attempts,
        snippet_id=save_result.get("id"),
    )
    _cc.bump_daily_count(user_id)

    now_iso = datetime.now().isoformat()
    state = _load_state()
    history = state.get("level2_history", [])
    history.append(
        {
            "challenge_id": challenge["id"],
            "slug": challenge.get("slug"),
            "sujet": sujet,
            "langage": langage,
            "difficulte": difficulte,
            "verdict": verdict_to_store,
            "tentatives": attempts,
            "time": now_iso,
        }
    )
    state["level2_history"] = history[-50:]

    still_pending = [
        c
        for c in _challenges_for_sujets(_cc.get_all_challenges(), sujets)
        if c.get("statut") == "pending"
    ]
    completed = not challenge_id and len(still_pending) == 0
    if completed:
        state["level2_active"] = False
    _save_state(state)

    return {
        "ok": True,
        "challenge_id": challenge["id"],
        "slug": challenge.get("slug"),
        "sujet": sujet,
        "langage": langage,
        "difficulte": difficulte,
        "description": description,
        "verdict": verdict_to_store,
        "tentatives": attempts,
        "snippet_id": save_result.get("id"),
        "db_ok": save_result.get("ok", False),
        "last_error": last_error if verdict_to_store != "passed" else None,
        "completed": completed,
        "active": bool(state.get("level2_active", False)),
    }


def step_challenge_isolated(
    user_id: str = DEFAULT_USER_ID,
    challenge_id: str | None = None,
    *,
    timeout_s: float = 240.0,
) -> dict:
    """Lance step_challenge dans un subprocess (segfault → worker seul)."""
    import subprocess
    import sys

    if os.environ.get("SINDIA_CHALLENGE_WORKER") == "1":
        return step_challenge(user_id=user_id, challenge_id=challenge_id)

    payload = json.dumps(
        {"user_id": user_id, "challenge_id": challenge_id},
        ensure_ascii=False,
    )
    env = {
        **os.environ,
        "SINDIA_CHALLENGE_WORKER": "1",
        "LEVEL2_ENABLED": os.getenv("LEVEL2_ENABLED", "1"),
        "PYTHONPATH": str(_BACKEND_DIR)
        + (
            os.pathsep + os.environ["PYTHONPATH"]
            if os.environ.get("PYTHONPATH")
            else ""
        ),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "exploration.challenge_job"],
            input=payload,
            capture_output=True,
            text=True,
            cwd=str(_BACKEND_DIR),
            timeout=timeout_s,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": f"challenge worker timeout ({timeout_s}s)",
            "isolated": True,
        }
    if proc.returncode < 0:
        return {
            "ok": False,
            "error": f"challenge worker signal {-proc.returncode} (segfault?)",
            "isolated": True,
            "stderr": (proc.stderr or "")[-800:],
        }
    line = (proc.stdout or "").strip().splitlines()
    if not line:
        return {
            "ok": False,
            "error": "challenge worker stdout vide",
            "isolated": True,
            "stderr": (proc.stderr or "")[-800:],
            "returncode": proc.returncode,
        }
    try:
        out = json.loads(line[-1])
    except json.JSONDecodeError as e:
        return {
            "ok": False,
            "error": f"challenge worker bad json: {e}",
            "isolated": True,
            "raw": line[-1][:400],
        }
    if isinstance(out, dict):
        out["isolated"] = True
        return out
    return {"ok": False, "error": "réponse worker invalide", "isolated": True}
