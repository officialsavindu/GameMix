"""In-memory Spotify adapter so engine/policy logic can be tested without Windows."""
from __future__ import annotations

import threading
from typing import Optional

from adapters.audio_session import SessionKey, SessionLostError
from core.volume_fade import clamp_volume


class MockSpotifyAdapter:
    def __init__(self, running: bool = True, volume: float = 1.0) -> None:
        self._lock = threading.Lock()
        self.running = running
        self.volume = volume
        self.generation = 1
        self.set_calls: list[float] = []
        self.fail_next_sets = 0
        # Things GameMix must never touch:
        self.other_sessions = {"Discord.exe": 1.0, "VALORANT-Win64-Shipping.exe": 0.9}
        self.master_volume = 0.55
        self.thread_init_calls = 0
        self.thread_shutdown_calls = 0
        self.close_calls = 0

    # --- test controls -------------------------------------------------
    def start_spotify(self, volume: float = 1.0) -> None:
        with self._lock:
            self.running = True
            self.generation += 1
            self.volume = volume

    def stop_spotify(self) -> None:
        with self._lock:
            self.running = False

    # --- adapter contract ----------------------------------------------
    def thread_init(self) -> None:
        self.thread_init_calls += 1

    def thread_shutdown(self) -> None:
        self.thread_shutdown_calls += 1

    def refresh(self) -> Optional[SessionKey]:
        with self._lock:
            return ("Spotify.exe", self.generation) if self.running else None

    def get_volume(self) -> float:
        with self._lock:
            if not self.running:
                raise SessionLostError("Spotify not running")
            return self.volume

    def set_volume(self, volume: float) -> None:
        with self._lock:
            if not self.running:
                raise SessionLostError("Spotify not running")
            if self.fail_next_sets > 0:
                self.fail_next_sets -= 1
                raise SessionLostError("simulated session invalidation")
            self.volume = clamp_volume(volume)
            self.set_calls.append(self.volume)

    def close(self) -> None:
        self.close_calls += 1
