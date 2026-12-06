"""Assemblage de snippets prouvés → proposition de code HITL.

Boucle : plan → sélection RAG/lexicale → squelette LLM → (apply) → test_cmd → retry.
Fonctionne avec la banque N2 même partielle (meilleure au fur et à mesure des passed).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from session.code_edit import (
    _PENDING,
    _format_proposal_reply,
    _guess_path,
    _safe_under_root,
    apply_pending,
    run_project_tests,
)


def is_compose_utterance(message: str) -> bool:
    m = (message or "").casefold()
    keys = (
        "assemble",
        "assembl",
        "compose",
        "en utilisant tes snippets",
        "avec tes snippets",
        "à partir des snippets",
        "a partir des snippets",
        "génère un module",
        "genere un module",
        "crée une feature",
        "cree une feature",
        "construis ",
        "build a ",
        "wire les snippets",
        "agencer",
        "agencement",
    )
    return any(k in m for k in keys)


def _llm_json(prompt: str, *, max_tokens: int = 800) -> dict[str, Any] | None:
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
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=max_tokens,
            timeout=45,
        )
        raw = (resp.choices[0].message.content or "").strip()
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            return None
        return json.loads(m.group(0))
    except Exception:
        return None


def _llm_code(prompt: str, *, max_tokens: int = 2500) -> str:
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
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.15,
            max_tokens=max_tokens,
            timeout=90,
        )
        raw = resp.choices[0].message.content or ""
        m = re.search(r"```(?:\w+)?\s*\n(.*?)```", raw, re.S)
        return (m.group(1) if m else raw).strip()
    except Exception as exc:
        return f"# Erreur génération compose : {exc}\n"


def _heuristic_plan(message: str) -> list[dict[str, str]]:
    """Plan minimal sans LLM si le modèle est down."""
    q = (message or "").strip()
    steps = [
        {"id": "core", "goal": q, "query": q},
    ]
    # Indices FR/EN fréquents → sous-requêtes
    hints = [
        ("tri", "trier liste"),
        ("sort", "sort list"),
        ("mail", "email validate"),
        ("date", "parse date"),
        ("dict", "dictionnaire"),
        ("hook", "react state"),
        ("fetch", "http fetch"),
        ("group", "groupBy"),
        ("unique", "unique array"),
    ]
    for needle, query in hints:
        if needle in q.casefold():
            steps.append({"id": needle, "goal": query, "query": query})
    # dédup
    seen = set()
    out = []
    for s in steps:
        k = s["query"].casefold()
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out[:5]


def plan_composition(message: str) -> list[dict[str, str]]:
    prompt = (
        "Tu planifies l'assemblage de code à partir de petites fonctions déjà prouvées.\n"
        "Réponds UNIQUEMENT avec un JSON :\n"
        '{"steps":[{"id":"s1","goal":"...","query":"mots clés pour retrouver un snippet"}]}\n'
        "3 à 5 steps max. query en français ou anglais, court.\n"
        f"Demande utilisateur : {message}\n"
    )
    data = _llm_json(prompt)
    steps = (data or {}).get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not steps:
        return _heuristic_plan(message)
    out = []
    for i, s in enumerate(steps[:5]):
        if not isinstance(s, dict):
            continue
        out.append(
            {
                "id": str(s.get("id") or f"s{i+1}"),
                "goal": str(s.get("goal") or s.get("query") or message)[:200],
                "query": str(s.get("query") or s.get("goal") or message)[:120],
            }
        )
    return out or _heuristic_plan(message)


def _boost_from_compose_recipes(user_id: str, query: str) -> list[str]:
    """Ids de snippets liés par une recette A⊕B acceptée (lecture SQL).

    Score = similarité hypothèse + poids graphe COMPOSE (A ∪ B ⇒ C).
    """
    try:
        from db import get_connection
        from core.relations_store import list_compose
        from world.code_syntax import extract_tags

        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT id::text AS id, snippet_a::text AS snippet_a,
                       snippet_b::text AS snippet_b, hypothesis
                FROM code_compose_recipes
                WHERE user_id = %s AND statut = 'accepted'
                ORDER BY decided_at DESC NULLS LAST, created_at DESC
                LIMIT 30
                """,
                (user_id,),
            ).fetchall()
        finally:
            conn.close()
        recipes = []
        for r in rows or []:
            if isinstance(r, dict):
                recipes.append(r)
            else:
                recipes.append(
                    {
                        "id": r[0],
                        "snippet_a": r[1],
                        "snippet_b": r[2],
                        "hypothesis": r[3],
                    }
                )
        if not recipes:
            return []
        q = (query or "").casefold()
        q_tags = set(extract_tags(query or "", langage="python", limit=10))
        poids_by_recipe: dict[str, float] = {}
        try:
            for c in list_compose(user_id, limit=100):
                rid = c.get("recipe_id")
                if rid:
                    poids_by_recipe[str(rid)] = float(c.get("poids") or 1.0)
                hit = sum(
                    1
                    for t in (c.get("left_el"), c.get("right_el"), c.get("result"))
                    if t in q_tags
                )
                if hit and rid:
                    poids_by_recipe[str(rid)] = max(
                        poids_by_recipe.get(str(rid), 0),
                        float(c.get("poids") or 1.0) + hit,
                    )
        except Exception:
            pass

        scored = []
        for r in recipes:
            hyp = (r.get("hypothesis") or "").casefold()
            lex = sum(1 for w in q.split() if len(w) > 2 and w in hyp)
            gp = float(poids_by_recipe.get(str(r.get("id") or ""), 0.0))
            scored.append((lex * 2 + gp, r))
        scored.sort(key=lambda x: -x[0])
        ids: list[str] = []
        for _, r in scored[:3]:
            for k in ("snippet_a", "snippet_b"):
                sid = r.get(k)
                if sid and sid not in ids:
                    ids.append(str(sid))
        if ids:
            return ids
        r0 = recipes[0]
        return [str(x) for x in (r0.get("snippet_a"), r0.get("snippet_b")) if x]
    except Exception:
        return []


