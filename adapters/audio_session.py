"""Adapter contract between the audio engine and a Spotify audio session."""
from __future__ import annotations

from typing import Hashable, Optional, Protocol

SessionKey = Hashable


class SessionLostError(RuntimeError):
    """Raised when the Spotify audio session disappears or becomes invalid."""


class SpotifyAudioAdapter(Protocol):
    def thread_init(self) -> None:
        """Called once on the engine worker thread before any other call (COM init)."""

    def thread_shutdown(self) -> None:
        """Called once on the engine worker thread when the engine stops."""

    def refresh(self) -> Optional[SessionKey]:
        """Re-discover Spotify sessions. Returns an identity key, or None if absent.

        A different key means Spotify (re)created its audio session(s)."""

    def get_volume(self) -> float:
        """Current Spotify session volume (0.0-1.0). Raises SessionLostError."""

    def set_volume(self, volume: float) -> None:
        """Set ONLY Spotify's session volume. Raises SessionLostError."""

    def close(self) -> None:
        """Release any held session references."""
