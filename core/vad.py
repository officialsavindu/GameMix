"""Voice-activity detection: PCM conversion, frame classification, speech state.

Everything here is in-memory only. Audio frames are analysed and immediately
discarded — nothing is recorded, stored or uploaded.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

log = logging.getLogger("gamemix.vad")

VAD_RATE = 16000
FRAME_MS = 20
FRAME_SAMPLES = VAD_RATE * FRAME_MS // 1000  # 320

# sensitivity 0..3 -> (webrtc aggressiveness, minimum level dBFS)
SENSITIVITY_PRESETS: dict[int, tuple[int, float]] = {
    0: (3, -36.0),  # Low: only clear, loud speech
    1: (3, -44.0),  # Medium
    2: (2, -50.0),  # High (default)
    3: (1, -58.0),  # Very high: quiet friends
}
SENSITIVITY_LABELS = ["Low", "Medium", "High", "Very high"]


# ----------------------------------------------------------------- PCM utils
def to_mono_float(raw: bytes, channels: int, bits: int) -> np.ndarray:
    if bits == 16:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif bits == 32:
        data = np.frombuffer(raw, dtype="<f4").astype(np.float32)
    else:
        raise ValueError(f"unsupported sample width {bits}")
    if channels > 1:
        usable = (len(data) // channels) * channels
        data = data[:usable].reshape(-1, channels).mean(axis=1)
    return data


def resample(mono: np.ndarray, src_rate: int, dst_rate: int = VAD_RATE) -> np.ndarray:
    if src_rate == dst_rate or mono.size == 0:
        return mono.astype(np.float32)
    ratio = src_rate / dst_rate
    if ratio > 1:  # crude anti-alias low-pass (box filter) before decimation
        width = int(round(ratio))
        if width > 1:
            mono = np.convolve(mono, np.ones(width, dtype=np.float32) / width, mode="same")
    n_out = int(mono.size / ratio)
    if n_out <= 0:
        return np.zeros(0, dtype=np.float32)
    x_new = np.arange(n_out, dtype=np.float64) * ratio
    return np.interp(x_new, np.arange(mono.size), mono).astype(np.float32)


def float_to_pcm16(samples: np.ndarray) -> bytes:
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def level_dbfs(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -96.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    return max(-96.0, 20.0 * np.log10(rms + 1e-12))


def is_tonal(samples: np.ndarray, threshold: float = 0.90) -> bool:
    """True for frames dominated by a single pure tone (beeps / simple chimes).

    A pure tone puts >99% of its energy in ~5 FFT bins; voiced speech spreads
    energy over many harmonics and formants. Conservative on purpose so real
    voices are never rejected; multi-note chimes are handled by the attack
    time instead."""
    if samples.size < 64:
        return False
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(samples.size))) ** 2
    total = float(spectrum.sum())
    if total <= 1e-12:
        return False
    top = np.sort(spectrum)[-5:].sum()
    return top / total >= threshold


class FrameChunker:
    """Collects arbitrary-length 16 kHz float chunks into fixed 20 ms frames."""

    def __init__(self) -> None:
        self._buf = np.zeros(0, dtype=np.float32)

    def push(self, samples: np.ndarray) -> list[np.ndarray]:
        self._buf = np.concatenate([self._buf, samples.astype(np.float32)])
        n = self._buf.size // FRAME_SAMPLES
        frames = [self._buf[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES] for i in range(n)]
        self._buf = self._buf[n * FRAME_SAMPLES:]
        return frames

    def clear(self) -> None:
        self._buf = np.zeros(0, dtype=np.float32)


# --------------------------------------------------------- frame classifier
class FrameClassifier:
    """WebRTC VAD + level gate + tonal rejection on 20 ms / 16 kHz frames."""

    def __init__(self, sensitivity: int = 2) -> None:
        self.backend = "webrtcvad"
        try:
            import webrtcvad  # type: ignore

            self._vad = webrtcvad.Vad()
        except ImportError:
            log.error("webrtcvad not installed; falling back to energy-only detection")
            self._vad = None
            self.backend = "energy-fallback"
        self.set_sensitivity(sensitivity)

    def set_sensitivity(self, sensitivity: int) -> None:
        self.sensitivity = max(0, min(3, int(sensitivity)))
        mode, self.min_dbfs = SENSITIVITY_PRESETS[self.sensitivity]
        if self._vad is not None:
            self._vad.set_mode(mode)

    def is_speech(self, frame: np.ndarray) -> bool:
        if level_dbfs(frame) < self.min_dbfs:
            return False
        if is_tonal(frame):
            return False
        if self._vad is None:
            return True
        return bool(self._vad.is_speech(float_to_pcm16(frame), VAD_RATE))


# ------------------------------------------------------------- state machine
@dataclass
class SpeechStateMachine:
    attack_ms: int = 150
    release_ms: int = 1000
    frame_ms: int = FRAME_MS
    gap_tolerance_frames: int = 2  # brief dips inside a word don't reset the attack timer

    speaking: bool = False
    _speech_ms: int = 0
    _gap_frames: int = 0
    _silence_ms: int = 0

    def feed(self, is_speech: bool) -> Optional[bool]:
        """Feed one frame. Returns the new state on a transition, else None."""
        if is_speech:
            self._speech_ms += self.frame_ms
            self._gap_frames = 0
            self._silence_ms = 0
            if not self.speaking and self._speech_ms >= self.attack_ms:
                self.speaking = True
                return True
            return None
        self._gap_frames += 1
        if self._gap_frames > self.gap_tolerance_frames:
            self._speech_ms = 0
        if self.speaking:
            self._silence_ms += self.frame_ms
            if self._silence_ms >= self.release_ms:
                return self._release()
        return None

    def advance_silence(self, ms: float) -> Optional[bool]:
        """No audio arrived for `ms` (Discord was silent / not rendering)."""
        if ms <= 0:
            return None
        self._speech_ms = 0
        self._gap_frames = self.gap_tolerance_frames + 1
        if self.speaking:
            self._silence_ms += int(ms)
            if self._silence_ms >= self.release_ms:
                return self._release()
        return None

    def force_silent(self) -> Optional[bool]:
        was = self.speaking
        self._release()
        return False if was else None

    def _release(self) -> bool:
        self.speaking = False
        self._speech_ms = self._silence_ms = 0
        self._gap_frames = 0
        return False
