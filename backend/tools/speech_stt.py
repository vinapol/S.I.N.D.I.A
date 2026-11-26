"""Speech-to-text — Whisper local/API si dispo.

``whisper_speech`` et ``speech_text`` partagent la même implémentation.
Backends (dans l'ordre) :
  1. HTTP OpenAI-compatible ``/v1/audio/transcriptions`` (WHISPER_BASE_URL + clé)
  2. CLI ``whisper`` si installé
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from tools.file_ops import _guard, _resolve

_AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}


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
    hdrs = {"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "SINDIA-stt"}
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
    bin_name = shutil.which("whisper")
    if not bin_name:
        return {"ok": False, "error": "CLI whisper absente"}
    cmd = [bin_name, str(path), "--output_format", "txt", "--output_dir", str(path.parent)]
    if language:
        cmd.extend(["--language", language])
    model = os.getenv("WHISPER_CLI_MODEL", "base")
    cmd.extend(["--model", model])
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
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


def _stt(
    *,
    user_id: str,
    tool: str,
    path: str | None,
    query: str | None,
    language: str | None,
) -> dict[str, Any]:
    p, err = _resolve_audio(user_id, path, query)
    if err or p is None:
        return {"ok": False, "error": err or "chemin invalide"}

    lang = (language or os.getenv("WHISPER_LANGUAGE") or "").strip() or None
    attempts: list[str] = []

    http = _transcribe_http(p, language=lang)
    if http.get("ok"):
        text = http["text"]
        return {
            "ok": True,
            "tool": tool,
            "path": str(p),
            "backend": http.get("backend"),
            "chars": len(text),
            "summary": text[:240] + ("…" if len(text) > 240 else ""),
            "data": [{"title": p.name, "path": str(p), "text": text}],
            "user_id": user_id,
        }
    attempts.append(str(http.get("error")))

    cli = _transcribe_cli(p, language=lang)
    if cli.get("ok"):
        text = cli["text"]
        return {
            "ok": True,
            "tool": tool,
            "path": str(p),
            "backend": cli.get("backend"),
            "chars": len(text),
            "summary": text[:240] + ("…" if len(text) > 240 else ""),
            "data": [{"title": p.name, "path": str(p), "text": text}],
            "user_id": user_id,
        }
    attempts.append(str(cli.get("error")))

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


def whisper_speech(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Transcrit un audio via Whisper (API ou CLI)."""
    return _stt(
        user_id=user_id,
        tool="whisper_speech",
        path=path,
        query=query,
        language=language,
    )


def speech_text(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Alias générique speech→texte (même moteur que whisper_speech)."""
    return _stt(
        user_id=user_id,
        tool="speech_text",
        path=path,
        query=query,
        language=language,
    )
