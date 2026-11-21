"""Réverb Schroeder de tts.py : forme, stabilité, effet audible."""

from __future__ import annotations

import numpy as np

import voice.tts as t


def _sine(sr=24000, sec=1.0):
    ts = np.arange(int(sr * sec)) / sr
    return 0.3 * np.sin(2 * np.pi * 220.0 * ts)


def test_reverb_stable():
    x = _sine()
    t.TTS_REVERB = 0.25
    y = t._add_reverb(x, 24000)
    assert y.shape == x.shape
    assert np.isfinite(y).all()
    assert float(np.abs(y).max()) <= 1.0


def test_reverb_change_le_signal():
    x = _sine(24000, 2.0)  # 2 s : la queue de réverb est audible après même
    t.TTS_REVERB = 0.4
    y = t._add_reverb(x, 24000)
    # énergie de fin différente (trainée de réverb) → le signal a bien changé
    assert abs(float(np.abs(y[30_000:]).mean()) - float(np.abs(x[30_000:]).mean())) > 1e-6


def test_reverb_zero_dry():
    x = _sine()
    t.TTS_REVERB = 0.0
    y = t._add_reverb(x, 24000)
    t.TTS_REVERB = 0.25  # remise d'état
    assert np.allclose(y, x, atol=1e-9)
