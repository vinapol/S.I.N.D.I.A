"""Génère une petite banque d'écoute FRIDAY / JARVIS (WAV dans data/tts/bank/).

Usage :
  cd backend && PYTHONPATH=. ../.venv/bin/python -m voice.bank_samples
"""

from __future__ import annotations

import os
from pathlib import Path

PHRASES = [
    "Bonjour. Systèmes en ligne. Que puis-je faire pour vous ?",
    "Snippet validé. La fonction compter occurrences est disponible.",
    "Attention. La mémoire vive dépasse quatre-vingts pour cent.",
    "Consolidation terminée. Aucune proposition en attente.",
    "Compris. Je lance un tour d'exploration de code.",
]


def main() -> None:
    # Forcer les profils via env avant import lourd
    root = Path(__file__).resolve().parent.parent / "data" / "tts" / "bank"
    root.mkdir(parents=True, exist_ok=True)

    for profile, voice in (("friday", "ff_siwis"), ("jarvis", "bm_george")):
        os.environ["TTS_PROFILE"] = profile
        os.environ["TTS_VOICE"] = voice
        # Recharger le module avec le profil voulu
        import importlib
        import voice.tts as tts

        importlib.reload(tts)
        for i, phrase in enumerate(PHRASES, 1):
            res = tts.speak(phrase, voice=voice)
            if not res.get("ok"):
                print(f"FAIL {profile} #{i}: {res.get('error')}")
                continue
            src = tts.OUTPUT_DIR / res["audio"]
            dest = root / f"{profile}_{i:02d}.wav"
            dest.write_bytes(src.read_bytes())
            print(f"OK {dest.name} ({voice})")


if __name__ == "__main__":
    main()
