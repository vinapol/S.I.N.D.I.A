"""Speech-to-text — Whisper local/API si dispo.

``whisper_speech`` et ``speech_text`` partagent la même implémentation.
Backends (dans l'ordre) :
  1. HTTP OpenAI-compatible ``/v1/audio/transcriptions`` (WHISPER_BASE_URL + clé)
  2. CLI ``whisper`` si installé (sous-processus — jamais dans uvicorn)

Par défaut, l'appel outil/API passe par ``tools.stt_job`` (process isolé) pour
éviter qu'un abort malloc (`free(): corrupted unsorted chunks`) tue l'API.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from tools.file_ops import _guard, _resolve

_AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}

# Isolation process (défaut ON). STT_ISOLATE=0 uniquement pour debug local.
_STT_ISOLATE = os.getenv("STT_ISOLATE", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
# Coupe le STT sans toucher au reste de l'API.
_STT_ENABLED = os.getenv("STT_ENABLED", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
# CLI whisper charge souvent torch → rester opt-in via isolation ; désactivable.
_STT_ALLOW_CLI = os.getenv("STT_ALLOW_CLI", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
# Interdit formellement openai-whisper / faster-whisper dans le process appelant
# sauf STT_ALLOW_INPROCESS=1 (dangereux : heap natif).
_STT_ALLOW_INPROCESS = os.getenv("STT_ALLOW_INPROCESS", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

_BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _resolve_audio(user_id: str, path: str | None, query: str | None) -> tuple[Path | None, str | None]:
    raw = (path or query or "").strip()
    if not raw:
        return None, "path (ou query) vers un fichier audio requis"
    p = _resolve(raw, user_id=user_id)
    err = _guard(p)
    if err:
        return None, err
    if not p.is_file():
        return None, f"fichier introuvable : {p}"
    if p.suffix.casefold() not in _AUDIO_EXT:
        return None, f"extension audio attendue {sorted(_AUDIO_EXT)}, reçu {p.suffix}"
    return p, None


def _transcribe_http(path: Path, *, language: str | None) -> dict[str, Any]:
    base = (os.getenv("WHISPER_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "").rstrip("/")
    key = (os.getenv("WHISPER_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    if not base:
        # Ollama n'expose pas STT ; endpoint OpenAI standard optionnel
        return {"ok": False, "error": "WHISPER_BASE_URL non configuré"}
    url = base + "/audio/transcriptions"
    if not url.startswith("http"):
        return {"ok": False, "error": "WHISPER_BASE_URL invalide"}

    boundary = "----SindiaWhisperBoundary"
    fields = [("model", os.getenv("WHISPER_MODEL", "whisper-1"))]
    if language:
        fields.append(("language", language))
    body = b""
    for name, val in fields:
        body += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
            f"{val}\r\n"
        ).encode()
    data = path.read_bytes()
    body += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
        f"filename=\"{path.name}\"\r\nContent-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    hdrs = {"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "Sindia-stt"}
    if key:
        hdrs["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=body, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            raw = resp.read().decode("utf-8")
            payload = json.loads(raw) if raw else {}
            text = payload.get("text") if isinstance(payload, dict) else str(payload)
            return {"ok": True, "text": (text or "").strip(), "backend": "http"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}: {e.read()[:300]!r}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _transcribe_cli(path: Path, *, language: str | None) -> dict[str, Any]:
    if not _STT_ALLOW_CLI:
        return {"ok": False, "error": "CLI whisper désactivée (STT_ALLOW_CLI=0)"}
    bin_name = shutil.which("whisper")
    if not bin_name:
        return {"ok": False, "error": "CLI whisper absente"}
    cmd = [bin_name, str(path), "--output_format", "txt", "--output_dir", str(path.parent)]
    if language:
        cmd.extend(["--language", language])
    model = os.getenv("WHISPER_CLI_MODEL", "base")
    cmd.extend(["--model", model])
    try:
        # Déjà hors process Python API si appelé via stt_job ; timeout dur.
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "whisper CLI: timeout 600s"}
    except Exception as e:
        return {"ok": False, "error": f"whisper CLI: {e}"}
    out_txt = path.with_suffix(".txt")
    if not out_txt.exists():
        # openai-whisper nomme parfois stem.ext.txt
        candidates = list(path.parent.glob(path.stem + "*.txt"))
        if not candidates:
            return {"ok": False, "error": "sortie whisper introuvable"}
        out_txt = candidates[0]
    text = out_txt.read_text(encoding="utf-8", errors="replace").strip()
    return {"ok": True, "text": text, "backend": "cli"}


def _transcribe_inprocess(_path: Path, *, language: str | None) -> dict[str, Any]:
    """Chemin volontairement désactivé : lib whisper/torch dans uvicorn = crash heap."""
    if not _STT_ALLOW_INPROCESS:
        return {
            "ok": False,
            "error": (
                "STT in-process interdit (STT_ALLOW_INPROCESS=0). "
                "Configure WHISPER_BASE_URL ou la CLI `whisper`."
            ),
        }
    # Garde-fou : même si opt-in, on refuse d'importer dans ce module
    # pour ne pas polluer le process parent si STT_ISOLATE=0 par erreur.
    return {
        "ok": False,
        "error": (
            "Import whisper/torch refusé dans speech_stt "
            f"(language={language!r}). Utilise HTTP/CLI isolés."
        ),
    }


def _ok_payload(
    *,
    tool: str,
    path: Path,
    text: str,
    backend: str | None,
    user_id: str,
) -> dict[str, Any]:
    return {
        "ok": True,
        "tool": tool,
        "path": str(path),
        "backend": backend,
        "chars": len(text),
        "summary": text[:240] + ("…" if len(text) > 240 else ""),
        "data": [{"title": path.name, "path": str(path), "text": text}],
        "user_id": user_id,
    }


def _stt(
    *,
    user_id: str,
    tool: str,
    path: str | None,
    query: str | None,
    language: str | None,
) -> dict[str, Any]:
    """Implémentation directe (appelée par stt_job ou si STT_ISOLATE=0)."""
    if not _STT_ENABLED:
        return {"ok": False, "error": "STT disabled (STT_ENABLED=0)", "tool": tool}

    p, err = _resolve_audio(user_id, path, query)
    if err or p is None:
        return {"ok": False, "error": err or "chemin invalide", "tool": tool}

    lang = (language or os.getenv("WHISPER_LANGUAGE") or "").strip() or None
    attempts: list[str] = []

    http = _transcribe_http(p, language=lang)
    if http.get("ok"):
        return _ok_payload(
            tool=tool,
            path=p,
            text=str(http["text"]),
            backend=str(http.get("backend") or "http"),
            user_id=user_id,
        )
    attempts.append(str(http.get("error")))

    cli = _transcribe_cli(p, language=lang)
    if cli.get("ok"):
        return _ok_payload(
            tool=tool,
            path=p,
            text=str(cli["text"]),
            backend=str(cli.get("backend") or "cli"),
            user_id=user_id,
        )
    attempts.append(str(cli.get("error")))

    # Jamais de whisper Python ici — résultat explicite si quelqu'un force le chemin.
    banned = _transcribe_inprocess(p, language=lang)
    attempts.append(str(banned.get("error")))

    return {
        "ok": False,
        "error": (
            "Aucun backend STT disponible. Configure WHISPER_BASE_URL "
            "(+ WHISPER_API_KEY) ou installe la CLI `whisper`. "
            f"Détails: {' | '.join(attempts)}"
        ),
        "path": str(p),
        "tool": tool,
    }


def _stt_isolated(
    *,
    user_id: str,
    tool: str,
    path: str | None,
    query: str | None,
    language: str | None,
) -> dict[str, Any]:
    """Lance tools.stt_job hors process API (crash natif → worker seul)."""
    payload = json.dumps(
        {
            "user_id": user_id,
            "tool": tool,
            "path": path,
            "query": query,
            "language": language,
        }
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(_BACKEND_ROOT)
        + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
        # Le worker exécute _stt directement ; pas besoin de ré-isoler.
        "STT_ISOLATE": "0",
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "tools.stt_job"],
            input=payload,
            capture_output=True,
            text=True,
            cwd=str(_BACKEND_ROOT),
            timeout=660,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "stt worker timeout (660s)", "tool": tool}
    except Exception as e:
        return {"ok": False, "error": f"stt worker spawn failed: {e}", "tool": tool}

    if proc.returncode != 0 and not (proc.stdout or "").strip():
        err = (proc.stderr or f"exit {proc.returncode}").strip()
        # exit <0 → signal (SIGABRT=-6, SIGSEGV=-11) : heap natif typique
        if proc.returncode < 0:
            return {
                "ok": False,
                "error": (
                    f"stt worker tué par signal {-proc.returncode} "
                    f"(crash natif probable). stderr: {err[:400]}"
                ),
                "tool": tool,
            }
        return {"ok": False, "error": f"stt worker failed: {err[:500]}", "tool": tool}

    line = (proc.stdout or "").strip().splitlines()
    if not line:
        err = (proc.stderr or "stdout vide").strip()
        return {"ok": False, "error": f"stt worker failed: {err[:500]}", "tool": tool}
    try:
        out = json.loads(line[-1])
    except json.JSONDecodeError as e:
        return {"ok": False, "error": f"stt worker bad json: {e}", "tool": tool}
    if not isinstance(out, dict):
        return {"ok": False, "error": "stt worker: réponse invalide", "tool": tool}
    return out


def whisper_speech(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Transcrit un audio via Whisper (API ou CLI), isolé par défaut."""
    kwargs = dict(
        user_id=user_id,
        tool="whisper_speech",
        path=path,
        query=query,
        language=language,
    )
    try:
        if _STT_ISOLATE:
            return _stt_isolated(**kwargs)
        return _stt(**kwargs)
    except Exception as e:
        return {"ok": False, "error": f"whisper_speech failed: {e}", "tool": "whisper_speech"}


def speech_text(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Alias générique speech→texte (même moteur que whisper_speech)."""
    kwargs = dict(
        user_id=user_id,
        tool="speech_text",
        path=path,
        query=query,
        language=language,
    )
    try:
        if _STT_ISOLATE:
            return _stt_isolated(**kwargs)
        return _stt(**kwargs)
    except Exception as e:
        return {"ok": False, "error": f"speech_text failed: {e}", "tool": "speech_text"}
