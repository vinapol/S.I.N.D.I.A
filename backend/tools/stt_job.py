"""Worker STT isolé — un crash whisper/native ne doit pas tuer uvicorn."""

from __future__ import annotations

import json
import sys


def main() -> int:
    req = json.load(sys.stdin)
    try:
        from dotenv import load_dotenv
        from pathlib import Path

        load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    except Exception:
        pass

    # Évite la récursion : le worker exécute le chemin direct, pas _stt_isolated.
    from tools import speech_stt as stt

    out = stt._stt(
        user_id=str(req.get("user_id") or "default"),
        tool=str(req.get("tool") or "whisper_speech"),
        path=req.get("path"),
        query=req.get("query"),
        language=req.get("language"),
    )
    if not isinstance(out, dict):
        out = {"ok": False, "error": "stt worker: réponse invalide"}
    sys.stdout.write(json.dumps(out, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
