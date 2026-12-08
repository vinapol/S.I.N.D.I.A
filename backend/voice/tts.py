"""Couche VOICE — synthèse vocale.

Moteurs (TTS_ENGINE) :
  piper  — Piper local CPU (défaut). Voix FR ONNX.
  xtts   — XTTS-v2 clone local (TTS_VOICE_REF=…wav).
  edge   — Edge TTS (Microsoft neural, réseau).
  kokoro — Kokoro local CPU (hexgrad).

Env (backend/.env) :
  TTS_ENABLED=1
  TTS_ENGINE=piper
  TTS_LANGUAGE=french
  TTS_VOICE=fr_FR-siwis-medium
  TTS_VOICE_REF=./data/voices/friday_ref_20s.wav
  TTS_PROFILE=friday      "" | friday | jarvis
  PIPER_MODELS_DIR=./data/piper
  TTS_MAX_CHARS=600
  Sous-params : TTS_TEMPO, TTS_EQ, TTS_COMPRESS, TTS_PUNCT, TTS_REVERB
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=True)

TTS_ENABLED = os.getenv("TTS_ENABLED", "1") == "1"
TTS_LANGUAGE = os.getenv("TTS_LANGUAGE", "french")
TTS_MAX_CHARS = int(os.getenv("TTS_MAX_CHARS", "600"))
TTS_ENGINE = os.getenv("TTS_ENGINE", "piper").strip().lower()
if TTS_ENGINE not in ("piper", "edge", "kokoro", "xtts"):
    TTS_ENGINE = "piper"

_BACKEND_ROOT = Path(__file__).parent.parent
PIPER_MODELS_DIR = Path(
    os.getenv("PIPER_MODELS_DIR", str(_BACKEND_ROOT / "data" / "piper"))
)
TTS_VOICE_REF = Path(
    os.getenv(
        "TTS_VOICE_REF",
        str(_BACKEND_ROOT / "data" / "voices" / "friday_ref_20s.wav"),
    )
)
TTS_XTTS_LANG = os.getenv("TTS_XTTS_LANG", "fr").strip() or "fr"

# Profils « assistant de bord » — jamais animatrice radio.
_PROFILE_DEFAULTS: dict[str, dict[str, str]] = {
    "": {
        "voice_piper": "fr_FR-siwis-medium",
        "voice_edge": "fr-FR-DeniseNeural",
        "voice_kokoro": "bf_emma",
        "reverb": "0.0",
        "tempo": "1.0",
        "eq": "0",
        "compress": "0",
        "punct": "0",
    },
    # F.R.I.D.A.Y. — claire, régulière (siwis).
    "friday": {
        "voice_piper": "fr_FR-siwis-medium",
        "voice_edge": "fr-FR-DeniseNeural",
        "voice_kokoro": "ff_siwis",
        "reverb": "0.0",
        "tempo": "1.06",
        "eq": "1",
        "compress": "1",
        "punct": "1",
    },
    # J.A.R.V.I.S. — plus grave / posé (tom).
    "jarvis": {
        "voice_piper": "fr_FR-tom-medium",
        "voice_edge": "fr-FR-HenriNeural",
        "voice_kokoro": "bm_george",
        "reverb": "0.0",
        "tempo": "0.98",
        "eq": "1",
        "compress": "1",
        "punct": "1",
    },
}

# Anciens ids → Piper (si .env pas encore migré).
_VOICE_TO_PIPER = {
    "ff_siwis": "fr_FR-siwis-medium",
    "bf_emma": "fr_FR-siwis-medium",
    "bm_george": "fr_FR-tom-medium",
    "fr-FR-DeniseNeural": "fr_FR-siwis-medium",
    "fr-FR-EloiseNeural": "fr_FR-siwis-medium",
    "fr-FR-HenriNeural": "fr_FR-tom-medium",
}

_KOKORO_TO_EDGE = {
    "ff_siwis": "fr-FR-DeniseNeural",
    "bf_emma": "fr-FR-EloiseNeural",
    "bm_george": "fr-FR-HenriNeural",
    "af_bella": "en-US-JennyNeural",
    "af_sarah": "en-US-AriaNeural",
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


def _default_voice() -> str:
    if TTS_ENGINE == "xtts":
        return "friday_clone"
    return _PROF[f"voice_{TTS_ENGINE}"]


TTS_VOICE = os.getenv("TTS_VOICE") or _default_voice()
if TTS_ENGINE == "piper" and TTS_VOICE in _VOICE_TO_PIPER:
    TTS_VOICE = _VOICE_TO_PIPER[TTS_VOICE]
elif TTS_ENGINE == "edge" and TTS_VOICE in _KOKORO_TO_EDGE:
    TTS_VOICE = _KOKORO_TO_EDGE[TTS_VOICE]

TTS_REVERB = min(max(float(_p("TTS_REVERB", _PROF["reverb"])), 0.0), 0.6)
TTS_TEMPO = min(max(float(_p("TTS_TEMPO", _PROF["tempo"])), 0.8), 1.5)
TTS_EQ = _p("TTS_EQ", _PROF["eq"]) == "1"
TTS_COMPRESS = _p("TTS_COMPRESS", _PROF["compress"]) == "1"
TTS_PUNCT = _p("TTS_PUNCT", _PROF["punct"]) == "1"

OUTPUT_DIR = Path(
    os.getenv("TTS_OUTPUT_DIR", str(_BACKEND_ROOT / "data" / "tts"))
)

_FILENAME_RE = re.compile(r"^[a-f0-9-]{36}\.(wav|mp3)$")
# Voix Piper : alphanum / _ / - uniquement (pas de path traversal ni flags CLI).
_PIPER_VOICE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_CLIENT_ERR_XTTS_PIPER = (
    "référence voix absente et modèle piper introuvable (pas de fallback edge)"
)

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

_pipelines: dict[str, object] = {}
_piper_voices: dict[str, object] = {}
# Un seul warning si xtts sans TTS_VOICE_REF → fallback piper (jamais edge).
_xtts_missing_ref_warned = False

_PUNCT_EXCL_RE = re.compile(r"[!¡]+")
_PUNCT_ELLIPSIS_RE = re.compile(r"…|\.\.\.+")

_LANG_BY_PREFIX = {
    "a": "a",
    "b": "b",
    "e": "e",
    "f": "f",
    "h": "h",
    "i": "i",
    "j": "j",
    "p": "p",
    "z": "z",
}


def lang_code_for_voice(voice: str) -> str:
    """Langue pour debug : Piper / Edge / Kokoro."""
    v = voice or ""
    if re.match(r"^[a-z]{2}_[A-Z]{2}-", v):  # fr_FR-siwis-medium
        return v[:2].lower()
    if re.match(r"^[a-z]{2}-[A-Z]{2}-", v):  # fr-FR-DeniseNeural
        return v[:2].lower()
    prefix = (v or "b")[:1].lower()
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
    """2026-11-25T10:00 → « mercredi 25 novembre à 10 heures »."""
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
    """Texte → lisible à voix haute."""
    out = text or ""
    out = _FENCE_RE.sub(" . bloc de code omis . ", out)
    out = _INLINE_CODE_RE.sub(r"\1", out)
    out = _LINK_RE.sub(r"\1", out)
    out = _URL_RE.sub(" ", out)
    out = _UUID_RE.sub(" ", out)
    out = _CJK_RE.sub(" ", out)
    out = _MARKDOWN_RE.sub("", out)
    out = _SYMBOL_RE.sub(" ", out)
    out = _ISO_DT_RE.sub(_iso_to_spoken, out)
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


def _edge_rate(tempo: float) -> str:
    pct = int(round((tempo - 1.0) * 100))
    return f"{pct:+d}%"


_PIPER_VOICE_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")


def _safe_piper_voice_name(voice: str) -> str:
    """Nom de voix Piper uniquement (pas de ``..``, slash, leading ``-``)."""
    raw = (voice or "").strip()
    if raw.endswith(".onnx"):
        raw = raw[:-5]
    # F25 — refuser tout séparateur / traversal avant basename.
    if (
        not raw
        or raw.startswith("-")
        or "/" in raw
        or "\\" in raw
        or ".." in raw
        or not _PIPER_VOICE_SAFE.match(raw)
    ):
        raise ValueError("invalid_voice")
    return raw


def _resolve_voice(voice: str | None) -> str:
    chosen = voice or TTS_VOICE
    if TTS_ENGINE == "piper" and chosen in _VOICE_TO_PIPER:
        return _VOICE_TO_PIPER[chosen]
    if TTS_ENGINE == "edge" and chosen in _KOKORO_TO_EDGE:
        return _KOKORO_TO_EDGE[chosen]
    return chosen


def _piper_voice_default() -> str:
    return _PROF.get("voice_piper") or "fr_FR-siwis-medium"


def _piper_voice_basename(voice: str) -> str:
    """Nom de voix Piper sûr : pas de `..`, `/`, ni flag CLI (`-…`)."""
    raw = (voice or "").strip()
    if raw.endswith(".onnx"):
        raw = raw[:-5]
    if (
        not raw
        or raw.startswith("-")
        or ".." in raw
        or not _PIPER_VOICE_NAME_RE.fullmatch(raw)
    ):
        raise ValueError("voix piper invalide")
    return raw


def _piper_model_path(voice: str) -> Path:
    """Chemin .onnx résolu, confiné sous PIPER_MODELS_DIR."""
    name = _piper_voice_basename(voice)
    models_dir = PIPER_MODELS_DIR.resolve()
    onnx = (models_dir / f"{name}.onnx").resolve()
    if not onnx.is_relative_to(models_dir):
        raise ValueError("voix piper hors répertoire modèles")
    return onnx


def _piper_onnx_ready(voice: str) -> bool:
    """True si .onnx + .json locaux existent (sans téléchargement)."""
    try:
        onnx = _piper_model_path(voice)
    except ValueError:
        return False
    return onnx.is_file() and Path(str(onnx) + ".json").is_file()


def _warn_xtts_fallback_once() -> None:
    """Un seul message au premier fallback xtts → piper (chemin côté serveur)."""
    global _xtts_missing_ref_warned
    if _xtts_missing_ref_warned:
        return
    _xtts_missing_ref_warned = True
    print(
        f"[tts] WARNING: TTS_VOICE_REF absent ({TTS_VOICE_REF}) — "
        "fallback piper local (jamais edge).",
        file=sys.stderr,
    )


def _effective_tts_engine() -> str:
    """Si TTS_ENGINE=xtts et TTS_VOICE_REF manquant → piper (jamais edge)."""
    if TTS_ENGINE != "xtts":
        return TTS_ENGINE
    if TTS_VOICE_REF.is_file():
        return "xtts"
    _warn_xtts_fallback_once()
    return "piper"


def _ensure_piper_model(voice: str) -> Path:
    """Garantit .onnx (+ .json) sous PIPER_MODELS_DIR (voix validée, chemin confiné)."""
    name = _piper_voice_basename(voice)
    onnx = _piper_model_path(name)
    json_sidecar = Path(str(onnx) + ".json")
    if onnx.is_file() and json_sidecar.is_file():
        return onnx
    models_dir = PIPER_MODELS_DIR.resolve()
    models_dir.mkdir(parents=True, exist_ok=True)
    # `name` déjà validé : jamais `..` ni leading `-` vers download_voices.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "piper.download_voices",
            name,
            "--download-dir",
            str(models_dir),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    if not onnx.is_file() or not onnx.is_relative_to(models_dir):
        raise FileNotFoundError("voix Piper introuvable après download")
    return onnx


def _get_piper(voice: str):
    """Charge et cache une PiperVoice."""
    if voice not in _piper_voices:
        from piper import PiperVoice

        onnx = _ensure_piper_model(voice)
        _piper_voices[voice] = PiperVoice.load(str(onnx))
    return _piper_voices[voice]


def _generate_piper(text: str, voice: str):
    """Texte → (audio float64, sample_rate) via Piper."""
    import numpy as np
    from piper import SynthesisConfig

    pv = _get_piper(voice)
    # tempo > 1 → plus rapide → length_scale < 1
    length_scale = max(0.5, min(2.0, 1.0 / TTS_TEMPO))
    syn = SynthesisConfig(length_scale=length_scale)

    chunks: list = []
    sr = 22050
    for chunk in pv.synthesize(text, syn_config=syn):
        sr = int(getattr(chunk, "sample_rate", sr) or sr)
        arr = getattr(chunk, "audio_float_array", None)
        if arr is None:
            raw = getattr(chunk, "audio_int16_bytes", b"")
            if not raw:
                continue
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32767.0
        else:
            arr = np.asarray(arr, dtype=np.float64).squeeze()
        if arr.size:
            chunks.append(arr)
    if not chunks:
        return np.zeros(0), sr
    audio = chunks[0] if len(chunks) == 1 else np.concatenate(chunks)
    return np.atleast_1d(audio), sr


def _generate_edge(text: str, voice: str) -> Path:
    """Edge TTS → fichier MP3."""
    import edge_tts

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4()}.mp3"
    path = OUTPUT_DIR / name
    rate = _edge_rate(TTS_TEMPO)

    async def _run() -> None:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(str(path))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(_run())
    else:
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: asyncio.run(_run())).result()

    if not path.is_file() or path.stat().st_size < 64:
        raise RuntimeError("edge-tts : fichier audio vide")
    return path


def _get_pipeline(lang_code: str):
    """KPipeline Kokoro par langue (cache)."""
    global _pipelines
    if lang_code not in _pipelines:
        from kokoro import KPipeline

        _pipelines[lang_code] = KPipeline(lang_code=lang_code)
    return _pipelines[lang_code]


def _generate_audio(text: str, voice: str):
    """Kokoro : texte → (audio float, 24 kHz)."""
    import numpy as np

    lang = lang_code_for_voice(voice)
    if re.match(r"^[a-z]{2}[-_][A-Z]{2}", voice):
        raise ValueError(f"voix incompatible Kokoro : {voice}")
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
    import numpy as np

    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * np.pi * f_center / sample_rate
    alpha = np.sin(w0) / (2.0 * q)
    b = np.array([1.0 + alpha * A, -2.0 * np.cos(w0), 1.0 - alpha * A])
    a = np.array([1.0 + alpha / A, -2.0 * np.cos(w0), 1.0 - alpha / A])
    return (b / a[0], a / a[0])


def _eq_voice(audio, sample_rate: int):
    import numpy as np
    from scipy.signal import butter, lfilter

    x = np.asarray(audio, dtype=np.float64)
    if x.size == 0:
        return x

    if _PROF_JARVIS:
        b, a = butter(2, 70.0, btype="highpass", fs=sample_rate)
        hp = lfilter(b, a, x)
        b, a = _peaking_eq(180.0, 1.5, 0.9, sample_rate)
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


def _write_wav_processed(audio, sample_rate: int, engine: str, chosen: str) -> dict:
    import numpy as np
    import scipy.io.wavfile as wavfile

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
    return {
        "ok": True,
        "audio": name,
        "audio_url": f"/tts/audio/{name}",
        "voice": chosen,
        "profile": TTS_PROFILE,
        "engine": engine,
        "lang_code": lang_code_for_voice(chosen),
    }


def _speak_isolated(engine: str, text: str, voice: str) -> dict:
    """Lance piper/xtts/kokoro hors process API (crash natif → worker seul)."""
    import json

    payload = json.dumps({"engine": engine, "text": text, "voice": voice})
    env = {
        **os.environ,
        "PYTHONPATH": str(_BACKEND_ROOT)
        + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "voice.tts_job"],
            input=payload,
            capture_output=True,
            text=True,
            cwd=str(_BACKEND_ROOT),
            timeout=180,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "tts worker timeout (180s)"}
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        # F25 — message générique (pas de stderr / chemins absolus côté client).
        import logging

        logging.getLogger("sindia.voice.tts").warning(
            "tts worker failed rc=%s", proc.returncode
        )
        return {"ok": False, "error": "tts_worker_failed"}
    line = (proc.stdout or "").strip().splitlines()
    if not line:
        return {"ok": False, "error": "tts_worker_failed"}
    try:
        out = json.loads(line[-1])
    except json.JSONDecodeError:
        return {"ok": False, "error": "tts_worker_failed"}
    if not isinstance(out, dict):
        return {"ok": False, "error": "tts_worker_failed"}
    # Ne jamais remonter un chemin absolu d'erreur worker.
    if out.get("ok") is False:
        return {"ok": False, "error": str(out.get("error") or "tts_failed")[:80]}
    return out


def speak(text: str, voice: str | None = None) -> dict:
    """Texte → { ok, audio_url, … } ou { ok: False, error }."""
    if not TTS_ENABLED:
        return {"ok": False, "error": "TTS disabled (TTS_ENABLED=0)"}

    text = _clean_text(text)
    if not text:
        return {"ok": False, "error": "texte vide après nettoyage"}

    engine = _effective_tts_engine()
    chosen = _resolve_voice(voice)

    # xtts sans ref → piper local ; jamais edge. Modèle piper absent → erreur propre.
    if TTS_ENGINE == "xtts" and engine == "piper":
        if not voice or chosen in ("friday_clone",) or chosen == TTS_VOICE:
            chosen = _resolve_voice(_piper_voice_default())
        try:
            chosen = _piper_voice_basename(chosen)
        except ValueError:
            return {"ok": False, "error": "voix piper invalide"}
        if not _piper_onnx_ready(chosen):
            _warn_xtts_fallback_once()
            print(
                f"[tts] ERROR: TTS_VOICE_REF={TTS_VOICE_REF} piper={chosen} "
                f"dir={PIPER_MODELS_DIR}",
                file=sys.stderr,
            )
            return {"ok": False, "error": _CLIENT_ERR_XTTS_PIPER}
    elif engine == "piper":
        try:
            chosen = _piper_voice_basename(chosen)
        except ValueError:
            return {"ok": False, "error": "voix piper invalide"}

    try:
        if engine == "edge":
            path = _generate_edge(text, chosen)
            return {
                "ok": True,
                "audio": path.name,
                "audio_url": f"/tts/audio/{path.name}",
                "voice": chosen,
                "profile": TTS_PROFILE,
                "engine": "edge",
                "lang_code": lang_code_for_voice(chosen),
            }
        # piper / xtts / kokoro : libs natives → subprocess isolé
        if engine in ("piper", "xtts", "kokoro"):
            return _speak_isolated(engine, text, chosen)
        return {"ok": False, "error": f"moteur TTS inconnu: {engine}"}
    except Exception as e:
        return {"ok": False, "error": f"tts failed: {e}"}


def resolve_audio_path(name: str) -> Path | None:
    if not _FILENAME_RE.match(name):
        return None
    path = OUTPUT_DIR / name
    return path if path.is_file() else None


def media_type_for(name: str) -> str:
    if name.endswith(".mp3"):
        return "audio/mpeg"
    return "audio/wav"


def profile_info() -> dict:
    return {
        "engine": TTS_ENGINE,
        "profile": TTS_PROFILE,
        "voice": TTS_VOICE,
        "lang_code": (
            TTS_XTTS_LANG if TTS_ENGINE == "xtts" else lang_code_for_voice(TTS_VOICE)
        ),
        "tempo": TTS_TEMPO,
        "reverb": TTS_REVERB,
        "eq": TTS_EQ,
        "compress": TTS_COMPRESS,
        "punct": TTS_PUNCT,
        "piper_models_dir": str(PIPER_MODELS_DIR),
        "voice_ref": str(TTS_VOICE_REF),
        "profiles": sorted(_PROFILE_DEFAULTS.keys()),
    }
