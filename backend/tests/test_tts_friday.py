"""Profil F.R.I.D.A.Y. — ponctuation chirurgicale, EQ, compression."""

from __future__ import annotations

import numpy as np

import voice.tts as t

SR = 24000


def test_punct_nettoie_exclamations_et_ellipses(monkeypatch):
    monkeypatch.setattr(t, "TTS_PUNCT", True)
    out = t._clean_text("Connexion établie ! Attends…… sérieusement ? oui!")
    assert "!" not in out
    assert "…" not in out


def test_punct_desactive_conserve(monkeypatch):
    monkeypatch.setattr(t, "TTS_PUNCT", False)
    assert "!" in t._clean_text("Bonjour !")


def test_eq_lowpass_au_dessous_de_90hz():
    ts = np.arange(SR) / SR
    grave = 0.5 * np.sin(2 * np.pi * 40.0 * ts)
    aigu = 0.5 * np.sin(2 * np.pi * 300.0 * ts)
    y_grave = t._eq_voice(grave, SR)
    y_aigu = t._eq_voice(aigu, SR)
    assert np.isfinite(y_grave).all()
    # 40 Hz (grondement) fortement réduit vs un signal vocal (300 Hz)
    assert float(np.abs(y_grave).max()) < 0.5 * float(np.abs(y_aigu).max())


def test_compression_resserre_la_dynamique():
    def burst(amp: float, sec: float = 0.3) -> np.ndarray:
        n = int(SR * sec)
        ts = np.arange(n) / SR
        return amp * np.sin(np.pi * ts / sec) * np.sin(2 * np.pi * 300.0 * ts)

    fort, faible = burst(0.95), burst(0.12)
    x = np.concatenate([fort, np.zeros(3000), faible])
    y = t._compress(x, SR)

    n = len(fort)
    ratio_avant = fort.std() / faible.std()
    ratio_apres = y[:n].std() / max(y[-n:].std(), 1e-9)
    assert ratio_avant > 5.0  # scénario pertinent (8:1 au départ)
    assert ratio_apres < ratio_avant * 0.75  # resserré nettement
    assert float(np.abs(y).max()) <= 1.0


def test_peaking_eq_profils_termines():
    b, a = t._peaking_eq(3000.0, -2.5, 1.2, SR)
    assert np.isfinite(b).all() and np.isfinite(a).all()
    assert a[0] == 1.0  # forme biquad normalisée pour lfilter


def test_lang_code_for_voice():
    assert t.lang_code_for_voice("ff_siwis") == "f"
    assert t.lang_code_for_voice("bm_george") == "b"
    assert t.lang_code_for_voice("af_bella") == "a"


def test_clean_text_omet_fence_code():
    out = t._clean_text("Voici\n```python\ndef f():\n  return 1\n```\nFin.")
    assert "def f" not in out
    assert "Fin" in out


def test_clean_text_dates_iso_parlees():
    out = t._clean_text("Daily — 2026-11-25 10:00; Weekly — 2026-12-01T12:30:00+01:00")
    assert "2026-11-25" not in out
    assert "tiret" not in out.casefold()
    assert "novembre" in out
    assert "10 heures" in out
    assert "décembre" in out


def test_profile_info_expose_profil():
    info = t.profile_info()
    assert "profile" in info
    assert "friday" in info["profiles"] or "" in info["profiles"]