def select_snippets_for_plan(
    user_id: str, steps: list[dict[str, str]], *, per_step: int = 1
) -> list[dict[str, Any]]:
    from exploration.snippet_store import find_matching_snippets, list_snippets

    picked: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1) recettes causales acceptées (A⊕B déjà prouvé)
    q0 = (steps[0].get("query") or steps[0].get("goal") or "") if steps else ""
    boost_ids = _boost_from_compose_recipes(user_id, q0)
    if boost_ids:
        bank = list_snippets(user_id=user_id, verdict="passed", limit=80).get("snippets") or []
        by_id = {str(s.get("id")): s for s in bank}
        for sid in boost_ids:
            hit = by_id.get(sid)
            if hit and sid not in seen:
                seen.add(sid)
                item = dict(hit)
                item["_step_id"] = "compose-causal"
                item["_step_goal"] = "recette A⊕B acceptée"
                picked.append(item)

    for step in steps:
        hits = find_matching_snippets(
            user_id, step.get("query") or step.get("goal") or "", limit=per_step, min_score=1
        )
        for h in hits:
            sid = str(h.get("id"))
            if sid in seen:
                continue
            seen.add(sid)
            item = dict(h)
            item["_step_id"] = step.get("id")
            item["_step_goal"] = step.get("goal")
            picked.append(item)
    # fallback : large net sur la demande entière
    if not picked and steps:
        for h in find_matching_snippets(
            user_id, steps[0].get("goal") or "", limit=3, min_score=1
        ):
            sid = str(h.get("id"))
            if sid not in seen:
                seen.add(sid)
                picked.append(dict(h))
    return picked


def _snippet_catalog(snippets: list[dict[str, Any]]) -> str:
    blocks = []
    for i, s in enumerate(snippets, 1):
        lang = s.get("langage") or "python"
        blocks.append(
            f"### Brique {i} (sujet={s.get('sujet')}, step={s.get('_step_id')})\n"
            f"Description : {s.get('description')}\n"
            f"```{lang}\n{s.get('code') or ''}\n```\n"
        )
    return "\n".join(blocks) if blocks else "(aucun snippet passed en mémoire — génère prudemment)"


