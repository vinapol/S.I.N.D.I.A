"""Création réelle de fichiers depuis le chat (pas seulement un fence)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from core.identity import DEFAULT_USER_ID

_EXT_LANG = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".md": "markdown",
    ".txt": "text",
    ".json": "json",
    ".css": "css",
    ".html": "html",
    ".sh": "bash",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".csv": "csv",
}

_PATH_RE = re.compile(
    r"(?i)(?:fichier|script|module|dans|vers|sous)?\s*"
    r"[«\"'`(]?(~/[\w./\-]+|/[\w./\-]+|[\w./\-]+\.(?:py|txt|md|json|ts|tsx|js|jsx|css|html|csv|sh|yml|yaml|toml))[»\"'`)]?"
)

_KIND_HINT = re.compile(
    r"(?i)\b("
    r"python|\.py|script\s+py|"
    r"texte|\.txt|markdown|\.md|"
    r"typescript|\.tsx?|javascript|\.jsx?|"
    r"json|\.json|bash|\.sh|shell"
    r")\b"
)

_CONTENT_SPLIT = re.compile(
    r"(?i)\s+(?:avec|contenant|qui\s+(?:contient|fait|affiche|calcule)|"
    r":\s*|—\s*|-\s+)\s*"
)


def _active_root(user_id: str) -> Path | None:
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id)
        if not proj or (proj.get("kind") or "code") == "pro":
            return None
        root = proj.get("root_path")
        if not root:
            return None
        p = Path(root)
        return p if p.is_dir() else None
    except Exception:
        return None


def _default_name(message: str) -> str:
    m = _KIND_HINT.search(message or "")
    raw = (m.group(1) if m else "").casefold()
    if "py" in raw or "python" in raw:
        return "script.py"
    if "tsx" in raw:
        return "component.tsx"
    if "ts" in raw or "typescript" in raw:
        return "module.ts"
    if "js" in raw or "javascript" in raw:
        return "script.js"
    if "md" in raw or "markdown" in raw:
        return "notes.md"
    if "json" in raw:
        return "data.json"
    if "sh" in raw or "bash" in raw or "shell" in raw:
        return "run.sh"
    return "notes.txt"


def extract_path_and_hint(message: str) -> tuple[str | None, str]:
    """Retourne (chemin relatif ou absolu, reste de la demande = hint contenu)."""
    msg = (message or "").strip()
    path = None
    m = _PATH_RE.search(msg)
    if m:
        path = m.group(1).strip().rstrip(".,;:)")
    hint = msg
    if path:
        hint = msg.replace(path, " ", 1)
    hint = re.sub(
        r"(?i)^\s*(?:cr[ée](?:[ée]z?|er|[ée])|g[ée]n[èe]re|fais|fait|[ée]cris?|"
        r"sauvegarde)\s+(?:moi\s+)?(?:un\s+|le\s+|nouveau\s+)?(?:fichier|script|module)\s*",
        "",
        hint,
    ).strip(" :,—-")
    parts = _CONTENT_SPLIT.split(hint, maxsplit=1)
    if len(parts) > 1 and parts[-1].strip():
        hint = parts[-1].strip(" «»\"'")
    return path, hint


def resolve_write_path(user_id: str, path: str | None, message: str) -> Path:
    """Chemin absolu sous projet actif si relatif, sinon cwd / home."""
    raw = (path or "").strip() or _default_name(message)
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p
    root = _active_root(user_id)
    if root is not None:
        return (root / p).resolve()
    # hors projet : ~/Documents/sindia-files
    base = Path.home() / "Documents" / "sindia-files"
    return (base / p).resolve()


_LLM_CONTENT_TIMEOUT = float(os.getenv("FILE_CREATE_LLM_TIMEOUT", "20"))


def _py_fallback(hint: str, message: str) -> str:
    note = (hint or message).replace("\n", " ")[:120]
    return (
        '"""Généré par SINDIA."""\n\n'
        f"# Demande : {note}\n\n"
        "def main() -> None:\n"
        '    print("hello")\n\n'
        'if __name__ == "__main__":\n'
        "    main()\n"
    )


def _llm_content(
    message: str, path: Path, hint: str, *, user_id: str = DEFAULT_USER_ID
) -> str:
    ext = path.suffix.lstrip(".").lower() or "txt"
    lang = _EXT_LANG.get("." + ext, ext)
    try:
        from openai import OpenAI
        from input.ollama_runtime import ensure_mode

        ensure_mode("code")
        model = (
            os.getenv("CODER_MODEL")
            or os.getenv("LLM_MODEL_CODE")
            or os.getenv("LLM_MODEL")
            or "qwen2.5-coder:7b"
        )
        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            api_key=os.getenv("LLM_API_KEY", "ollama"),
        )
        prior_block = ""
        try:
            from world.code_prior import build_code_prior, prior_prompt_block

            prior_block = prior_prompt_block(
                build_code_prior(user_id, message), max_chars=1500
            )
        except Exception:
            prior_block = ""
        prompt = (
            "Tu génères le contenu COMPLET d'un fichier à créer sur disque.\n"
            "Réponds UNIQUEMENT avec le contenu du fichier, sans explication, "
            "sans balises markdown sauf si le fichier est du markdown.\n"
            f"Chemin : {path.name}\n"
            f"Type/langage : {lang}\n"
            f"Demande utilisateur : {message}\n"
            f"Précision contenu : {hint or '(aucune — contenu minimal utile)'}\n"
        )
        if prior_block:
            prompt += (
                f"\nContexte projet / leçons / briques (inspire-toi, "
                f"ne colle pas de journal) :\n{prior_block}\n"
            )
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2500,
            timeout=_LLM_CONTENT_TIMEOUT,
        )
        raw = (resp.choices[0].message.content or "").strip()
        fence = re.search(r"```(?:\w+)?\s*\n(.*?)```", raw, re.S)
        return (fence.group(1) if fence else raw).strip() + "\n"
    except Exception as exc:
        # Fallback déterministe minimal (LLM lent / down → ne pas bloquer le chat)
        if ext == "py":
            return _py_fallback(hint, message)
        if ext in ("txt", "md"):
            body = hint or message
            return f"{body.strip()}\n"
        return f"# Généré par SINDIA ({exc})\n{hint or message}\n"


def _template_python(hint: str, message: str) -> str | None:
    """Squelettes déterministes pour demandes code courantes (sans LLM)."""
    src = f"{hint or ''} {message or ''}".casefold()
    if re.search(r"occur+ence|compter|count", src) and re.search(
        r"\bmot|word|liste\b", src
    ):
        return (
            '"""Compte les occurrences d\'un mot dans une liste."""\n\n'
            "from collections import Counter\n\n\n"
            "def compter_occurrences(mots: list[str], cible: str) -> int:\n"
            '    """Nombre d\'occurrences de ``cible`` dans ``mots``."""\n'
            "    return sum(1 for m in mots if m == cible)\n\n\n"
            "def compter_tout(mots: list[str]) -> dict[str, int]:\n"
            "    return dict(Counter(mots))\n\n\n"
            "def main() -> None:\n"
            '    mots = ["chat", "chien", "chat", "oiseau", "chat"]\n'
            '    cible = "chat"\n'
            "    n = compter_occurrences(mots, cible)\n"
            '    print(f"{cible!r} apparaît {n} fois")\n'
            '    print("Totaux :", compter_tout(mots))\n\n\n'
            'if __name__ == "__main__":\n'
            "    main()\n"
        )
    return None


