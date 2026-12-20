"""Discord voice detector: process-loopback capture -> VAD -> speaking events."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional, Protocol

import numpy as np

from core.vad import FrameChunker, FrameClassifier, SpeechStateMachine, level_dbfs

log = logging.getLogger("gamemix.discord")


class DiscordStatus(str, Enum):
    DISABLED = "Disabled"
    WAITING = "Waiting for Discord"
    LISTENING = "Listening"
    SPEAKING = "Voice detected"
    UNSUPPORTED = "Unsupported Windows version"
    ERROR = "Capture error"


class AudioCapture(Protocol):
    def open(self) -> None: ...
    def read(self, timeout_ms: int) -> Optional[np.ndarray]:
        """Return mono float32 @16 kHz, or None if nothing arrived in time."""
    def close(self) -> None: ...


class CaptureUnsupportedError(RuntimeError):
    """Process-loopback capture isn't available on this system."""


@dataclass(frozen=True)
class DetectorConfig:
    enabled: bool = True
    sensitivity: int = 2
    attack_ms: int = 150
    release_ms: int = 1000
    process_names: tuple[str, ...] = ("discord.exe", "discordptb.exe", "discordcanary.exe")


class DiscordDetector:
    def __init__(
        self,
        on_speaking: Callable[[bool], None],
        on_status: Callable[[DiscordStatus, str], None],
        on_level: Callable[[float], None] = lambda db: None,
        *,
        capture_factory: Callable[[int], AudioCapture],
        find_discord_pid: Callable[[tuple[str, ...]], Optional[int]],
        pid_alive: Callable[[int], bool],
        classifier: Optional[FrameClassifier] = None,
        config: DetectorConfig = DetectorConfig(),
        retry_interval_s: float = 3.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._on_speaking = on_speaking
        self._on_status = on_status
        self._on_level = on_level
        self._capture_factory = capture_factory
        self._find_pid = find_discord_pid
        self._pid_alive = pid_alive
        self._classifier = classifier or FrameClassifier(config.sensitivity)
        self._config = config
        self._retry = retry_interval_s
        self._clock = clock
        self._state = SpeechStateMachine(config.attack_ms, config.release_ms)
        self._stop = threading.Event()
        self._reconfigure = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.status = DiscordStatus.DISABLED

    # -------------------------------------------------------------- public
    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="DiscordDetector", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._reconfigure.set()
        if self._thread:
            self._thread.join(timeout)
        self._thread = None

    def update_config(self, config: DetectorConfig) -> None:
        with self._lock:
            old = self._config
            self._config = config
            self._classifier.set_sensitivity(config.sensitivity)
            self._state.attack_ms = config.attack_ms
            self._state.release_ms = config.release_ms
        if old.enabled != config.enabled or old.process_names != config.process_names:
            self._reconfigure.set()

    # ------------------------------------------------------------ internals
    def _set_status(self, status: DiscordStatus, detail: str = "") -> None:
        if status != self.status:
            self.status = status
            log.info("discord detector status", extra={"fields": {"status": status.value, "detail": detail}})
        try:
            self._on_status(status, detail)
        except Exception:
            log.exception("status callback failed")

    def _emit_speaking(self, transition: Optional[bool]) -> None:
        if transition is None:
            return
        self._set_status(DiscordStatus.SPEAKING if transition else DiscordStatus.LISTENING)
        try:
            self._on_speaking(transition)
        except Exception:
            log.exception("speaking callback failed")

    def _wait(self, seconds: float) -> bool:
        """Sleep unless stopped/reconfigured. Returns True if we should stop."""
        self._reconfigure.wait(seconds)
        self._reconfigure.clear()
        return self._stop.is_set()

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                cfg = self._config
            if not cfg.enabled:
                self._set_status(DiscordStatus.DISABLED)
                if self._wait(3600):
                    break
                continue
            try:
                pid = self._find_pid(cfg.process_names)
            except Exception:
                log.exception("discord lookup failed")
                pid = None
            if pid is None:
                self._set_status(DiscordStatus.WAITING)
                if self._wait(self._retry):
                    break
                continue
            outcome = self._capture_session(pid)
            if outcome == "unsupported":
                if self._wait(3600):  # nothing will change until restart/settings change
                    break
            elif outcome == "error":
                if self._wait(self._retry):
                    break
        self._emit_speaking(self._state.force_silent())

    def _capture_session(self, pid: int) -> str:
        self._reconfigure.clear()
        try:
            capture = self._capture_factory(pid)
            capture.open()
        except CaptureUnsupportedError as exc:
            self._set_status(DiscordStatus.UNSUPPORTED, str(exc))
            return "unsupported"
        except Exception as exc:
            log.exception("could not start Discord capture")
            self._set_status(DiscordStatus.ERROR, str(exc))
            return "error"

        log.info("capturing Discord output", extra={"fields": {"pid": pid}})
        self._set_status(DiscordStatus.LISTENING, f"PID {pid}")
        chunker = FrameChunker()
        last_audio = self._clock()
        last_alive_check = last_audio
        last_level_emit = 0.0
        outcome = "ended"
        try:
            while not self._stop.is_set():
                if self._reconfigure.is_set():
                    break
                try:
                    samples = capture.read(100)
                except Exception as exc:
                    log.warning("capture read failed", extra={"fields": {"error": exc}})
                    self._set_status(DiscordStatus.ERROR, str(exc))
                    outcome = "error"
                    break
                now = self._clock()
                if samples is not None and samples.size:
                    last_audio = now
                    with self._lock:
                        for frame in chunker.push(samples):
                            self._emit_speaking(self._state.feed(self._classifier.is_speech(frame)))
                    if now - last_level_emit > 0.08:
                        last_level_emit = now
                        self._on_level(level_dbfs(samples))
                else:
                    gap_ms = (now - last_audio) * 1000.0
                    if gap_ms >= 100:
                        with self._lock:
                            self._emit_speaking(self._state.advance_silence(gap_ms))
                        last_audio = now
                        if now - last_level_emit > 0.08:
                            last_level_emit = now
                            self._on_level(-96.0)
                if now - last_alive_check > 2.0:
                    last_alive_check = now
                    if not self._pid_alive(pid):
                        log.info("Discord process exited", extra={"fields": {"pid": pid}})
                        break
        finally:
            try:
                capture.close()
            except Exception:
                log.exception("capture close failed")
            self._emit_speaking(self._state.force_silent())
            self._on_level(-96.0)
        return outcome
