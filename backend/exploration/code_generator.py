"""Générateur de code via LLM local (Niveau 2).

Appelle Ollama avec le modèle `qwen2.5-coder:7b` (ou configurable via env
`CODER_MODEL`) pour produire un snippet Python à partir d'une description
et d'un bloc d'assertions.

Ce module est UNIQUEMENT utilisé pour le Niveau 2 (errance active) ;
toutes les autres parties du système restent 100% déterministes.
"""

from __future__ import annotations

import os
import re

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# CODER_MODEL prioritaire ; fallback LLM_MODEL_CODE (même convention que le chat)
_CODER_MODEL = (
    os.getenv("CODER_MODEL")
    or os.getenv("LLM_MODEL_CODE")
    or "qwen2.5-coder:7b"
)
_LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
_LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")

# Regex pour extraire le premier bloc ```python...``` de la réponse LLM
_CODE_BLOCK_RE = re.compile(
    r"```(?:python)?\s*\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


def _build_prompt(description: str, assertions: str, previous_error: str | None = None) -> str:
    """Construit le prompt pour le générateur de code."""
    lines = [
        "Tu es un assistant Python expert. Réponds UNIQUEMENT avec un bloc de code Python.",
        "N'ajoute aucune explication, aucun commentaire en dehors du code.",
        "",
        f"Tâche : {description}",
        "",
        "Ton code sera évalué avec ces assertions :",
        "```python",
        assertions,
        "```",
    ]
    if previous_error:
        lines += [
            "",
            "⚠️  Ton code précédent a échoué avec l'erreur suivante :",
            "```",
            previous_error[:800],  # Tronquer pour ne pas saturer le contexte
            "```",
            "Corrige ton implémentation en tenant compte de cette erreur.",
        ]
    lines += [
        "",
        "Réponds maintenant avec uniquement le code Python (bloc ```python ... ```).",
    ]
    return "\n".join(lines)


def _extract_code_from_response(response_text: str) -> str | None:
    """Extrait le premier bloc de code Python de la réponse du LLM."""
    m = _CODE_BLOCK_RE.search(response_text)
    if m:
        return m.group(1).strip()
    # Fallback : si toute la réponse ressemble à du code Python, on l'accepte
    text = response_text.strip()
    if text.startswith("def ") or text.startswith("import ") or "def " in text:
        return text
    return None


def generate_code(
    description: str,
    assertions: str,
    previous_error: str | None = None,
) -> dict:
    """Génère un snippet Python via le LLM local.

    Returns:
        {
            "ok": bool,
            "code": str | None,     # snippet extrait
            "raw_response": str,    # réponse brute du LLM
            "model": str,
            "error": str | None,    # message d'erreur si ok=False
        }
    """
    try:
        # Import tardif pour ne pas rendre le module entier dépendant d'openai
        from openai import OpenAI  # type: ignore

        client = OpenAI(base_url=_LLM_BASE_URL, api_key=_LLM_API_KEY)
        prompt = _build_prompt(description, assertions, previous_error)

        resp = client.chat.completions.create(
            model=_CODER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,       # Faible température = plus déterministe
            max_tokens=512,
            timeout=30,
        )
        raw = resp.choices[0].message.content or ""
        code = _extract_code_from_response(raw)

        if code:
            return {
                "ok": True,
                "code": code,
                "raw_response": raw,
                "model": _CODER_MODEL,
                "error": None,
            }
        else:
            return {
                "ok": False,
                "code": None,
                "raw_response": raw,
                "model": _CODER_MODEL,
                "error": "Aucun bloc de code Python trouvé dans la réponse du LLM.",
            }

    except Exception as exc:
        return {
            "ok": False,
            "code": None,
            "raw_response": "",
            "model": _CODER_MODEL,
            "error": str(exc),
        }
