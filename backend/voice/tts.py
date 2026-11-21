"""Couche VOICE — synthèse vocale Pocket TTS (Kyutai).

Transforme le texte de sortie de SINDIA (result.reply) en fichier WAV.
Modèle local 100M params, 100 % CPU, aucun LLM : l'appel est déterministe.
Le modèle et les états de voix sont gardés en mémoire (import → premier
appel lent, appels suivants plus rapides qu'en temps réel).

Env (backend/.env) :
  TTS_ENABLED=1       0 pour désactiver sans désinstaller (réponse ok=False)
  TTS_LANGUAGE=french
  TTS_VOICE=estelle   nom prédéfini, chemin .wav/.safetensors, ou hf://…
  TTS_QUANTIZE=0      int8 dynamique CPU (plus lent à charger, empreinte moindre)
  TTS_MAX_CHARS=600   coupe le texte avant synthèse (garde-fou latence)
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

TTS_ENABLED = os.getenv("TTS_ENABLED", "1") == "1"
TTS_LANGUAGE = os.getenv("TTS_LANGUAGE", "french")
TTS_VOICE = os.getenv("TTS_VOICE", "estelle")
TTS_QUANTIZE = os.getenv("TTS_QUANTIZE", "0") == "1"
TTS_MAX_CHARS = int(os.getenv("TTS_MAX_CHARS", "600"))
# Réverb « IA de bord » (JARVIS/FRIDAY) : 0 = sèche, 0.25 par défaut. Max 0.6.
TTS_REVERB = min(max(float(os.getenv("TTS_REVERB", "0.25")), 0.0), 0.6)
# Prosodie plate : 0 = intonation naturelle, 1 = f0 totalement plate. Default 0.85.
TTS_FLAT = min(max(float(os.getenv("TTS_FLAT", "0.85")), 0.0), 1.0)

OUTPUT_DIR = Path(
    os.getenv("TTS_OUTPUT_DIR", str(Path(__file__).parent.parent / "data" / "tts"))
)

# /tts/audio/{nom} — uniquement les WAV générés ici
_FILENAME_RE = re.compile(r"^[a-f0-9-]{36}\.wav$")

_MARKDOWN_RE = re.compile(r"[*_`#>|]")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_SYMBOL_RE = re.compile(r"[∈∉⊆⊇∪∩∖×→]")

_model = None
_voice_states: dict[str, dict] = {}


def _clean_text(text: str) -> str:
    """Texte → lisible à voix haute (sans markdown, URLs ni symboles mathématiques).

    Les URLs et retours à la ligne cassent le découpage en phrases de
    pocket-tts : sans frontières de ponctuation, des blocs entiers dépassent
    la taille max d'un chunk de génération et le modèle saute des mots
    (perçus comme le début des phrases avalé). Chaque retour à la ligne
    devient donc une vraie fin de phrase.
    """
    out = _LINK_RE.sub(r"\1", text or "")
    out = _URL_RE.sub(" ", out)
    out = _UUID_RE.sub(" ", out)
    out = _CJK_RE.sub(" ", out)
    out = _MARKDOWN_RE.sub("", out)
    out = _SYMBOL_RE.sub(" ", out)
    out = re.sub(r"\s*\n+\s*", lambda m: " " if m.string[max(0, m.start() - 1)] in ":;,–—" else ". ", out)
    out = re.sub(r"[.\s]{3,}", ". ", out)
    return out.strip()[:TTS_MAX_CHARS]


def _get_model():
    global _model
    if _model is None:
        from pocket_tts import TTSModel

        _model = TTSModel.load_model(language=TTS_LANGUAGE, quantize=TTS_QUANTIZE)
    return _model


def _voice_state(voice: str) -> dict:
    if voice not in _voice_states:
        _voice_states[voice] = _get_model().get_state_for_audio_prompt(voice)
    return _voice_states[voice]


def _flatten_prosody(audio, sample_rate: int):
    """Aplatit la courbe de hauteur (f0) via le vocoder WORLD.

    L'enveloppe spectrale (timbre) est conservée ; seule la mélodie parlée
    est compressée vers sa moyenne → débit posé, voix « machine calme ».
    amount = TTS_FLAT : 0 naturel, 1 strictement monotone.
    """
    import numpy as np
    try:
        import pyworld
    except ImportError:
        return audio

    x = np.ascontiguousarray(np.asarray(audio, dtype=np.float64).squeeze())
    if x.ndim != 1 or x.size < sample_rate // 10:
        return x

    f0, t = pyworld.harvest(x, sample_rate, f0_floor=60.0, f0_ceil=400.0)
    voiced = f0 > 0
    if voiced.sum() < 10:
        return x
    f0_moy = float(f0[voiced].mean())
    new_f0 = np.where(voiced, (1.0 - TTS_FLAT) * f0 + TTS_FLAT * f0_moy, 0.0)

    spec = pyworld.cheaptrick(x, f0, t, sample_rate)
    ap = pyworld.d4c(x, f0, t, sample_rate)
    y = pyworld.synthesize(new_f0, spec, ap, sample_rate)

    peak = float(np.abs(y).max()) if y.size else 0.0
    if peak > 0.95:
        y *= 0.95 / peak
    return y


def _add_reverb(audio, sample_rate: int):
    """Réverbération Schroeder (4 peignes + 2 all-pass), pure numpy/scipy.

    Léger et déterministe — donne l'aspect « voix dans une pièce métallique »
    des IA de type JARVIS/FRIDAY sans modèle supplémentaire.
    """
    import numpy as np
    from scipy.signal import lfilter

    x = np.asarray(audio, dtype=np.float64)
    y = np.zeros_like(x)
    for d_ms, g in ((29.7, 0.77), (37.1, 0.76), (41.1, 0.75), (43.7, 0.74)):
        d = max(1, round(sample_rate * d_ms / 1000))
        a = np.zeros(d + 1)
        a[0], a[d] = 1.0, -g
        y += lfilter([1.0], a, x)
    y /= 4.0
    for d_ms, g in ((5.0, 0.7), (1.7, 0.7)):
        d = max(1, round(sample_rate * d_ms / 1000))
        b = np.zeros(d + 1)
        a = np.zeros(d + 1)
        b[0], b[d] = -g, 1.0
        a[0], a[d] = 1.0, -g
        y = lfilter(b, a, y)
    out = x * (1.0 - TTS_REVERB) + y * TTS_REVERB
    peak = float(np.abs(out).max()) if out.size else 0.0
    if peak > 0.95:
        out *= 0.95 / peak
    return out.astype(x.dtype)


def speak(text: str, voice: str | None = None) -> dict:
    """Texte → { ok, audio_url, sample_rate } ou { ok: False, error }."""
    if not TTS_ENABLED:
        return {"ok": False, "error": "TTS disabled (TTS_ENABLED=0)"}

    text = _clean_text(text)
    if not text:
        return {"ok": False, "error": "texte vide après nettoyage"}

    import numpy as np
    import scipy.io.wavfile as wavfile

    try:
        model = _get_model()
        state = _voice_state(voice or TTS_VOICE)
        audio = model.generate_audio(state, text)
        if hasattr(audio, "detach"):
            audio = audio.detach().cpu().numpy()
        if TTS_FLAT > 0:
            audio = _flatten_prosody(audio, model.sample_rate)
        if TTS_REVERB > 0:
            audio = _add_reverb(audio, model.sample_rate)
        # PCM 16 bits : certains navigateurs ne lisent pas les WAV float32
        audio = np.clip(audio, -1.0, 1.0)
        audio = (audio * 32767).astype(np.int16)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4()}.wav"
        wavfile.write(OUTPUT_DIR / name, model.sample_rate, audio)
    except Exception as e:
        return {"ok": False, "error": f"tts failed: {e}"}

    return {"ok": True, "audio": name, "audio_url": f"/tts/audio/{name}"}


def resolve_audio_path(name: str) -> Path | None:
    """Retourne le chemin du WAV demandé, None si le nom est invalide ou absent."""
    if not _FILENAME_RE.match(name):
        return None
    path = OUTPUT_DIR / name
    return path if path.is_file() else None
