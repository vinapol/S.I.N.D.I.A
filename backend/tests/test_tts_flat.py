"""Prosodie plate (_flatten_prosody) : la hauteur doit se rapprocher d'une constante."""

from pathlib import Path

import numpy as np
import pyworld
import pytest
import scipy.io.wavfile as wavfile

import voice.tts as t

SR = 24000
SAMPLE = Path(__file__).parent.parent / "data" / "tts" / "candidat_estelle.wav"


def _f0_std(x, sr=SR):
    x = np.ascontiguousarray(x, dtype=np.float64)
    f0, _ = pyworld.harvest(x, sr, f0_floor=60.0, f0_ceil=400.0)
    v = f0[f0 > 0]
    return float(v.std()) if v.size else 0.0


@pytest.fixture(scope="module")
def echantillon():
    if not SAMPLE.is_file():
        pytest.skip("pas d'échantillon TTS (data/tts/candidat_estelle.wav absent)")
    sr, d = wavfile.read(SAMPLE)
    if d.dtype == np.int16:
        d = d.astype(np.float64) / 32767.0
    d = d.squeeze()[: sr * 3]  # 3 s suffisent
    return d


@pytest.mark.skipif(not hasattr(pyworld, "synthesize"), reason="pyworld absent")
def test_prosodie_aplatie(echantillon):
    t.TTS_FLAT = 0.85
    y = t._flatten_prosody(echantillon, SR)
    avant, apres = _f0_std(echantillon), _f0_std(y)
    assert avant > 5.0 and apres < avant * 0.75  # réduction nette de la mélodie


def test_flat_zero_intact(echantillon):
    orig = t.TTS_FLAT
    t.TTS_FLAT = 0.0
    y = t._flatten_prosody(echantillon, SR)
    t.TTS_FLAT = orig
    assert abs(_f0_std(y) - _f0_std(echantillon)) < max(3.0, 0.5 * _f0_std(echantillon))
