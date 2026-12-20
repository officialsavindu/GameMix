"""Static checks for the Windows-only adapters that can run on any OS."""
import ctypes
import importlib

import pytest


@pytest.mark.parametrize("module", [
    "adapters.windows_audio", "adapters.windows_loopback", "adapters.windows_hotkeys",
    "adapters.windows_startup", "adapters.spotify", "adapters.process_monitor",
    "adapters.windows_keyboard_hook",
])
def test_modules_import_everywhere(module):
    importlib.import_module(module)


def test_loopback_struct_layouts_match_windows_sdk():
    from adapters import windows_loopback as wl
    assert ctypes.sizeof(wl.WAVEFORMATEX) == 18
    assert ctypes.sizeof(wl.AUDIOCLIENT_ACTIVATION_PARAMS) == 12
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(wl.PROPVARIANT) == 24
        assert wl.PROPVARIANT.blob.offset == 8


def test_loopback_refuses_on_unsupported_os(monkeypatch):
    from adapters import windows_loopback as wl
    from core.discord_detector import CaptureUnsupportedError
    monkeypatch.setattr(wl, "process_loopback_supported", lambda: False)
    with pytest.raises(CaptureUnsupportedError):
        wl.ProcessLoopbackCapture(1234)


def test_engine_apply_state_is_atomic():
    from adapters.mock_audio import MockSpotifyAdapter
    from core.audio_engine import AudioEngine
    from tests.helpers import wait_until
    mock = MockSpotifyAdapter(volume=0.7)
    e = AudioEngine(mock, refresh_interval_s=0.05, transition_ms=0)
    e.start()
    try:
        e.apply_state(0.6, 0.2, 0)
        assert wait_until(lambda: abs(mock.volume - 0.2) < 1e-6)
        assert e.status().base_volume == pytest.approx(0.6)
        e.apply_state(0.6, None, 0)
        assert wait_until(lambda: abs(mock.volume - 0.6) < 1e-6)
    finally:
        e.stop()
