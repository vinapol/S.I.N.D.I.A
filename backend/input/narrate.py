"""Reformulation naturelle des résultats tools (plus de phrases préfabriquées)."""

from __future__ import annotations

import json
from typing import Any

from input.models import client_for
from input.persona import PERSONA_PROMPT

NARRATE_SYSTEM = """
Tu es la voix de S.I.N.D.I.A, pour Symbolic Inference Network Deterministic Intelligence Assistant.
Tu réponds à l'utilisateur en français, tutoiement, phrases courtes et naturelles.
Interdit : jargon technique, symboles ∈ ⊆, noms d'intents/tools, listes à puces robotiques,
formules toutes faites du type « C'est noté », « Voici ce que j'ai », « Relation notée ».
Tu t'appuies UNIQUEMENT sur le JSON « résultat outil » fourni. N'invente aucun fait.
Si le résultat est vide ou en échec, dis-le simplement et clairement.
"""


def _sanitize(result: dict[str, Any]) -> dict[str, Any]:
    """Retire les replies préfabriquées avant narration."""
    out = {k: v for k, v in result.items() if k not in {"reply", "message"}}
    # Limite la taille pour le prompt
    data = out.get("data")
    if isinstance(data, list):
        slim = []
        for row in data[:8]:
            if isinstance(row, dict):
                slim.append(
                    {
                        k: row[k]
                        for k in (
                            "content", "tags", "score", "child", "parent",
                            "element", "set_name", "belongs", "op", "result",
                            "left", "right", "name", "domain", "codomain",
                            "rel_name", "left_el", "right_el",
                            "title", "url", "snippet", "query",
                        )
                        if k in row and row[k] is not None
                    }
                )
            else:
                slim.append(row)
        out["data"] = slim
    return out


def narrate(
    user_message: str,
    *,
    task: str | None,
    result: dict[str, Any],
) -> str:
    client, model = client_for("chitchat")
    payload = {
        "outil": task,
        "ok": bool(result.get("ok")),
        "données": _sanitize(result),
    }
    try:
        r = client.chat.completions.create(
            model=model,
            temperature=0.5,
            messages=[
                {"role": "system", "content": PERSONA_PROMPT},
                {"role": "system", "content": NARRATE_SYSTEM},
                {
                    "role": "system",
                    "content": "Résultat outil (JSON) :\n"
                    + json.dumps(payload, ensure_ascii=False, default=str),
                },
                {"role": "user", "content": user_message},
            ],
        )
        text = (r.choices[0].message.content or "").strip()
        return text or "…"
    except Exception as e:
        # Dernier recours minimal (pas une phrase marketing)
        return str(result.get("error") or e)
