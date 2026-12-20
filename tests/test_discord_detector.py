import time

import numpy as np

from core.demo_audio import synth_voice
from core.discord_detector import CaptureUnsupportedError, DetectorConfig, DiscordDetector, DiscordStatus
from tests.helpers import wait_until


class ScriptedCapture:
    """Plays a list of chunks (None = no audio this read)."""

    instances = []

    def __init__(self, script):
        self.script = list(script)
        self.opened = self.closed = False

    def open(self):
        self.opened = True

    def read(self, timeout_ms):
        time.sleep(0.005)
        if self.script:
            return self.script.pop(0)
        time.sleep(timeout_ms / 1000)
        return None

    def close(self):
        self.closed = True


def make(script=None, pid=123, alive=lambda pid: True, factory=None, cfg=None):
    events, statuses = [], []
    cap = ScriptedCapture(script or [])
    det = DiscordDetector(
        events.append, lambda s, d: statuses.append(s),
        capture_factory=factory or (lambda p: cap),
        find_discord_pid=lambda names: pid, pid_alive=alive,
        config=cfg or DetectorConfig(release_ms=300), retry_interval_s=0.05,
    )
    return det, events, statuses, cap


def test_voice_ducks_then_releases():
    chunks = [synth_voice(0.1, t0=i * 0.1) for i in range(20)]
    det, events, statuses, cap = make(chunks)
    det.start()
    try:
        assert wait_until(lambda: events[:2] == [True, False], timeout=5)
        assert DiscordStatus.SPEAKING in statuses
    finally:
        det.stop()
    assert cap.closed


def test_silence_never_triggers():
    det, events, _, _ = make([np.zeros(1600, dtype=np.float32)] * 10)
    det.start()
    time.sleep(0.4)
    det.stop()
    assert events == []


def test_waits_when_discord_not_running():
    statuses = []
    det = DiscordDetector(lambda s: None, lambda s, d: statuses.append(s),
                          capture_factory=lambda p: None, find_discord_pid=lambda n: None,
                          pid_alive=lambda p: False, retry_interval_s=0.05)
    det.start()
    assert wait_until(lambda: DiscordStatus.WAITING in statuses)
    det.stop()


def test_unsupported_windows_reported_without_fallback():
    def factory(pid):
        raise CaptureUnsupportedError("needs build 20348")

    det, _, statuses, _ = make(factory=factory)
    det.start()
    assert wait_until(lambda: DiscordStatus.UNSUPPORTED in statuses)
    det.stop()


def test_discord_exit_releases_ducking_and_reconnects():
    alive = {"v": True}
    opened = []

    def factory(pid):
        c = ScriptedCapture([synth_voice(0.1, t0=i * 0.1) for i in range(30)])
        opened.append(c)
        return c

    det, events, _, _ = make(factory=factory, alive=lambda p: alive["v"],
                             cfg=DetectorConfig(release_ms=5000))
    det.start()
    try:
        assert wait_until(lambda: True in events, timeout=5)
        alive["v"] = False  # Discord closes while friend is talking
        assert wait_until(lambda: events[-1] is False, timeout=5)
        alive["v"] = True
        assert wait_until(lambda: len(opened) >= 2, timeout=5)
    finally:
        det.stop()


def test_capture_error_recovers():
    calls = {"n": 0}

    class Broken(ScriptedCapture):
        def read(self, timeout_ms):
            raise OSError("AUDCLNT_E_DEVICE_INVALIDATED")

    def factory(pid):
        calls["n"] += 1
        return Broken([])

    det, _, statuses, _ = make(factory=factory)
    det.start()
    assert wait_until(lambda: calls["n"] >= 2)
    det.stop()
    assert DiscordStatus.ERROR in statuses


def test_disable_stops_capture():
    det, events, statuses, cap = make([None] * 1000)
    det.start()
    assert wait_until(lambda: cap.opened)
    det.update_config(DetectorConfig(enabled=False))
    assert wait_until(lambda: statuses and statuses[-1] == DiscordStatus.DISABLED)
    assert cap.closed
    det.stop()
