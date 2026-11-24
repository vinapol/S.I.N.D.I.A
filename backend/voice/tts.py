"""Couche VOICE — synthèse vocale Kokoro (hexgrad, 82M params).

Transforme le texte de sortie de SINDIA (result.reply) en fichier WAV.
Modèle local, 100 % CPU, aucun LLM : l'appel est déterministe. Le pipeline
et le modèle sont gardés en mémoire (import → premier appel lent, appels
suivants quasi temps réel). Les poids (~300 Mo) sont téléchargés de HF au
premier appel.

Env (backend/.env) :
  TTS_ENABLED=1
  TTS_LANGUAGE=french     informatif
  TTS_VOICE=ff_siwis      voix Kokoro (ff_*=FR, bf_*=EN-GB, bm_*=EN-GB masc…)
  TTS_PROFILE=friday      "" | friday | jarvis
  TTS_MAX_CHARS=600
  Sous-params : TTS_TEMPO, TTS_EQ, TTS_COMPRESS, TTS_PUNCT, TTS_REVERB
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
TTS_MAX_CHARS = int(os.getenv("TTS_MAX_CHARS", "600"))

# Profils « assistant de bord » — jamais animatrice radio.
_PROFILE_DEFAULTS: dict[str, dict[str, str]] = {
    "": {
        "voice": "bf_emma",
        "reverb": "0.0",
        "tempo": "1.0",
        "eq": "0",
        "compress": "0",
        "punct": "0",
    },
    # F.R.I.D.A.Y. — claire, régulière, sèche (pas de résonance de salle).
    "friday": {
        "voice": "ff_siwis",
        "reverb": "0.0",
        "tempo": "1.06",
        "eq": "1",
        "compress": "1",
        "punct": "1",
    },
    # J.A.R.V.I.S. — plus grave / posé (voix masculine EN bm_george).
    "jarvis": {
        "voice": "bm_george",
        "reverb": "0.0",
        "tempo": "0.98",
        "eq": "1",
        "compress": "1",
        "punct": "1",
    },
}

TTS_PROFILE = os.getenv("TTS_PROFILE", "friday").strip().lower()
if TTS_PROFILE not in _PROFILE_DEFAULTS:
    TTS_PROFILE = "friday"
_PROF = _PROFILE_DEFAULTS[TTS_PROFILE]
_PROF_FRIDAY = TTS_PROFILE == "friday"
_PROF_JARVIS = TTS_PROFILE == "jarvis"


def _p(env_key: str, default: str) -> str:
    """Valeur d'un sous-paramètre : env personnel > défaut du profil."""
    v = os.getenv(env_key)
    if v is None or v == "":
        return default
    return v


TTS_VOICE = os.getenv("TTS_VOICE") or _PROF["voice"]
TTS_REVERB = min(max(float(_p("TTS_REVERB", _PROF["reverb"])), 0.0), 0.6)
TTS_TEMPO = min(max(float(_p("TTS_TEMPO", _PROF["tempo"])), 0.8), 1.5)
TTS_EQ = _p("TTS_EQ", _PROF["eq"]) == "1"
TTS_COMPRESS = _p("TTS_COMPRESS", _PROF["compress"]) == "1"
TTS_PUNCT = _p("TTS_PUNCT", _PROF["punct"]) == "1"

OUTPUT_DIR = Path(
    os.getenv("TTS_OUTPUT_DIR", str(Path(__file__).parent.parent / "data" / "tts"))
)

_FILENAME_RE = re.compile(r"^[a-f0-9-]{36}\.wav$")

_MARKDOWN_RE = re.compile(r"[*_`#>|]")
_FENCE_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_SYMBOL_RE = re.compile(r"[∈∉⊆⊇∪∩∖×→]")

_model = None
_pipelines: dict[str, object] = {}

_PUNCT_EXCL_RE = re.compile(r"[!¡]+")
_PUNCT_ELLIPSIS_RE = re.compile(r"…|\.\.\.+")

# Préfixe Kokoro → lang_code (doc hexgrad)
_LANG_BY_PREFIX = {
    "a": "a",  # American English
    "b": "b",  # British English
    "e": "e",  # Spanish
    "f": "f",  # French
    "h": "h",  # Hindi
    "i": "i",  # Italian
    "j": "j",  # Japanese
    "p": "p",  # Brazilian Portuguese
    "z": "z",  # Mandarin
}


def lang_code_for_voice(voice: str) -> str:
    """Déduit le lang_code Kokoro du préfixe de voix (ff_siwis → f)."""
    prefix = (voice or "b")[:1].lower()
    return _LANG_BY_PREFIX.get(prefix, "b")


_ISO_DT_RE = re.compile(
    r"\b(20\d{2})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2})?(?:[+-]\d{2}:?\d{2}|Z)?)?\b"
)
_JOURS_TTS = (
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
)
_MOIS_TTS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def _iso_to_spoken(m: re.Match) -> str:
    """2026-11-25T10:00 → « mercredi 25 novembre à 10 heures » (anti-épellation)."""
    from datetime import date

    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        dt = date(y, mo, d)
    except ValueError:
        return m.group(0)
    jour = _JOURS_TTS[dt.weekday()]
    mois = _MOIS_TTS[mo - 1]
    day = "1er" if d == 1 else str(d)
    base = f"{jour} {day} {mois}"
    if not m.group(4):
        return base
    h, mi = int(m.group(4)), int(m.group(5) or 0)
    if h == 0 and mi == 0:
        heure = "minuit"
    elif h == 12 and mi == 0:
        heure = "midi"
    elif mi == 0:
        heure = "1 heure" if h == 1 else f"{h} heures"
    else:
        heure = f"{h} heures {mi}"
    return f"{base} à {heure}"


