"""Création réelle de fichiers depuis le chat (pas seulement un fence)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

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


def _llm_content(message: str, path: Path, hint: str) -> str:
    ext = path.suffix.lstrip(".").lower() or "txt"
    lang = _EXT_LANG.get("." + ext, ext)
    try:
        from openai import OpenAI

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
        prompt = (
            "Tu génères le contenu COMPLET d'un fichier à créer sur disque.\n"
            "Réponds UNIQUEMENT avec le contenu du fichier, sans explication, "
            "sans balises markdown sauf si le fichier est du markdown.\n"
            f"Chemin : {path.name}\n"
            f"Type/langage : {lang}\n"
            f"Demande utilisateur : {message}\n"
            f"Précision contenu : {hint or '(aucune — contenu minimal utile)'}\n"
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2500,
            timeout=90,
        )
        raw = (resp.choices[0].message.content or "").strip()
        fence = re.search(r"```(?:\w+)?\s*\n(.*?)```", raw, re.S)
        return (fence.group(1) if fence else raw).strip() + "\n"
    except Exception as exc:
        # Fallback déterministe minimal
        if ext == "py":
            note = (hint or message).replace("\n", " ")[:120]
            return (
                '"""Généré par SINDIA."""\n\n'
                f"# Demande : {note}\n\n"
                "def main() -> None:\n"
                '    print("hello")\n\n'
                'if __name__ == "__main__":\n'
                "    main()\n"
            )
        if ext in ("txt", "md"):
            body = hint or message
            return f"{body.strip()}\n"
        return f"# Généré par SINDIA ({exc})\n{hint or message}\n"


def _direct_content(hint: str, *, path: Path | None = None) -> str | None:
    """Si le hint est déjà le contenu (court, pas une consigne), l'utiliser tel quel."""
    h = (hint or "").strip()
    if not h:
        return None
    # consignes / code demandé → laisser le LLM
    if re.search(
        r"(?i)\b(qui\s+(?:fait|calcule|affiche)|fonction|classe|script|programme|"
        r"impl[ée]mente|g[ée]n[èe]re|calcule|affiche)\b",
        h,
    ):
        return None
    # fichiers code : ne pas coller une consigne courte comme corps
    ext = (path.suffix if path else "").lower()
    if ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".sh"}:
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
    if not body:
        direct = _direct_content(hint, path=target)
        body = direct if direct is not None else _llm_content(message, target, hint)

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
        from world.loop_learn import record_outcome

        proj = get_active_project(user_id)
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