_CODE_SNIPPET_RE = re.compile(
    r"(?x)^\s*(?:"
    r"print\s*\(.*\)|"
    r"(?:def|class|async\s+def)\s+\w+|"
    r"(?:import|from)\s+\w+|"
    r"(?:const|let|var|function|export)\s+\w+|"
    r"console\.(?:log|error|warn)\s*\(.*\)|"
    r"echo\s+.|"
    r"[A-Za-z_]\w*\s*=\s*.+"
    r")\s*$"
)


def _looks_like_code_snippet(h: str) -> bool:
    """True si le hint est déjà du code collable (pas une consigne FR)."""
    t = (h or "").strip()
    if not t or len(t) > 800:
        return False
    if "\n" in t and not re.search(
        r"(?i)\b(qui\s+fait|fonction|classe|impl[ée]mente|compter)\b", t
    ):
        # multi-ligne sans consigne → snippet
        return True
    return bool(_CODE_SNIPPET_RE.match(t))


def _direct_content(hint: str, *, path: Path | None = None) -> str | None:
    """Si le hint est déjà le contenu (court, pas une consigne), l'utiliser tel quel."""
    h = (hint or "").strip()
    if not h:
        return None
    # consignes / code demandé → laisser le LLM / template
    if re.search(
        r"(?i)\b(qui\s+(?:fait|calcule|affiche)|fonction|classe|script|programme|"
        r"impl[ée]mente|g[ée]n[èe]re|calcule|affiche|compter|code)\b",
        h,
    ):
        return None
    ext = (path.suffix if path else "").lower()
    # fichiers code : accepter un snippet explicite (ex. print(1)), sinon LLM
    if ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".sh"}:
        if _looks_like_code_snippet(h):
            return h.rstrip() + "\n"
        return None
    if len(h) > 4000:
        return h[:4000] + "\n"
    # phrase courte type « acheter du pain » / texte libre
    if "\n" in h or len(h) < 280:
        return h.rstrip() + "\n"
    return None