def compose_proposal(
    user_id: str,
    message: str,
    *,
    path: str | None = None,
    previous_error: str | None = None,
) -> dict[str, Any]:
    """Planifie, sélectionne des snippets, génère une proposition HITL."""
    from session.projects import get_active_project

    proj = get_active_project(user_id)
    if not proj:
        return {
            "ok": False,
            "error": "Aucun projet actif. Enregistre / active un projet d'abord.",
            "reply": "Aucun projet actif — active un projet code dans Workspace → Projet.",
        }
    if (proj.get("kind") or "code") == "pro" or not proj.get("root_path"):
        name = proj.get("name") or "?"
        return {
            "ok": False,
            "error": "projet pro — pas de root",
            "reply": (
                f"Le projet «{name}» est de type pro (métier), sans racine code. "
                "Active un projet kind=code pour composer."
            ),
        }

    root = Path(proj["root_path"])
    steps = plan_composition(message)
    snippets = select_snippets_for_plan(user_id, steps, per_step=1)

    stack = (proj.get("stack") or "fullstack").lower()
    prefer_ts = stack == "react" or "react" in (message or "").casefold() or "tsx" in (
        message or ""
    ).casefold()
    default_lang = "typescript" if prefer_ts else "python"
    ext = "ts" if prefer_ts else "py"

    cand_path = path or _guess_path(message, root) or f"src/composed_feature.{ext}"
    existing = ""
    target = _safe_under_root(root, cand_path)
    if target and target.exists():
        existing = target.read_text(encoding="utf-8")[:6000]

    catalog = _snippet_catalog(snippets)
    err_block = ""
    if previous_error:
        err_block = (
            "\nLe run précédent a échoué avec :\n```\n"
            f"{previous_error[:1200]}\n```\nCorrige en réutilisant les briques.\n"
        )
    learn_block = ""
    try:
        from world.code_prior import build_code_prior, prior_prompt_block

        # snippets déjà dans catalog ; prior = leçons + faits code + projet
        prior = build_code_prior(user_id, message)
        prior = {**prior, "snippets": []}  # évite doublon avec catalog
        block = prior_prompt_block(prior, max_chars=1800)
        if block:
            learn_block = f"\n{block}\n"
    except Exception:
        learn_block = ""

    prompt = (
        f"Tu es un assembleur de code. Langage cible : {default_lang}.\n"
        "Réutilise AU MAXIMUM le code des briques prouvées ci-dessous "
        "(copie/adapte, ne réinvente pas si une brique suffit).\n"
        "Produis UNIQUEMENT le contenu complet d'UN fichier, bloc markdown.\n"
        "Ajoute des imports / glue minimaux pour que les briques travaillent ensemble.\n"
        f"Projet : {proj.get('name')} (stack={stack})\n"
        f"Fichier cible : {cand_path}\n"
        f"Demande : {message}\n"
        f"Plan : {json.dumps(steps, ensure_ascii=False)}\n"
        f"Existant (extrait) :\n```\n{existing}\n```\n"
        f"Briques prouvées :\n{catalog}\n"
        f"{err_block}{learn_block}"
    )
    code = _llm_code(prompt)

    proposal = {
        "user_id": user_id,
        "project_id": proj["id"],
        "root_path": str(root),
        "path": cand_path,
        "old_content": existing,
        "new_content": code,
        "message": message,
        "mode": "compose",
        "plan": steps,
        "snippet_ids": [s.get("id") for s in snippets],
        "snippets_used": [
            {
                "id": s.get("id"),
                "sujet": s.get("sujet"),
                "description": (s.get("description") or "")[:120],
            }
            for s in snippets
        ],
    }
    _PENDING[user_id] = proposal

    plan_lines = "\n".join(
        f"- `{s['id']}` : {s['goal']}" for s in steps
    )
    briques = (
        "\n".join(
            f"- {s.get('sujet')}: {(s.get('description') or '')[:80]}"
            for s in snippets
        )
        or "- (aucun snippet passed — génération libre)"
    )
    hint = (
        f"\n\n**Plan d'assemblage**\n{plan_lines}\n\n"
        f"**Briques rappelées** ({len(snippets)})\n{briques}\n\n"
        "Dis « applique le patch » puis « lance les tests ». "
        "Si ça casse : « réessaie l'assemblage »."
    )
    reply = _format_proposal_reply(cand_path, code, hint)
    return {
        "ok": True,
        "hitl": True,
        "mode": "compose",
        "reply": reply,
        "plan": steps,
        "snippets_used": proposal["snippets_used"],
        "proposal": {
            "path": cand_path,
            "project": proj["name"],
            "has_old": bool(existing),
            "snippet_count": len(snippets),
        },
        "source": "assist:compose",
    }


