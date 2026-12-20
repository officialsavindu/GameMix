"""GameMixController: glues detectors, hotkeys and the policy to the audio engine.

UI-independent. The UI only calls the public command methods and reads
`state()` snapshots — it never touches Windows APIs directly.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field, replace
from typing import Callable, Optional

from core.audio_engine import AudioEngine, EngineStatus
from core.audio_policy import AudioPolicy
from core.discord_detector import DetectorConfig, DiscordDetector, DiscordStatus
from core.game_detector import GameDetector
from core.hotkey_manager import HotkeyManager
from core.profile_manager import ProfileManager
from core.settings_store import AppSettings, SettingsStore
from models.audio_state import AudioMode
from models.profile import Profile

log = logging.getLogger("gamemix.controller")

UI_ACTIONS = {"toggle_window"}


@dataclass(frozen=True)
class AppState:
    spotify_connected: bool = False
    spotify_volume: Optional[float] = None
    target_volume: float = 0.70
    mode: AudioMode = AudioMode.NORMAL
    profile_name: str = "Default"
    active_game_exe: Optional[str] = None
    discord_status: DiscordStatus = DiscordStatus.DISABLED
    discord_detail: str = ""
    discord_speaking: bool = False
    discord_level_db: float = -96.0
    manual_mute: bool = False
    manual_boost: bool = False
    hotkey_errors: dict = field(default_factory=dict)


class GameMixController:
    def __init__(self, engine: AudioEngine, profiles: ProfileManager, settings: SettingsStore,
                 spotify_control) -> None:
        self.engine = engine
        self.profiles = profiles
        self.settings = settings
        self._spotify = spotify_control
        self._lock = threading.RLock()
        cfg = settings.get()
        self._policy = AudioPolicy(profiles.default_profile(),
                                   boost_resets_on_profile_change=cfg.boost_resets_on_profile_change)
        self._policy.discord_ducking_enabled = cfg.discord_ducking_enabled
        self._game_profile_id: Optional[int] = None
        self._state = AppState(profile_name=self._policy.profile.name)
        self._listeners: list[Callable[[AppState], None]] = []
        self._ui_request: Callable[[str], None] = lambda action: None
        self.discord: Optional[DiscordDetector] = None
        self.games: Optional[GameDetector] = None
        self.hotkeys: Optional[HotkeyManager] = None
        engine.add_listener(self._on_engine_status)
        profiles.add_listener(self._on_profiles_changed)
        settings.add_listener(self._on_settings_changed)

    # --------------------------------------------------------------- wiring
    def attach(self, *, discord: Optional[DiscordDetector] = None, games: Optional[GameDetector] = None,
               hotkeys: Optional[HotkeyManager] = None) -> None:
        self.discord, self.games, self.hotkeys = discord, games, hotkeys

    def set_ui_request_handler(self, handler: Callable[[str], None]) -> None:
        self._ui_request = handler

    def add_listener(self, cb: Callable[[AppState], None]) -> None:
        self._listeners.append(cb)

    def start(self) -> None:
        self.engine.start()
        self._apply()
        if self.games:
            self.games.start()
        if self.discord:
            self.discord.start()
        if self.hotkeys:
            cfg = self.settings.get()
            errors = self.hotkeys.apply(cfg.hotkeys, cfg.hotkey_suppress)
            self._update(hotkey_errors=dict(errors))

    def shutdown(self) -> None:
        log.info("shutting down")
        for name, stop in (("hotkeys", self.hotkeys and self.hotkeys.stop),
                           ("discord", self.discord and self.discord.stop),
                           ("games", self.games and self.games.stop),
                           ("engine", self.engine.stop)):
            if stop:
                try:
                    stop()
                except Exception:
                    log.exception("failed to stop %s", name)

    # ------------------------------------------------------------- commands
    def state(self) -> AppState:
        with self._lock:
            return self._state

    def policy_profile(self) -> Profile:
        with self._lock:
            return self._policy.profile

    def toggle_mute(self) -> None:
        with self._lock:
            self._policy.toggle_mute()
            self._apply()

    def toggle_boost(self) -> None:
        with self._lock:
            self._policy.toggle_boost()
            self._apply()

    def reset(self) -> None:
        with self._lock:
            self._policy.reset()
            self._apply()

    def play_pause(self) -> str:
        try:
            return self._spotify.play_pause()
        except Exception:
            log.exception("play/pause failed")
            return "error"

    def handle_hotkey(self, action: str) -> None:
        log.info("hotkey", extra={"fields": {"action": action}})
        if action == "toggle_mute":
            self.toggle_mute()
        elif action == "toggle_boost":
            self.toggle_boost()
        elif action == "reset":
            self.reset()
        elif action == "play_pause":
            self.play_pause()
        elif action in UI_ACTIONS:
            self._ui_request(action)

    def apply_hotkeys(self, bindings: dict[str, str],
                      suppress: Optional[dict[str, bool]] = None) -> dict[str, str]:
        if not self.hotkeys:
            return {}
        if suppress is None:
            suppress = self.settings.get().hotkey_suppress
        errors = self.hotkeys.apply(bindings, suppress)
        self._update(hotkey_errors=dict(errors))
        return errors

    def suspend_hotkeys(self) -> None:
        """Temporarily release global shortcuts (e.g. while the user records a new one)."""
        if self.hotkeys:
            self.hotkeys.apply({})

    def resume_hotkeys(self) -> None:
        if self.hotkeys:
            cfg = self.settings.get()
            self.apply_hotkeys(cfg.hotkeys, cfg.hotkey_suppress)

    @property
    def hotkeys_support_single_keys(self) -> bool:
        return bool(self.hotkeys and self.hotkeys.supports_single_keys)

    @property
    def hotkeys_support_blocking(self) -> bool:
        return bool(self.hotkeys and self.hotkeys.supports_suppress)

    # -------------------------------------------------------------- events
    def on_speaking(self, speaking: bool) -> None:
        with self._lock:
            self._policy.set_discord_speaking(speaking)
            self._apply(discord_speaking=speaking)

    def on_discord_status(self, status: DiscordStatus, detail: str) -> None:
        self._update(discord_status=status, discord_detail=detail)

    def on_discord_level(self, db: float) -> None:
        self._update(discord_level_db=db, notify=False)

    def on_game_changed(self, profile: Optional[Profile], exe: Optional[str]) -> None:
        with self._lock:
            self._game_profile_id = profile.id if profile else None
            self._policy.set_profile(profile or self.profiles.default_profile())
            self._apply(active_game_exe=exe)

    # ------------------------------------------------------------ internals
    def _on_profiles_changed(self) -> None:
        with self._lock:
            current = None
            if self._game_profile_id is not None:
                current = next((p for p in self.profiles.list_profiles() if p.id == self._game_profile_id), None)
            if current is None:
                self._game_profile_id = None
            self._policy.set_profile(current or self.profiles.default_profile())
            self._apply()
        if self.games:
            self.games.poke()

    def _on_settings_changed(self, cfg: AppSettings) -> None:
        with self._lock:
            self._policy.boost_resets_on_profile_change = cfg.boost_resets_on_profile_change
            self._policy.discord_ducking_enabled = cfg.discord_ducking_enabled
            self._apply()
        if self.discord:
            self.discord.update_config(detector_config(cfg))
        if self.games:
            self.games.set_interval(cfg.game_poll_interval_s)

    def _apply(self, **extra) -> None:
        with self._lock:
            d = self._policy.decision()
            override = None if d.mode is AudioMode.NORMAL else d.volume
            self.engine.apply_state(d.base_volume, override, d.transition_ms)
            self._update(mode=d.mode, target_volume=d.volume, profile_name=d.profile_name,
                         manual_mute=self._policy.manual_mute, manual_boost=self._policy.manual_boost, **extra)

    def _on_engine_status(self, status: EngineStatus) -> None:
        self._update(spotify_connected=status.connected, spotify_volume=status.current_volume,
                     notify=not status.fading)

    def _update(self, notify: bool = True, **changes) -> None:
        with self._lock:
            self._state = replace(self._state, **changes)
            state = self._state
        if notify:
            for cb in list(self._listeners):
                try:
                    cb(state)
                except Exception:
                    log.exception("state listener failed")


def detector_config(cfg: AppSettings) -> DetectorConfig:
    return DetectorConfig(
        enabled=cfg.discord_ducking_enabled,
        sensitivity=cfg.vad_sensitivity,
        attack_ms=cfg.speech_attack_ms,
        release_ms=cfg.silence_release_ms,
        process_names=tuple(cfg.discord_process_names),
    )
