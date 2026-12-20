"""Game detection: decides which profile is active from running processes."""
from __future__ import annotations

import logging
import threading
from typing import Callable, Iterable, Optional

from models.profile import Profile

log = logging.getLogger("gamemix.game_detector")


def select_game_profile(
    running: Iterable[str],
    foreground: Optional[str],
    exe_map: dict[str, Profile],
    previous: Optional[Profile] = None,
) -> Optional[Profile]:
    """Pick the active game profile (None => Default).

    1. Foreground game wins.
    2. Otherwise keep the previous game while it is still running (no flapping
       when you alt-tab to Discord/desktop).
    3. Otherwise any running game (stable alphabetical choice).
    """
    running_set = {r.lower() for r in running}
    if foreground:
        fg = foreground.lower()
        if fg in exe_map:
            return exe_map[fg]
    matches = [exe_map[exe] for exe in sorted(running_set) if exe in exe_map]
    if not matches:
        return None
    if previous is not None:
        for m in matches:
            if m.name == previous.name:
                return m
    return sorted(matches, key=lambda p: p.name.lower())[0]


class GameDetector:
    def __init__(
        self,
        exe_map_provider: Callable[[], dict[str, Profile]],
        on_change: Callable[[Optional[Profile], Optional[str]], None],
        *,
        process_lister: Optional[Callable[[], set[str]]] = None,
        foreground_provider: Optional[Callable[[], Optional[str]]] = None,
        interval_s: float = 3.0,
    ) -> None:
        if process_lister is None or foreground_provider is None:
            from adapters import process_monitor

            process_lister = process_lister or process_monitor.running_process_names
            foreground_provider = foreground_provider or process_monitor.foreground_process_name
        self._exe_map_provider = exe_map_provider
        self._on_change = on_change
        self._list = process_lister
        self._foreground = foreground_provider
        self._interval = interval_s
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._current: Optional[Profile] = None
        self._current_exe: Optional[str] = None

    @property
    def current(self) -> Optional[Profile]:
        return self._current

    def set_interval(self, seconds: float) -> None:
        self._interval = max(0.05, seconds)

    def poke(self) -> None:
        """Re-evaluate now (e.g. after profiles were edited)."""
        self._wake.set()

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="GameDetector", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)
        self._thread = None

    def check_once(self) -> Optional[Profile]:
        try:
            running = self._list()
            foreground = self._foreground()
            exe_map = self._exe_map_provider()
        except Exception:
            log.exception("process scan failed")
            return self._current
        chosen = select_game_profile(running, foreground, exe_map, self._current)
        exe = None
        if chosen is not None:
            fg = (foreground or "").lower()
            exe = fg if fg in chosen.executables else next((e for e in chosen.executables if e in running), None)
        changed = (chosen is None) != (self._current is None) or (
            chosen is not None and self._current is not None and chosen != self._current
        )
        if changed:
            log.info("active game changed", extra={"fields": {"profile": chosen.name if chosen else "Default", "exe": exe}})
            self._current, self._current_exe = chosen, exe
            try:
                self._on_change(chosen, exe)
            except Exception:
                log.exception("game change callback failed")
        return chosen

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check_once()
            self._wake.wait(self._interval)
            self._wake.clear()
