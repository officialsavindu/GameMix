"""Builds the full object graph for real Windows use or demo/testing mode."""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Optional

from core.audio_engine import AudioEngine
from core.controller import GameMixController, detector_config
from core.discord_detector import DiscordDetector
from core.game_detector import GameDetector
from core.hotkey_manager import FakeHotkeyBackend, HotkeyManager
from core.profile_manager import ProfileManager
from core.settings_store import SettingsStore
from database.database import Database

log = logging.getLogger("gamemix.bootstrap")


def build_controller(db_path: Optional[str | Path] = None, demo: bool = False) -> GameMixController:
    db = Database(db_path)
    settings = SettingsStore(db)
    profiles = ProfileManager(db)
    cfg = settings.get()

    if demo or sys.platform != "win32":
        from adapters.mock_audio import MockSpotifyAdapter
        from adapters.spotify import NullSpotifyControl

        adapter = MockSpotifyAdapter(volume=1.0)
        spotify = NullSpotifyControl()
        hotkey_backend = FakeHotkeyBackend()
    else:
        import comtypes  # noqa: F401  (initialise COM on the main thread before worker threads start)

        from adapters.spotify import SpotifyControl
        from adapters.windows_audio import WindowsSpotifyAudioAdapter
        from adapters.windows_keyboard_hook import LowLevelKeyboardHookBackend

        adapter = WindowsSpotifyAudioAdapter()
        spotify = SpotifyControl()
        hotkey_backend = LowLevelKeyboardHookBackend()

    default = profiles.default_profile()
    engine = AudioEngine(adapter, base_volume=default.normal_volume, transition_ms=default.transition_ms)
    controller = GameMixController(engine, profiles, settings, spotify)

    if demo or sys.platform != "win32":
        capture_factory, find_pid, alive = _demo_capture()
        process_lister, foreground = (lambda: set()), (lambda: None)
    else:
        from adapters import process_monitor
        from adapters.windows_loopback import ProcessLoopbackCapture, find_discord_root_pid

        capture_factory, find_pid, alive = ProcessLoopbackCapture, find_discord_root_pid, process_monitor.pid_alive
        process_lister, foreground = process_monitor.running_process_names, process_monitor.foreground_process_name

    discord = DiscordDetector(
        controller.on_speaking, controller.on_discord_status, controller.on_discord_level,
        capture_factory=capture_factory, find_discord_pid=find_pid, pid_alive=alive,
        config=detector_config(cfg),
    )
    games = GameDetector(profiles.executable_map, controller.on_game_changed,
                         process_lister=process_lister, foreground_provider=foreground,
                         interval_s=cfg.game_poll_interval_s)
    hotkeys = HotkeyManager(hotkey_backend, controller.handle_hotkey)
    controller.attach(discord=discord, games=games, hotkeys=hotkeys)
    return controller


def _demo_capture():
    """Synthetic 'friend talking' audio so the UI can be explored without Discord."""

    from core.demo_audio import synth_voice

    class DemoCapture:
        def __init__(self, pid: int) -> None:
            self._t0 = time.monotonic()

        def open(self) -> None:
            pass

        def read(self, timeout_ms: int):
            time.sleep(timeout_ms / 1000.0)
            t = time.monotonic() - self._t0
            if (t % 10.0) >= 3.0:  # a friend talks for 3 s every 10 s
                return None
            return synth_voice(timeout_ms / 1000.0, t0=t)

        def close(self) -> None:
            pass

    return DemoCapture, (lambda names: 4242), (lambda pid: True)
