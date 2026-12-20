"""Integration: controller + policy + engine + profiles with the mock Spotify adapter."""
import pytest

from adapters.mock_audio import MockSpotifyAdapter
from adapters.spotify import NullSpotifyControl
from core.audio_engine import AudioEngine
from core.controller import GameMixController
from core.hotkey_manager import MOD_ALT, MOD_CONTROL, FakeHotkeyBackend, HotkeyManager
from core.profile_manager import ProfileManager
from core.settings_store import SettingsStore
from database.database import Database
from models.audio_state import AudioMode
from tests.helpers import wait_until


@pytest.fixture
def rig(tmp_path):
    db = Database(tmp_path / "c.db")
    profiles, settings = ProfileManager(db), SettingsStore(db)
    mock = MockSpotifyAdapter(volume=1.0)
    engine = AudioEngine(mock, refresh_interval_s=0.05, fade_tick_s=0.003)
    ctl = GameMixController(engine, profiles, settings, NullSpotifyControl())
    backend = FakeHotkeyBackend()
    ctl.attach(hotkeys=HotkeyManager(backend, ctl.handle_hotkey, debounce_s=0))
    ctl.start()
    yield ctl, mock, profiles, settings, backend
    ctl.shutdown()
    db.close()


def vol(mock, v):
    return wait_until(lambda: abs(mock.volume - v) < 1e-6)


def test_full_brief_scenario(rig):
    ctl, mock, profiles, _, _ = rig
    assert vol(mock, 0.70)
    ctl.on_game_changed(profiles.get("Valorant"), "valorant-win64-shipping.exe")
    assert ctl.state().profile_name == "Valorant"
    ctl.on_speaking(True);  assert vol(mock, 0.20) and ctl.state().mode is AudioMode.DUCKING
    ctl.on_speaking(False); assert vol(mock, 0.70)
    ctl.toggle_boost();     assert vol(mock, 0.85) and ctl.state().mode is AudioMode.BOOSTED
    ctl.on_speaking(True);  assert vol(mock, 0.20)
    ctl.toggle_mute();      assert vol(mock, 0.0) and ctl.state().mode is AudioMode.MUTED
    ctl.on_speaking(False); assert vol(mock, 0.0)
    ctl.toggle_mute();      assert vol(mock, 0.85)
    ctl.reset();            assert vol(mock, 0.70)
    assert ctl.engine.status().base_volume == pytest.approx(0.70)


def test_game_profile_switch_and_close(rig):
    ctl, mock, profiles, _, _ = rig
    ctl.on_game_changed(profiles.get("Roblox"), "robloxplayerbeta.exe")
    ctl.on_speaking(True)
    assert vol(mock, 0.30)
    ctl.on_speaking(False)
    ctl.on_game_changed(None, None)
    assert ctl.state().profile_name == "Default"


def test_editing_active_profile_applies_immediately(rig):
    ctl, mock, profiles, _, _ = rig
    val = profiles.get("Valorant")
    ctl.on_game_changed(val, "x")
    profiles.update(val.with_changes(normal_volume=0.5))
    assert vol(mock, 0.5)


def test_deleting_active_profile_falls_back_to_default(rig):
    ctl, mock, profiles, _, _ = rig
    from models.profile import Profile
    p = profiles.create(Profile("Temp", 0.4, 0.1, 0.9, 0, ("temp.exe",)))
    ctl.on_game_changed(p, "temp.exe")
    assert vol(mock, 0.4)
    profiles.delete(p.id)
    assert vol(mock, 0.70) and ctl.state().profile_name == "Default"


def test_hotkeys_drive_controller(rig):
    ctl, mock, _, _, backend = rig
    requests = []
    ctl.set_ui_request_handler(requests.append)
    backend.press(MOD_CONTROL | MOD_ALT, ord("M")); assert vol(mock, 0.0)
    backend.press(MOD_CONTROL | MOD_ALT, ord("M")); assert vol(mock, 0.70)
    backend.press(MOD_CONTROL | MOD_ALT, ord("D")); assert vol(mock, 0.85)
    backend.press(MOD_CONTROL | MOD_ALT, ord("R")); assert vol(mock, 0.70)
    backend.press(MOD_CONTROL | MOD_ALT, ord("P"))
    backend.press(MOD_CONTROL | MOD_ALT, ord("G"))
    assert ctl._spotify.calls == 1 and requests == ["toggle_window"]


def test_disabling_ducking_in_settings(rig):
    ctl, mock, _, settings, _ = rig
    settings.update(discord_ducking_enabled=False)
    ctl.on_speaking(True)
    assert ctl.state().mode is AudioMode.NORMAL


def test_spotify_missing_then_started(tmp_path):
    db = Database(tmp_path / "m.db")
    mock = MockSpotifyAdapter(running=False)
    engine = AudioEngine(mock, refresh_interval_s=0.05, fade_tick_s=0.003)
    ctl = GameMixController(engine, ProfileManager(db), SettingsStore(db), NullSpotifyControl())
    ctl.start()
    try:
        ctl.toggle_boost()
        assert not ctl.state().spotify_connected
        mock.start_spotify(1.0)
        assert vol(mock, 0.85)
        assert wait_until(lambda: ctl.state().spotify_connected)
    finally:
        ctl.shutdown()


def test_bootstrap_demo_mode_builds_and_runs(tmp_path):
    from core.bootstrap import build_controller
    ctl = build_controller(tmp_path / "demo.db", demo=True)
    ctl.start()
    try:
        assert wait_until(lambda: ctl.state().spotify_connected)
        assert wait_until(lambda: ctl.state().discord_speaking, timeout=6)
    finally:
        ctl.shutdown()


def test_single_key_hotkeys_with_blocking_from_settings(rig):
    ctl, mock, _, settings, backend = rig
    settings.update(hotkeys={"toggle_mute": "M", "toggle_boost": "B"}, hotkey_suppress={"toggle_mute": True})
    assert ctl.apply_hotkeys(settings.get().hotkeys) == {}
    blocked = {backend.active[h][1]: backend.suppressed[h] for h in backend.active}
    assert blocked[ord("M")] is True and blocked[ord("B")] is False
    backend.press(0, ord("M")); assert vol(mock, 0.0)
    backend.press(0, ord("M")); assert vol(mock, 0.70)
    backend.press(0, ord("B")); assert vol(mock, 0.85)


def test_suspend_and_resume_keep_blocking_choice(rig):
    ctl, _, _, settings, backend = rig
    settings.update(hotkeys={"toggle_mute": "M"}, hotkey_suppress={"toggle_mute": True})
    ctl.suspend_hotkeys()
    assert backend.active == {}
    ctl.resume_hotkeys()
    flags = {backend.active[h][1]: backend.suppressed[h] for h in backend.active}
    assert flags[ord("M")] is True
    assert sum(flags.values()) == 1  # only the blocked one
