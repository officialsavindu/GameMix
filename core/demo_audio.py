"""Synthetic test signals (speech-like voice, chime, noise). Used by demo mode and tests."""
from __future__ import annotations

import numpy as np

SR = 16000


def synth_voice(seconds: float, t0: float = 0.0, seed: int = 0) -> np.ndarray:
    """Formant-shaped harmonic 'vowel' with syllable envelope — WebRTC VAD treats it as speech."""
    n = int(SR * seconds)
    t = np.arange(n) / SR + t0
    f0 = 120 + 30 * np.sin(2 * np.pi * 0.8 * t)
    phase = np.cumsum(2 * np.pi * f0 / SR)
    out = np.zeros(n)
    for k in range(1, 40):
        fk = k * f0
        gain = sum(a * np.exp(-((fk - f) / 120) ** 2) for f, a in ((700, 1.0), (1200, 0.6), (2600, 0.3))) + 0.05
        out += gain * np.sin(k * phase)
    env = np.clip(np.sin(2 * np.pi * 2.5 * t), 0, 1) ** 0.5
    rng = np.random.default_rng(seed)
    peak = np.abs(out).max() or 1.0
    return (0.1 * out / peak * env + 0.003 * rng.standard_normal(n)).astype(np.float32)


def synth_chime(seconds: float = 0.25, freq: float = 880.0) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return (0.3 * np.sin(2 * np.pi * freq * t) * np.exp(-6 * t)).astype(np.float32)


def synth_noise(seconds: float, level: float = 0.0005, seed: int = 1) -> np.ndarray:
    return (level * np.random.default_rng(seed).standard_normal(int(SR * seconds))).astype(np.float32)