def handle_create_file(
    user_id: str,
    message: str,
    *,
    path: str | None = None,
    content: str | None = None,
) -> dict[str, Any]:
    """Parse la demande, génère le contenu si besoin, écrit le fichier, confirme."""
    from tools.file_ops import create_file

    extracted, hint = extract_path_and_hint(message)
    target = resolve_write_path(user_id, path or extracted, message)

    body = (content or "").strip()
    # Ne jamais écrire la consigne utilisateur comme corps de fichier code
    if body and body.strip() == (message or "").strip():
        body = ""
    if not body:
        templ = (
            _template_python(hint, message)
            if target.suffix.lower() == ".py"
            else None
        )
        if templ:
            body = templ
        else:
            direct = _direct_content(hint, path=target)
            body = (
                direct
                if direct is not None
                else _llm_content(message, target, hint, user_id=user_id)
            )

    out = create_file(user_id=user_id, path=str(target), content=body)
    if not out.get("ok"):
        return {
            "ok": False,
            "reply": f"Impossible d'écrire `{target}` : {out.get('error') or 'échec'}",
            "source": "file_create",
            **out,
        }

    ext = target.suffix.lower()
    lang = _EXT_LANG.get(ext, ext.lstrip(".") or "text")
    preview = body if len(body) <= 2500 else body[:2500] + "\n…\n"
    root = _active_root(user_id)
    where = (
        f"sous le projet actif (`{root}`)"
        if root and str(target).startswith(str(root))
        else "sur le disque"
    )
    reply = (
        f"Fichier créé {where} :\n`{target}` ({out.get('bytes', 0)} octets).\n\n"
        f"```{lang}\n{preview.rstrip()}\n```"
    )
    try:
        from session.projects import get_active_project
        from world.graph_feed import feed_from_code_apply
        from world.loop_learn import record_outcome

        proj = get_active_project(user_id)
        try:
            feed_from_code_apply(
                user_id,
                path=str(target),
                project_name=(proj or {}).get("name"),
                project_id=(proj or {}).get("id"),
            )
        except Exception:
            pass
        try:
            from world.code_learn import learn_from_context

            learn_from_context(
                user_id,
                ok=True,
                message=str(message or ""),
                path=str(target),
                project_name=(proj or {}).get("name"),
            )
        except Exception:
            pass
        record_outcome(
            user_id,
            "code",
            {
                "ok": True,
                "action": "création",
                "path": str(target),
                "note": f"{out.get('bytes', 0)} octets",
            },
            project_id=(proj or {}).get("id"),
        )
    except Exception:
        pass
    return {
        "ok": True,
        "reply": reply,
        "path": str(target),
        "bytes": out.get("bytes"),
        "source": "file_create",
        "deterministic": False,
    }
