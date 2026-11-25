"""Worker TTS isolé — un crash ONNX/torch ne doit pas tuer uvicorn."""

from __future__ import annotations

import json
import sys


def main() -> int:
    req = json.load(sys.stdin)
    from voice import tts as t

    engine = str(req.get("engine") or "")
    text = str(req.get("text") or "")
    voice = str(req.get("voice") or "")
    try:
        if engine == "piper":
            audio, sr = t._generate_piper(text, voice)
            out = t._write_wav_processed(audio, sr, "piper", voice)
        elif engine == "kokoro":
            audio, sr = t._generate_audio(text, voice)
            out = t._write_wav_processed(audio, sr, "kokoro", voice)
        elif engine == "xtts":
            if not t.TTS_VOICE_REF.is_file():
                out = {
                    "ok": False,
                    "error": f"référence voix absente : {t.TTS_VOICE_REF}",
                }
            else:
                from voice.xtts_engine import synthesize_to_file

                t.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                import uuid

                name = f"{uuid.uuid4()}.wav"
                synthesize_to_file(
                    text,
                    speaker_wav=t.TTS_VOICE_REF,
                    out_path=t.OUTPUT_DIR / name,
                    language=t.TTS_XTTS_LANG,
                )
                out = {
                    "ok": True,
                    "audio": name,
                    "audio_url": f"/tts/audio/{name}",
                    "voice": voice,
                    "profile": t.TTS_PROFILE,
                    "engine": "xtts",
                    "lang_code": t.TTS_XTTS_LANG,
                    "voice_ref": str(t.TTS_VOICE_REF),
                }
        else:
            out = {"ok": False, "error": f"engine non isolé: {engine}"}
    except Exception as e:
        out = {"ok": False, "error": f"tts failed: {e}"}

    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