def retry_compose_after_tests(user_id: str) -> dict[str, Any]:
    """Relance compose en injectant stderr des derniers tests / erreur stockée."""
    prop = _PENDING.get(user_id) or {}
    message = prop.get("message") or "réessaie l'assemblage"
    path = prop.get("path")
    err = prop.get("last_test_error") or prop.get("last_error") or ""
    if not err:
        # tenter un run tests pour capturer l'erreur
        test = run_project_tests(user_id)
        if not test.get("ok"):
            err = test.get("stderr") or test.get("stdout") or test.get("error") or ""
            prop["last_test_error"] = err
            _PENDING[user_id] = {**prop, **(_PENDING.get(user_id) or {})}
    return compose_proposal(user_id, message, path=path, previous_error=err or None)


def apply_and_test(user_id: str) -> dict[str, Any]:
    """Apply HITL puis lance test_cmd ; conserve l'erreur pour retry compose."""
    prev = _PENDING.get(user_id) or {}
    orig_message = str(prev.get("message") or "")
    applied = apply_pending(user_id, skip_learn=True)
    if not applied.get("ok"):
        return {
            "ok": False,
            "reply": applied.get("error") or "échec apply",
            "source": "assist:compose",
        }
    # re-stash meta for retry (apply_pending clears pending)
    meta = {
        "user_id": user_id,
        "path": applied.get("path"),
        "message": orig_message or "réessaie l'assemblage",
        "mode": "compose",
    }
    tests = run_project_tests(user_id)
    try:
        from world.code_learn import learn_from_context
        from session.projects import get_active_project

        proj = get_active_project(user_id) or {}
        learn_from_context(
            user_id,
            ok=bool(tests.get("ok")),
            message=orig_message or str(meta.get("message") or ""),
            path=applied.get("path"),
            project_name=proj.get("name") or applied.get("project_id"),
        )
    except Exception:
        pass
    try:
        from world.loop_learn import record_outcome

        record_outcome(
            user_id,
            "code",
            {
                "ok": bool(tests.get("ok")),
                "action": "apply+test",
                "path": applied.get("path"),
                "tests_ok": bool(tests.get("ok")),
                "note": "tests OK" if tests.get("ok") else "tests en échec",
            },
            project_id=applied.get("project_id"),
        )
    except Exception:
        pass
    if tests.get("ok"):
        try:
            from world.graph_feed import feed_from_code_apply
            from session.projects import get_active_project

            proj = get_active_project(user_id) or {}
            feed_from_code_apply(
                user_id,
                path=applied.get("path"),
                project_name=proj.get("name") or applied.get("project_id"),
                project_id=applied.get("project_id"),
            )
        except Exception:
            pass
        return {
            "ok": True,
            "reply": (
                f"Patch appliqué (`{applied.get('path')}`) et **tests OK**.\n"
                f"```\n{(tests.get('stdout') or '')[-2000:]}\n```"
            ),
            "applied": applied,
            "tests": tests,
            "source": "assist:compose",
        }
    err = tests.get("stderr") or tests.get("stdout") or tests.get("error") or ""
    meta["last_test_error"] = err
    meta["message"] = f"Corrige après échec tests pour `{applied.get('path')}`"
    _PENDING[user_id] = meta
    try:
        from world.tool_request import note_code_failure

        note_code_failure(
            user_id,
            message=orig_message or str(meta.get("message") or ""),
            path=applied.get("path"),
            error=str(err)[:500],
            kind="tests_ko",
        )
    except Exception:
        pass
    return {
        "ok": False,
        "reply": (
            f"Patch appliqué (`{applied.get('path')}`) mais **tests en échec**.\n"
            f"```\n{err[-2500:]}\n```\n"
            "Dis « réessaie l'assemblage » pour une nouvelle proposition "
            "avec cette erreur injectée."
        ),
        "applied": applied,
        "tests": tests,
        "source": "assist:compose",
    }


def handle_compose(user_id: str, message: str) -> dict[str, Any]:
    m = (message or "").casefold()
    if "réessaie" in m or "reessaie" in m or "retry compose" in m:
        return retry_compose_after_tests(user_id)
    if "applique et teste" in m or "apply and test" in m:
        return apply_and_test(user_id)
    return compose_proposal(user_id, message)
