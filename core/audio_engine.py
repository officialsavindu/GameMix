"""Central Spotify volume engine.

* Owns a single worker thread; every adapter (COM) call happens on that thread.
* Keeps the user's base volume separate from temporary overrides
  (ducking / boost / mute will be layered on by the Phase 2 policy engine).
* Applies smooth, configurable transitions.
* Detects Spotify start / close / session re-creation and reconnects,
  re-applying the current target volume automatically.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from adapters.audio_session import SessionKey, SessionLostError, SpotifyAudioAdapter
from core.volume_fade import VolumeFade, clamp_volume

log = logging.getLogger("gamemix.audio_engine")


@dataclass(frozen=True)
class EngineStatus:
    connected: bool
    current_volume: Optional[float]
    target_volume: float
    base_volume: float
    override_volume: Optional[float]
    fading: bool
    session_key: Optional[SessionKey]


StatusListener = Callable[[EngineStatus], None]


class AudioEngine:
    def __init__(
        self,
        adapter: SpotifyAudioAdapter,
        *,
        base_volume: float = 0.70,
        transition_ms: int = 300,
        refresh_interval_s: float = 2.0,
        fade_tick_s: float = 0.015,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._adapter = adapter
        self._clock = clock
        self._refresh_interval = max(0.01, refresh_interval_s)
        self._fade_tick = max(0.001, fade_tick_s)

        self._cond = threading.Condition()
        # --- state shared with callers (guarded by _cond) ---
        self._base = clamp_volume(base_volume)
        self._override: Optional[float] = None
        self._transition_ms = max(0, int(transition_ms))
        self._pending_transition_ms: Optional[int] = None
        self._force_refresh = False
        self._stop_requested = False
        self._status: EngineStatus = self._make_status(False, None, None, False)
        self._listeners: list[StatusListener] = []
        # --- worker-thread-only state ---
        self._connected = False
        self._session_key: Optional[SessionKey] = None
        self._current: Optional[float] = None
        self._fade: Optional[VolumeFade] = None
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ API
    def start(self) -> None:
        with self._cond:
            if self._thread is not None:
                return
            self._stop_requested = False
            self._thread = threading.Thread(target=self._run, name="AudioEngine", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        with self._cond:
            thread = self._thread
            self._stop_requested = True
            self._cond.notify_all()
        if thread is not None:
            thread.join(timeout)
            if thread.is_alive():
                log.error("audio engine worker did not stop in time")
        with self._cond:
            self._thread = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_base_volume(self, volume: float, transition_ms: Optional[int] = None) -> None:
        with self._cond:
            self._base = clamp_volume(volume)
            self._retarget(transition_ms)

    def apply_override(self, volume: float, transition_ms: Optional[int] = None) -> None:
        """Temporary volume (duck / boost / mute). Never touches the base volume."""
        with self._cond:
            self._override = clamp_volume(volume)
            self._retarget(transition_ms)

    def clear_override(self, transition_ms: Optional[int] = None) -> None:
        with self._cond:
            self._override = None
            self._retarget(transition_ms)

    def apply_state(
        self, base_volume: float, override_volume: Optional[float], transition_ms: Optional[int] = None
    ) -> None:
        """Atomically set base + override (used by the policy layer)."""
        with self._cond:
            self._base = clamp_volume(base_volume)
            self._override = None if override_volume is None else clamp_volume(override_volume)
            if transition_ms is not None:
                self._transition_ms = max(0, int(transition_ms))
            self._retarget(transition_ms)

    def set_transition_ms(self, transition_ms: int) -> None:
        with self._cond:
            self._transition_ms = max(0, int(transition_ms))

    def request_refresh(self) -> None:
        with self._cond:
            self._force_refresh = True
            self._cond.notify_all()

    def add_listener(self, listener: StatusListener) -> None:
        with self._cond:
            self._listeners.append(listener)

    def status(self) -> EngineStatus:
        with self._cond:
            return self._status

    # ------------------------------------------------------------ internals
    def _target_locked(self) -> float:
        return self._override if self._override is not None else self._base

    def _retarget(self, transition_ms: Optional[int]) -> None:
        self._pending_transition_ms = self._transition_ms if transition_ms is None else max(0, int(transition_ms))
        self._cond.notify_all()

    def _make_status(
        self, connected: bool, current: Optional[float], key: Optional[SessionKey], fading: bool
    ) -> EngineStatus:
        return EngineStatus(
            connected=connected,
            current_volume=current,
            target_volume=self._target_locked(),
            base_volume=self._base,
            override_volume=self._override,
            fading=fading,
            session_key=key,
        )

    def _run(self) -> None:
        try:
            self._adapter.thread_init()
        except Exception:
            log.exception("adapter thread_init failed; engine not started")
            return
        last_refresh = float("-inf")
        try:
            while True:
                with self._cond:
                    if self._stop_requested:
                        break
                    busy = self._fade is not None or self._pending_transition_ms is not None
                    if busy:
                        timeout = self._fade_tick
                    else:
                        timeout = self._refresh_interval - (self._clock() - last_refresh)
                    if self._fade is not None or (not busy and not self._force_refresh and timeout > 0):
                        self._cond.wait(max(0.0, timeout))
                    if self._stop_requested:
                        break
                    pending = self._pending_transition_ms
                    self._pending_transition_ms = None
                    force = self._force_refresh
                    self._force_refresh = False
                    target = self._target_locked()

                now = self._clock()
                if force or now - last_refresh >= self._refresh_interval:
                    self._refresh(target)
                    last_refresh = self._clock()
                if pending is not None:
                    self._begin_fade(target, pending)
                if self._fade is not None:
                    self._tick_fade()
                self._publish()
        except Exception:
            log.exception("audio engine worker crashed")
        finally:
            try:
                self._adapter.close()
                self._adapter.thread_shutdown()
            except Exception:
                log.exception("adapter shutdown failed")
            self._connected = False
            self._publish()

    def _refresh(self, target: float) -> None:
        try:
            key = self._adapter.refresh()
        except Exception as exc:
            log.warning("spotify session refresh failed", extra={"fields": {"error": exc}})
            key = None

        if key is None:
            if self._connected:
                log.info("spotify audio session lost")
            self._mark_disconnected()
            return

        if not self._connected or key != self._session_key:
            reason = "recreated" if self._connected else "connected"
            self._connected = True
            self._session_key = key
            try:
                self._current = self._adapter.get_volume()
            except SessionLostError:
                self._mark_disconnected()
                return
            log.info(
                "spotify audio session " + reason,
                extra={"fields": {"key": key, "volume": f"{self._current:.2f}", "target": f"{target:.2f}"}},
            )
            with self._cond:
                transition = self._transition_ms
            self._begin_fade(target, transition)
            return

        if self._fade is None:
            try:  # track external changes (e.g. Windows volume mixer) without fighting them
                self._current = self._adapter.get_volume()
            except SessionLostError:
                self._mark_disconnected()

    def _mark_disconnected(self) -> None:
        self._connected = False
        self._session_key = None
        self._current = None
        self._fade = None

    def _begin_fade(self, target: float, transition_ms: int) -> None:
        if not self._connected:
            return  # target is remembered and applied on (re)connect
        start = self._current if self._current is not None else target
        if transition_ms <= 0 or abs(start - target) < 1e-4:
            self._fade = None
            self._write(target)
            return
        self._fade = VolumeFade(start, target, self._clock(), transition_ms / 1000.0)

    def _tick_fade(self) -> None:
        fade = self._fade
        if fade is None:
            return
        now = self._clock()
        self._write(fade.value_at(now))
        if self._fade is fade and fade.is_done(now):
            self._fade = None

    def _write(self, volume: float) -> None:
        try:
            self._adapter.set_volume(volume)
            self._current = volume
        except SessionLostError as exc:
            log.warning("spotify session lost while writing volume", extra={"fields": {"error": exc}})
            self._mark_disconnected()
            with self._cond:
                self._force_refresh = True

    def _publish(self) -> None:
        with self._cond:
            status = self._make_status(self._connected, self._current, self._session_key, self._fade is not None)
            if status == self._status:
                return
            self._status = status
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(status)
            except Exception:
                log.exception("status listener raised")
