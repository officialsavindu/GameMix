import numpy as np
import pytest

from core.demo_audio import synth_chime, synth_noise, synth_voice
from core.vad import (FRAME_SAMPLES, FrameChunker, FrameClassifier, SpeechStateMachine, is_tonal, level_dbfs,
                      resample, to_mono_float)


def frames(sig):
    return [sig[i:i + FRAME_SAMPLES] for i in range(0, sig.size - FRAME_SAMPLES + 1, FRAME_SAMPLES)]


# ------------------------------------------------------------- conversions
def test_stereo_int16_to_mono():
    stereo = np.array([[16384, -16384], [32767, 32767]], dtype="<i2").tobytes()
    mono = to_mono_float(stereo, channels=2, bits=16)
    assert mono.shape == (2,) and abs(mono[0]) < 1e-6 and mono[1] == pytest.approx(1.0, abs=1e-3)


def test_resample_48k_to_16k_length_and_tone():
    t = np.arange(48000) / 48000
    out = resample(np.sin(2 * np.pi * 440 * t).astype(np.float32), 48000)
    assert abs(out.size - 16000) <= 1
    peak_bin = np.argmax(np.abs(np.fft.rfft(out)))
    assert abs(peak_bin - 440) <= 2


def test_chunker_produces_20ms_frames():
    ch = FrameChunker()
    assert ch.push(np.zeros(500, dtype=np.float32))[0].size == 320
    assert len(ch.push(np.zeros(500, dtype=np.float32))) == 2  # 180 left over + 500


def test_level_and_tonal():
    assert level_dbfs(np.zeros(320)) == -96.0
    assert is_tonal(synth_chime()[:320])
    assert not any(is_tonal(f) for f in frames(synth_voice(1.0)))


# -------------------------------------------------------- real WebRTC VAD
def test_classifier_detects_voice_and_ignores_noise_and_chime():
    c = FrameClassifier(2)
    voice_hits = sum(c.is_speech(f) for f in frames(synth_voice(2.0)))
    assert voice_hits >= 20
    assert not any(c.is_speech(f) for f in frames(synth_noise(1.0)))
    assert not any(c.is_speech(f) for f in frames(synth_chime(0.3)))


def test_sensitivity_changes_level_gate():
    quiet = synth_voice(2.0) * 0.05
    low, high = FrameClassifier(0), FrameClassifier(3)
    assert sum(high.is_speech(f) for f in frames(quiet)) > sum(low.is_speech(f) for f in frames(quiet))


# ------------------------------------------------------------ state machine
def test_attack_requires_sustained_speech():
    sm = SpeechStateMachine(attack_ms=150, release_ms=1000)
    results = [sm.feed(True) for _ in range(7)]  # 140 ms
    assert results == [None] * 7 and not sm.speaking
    assert sm.feed(True) is True  # 160 ms


def test_short_blip_never_triggers():
    sm = SpeechStateMachine(attack_ms=150)
    for _ in range(20):
        for _ in range(4):
            assert sm.feed(True) is None
        for _ in range(4):
            assert sm.feed(False) is None
    assert not sm.speaking


def test_small_gaps_inside_speech_tolerated():
    sm = SpeechStateMachine(attack_ms=150)
    seq = [True] * 4 + [False] * 2 + [True] * 4
    assert any(sm.feed(x) for x in seq)


def test_release_after_configured_silence():
    sm = SpeechStateMachine(attack_ms=40, release_ms=1000)
    sm.feed(True); sm.feed(True)
    assert sm.speaking
    out = [sm.feed(False) for _ in range(49)]
    assert all(o is None for o in out) and sm.speaking
    assert sm.feed(False) is False


def test_speech_during_release_window_keeps_ducking():
    sm = SpeechStateMachine(attack_ms=40, release_ms=1000)
    sm.feed(True); sm.feed(True)
    for _ in range(40):
        sm.feed(False)
    sm.feed(True)
    for _ in range(40):
        assert sm.feed(False) is None
    assert sm.speaking


def test_no_audio_gap_releases():
    sm = SpeechStateMachine(attack_ms=40, release_ms=1000)
    sm.feed(True); sm.feed(True)
    assert sm.advance_silence(600) is None
    assert sm.advance_silence(500) is False


def test_chime_does_not_trigger_end_to_end():
    c, sm = FrameClassifier(3), SpeechStateMachine()
    sig = np.concatenate([synth_chime(0.4), synth_noise(0.5)])
    assert not any(sm.feed(c.is_speech(f)) for f in frames(sig))


def test_voice_triggers_end_to_end():
    c, sm = FrameClassifier(2), SpeechStateMachine()
    assert any(sm.feed(c.is_speech(f)) for f in frames(synth_voice(2.0)))
