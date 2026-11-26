"""Générateur de code multi-langage via LLM local (Niveau 2)."""

from __future__ import annotations

import os
import re

_CODER_MODEL = (
    os.getenv("CODER_MODEL")
    or os.getenv("LLM_MODEL_CODE")
    or "qwen2.5-coder:7b"
)
_LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
_LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")

_CODE_BLOCK_RE = re.compile(
    r"```(?:python|typescript|tsx|ts|javascript|js)?\s*\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


def _lang_label(lang: str) -> tuple[str, str]:
    lang_l = (lang or "python").lower()
    if lang_l in ("typescript", "ts", "react"):
        return "TypeScript", "typescript"
    if lang_l in ("javascript", "js"):
        return "JavaScript", "javascript"
    return "Python", "python"


def _build_prompt(
    description: str,
    assertions: str,
    previous_error: str | None = None,
    *,
    langage: str = "python",
) -> str:
    label, fence = _lang_label(langage)
    lines = [
        f"Tu es un assistant {label} expert. Réponds UNIQUEMENT avec un bloc de code {label}.",
        "N'ajoute aucune explication, aucun commentaire en dehors du code.",
        "",
        f"Tâche : {description}",
        "",
        "Ton code sera évalué avec ces assertions :",
        f"```{fence}",
        assertions,
        "```",
    ]
    if langage.lower() in ("typescript", "ts", "react", "javascript", "js"):
        lines += [
            "",
            "Exporte les fonctions au niveau module (function name() ou const name =).",
            "N'utilise pas import/require externes.",
        ]
    if previous_error:
        lines += [
            "",
            "Ton code précédent a échoué avec l'erreur suivante :",
            "```",
            previous_error[:800],
            "```",
            "Corrige ton implémentation en tenant compte de cette erreur.",
        ]
    lines += [
        "",
        f"Réponds maintenant avec uniquement le code (bloc ```{fence} ... ```).",
    ]
    return "\n".join(lines)


def _extract_code_from_response(response_text: str, langage: str = "python") -> str | None:
    m = _CODE_BLOCK_RE.search(response_text)
    if m:
        return m.group(1).strip()
    text = response_text.strip()
    lang_l = langage.lower()
    if lang_l in ("typescript", "ts", "react", "javascript", "js"):
        if "function " in text or "const " in text or "export " in text:
            return text
    if text.startswith("def ") or text.startswith("import ") or "def " in text or "class " in text:
        return text
    return None


def generate_code(
    description: str,
    assertions: str,
    previous_error: str | None = None,
    *,
    langage: str = "python",
) -> dict:
    """Génère un snippet via le LLM local."""
    try:
        from openai import OpenAI  # type: ignore
        from input.ollama_runtime import ensure_mode

        ensure_mode("code")
        client = OpenAI(base_url=_LLM_BASE_URL, api_key=_LLM_API_KEY)
        prompt = _build_prompt(
            description, assertions, previous_error, langage=langage
        )
        resp = client.chat.completions.create(
            model=_CODER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1024,
            timeout=20,
        )
        raw = resp.choices[0].message.content or ""
        code = _extract_code_from_response(raw, langage=langage)
        if code:
            return {
                "ok": True,
                "code": code,
                "raw_response": raw,
                "model": _CODER_MODEL,
                "error": None,
            }
        return {
            "ok": False,
            "code": None,
            "raw_response": raw,
            "model": _CODER_MODEL,
            "error": "Aucun bloc de code trouvé dans la réponse du LLM.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "code": None,
            "raw_response": "",
            "model": _CODER_MODEL,
            "error": str(exc),
        }
