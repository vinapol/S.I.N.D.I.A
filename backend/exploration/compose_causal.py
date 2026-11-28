"""Causalité d'assemblage : snippet A ⊕ snippet B ⇒ comportement C.

Boucle déterministe (preuve sandbox) :
  1. tire 2 snippets `passed` (même langage)
  2. LLM propose glue + assertions (hypothèse C)
  3. exécute ; si OK → recette `accepted` (+ snippet composé optionnel)
  4. sinon → `failed` / `rejected` après N tentatives

Plus polyvalent que des atomes seuls : on apprend des *recettes* réutilisables.
"""

from __future__ import annotations

import json
import os
import random
import re
from typing import Any

from db import get_connection
from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("COMPOSE_CAUSAL_ACTIVE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
MAX_RETRIES = int(os.getenv("COMPOSE_CAUSAL_RETRIES", "2"))
DAILY_MAX = int(os.getenv("COMPOSE_CAUSAL_DAILY_MAX", "40"))

_SCHEMA_READY = False
_CODE_BLOCK_RE = re.compile(
    r"```(?:python|typescript|tsx|ts|javascript|js)?\s*\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


def ensure_schema(conn: Any | None = None) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS code_compose_recipes (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id TEXT NOT NULL,
                snippet_a UUID NOT NULL,
                snippet_b UUID NOT NULL,
                langage TEXT NOT NULL DEFAULT 'python',
                hypothesis TEXT NOT NULL DEFAULT '',
                assertions TEXT NOT NULL DEFAULT '',
                glue_code TEXT NOT NULL DEFAULT '',
                verdict TEXT NOT NULL DEFAULT 'pending'
                    CHECK (verdict IN ('pending', 'passed', 'failed', 'skipped')),
                tentatives INT NOT NULL DEFAULT 0 CHECK (tentatives >= 0),
                erreur TEXT,
                statut TEXT NOT NULL DEFAULT 'pending'
                    CHECK (statut IN ('pending', 'accepted', 'rejected')),
                occurrences INT NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
                source TEXT NOT NULL DEFAULT 'learn:compose',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                decided_at TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS code_compose_recipes_user_statut_idx
                ON code_compose_recipes (user_id, statut, verdict)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS code_compose_recipes_pair_idx
                ON code_compose_recipes (user_id, snippet_a, snippet_b)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS code_compose_daily (
                user_id TEXT NOT NULL,
                day DATE NOT NULL DEFAULT CURRENT_DATE,
                count INT NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
            """
        )
        conn.commit()
        _SCHEMA_READY = True
    finally:
        if own:
            conn.close()


def is_active() -> bool:
    return ACTIVE


def _daily_count(user_id: str) -> int:
    ensure_schema()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT count FROM code_compose_daily
            WHERE user_id = %s AND day = CURRENT_DATE
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return 0
        return int(row["count"] if isinstance(row, dict) else row[0])
    finally:
        conn.close()


def _bump_daily(user_id: str) -> None:
    ensure_schema()
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO code_compose_daily (user_id, day, count)
            VALUES (%s, CURRENT_DATE, 1)
            ON CONFLICT (user_id, day) DO UPDATE
            SET count = code_compose_daily.count + 1
            """,
            (user_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _pick_pair(user_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Deux snippets passed, même langage, paire pas encore accepted."""
    from exploration.snippet_store import list_snippets

    res = list_snippets(user_id=user_id, verdict="passed", limit=80)
    snips = res.get("snippets") or []
    if len(snips) < 2:
        return None

    by_lang: dict[str, list[dict[str, Any]]] = {}
    for s in snips:
        lang = (s.get("langage") or "python").lower()
        if lang in ("ts", "tsx", "javascript", "js", "react"):
            lang = "typescript"
        by_lang.setdefault(lang, []).append(s)

    ensure_schema()
    conn = get_connection()
    try:
        known = conn.execute(
            """
            SELECT snippet_a::text, snippet_b::text
            FROM code_compose_recipes
            WHERE user_id = %s AND statut = 'accepted'
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    known_pairs: set[tuple[str, str]] = set()
    for r in known:
        a = str(r["snippet_a"] if isinstance(r, dict) else r[0])
        b = str(r["snippet_b"] if isinstance(r, dict) else r[1])
        known_pairs.add(tuple(sorted((a, b))))

    langs = [k for k, v in by_lang.items() if len(v) >= 2]
    # Python d'abord : le glue LLM mélange souvent Py/TS sinon
    langs.sort(key=lambda k: 0 if k == "python" else 1)
    if len(langs) > 1 and random.random() < 0.15:
        random.shuffle(langs)
    for lang in langs:
        pool = list(by_lang[lang])
        random.shuffle(pool)
        for i in range(len(pool)):
            for j in range(i + 1, len(pool)):
                a, b = pool[i], pool[j]
                key = tuple(sorted((str(a["id"]), str(b["id"]))))
                if key in known_pairs:
                    continue
                return a, b
    return None


def _extract_blocks(raw: str) -> tuple[str, str, str]:
    """hypothesis text + glue code + assertions code."""
    blocks = _CODE_BLOCK_RE.findall(raw or "")
    glue = (blocks[0] if blocks else "").strip()
    assertions = (blocks[1] if len(blocks) > 1 else "").strip()
    # hypothesis = texte avant premier fence
    hyp = (raw or "").strip()
    m = re.search(r"```", hyp)
    if m:
        hyp = hyp[: m.start()].strip()
    hyp = re.sub(r"^#+\s*", "", hyp, flags=re.M).strip()
    hyp = hyp.split("\n")[0][:240] if hyp else "composition A⊕B"
    if not glue and raw:
        glue = raw.strip()
    return hyp, glue, assertions


def _propose_composition(a: dict[str, Any], b: dict[str, Any]) -> dict[str, str]:
    lang = (a.get("langage") or "python").lower()
    if lang in ("ts", "tsx", "javascript", "js", "react"):
        lang_label, fence = "TypeScript", "typescript"
    else:
        lang_label, fence = "Python", "python"

    prompt = (
        f"Tu es un assembleur {lang_label}. On te donne DEUX briques déjà prouvées (A et B).\n"
        "Propose une composition A⊕B qui utilise les DEUX, avec un résultat testable C.\n"
        "Contraintes glue :\n"
        f"- Écris UNIQUEMENT du {lang_label} valide (pas d'autre langage).\n"
        "- INLINE le code de A et B dans le glue (pas d'import depuis utils / modules externes).\n"
        "- Une fonction claire + assertions simples sur des littéraux.\n"
        "Réponds STRICTEMENT dans cet ordre :\n"
        "1) Une ligne : hypothèse C (ce que la composition fait).\n"
        f"2) Un bloc ```{fence} avec le code glue (A et B inclus).\n"
        f"3) Un bloc ```{fence} UNIQUEMENT d'assertions / tests qui prouvent C "
        "(assert / console.assert).\n"
        "Pas d'autre texte.\n\n"
        f"### Brique A — {a.get('sujet')}\n{a.get('description')}\n"
        f"```{fence}\n{a.get('code') or ''}\n```\n\n"
        f"### Brique B — {b.get('sujet')}\n{b.get('description')}\n"
        f"```{fence}\n{b.get('code') or ''}\n```\n"
    )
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
            temperature=0.25,
            max_tokens=1800,
            timeout=90,
        )
        raw = resp.choices[0].message.content or ""
    except Exception as exc:
        return {
            "hypothesis": "",
            "glue_code": "",
            "assertions": "",
            "error": str(exc),
        }

    hyp, glue, asserts = _extract_blocks(raw)
    return {
        "hypothesis": hyp,
        "glue_code": glue,
        "assertions": asserts,
        "error": "" if glue and asserts else "blocs glue/assertions manquants",
    }


def _save_recipe(
    *,
    user_id: str,
    a_id: str,
    b_id: str,
    langage: str,
    hypothesis: str,
    assertions: str,
    glue_code: str,
    verdict: str,
    tentatives: int,
    erreur: str | None,
    statut: str,
) -> str | None:
    ensure_schema()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO code_compose_recipes (
                user_id, snippet_a, snippet_b, langage,
                hypothesis, assertions, glue_code,
                verdict, tentatives, erreur, statut, decided_at
            ) VALUES (
                %s, %s::uuid, %s::uuid, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                CASE WHEN %s IN ('accepted', 'rejected') THEN CURRENT_TIMESTAMP ELSE NULL END
            )
            RETURNING id::text
            """,
            (
                user_id,
                a_id,
                b_id,
                langage,
                hypothesis,
                assertions,
                glue_code,
                verdict,
                tentatives,
                erreur,
                statut,
                statut,
            ),
        ).fetchone()
        conn.commit()
        return str(row["id"] if isinstance(row, dict) else row[0]) if row else None
    except Exception:
        conn.rollback()
        return None
    finally:
        conn.close()


def list_recipes(
    user_id: str = DEFAULT_USER_ID,
    *,
    statut: str | None = "accepted",
    limit: int = 30,
) -> dict[str, Any]:
    ensure_schema()
    conn = get_connection()
    try:
        if statut:
            rows = conn.execute(
                """
                SELECT id::text, snippet_a::text, snippet_b::text, langage,
                       hypothesis, verdict, statut, tentatives, occurrences,
                       created_at, decided_at
                FROM code_compose_recipes
                WHERE user_id = %s AND statut = %s
                ORDER BY decided_at DESC NULLS LAST, created_at DESC
                LIMIT %s
                """,
                (user_id, statut, max(1, min(limit, 100))),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id::text, snippet_a::text, snippet_b::text, langage,
                       hypothesis, verdict, statut, tentatives, occurrences,
                       created_at, decided_at
                FROM code_compose_recipes
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (user_id, max(1, min(limit, 100))),
            ).fetchall()
        data = []
        for r in rows:
            if isinstance(r, dict):
                data.append(
                    {
                        "id": r.get("id"),
                        "snippet_a": r.get("snippet_a"),
                        "snippet_b": r.get("snippet_b"),
                        "langage": r.get("langage"),
                        "hypothesis": r.get("hypothesis"),
                        "verdict": r.get("verdict"),
                        "statut": r.get("statut"),
                        "tentatives": r.get("tentatives"),
                        "occurrences": r.get("occurrences"),
                        "created_at": (
                            r["created_at"].isoformat()
                            if r.get("created_at") and hasattr(r["created_at"], "isoformat")
                            else r.get("created_at")
                        ),
                    }
                )
            else:
                data.append(
                    {
                        "id": r[0],
                        "snippet_a": r[1],
                        "snippet_b": r[2],
                        "langage": r[3],
                        "hypothesis": r[4],
                        "verdict": r[5],
                        "statut": r[6],
                        "tentatives": r[7],
                        "occurrences": r[8],
                    }
                )
        return {"ok": True, "data": data, "count": len(data)}
    except Exception as e:
        return {"ok": False, "error": str(e), "data": [], "count": 0}
    finally:
        conn.close()


def status(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    ensure_schema()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT
              COUNT(*) FILTER (WHERE statut = 'accepted') AS accepted,
              COUNT(*) FILTER (WHERE verdict = 'failed') AS failed,
              COUNT(*) FILTER (WHERE statut = 'pending') AS pending,
              COUNT(*) AS total
            FROM code_compose_recipes WHERE user_id = %s
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if isinstance(row, dict):
        stats = {k: int(row.get(k) or 0) for k in ("accepted", "failed", "pending", "total")}
    else:
        stats = {
            "accepted": int(row[0] or 0),
            "failed": int(row[1] or 0),
            "pending": int(row[2] or 0),
            "total": int(row[3] or 0),
        }
    return {
        "ok": True,
        "active": is_active(),
        "daily": {"count": _daily_count(user_id), "max": DAILY_MAX},
        "recipes": stats,
    }


def step(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    """Un essai A⊕B⇒C. À appeler depuis le scheduler (idéalement isolé)."""
    if not is_active():
        return {
            "ok": False,
            "skipped": True,
            "reason": "COMPOSE_CAUSAL_ACTIVE=0",
        }

    daily = _daily_count(user_id)
    if daily >= DAILY_MAX:
        return {
            "ok": False,
            "skipped": True,
            "reason": f"plafond journalier compose ({DAILY_MAX})",
        }

    pair = _pick_pair(user_id)
    if not pair:
        return {
            "ok": True,
            "skipped": True,
            "reason": "pas assez de snippets passed distincts (besoin ≥ 2 même langage)",
        }

    a, b = pair
    lang = (a.get("langage") or "python").lower()
    _bump_daily(user_id)

    last_err: str | None = None
    hyp = glue = asserts = ""
    attempts = 0
    verdict = "failed"

    from exploration.code_runner import run_challenge

    for attempt in range(1, MAX_RETRIES + 1):
        attempts = attempt
        prop = _propose_composition(a, b)
        if prop.get("error") and not prop.get("glue_code"):
            last_err = prop["error"]
            continue
        hyp = prop["hypothesis"]
        glue = prop["glue_code"]
        asserts = prop["assertions"]
        if not glue or not asserts:
            last_err = prop.get("error") or "glue/assertions vides"
            continue
        run = run_challenge(lang, glue, asserts, difficulte=2)
        if run.get("verdict") == "passed":
            verdict = "passed"
            last_err = None
            break
        last_err = run.get("stderr") or run.get("stdout") or "échec"
        # injecte l'erreur au tour suivant via previous_error dans le prompt
        # (simplifié : on retente à froid ; suffisant pour MVP)

    statut = "accepted" if verdict == "passed" else (
        "rejected" if attempts >= MAX_RETRIES else "pending"
    )
    if verdict != "passed" and attempts >= MAX_RETRIES:
        verdict = "skipped"

    recipe_id = _save_recipe(
        user_id=user_id,
        a_id=str(a["id"]),
        b_id=str(b["id"]),
        langage=lang,
        hypothesis=hyp or "composition",
        assertions=asserts,
        glue_code=glue,
        verdict=verdict if verdict != "skipped" else "skipped",
        tentatives=attempts,
        erreur=last_err,
        statut=statut,
    )

    snippet_id = None
    if verdict == "passed" and glue:
        from exploration.snippet_store import save_snippet

        saved = save_snippet(
            user_id=user_id,
            sujet="compose",
            description=hyp or f"compose {a.get('sujet')}+{b.get('sujet')}",
            code=glue,
            verdict="passed",
            erreur=None,
            tentatives=attempts,
            langage=lang,
        )
        snippet_id = saved.get("id")

    graph_learn: dict[str, Any] | None = None
    try:
        from world.compose_graph import learn_recipe

        graph_learn = learn_recipe(
            user_id,
            ok=(statut == "accepted"),
            code_a=str(a.get("code") or ""),
            code_b=str(b.get("code") or ""),
            glue=glue or "",
            hypothesis=hyp or "",
            langage=lang,
            recipe_id=recipe_id,
            occurrences=1,
        )
    except Exception as exc:
        graph_learn = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "recipe_id": recipe_id,
        "snippet_a": a.get("id"),
        "snippet_b": b.get("id"),
        "sujet_a": a.get("sujet"),
        "sujet_b": b.get("sujet"),
        "langage": lang,
        "hypothesis": hyp,
        "verdict": verdict,
        "statut": statut,
        "tentatives": attempts,
        "last_error": last_err if statut != "accepted" else None,
        "composed_snippet_id": snippet_id,
        "causal": statut == "accepted",
        "graph": graph_learn,
    }


def step_isolated(user_id: str = DEFAULT_USER_ID, timeout_s: float = 240.0) -> dict[str, Any]:
    """Subprocess : un crash natif ne tue pas uvicorn."""
    import subprocess
    import sys
    from pathlib import Path

    if os.environ.get("SINDIA_COMPOSE_WORKER") == "1":
        return step(user_id=user_id)

    backend = Path(__file__).resolve().parent.parent
    env = {
        **os.environ,
        "SINDIA_COMPOSE_WORKER": "1",
        "COMPOSE_CAUSAL_ACTIVE": os.getenv("COMPOSE_CAUSAL_ACTIVE", "1"),
        "PYTHONPATH": str(backend)
        + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "exploration.compose_job"],
            input=json.dumps({"user_id": user_id}),
            capture_output=True,
            text=True,
            cwd=str(backend),
            timeout=timeout_s,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"compose worker timeout ({timeout_s}s)", "isolated": True}
    if proc.returncode < 0:
        return {
            "ok": False,
            "error": f"compose worker signal {-proc.returncode}",
            "isolated": True,
            "stderr": (proc.stderr or "")[-600:],
        }
    lines = (proc.stdout or "").strip().splitlines()
    if not lines:
        return {
            "ok": False,
            "error": "compose worker stdout vide",
            "isolated": True,
            "stderr": (proc.stderr or "")[-600:],
        }
    try:
        out = json.loads(lines[-1])
    except json.JSONDecodeError as e:
        return {"ok": False, "error": f"bad json: {e}", "isolated": True}
    if isinstance(out, dict):
        out["isolated"] = True
        return out
    return {"ok": False, "error": "réponse invalide", "isolated": True}
