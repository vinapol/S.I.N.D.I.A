"""Couche VOICE — synthèse vocale Kokoro (hexgrad, 82M params).

Transforme le texte de sortie de SINDIA (result.reply) en fichier WAV.
Modèle local, 100 % CPU, aucun LLM : l'appel est déterministe. Le pipeline
et le modèle sont gardés en mémoire (import → premier appel lent, appels
suivants quasi temps réel). Les poids (~300 Mo) sont téléchargés de HF au
premier appel.

Env (backend/.env) :
  TTS_ENABLED=1       0 pour désactiver sans désinstaller (réponse ok=False)
  TTS_LANGUAGE=french informatif (Kokoro : pipeline(lang_code) fixe)
  TTS_VOICE=bf_emma   voix Kokoro (bf_* = britannique, af_* = américaine…)
  TTS_QUANTIZE=0      sans objet avec Kokoro (conservé pour compat .env)
  TTS_MAX_CHARS=600   coupe le texte avant synthèse (garde-fou latence)

Profil vocal (chaînage du signal) :
  TTS_PROFILE=""      vide = chaîne de base (réverbe 0.25, son brut Kokoro)
  TTS_PROFILE=friday  assistant de bord : débit régulier et légèrement
                      accéléré, EQ propre, compression légère, réverbe
                      très discrète — never « animatrice radio ».
  Chaque sous-paramètre reste surdéfinissable individuellement :
  TTS_TEMPO, TTS_EQ, TTS_COMPRESS, TTS_PUNCT, TTS_REVERB.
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
TTS_VOICE = os.getenv("TTS_VOICE", "bf_emma")
TTS_QUANTIZE = os.getenv("TTS_QUANTIZE", "0") == "1"
TTS_MAX_CHARS = int(os.getenv("TTS_MAX_CHARS", "600"))
# Profil vocal : "" (historique) ou "friday" — définit les défauts ci-dessous.
TTS_PROFILE = os.getenv("TTS_PROFILE", "").strip().lower()
_PROF_FRIDAY = TTS_PROFILE == "friday"


def _p(env_key: str, default: str) -> str:
    """Valeur d'un sous-paramètre : env personnel > défaut du profil."""
    v = os.getenv(env_key)
    if v is None or v == "":
        return default
    return v


# Réverb « IA de bord » : 0 = sèche ; FRIDAY = 0.07 (salle très sèche, jamais caverne).
TTS_REVERB = min(
    max(float(_p("TTS_REVERB", "0.07" if _PROF_FRIDAY else "0.25")), 0.0), 0.6
)
# Tempo : ≥ 1 accélère (paramètre natif Kokoro). FRIDAY = 1.06 → débit régulier.
TTS_TEMPO = min(max(float(_p("TTS_TEMPO", "1.06" if _PROF_FRIDAY else "1.0")), 0.8), 1.5)
# EQ éclaircissement (FRIDAY) : coupe-bas 90 Hz, -2,5 dB à 3 kHz, +2 dB à 5 kHz.
TTS_EQ = _p("TTS_EQ", "1" if _PROF_FRIDAY else "0") == "1"
# Compression légère (FRIDAY) : volume constant, sans pics ni chutes.
TTS_COMPRESS = _p("TTS_COMPRESS", "1" if _PROF_FRIDAY else "0") == "1"
# Ponctuation chirurgicale (FRIDAY) : « ! » et « … » → point, pas d'émotion jouée.
TTS_PUNCT = _p("TTS_PUNCT", "1" if _PROF_FRIDAY else "0") == "1"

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
_pipeline = None
_voice_states: dict[str, dict] = {}


_PUNCT_EXCL_RE = re.compile(r"[!¡]+")
_PUNCT_ELLIPSIS_RE = re.compile(r"…|\.\.\.+")


def _clean_text(text: str) -> str:
    """Texte → lisible à voix haute (sans markdown, URLs ni symboles mathématiques).

    Les URLs et retours à la ligne cassent le découpage en phrases de
    pocket-tts : sans frontières de ponctuation, des blocs entiers dépassent
    la taille max d'un chunk de génération et le modèle saute des mots
    (perçus comme le début des phrases avalé). Chaque retour à la ligne
    devient donc une vraie fin de phrase.

    Profil FRIDAY (TTS_PUNCT) : ponctuation chirurgicale — les « ! » et
    « … » deviennent des points secs, le moteur n'a jamais à « jouer » une
    émotion.
    """
    out = _LINK_RE.sub(r"\1", text or "")
    out = _URL_RE.sub(" ", out)
    out = _UUID_RE.sub(" ", out)
    out = _CJK_RE.sub(" ", out)
    out = _MARKDOWN_RE.sub("", out)
    out = _SYMBOL_RE.sub(" ", out)
    if TTS_PUNCT:
        out = _PUNCT_EXCL_RE.sub(" .", out)
        out = _PUNCT_ELLIPSIS_RE.sub(" .", out)
    out = re.sub(r"\s*\n+\s*", lambda m: " " if m.string[max(0, m.start() - 1)] in ":;,–—" else ". ", out)
    out = re.sub(r"[.\s]{3,}", ". ", out)
    return out.strip()[:TTS_MAX_CHARS]


