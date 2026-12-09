"""LLM → JSON de relations symboliques (sans persistance)."""

from __future__ import annotations

import json
import re

from input.models import client_for

EXTRACT_PROMPT = """
Tu extrais UNIQUEMENT des relations d'ensembles depuis le texte.
JSON valide, sans markdown :
{
  "subsets": [{"child":"...","parent":"..."}],
  "instances": [{"element":"...","set_name":"..."}],
  "pairs": [{"rel_name":"...","left_el":"...","right_el":"..."}],
  "decls": [{"name":"...","domain":"...","codomain":"..."}]
}
Règles : symboles courts, minuscules conceptuelles OK ; n'invente rien hors texte ;
listes vides si rien de clair ; max 12 items par liste.
"""


def extract_relations_json(
    text: str,
    *,
    user_id: str | None = None,
    project_id: str | None = None,
) -> dict:
    # user_id requis pour openai_compat (sinon fail-closed Ollama + nom Scaleway → 404)
    client, model = client_for("parse", user_id=user_id, project_id=project_id)
    raw = ""
    try:
        resp = client.chat.completions.create(
            model=model,
            temperature=0,
            max_tokens=1200,
            messages=[
                {"role": "system", "content": EXTRACT_PROMPT},
                {"role": "user", "content": text[:6000]},
            ],
        )
        raw = resp.choices[0].message.content or ""
        data = _parse_json(raw)
    except Exception as e:
        return {"ok": False, "error": f"extract failed: {e}", "raw": raw[:500]}

    if not isinstance(data, dict):
        return {"ok": False, "error": "JSON invalide", "raw": raw[:500]}
    from core.system_relations import filter_extracted_relations

    filtered = filter_extracted_relations(
        {
            "subsets": list(data.get("subsets") or [])[:12],
            "instances": list(data.get("instances") or [])[:12],
            "pairs": list(data.get("pairs") or [])[:12],
            "decls": list(data.get("decls") or [])[:12],
        }
    )
    return {
        "ok": True,
        "subsets": filtered["subsets"],
        "instances": filtered["instances"],
        "pairs": filtered["pairs"],
        "decls": filtered["decls"],
        "dropped_system_pairs": filtered.get("dropped_system_pairs") or [],
        "dropped_system_decls": filtered.get("dropped_system_decls") or [],
    }


def _parse_json(text: str) -> dict:
    """Accepte un objet JSON même si le LLM ajoute du texte / un 2e bloc après."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```.*$", "", t, flags=re.S).strip()
    start = t.find("{")
    if start < 0:
        raise json.JSONDecodeError("pas d'objet JSON", t, 0)
    data, _end = json.JSONDecoder().raw_decode(t[start:])
    if not isinstance(data, dict):
        raise ValueError("JSON non-objet")
    return data
