"""Typed application settings persisted as JSON values in SQLite."""
from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Callable

from database.database import Database

DEFAULT_HOTKEYS: dict[str, str] = {
    "toggle_mute": "Ctrl+Alt+M",
    "toggle_boost": "Ctrl+Alt+D",
    "reset": "Ctrl+Alt+R",
    "play_pause": "Ctrl+Alt+P",
    "toggle_window": "Ctrl+Alt+G",
}

HOTKEY_LABELS: dict[str, str] = {
    "toggle_mute": "Toggle Spotify mute",
    "toggle_boost": "Toggle music boost",
    "reset": "Reset to normal volume",
    "play_pause": "Pause / resume Spotify",
    "toggle_window": "Show / hide GameMix",
}


@dataclass(frozen=True)
class AppSettings:
    discord_ducking_enabled: bool = True
    vad_sensitivity: int = 2              # 0 low .. 3 very high
    speech_attack_ms: int = 150
    silence_release_ms: int = 1000
    hotkeys: dict = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    # action -> True: block the key so the foreground app/game never receives it
    hotkey_suppress: dict = field(default_factory=lambda: {a: False for a in DEFAULT_HOTKEYS})
    launch_on_startup: bool = False
    minimize_to_tray: bool = True
    start_minimized: bool = False
    boost_resets_on_profile_change: bool = False
    discord_process_names: tuple = ("discord.exe", "discordptb.exe", "discordcanary.exe")
    game_poll_interval_s: float = 3.0

    def validated(self) -> "AppSettings":
        hk = dict(DEFAULT_HOTKEYS)
        hk.update({k: str(v) for k, v in (self.hotkeys or {}).items() if k in DEFAULT_HOTKEYS})
        sup = {a: False for a in DEFAULT_HOTKEYS}
        sup.update({k: bool(v) for k, v in (self.hotkey_suppress or {}).items() if k in DEFAULT_HOTKEYS})
        return replace(
            self,
            vad_sensitivity=max(0, min(3, int(self.vad_sensitivity))),
            speech_attack_ms=max(40, min(1000, int(self.speech_attack_ms))),
            silence_release_ms=max(200, min(10000, int(self.silence_release_ms))),
            hotkeys=hk,
            hotkey_suppress=sup,
            discord_process_names=tuple(n.lower() for n in self.discord_process_names),
            game_poll_interval_s=max(1.0, min(30.0, float(self.game_poll_interval_s))),
        )


class SettingsStore:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._listeners: list[Callable[[AppSettings], None]] = []
        self._cache = self._load()

    def add_listener(self, cb: Callable[[AppSettings], None]) -> None:
        self._listeners.append(cb)

    def get(self) -> AppSettings:
        with self._lock:
            return self._cache

    def _load(self) -> AppSettings:
        raw = dict(self._db.query("SELECT key, value FROM settings"))
        known = {f.name for f in fields(AppSettings)}
        values = {}
        for key, text in raw.items():
            if key in known:
                try:
                    values[key] = json.loads(text)
                except ValueError:
                    continue
        if "discord_process_names" in values:
            values["discord_process_names"] = tuple(values["discord_process_names"])
        try:
            return AppSettings(**values).validated()
        except (TypeError, ValueError):
            return AppSettings().validated()

    def save(self, settings: AppSettings) -> AppSettings:
        settings = settings.validated()
        with self._lock:
            with self._db.transaction() as conn:
                for key, value in asdict(settings).items():
                    if isinstance(value, tuple):
                        value = list(value)
                    conn.execute(
                        "INSERT INTO settings(key, value) VALUES (?, ?)"
                        " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, json.dumps(value)),
                    )
            self._cache = settings
        for cb in list(self._listeners):
            cb(settings)
        return settings

    def update(self, **changes) -> AppSettings:
        return self.save(replace(self.get(), **changes))