def _get_pipeline():
    """KPipeline Kokoro ; lang_code « b » = anglais britannique (voix bf_*)."""
    global _pipeline
    if _pipeline is None:
        from kokoro import KPipeline

        _pipeline = KPipeline(lang_code="b")
    return _pipeline


def _generate_audio(text: str, voice: str):
    """Texte → (audio float 1D, sample_rate). Kokoro : 24 kHz, par morceaux."""
    import numpy as np

    morceaux = []
    for res in _get_pipeline()(text, voice=voice, speed=TTS_TEMPO):
        a = getattr(res, "audio", None)
        if a is None:
            continue
        if hasattr(a, "numpy"):
            a = a.detach().cpu().numpy()
        vide = np.asarray(a, dtype=np.float64).squeeze()
        if vide.size:
            morceaux.append(vide)
    if not morceaux:
        return np.zeros(0), 24000
    audio = morceaux[0] if len(morceaux) == 1 else np.concatenate(morceaux)
    return np.atleast_1d(audio), 24000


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


def _peaking_eq(f_center: float, gain_db: float, q: float, sample_rate: int) -> tuple:
    """Biquad « peaking » (formules RBJ) → (b, a) pour scipy.signal.lfilter."""
    import numpy as np

    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f_center / sample_rate
    alpha = np.sin(w0) / (2.0 * q)
    b = np.array([1.0 + alpha * A, -2.0 * np.cos(w0), 1.0 - alpha * A])
    a = np.array([1.0 + alpha / A, -2.0 * np.cos(w0), 1.0 - alpha / A])
    return (b / a[0], a / a[0])


def _eq_voice(audio, sample_rate: int):
    """Equalisation « console propre » pour la voix : nettoyage + présence.

    Coupe-bas (90 Hz) : plus de grondement inutile sous les fondamentales.
    -2,5 dB à 3 kHz : atténue les médiums qui piquent l'oreille.
    +2 dB à 5 kHz : consonnes intelligibles sur haut-parleur / casque.
    """
    import numpy as np
    from scipy.signal import butter, lfilter

    x = np.asarray(audio, dtype=np.float64)
    if x.size == 0:
        return x

    b, a = butter(2, 90.0, btype="highpass", fs=sample_rate)
    hp = lfilter(b, a, x)
    b, a = _peaking_eq(3000.0, -2.5, 1.2, sample_rate)
    dip = lfilter(b, a, hp)
    b, a = _peaking_eq(5000.0, 2.0, 1.0, sample_rate)
    y = lfilter(b, a, dip)

    peak = float(np.abs(y).max()) if y.size else 0.0
    if peak > 0.95:
        y *= 0.95 / peak
    return y


def _compress(audio, sample_rate: int):
    """Compression légère à enveloppe : volume constant, sans pic ni chute.

    Seuil 0,35 ; rapport 3:1 ; lissage 50 ms (attaque + release uniques,
    suffisant pour de la parole) ; make-up 1,25. Sortie renormalisée.
    """
    import numpy as np
    from scipy.signal import lfilter

    x = np.asarray(audio, dtype=np.float64)
    if x.size == 0:
        return x

    coeff = float(np.exp(-1.0 / (sample_rate * 0.05)))
    env = lfilter([1.0 - coeff], [1.0 - coeff], np.abs(x))
    env = np.maximum(env, 1e-6)

    seuil, ratio, makeup = 0.35, 3.0, 1.25
    cible = np.where(env > seuil, seuil + (env - seuil) / ratio, env)
    gain = np.clip(cible / env * makeup, 0.0, 2.0)
    y = x * gain

    peak = float(np.abs(y).max()) if y.size else 0.0
    if peak > 0.92:
        y *= 0.92 / peak
    return y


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
        audio, sample_rate = _generate_audio(text, voice or TTS_VOICE)
        if audio.size == 0:
            return {"ok": False, "error": "aucun audio généré"}
        if TTS_EQ:
            audio = _eq_voice(audio, sample_rate)
        if TTS_COMPRESS:
            audio = _compress(audio, sample_rate)
        if TTS_REVERB > 0:
            audio = _add_reverb(audio, sample_rate)
        # PCM 16 bits : certains navigateurs ne lisent pas les WAV float32
        audio = np.clip(audio, -1.0, 1.0)
        audio = (audio * 32767).astype(np.int16)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4()}.wav"
        wavfile.write(OUTPUT_DIR / name, sample_rate, audio)
    except Exception as e:
        return {"ok": False, "error": f"tts failed: {e}"}

    return {"ok": True, "audio": name, "audio_url": f"/tts/audio/{name}"}


def resolve_audio_path(name: str) -> Path | None:
    """Retourne le chemin du WAV demandé, None si le nom est invalide ou absent."""
    if not _FILENAME_RE.match(name):
        return None
    path = OUTPUT_DIR / name
    return path if path.is_file() else None
