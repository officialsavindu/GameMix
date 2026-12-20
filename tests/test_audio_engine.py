import pytest

from adapters.mock_audio import MockSpotifyAdapter
from core.audio_engine import AudioEngine
from tests.helpers import wait_until


def approx(a, b, tol=1e-6):
    return a is not None and abs(a - b) < tol


@pytest.fixture
def make_engine():
    engines = []

    def factory(adapter, **kwargs):
        kwargs.setdefault("refresh_interval_s", 0.05)
        kwargs.setdefault("fade_tick_s", 0.005)
        kwargs.setdefault("transition_ms", 60)
        engine = AudioEngine(adapter, **kwargs)
        engines.append(engine)
        engine.start()
        return engine

    yield factory
    for engine in engines:
        engine.stop()


def test_connects_and_applies_base_volume_smoothly(make_engine):
    mock = MockSpotifyAdapter(volume=1.0)
    engine = make_engine(mock, base_volume=0.70)
    assert wait_until(lambda: approx(mock.volume, 0.70) and not engine.status().fading)
    assert len(mock.set_calls) > 2, "expected a smooth multi-step fade, not a jump"
    assert all(b <= a + 1e-9 for a, b in zip(mock.set_calls, mock.set_calls[1:]))
    assert engine.status().connected


def test_zero_transition_is_single_write(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70)
    assert wait_until(lambda: engine.status().connected)
    mock.set_calls.clear()
    engine.apply_override(0.0, transition_ms=0)
    assert wait_until(lambda: approx(mock.volume, 0.0))
    assert mock.set_calls == [0.0]


def test_override_never_overwrites_base_volume(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70)
    for temp in (0.20, 0.85, 0.0):
        engine.apply_override(temp)
        assert wait_until(lambda: approx(mock.volume, temp))
        assert engine.status().base_volume == pytest.approx(0.70)
        assert engine.status().target_volume == pytest.approx(temp)
    engine.clear_override()
    assert wait_until(lambda: approx(mock.volume, 0.70))
    assert engine.status().override_volume is None


def test_base_change_during_override_applies_after_clear(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70)
    engine.apply_override(0.20)
    assert wait_until(lambda: approx(mock.volume, 0.20))
    engine.set_base_volume(0.50)
    assert wait_until(lambda: not engine.status().fading)
    assert approx(mock.volume, 0.20), "override must stay in force"
    engine.clear_override()
    assert wait_until(lambda: approx(mock.volume, 0.50))


def test_missing_spotify_does_not_crash_and_connects_later(make_engine):
    mock = MockSpotifyAdapter(running=False)
    engine = make_engine(mock, base_volume=0.70)
    assert wait_until(lambda: engine.is_running)
    engine.apply_override(0.20)  # commands while Spotify closed are remembered
    assert not engine.status().connected
    assert mock.set_calls == []
    mock.start_spotify(volume=1.0)
    assert wait_until(lambda: approx(mock.volume, 0.20) and engine.status().connected)


def test_spotify_restart_reapplies_target(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70)
    assert wait_until(lambda: engine.status().connected)
    mock.stop_spotify()
    assert wait_until(lambda: not engine.status().connected)
    mock.start_spotify(volume=1.0)  # Spotify starts at 100% after restart
    assert wait_until(lambda: approx(mock.volume, 0.70) and engine.status().connected)


def test_session_recreated_without_disconnect_reapplies_target(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70)
    assert wait_until(lambda: engine.status().connected)
    first_key = engine.status().session_key
    mock.start_spotify(volume=1.0)  # new generation = new session identity
    assert wait_until(lambda: engine.status().session_key != first_key)
    assert wait_until(lambda: approx(mock.volume, 0.70))


def test_write_failure_mid_fade_recovers(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70, transition_ms=100)
    assert wait_until(lambda: engine.status().connected)
    mock.fail_next_sets = 1
    engine.apply_override(0.20)
    assert wait_until(lambda: approx(mock.volume, 0.20) and engine.status().connected)


def test_never_touches_other_sessions_or_master(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    before_others, before_master = dict(mock.other_sessions), mock.master_volume
    engine = make_engine(mock, base_volume=0.70)
    for v in (0.2, 0.85, 0.0, 0.7):
        engine.apply_override(v)
        assert wait_until(lambda: approx(mock.volume, v))
    assert mock.other_sessions == before_others
    assert mock.master_volume == before_master


def test_out_of_range_values_are_clamped(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = make_engine(mock, base_volume=0.70, transition_ms=0)
    engine.apply_override(5.0)
    assert wait_until(lambda: approx(mock.volume, 1.0))
    engine.apply_override(-3.0)
    assert wait_until(lambda: approx(mock.volume, 0.0))


def test_listener_exception_does_not_kill_engine(make_engine):
    mock = MockSpotifyAdapter(volume=0.70)
    engine = AudioEngine(mock, refresh_interval_s=0.05, fade_tick_s=0.005, transition_ms=0)
    engine.add_listener(lambda status: (_ for _ in ()).throw(RuntimeError("boom")))
    engine.start()
    try:
        engine.apply_override(0.3)
        assert wait_until(lambda: approx(mock.volume, 0.3))
        assert engine.is_running
    finally:
        engine.stop()


def test_stop_is_clean_and_idempotent():
    mock = MockSpotifyAdapter()
    engine = AudioEngine(mock, refresh_interval_s=0.05)
    engine.start()
    assert wait_until(lambda: engine.status().connected)
    engine.stop()
    engine.stop()
    assert not engine.is_running
    assert mock.thread_init_calls == 1
    assert mock.thread_shutdown_calls == 1
    assert mock.close_calls >= 1


def test_idle_engine_does_not_busy_poll():
    mock = MockSpotifyAdapter(volume=0.70)
    calls = {"n": 0}
    original = mock.refresh

    def counting_refresh():
        calls["n"] += 1
        return original()

    mock.refresh = counting_refresh
    engine = AudioEngine(mock, base_volume=0.70, refresh_interval_s=0.2, transition_ms=0)
    engine.start()
    try:
        import time
        time.sleep(1.0)
    finally:
        engine.stop()
    assert calls["n"] <= 8, f"refresh called {calls['n']} times in 1s with 0.2s interval"