def _clean_text(text: str) -> str:
    """Texte → lisible à voix haute (sans markdown, URLs ni symboles mathématiques)."""
    out = text or ""
    out = _FENCE_RE.sub(" . bloc de code omis . ", out)
    out = _INLINE_CODE_RE.sub(r"\1", out)
    out = _LINK_RE.sub(r"\1", out)
    out = _URL_RE.sub(" ", out)
    out = _UUID_RE.sub(" ", out)
    out = _CJK_RE.sub(" ", out)
    out = _MARKDOWN_RE.sub("", out)
    out = _SYMBOL_RE.sub(" ", out)
    # Dates ISO → français parlé (évite « deux zéro deux six tiret… »)
    out = _ISO_DT_RE.sub(_iso_to_spoken, out)
    # Tirets / listes télégraphiques → pauses naturelles
    out = out.replace("—", ", ").replace("–", ", ")
    out = re.sub(r"\s*;\s*", ". ", out)
    if TTS_PUNCT:
        out = _PUNCT_EXCL_RE.sub(" .", out)
        out = _PUNCT_ELLIPSIS_RE.sub(" .", out)
    out = re.sub(
        r"\s*\n+\s*",
        lambda m: " " if m.string[max(0, m.start() - 1)] in ":;,–—" else ". ",
        out,
    )
    out = re.sub(r"[.\s]{3,}", ". ", out)
    return out.strip()[:TTS_MAX_CHARS]


def _get_pipeline(lang_code: str):
    """KPipeline Kokoro par langue (cache)."""
    global _pipelines
    if lang_code not in _pipelines:
        from kokoro import KPipeline

        _pipelines[lang_code] = KPipeline(lang_code=lang_code)
    return _pipelines[lang_code]


def _generate_audio(text: str, voice: str):
    """Texte → (audio float 1D, sample_rate). Kokoro : 24 kHz, par morceaux."""
    import numpy as np

    lang = lang_code_for_voice(voice)
    morceaux = []
    for res in _get_pipeline(lang)(text, voice=voice, speed=TTS_TEMPO):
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
    """Réverbération Schroeder (4 peignes + 2 all-pass), pure numpy/scipy."""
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
    """Biquad peaking (RBJ) → (b, a) pour scipy.signal.lfilter."""
    import numpy as np

    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f_center / sample_rate
    alpha = np.sin(w0) / (2.0 * q)
    b = np.array([1.0 + alpha * A, -2.0 * np.cos(w0), 1.0 - alpha * A])
    a = np.array([1.0 + alpha / A, -2.0 * np.cos(w0), 1.0 - alpha / A])
    return (b / a[0], a / a[0])


def _eq_voice(audio, sample_rate: int):
    """EQ console : FRIDAY = présence claire ; JARVIS = plus sombre / grave."""
    import numpy as np
    from scipy.signal import butter, lfilter

    x = np.asarray(audio, dtype=np.float64)
    if x.size == 0:
        return x

    if _PROF_JARVIS:
        # Coupe-bas plus bas (garde le corps), médiums moins piquants, présence douce.
        b, a = butter(2, 70.0, btype="highpass", fs=sample_rate)
        hp = lfilter(b, a, x)
        b, a = _peaking_eq(180.0, 1.5, 0.9, sample_rate)  # corps
        body = lfilter(b, a, hp)
        b, a = _peaking_eq(3000.0, -3.0, 1.2, sample_rate)
        dip = lfilter(b, a, body)
        b, a = _peaking_eq(4500.0, 1.2, 1.0, sample_rate)
        y = lfilter(b, a, dip)
    else:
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
    """Compression légère à enveloppe : volume constant."""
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

    chosen = voice or TTS_VOICE
    try:
        audio, sample_rate = _generate_audio(text, chosen)
        if audio.size == 0:
            return {"ok": False, "error": "aucun audio généré"}
        if TTS_EQ:
            audio = _eq_voice(audio, sample_rate)
        if TTS_COMPRESS:
            audio = _compress(audio, sample_rate)
        if TTS_REVERB > 0:
            audio = _add_reverb(audio, sample_rate)
        audio = np.clip(audio, -1.0, 1.0)
        audio = (audio * 32767).astype(np.int16)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4()}.wav"
        wavfile.write(OUTPUT_DIR / name, sample_rate, audio)
    except Exception as e:
        return {"ok": False, "error": f"tts failed: {e}"}

    return {
        "ok": True,
        "audio": name,
        "audio_url": f"/tts/audio/{name}",
        "voice": chosen,
        "profile": TTS_PROFILE,
        "lang_code": lang_code_for_voice(chosen),
    }


def resolve_audio_path(name: str) -> Path | None:
    """Retourne le chemin du WAV demandé, None si le nom est invalide ou absent."""
    if not _FILENAME_RE.match(name):
        return None
    path = OUTPUT_DIR / name
    return path if path.is_file() else None


def profile_info() -> dict:
    """État vocal courant (debug / UI)."""
    return {
        "profile": TTS_PROFILE,
        "voice": TTS_VOICE,
        "lang_code": lang_code_for_voice(TTS_VOICE),
        "tempo": TTS_TEMPO,
        "reverb": TTS_REVERB,
        "eq": TTS_EQ,
        "compress": TTS_COMPRESS,
        "punct": TTS_PUNCT,
        "profiles": sorted(_PROFILE_DEFAULTS.keys()),
    }
