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
            voice = t._piper_voice_basename(voice)
            audio, sr = t._generate_piper(text, voice)
            out = t._write_wav_processed(audio, sr, "piper", voice)
        elif engine == "kokoro":
            audio, sr = t._generate_audio(text, voice)
            out = t._write_wav_processed(audio, sr, "kokoro", voice)
        elif engine == "xtts":
            # Défense : ref absente → piper local (jamais edge). Erreur propre si modèle absent.
            if not t.TTS_VOICE_REF.is_file():
                t._warn_xtts_fallback_once()
                pvoice = voice
                if not pvoice or pvoice in ("friday_clone",) or pvoice == t.TTS_VOICE:
                    pvoice = t._piper_voice_default()
                pvoice = t._resolve_voice(pvoice)
                try:
                    pvoice = t._piper_voice_basename(pvoice)
                except ValueError:
                    out = {"ok": False, "error": "voix piper invalide"}
                elif not t._piper_onnx_ready(pvoice):
                    print(
                        f"[tts] ERROR: TTS_VOICE_REF={t.TTS_VOICE_REF} "
                        f"piper={pvoice} dir={t.PIPER_MODELS_DIR}",
                        file=sys.stderr,
                    )
                    out = {"ok": False, "error": t._CLIENT_ERR_XTTS_PIPER}
                else:
                    audio, sr = t._generate_piper(text, pvoice)
                    out = t._write_wav_processed(audio, sr, "piper", pvoice)
                    out["fallback_from"] = "xtts"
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
