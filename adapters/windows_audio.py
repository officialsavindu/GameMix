"""Windows Core Audio (WASAPI session) adapter for Spotify, built on pycaw.

Only ISimpleAudioVolume of sessions owned by Spotify.exe is ever written.
The Windows endpoint (master) volume, Discord, microphone and games are never
modified. pycaw/comtypes are imported lazily so this module can be imported
(and its logic unit-tested with fakes) on non-Windows machines.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from adapters.audio_session import SessionKey, SessionLostError
from core.volume_fade import clamp_volume

log = logging.getLogger("gamemix.windows_audio")

SPOTIFY_PROCESS_NAMES: frozenset[str] = frozenset({"spotify.exe"})
AUDIO_SESSION_STATE_ACTIVE = 1


def _com_errors() -> tuple[type[BaseException], ...]:
    errors: list[type[BaseException]] = [OSError]
    try:
        from _ctypes import COMError  # type: ignore[attr-defined]

        errors.append(COMError)
    except ImportError:
        pass
    return tuple(errors)


_COM_ERRORS = _com_errors()


def _default_session_provider() -> Iterable[Any]:
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetAllSessions()


def session_process_name(session: Any) -> Optional[str]:
    """Best-effort executable name for a pycaw AudioSession (None for system sounds)."""
    try:
        proc = session.Process
        if proc is not None:
            return str(proc.name())
    except Exception:  # process exited between enumeration and lookup
        pass
    pid = getattr(session, "ProcessId", 0) or 0
    if pid:
        try:
            import psutil

            return psutil.Process(pid).name()
        except Exception:
            return None
    return None


def session_simple_volume(session: Any) -> Optional[Any]:
    vol = getattr(session, "SimpleAudioVolume", None)
    if vol is not None:
        return vol
    try:  # older pycaw versions
        from pycaw.pycaw import ISimpleAudioVolume

        return session._ctl.QueryInterface(ISimpleAudioVolume)
    except Exception:
        return None


def session_identity(session: Any) -> str:
    for attr in ("InstanceIdentifier", "Identifier"):
        try:
            value = getattr(session, attr)
            if value:
                return str(value)
        except Exception:
            continue
    return f"pid:{getattr(session, 'ProcessId', 0)}"


def session_state(session: Any) -> int:
    try:
        return int(session.State)
    except Exception:
        return -1


@dataclass(frozen=True)
class SessionSnapshot:
    process_name: str
    pid: int
    volume: Optional[float]
    muted: Optional[bool]
    state: int


class WindowsSpotifyAudioAdapter:
    def __init__(
        self,
        process_names: frozenset[str] = SPOTIFY_PROCESS_NAMES,
        session_provider: Callable[[], Iterable[Any]] = _default_session_provider,
        manage_com: bool = True,
    ) -> None:
        self._names = frozenset(n.lower() for n in process_names)
        self._provider = session_provider
        self._manage_com = manage_com
        self._volumes: list[Any] = []
        self._key: Optional[SessionKey] = None
        self._com_ready = False

    # COM must be initialised on the thread that uses the interfaces.
    def thread_init(self) -> None:
        if not self._manage_com:
            return
        import comtypes

        comtypes.CoInitialize()
        self._com_ready = True

    def thread_shutdown(self) -> None:
        self.close()
        if self._com_ready:
            import comtypes

            comtypes.CoUninitialize()
            self._com_ready = False

    def refresh(self) -> Optional[SessionKey]:
        try:
            sessions = list(self._provider())
        except _COM_ERRORS as exc:
            log.warning("session enumeration failed", extra={"fields": {"error": exc}})
            self.close()
            return None

        matched: list[tuple[Any, Any]] = []
        for session in sessions:
            name = session_process_name(session)
            if not name or name.lower() not in self._names:
                continue
            vol = session_simple_volume(session)
            if vol is not None:
                matched.append((session, vol))

        if not matched:
            self.close()
            return None

        # Read volume from an active (playing) session first when possible.
        matched.sort(key=lambda item: 0 if session_state(item[0]) == AUDIO_SESSION_STATE_ACTIVE else 1)
        self._volumes = [vol for _, vol in matched]
        self._key = tuple(sorted(session_identity(s) for s, _ in matched))
        return self._key

    def get_volume(self) -> float:
        if not self._volumes:
            raise SessionLostError("no Spotify audio session")
        try:
            return clamp_volume(float(self._volumes[0].GetMasterVolume()))
        except _COM_ERRORS as exc:
            raise SessionLostError(str(exc)) from exc

    def set_volume(self, volume: float) -> None:
        if not self._volumes:
            raise SessionLostError("no Spotify audio session")
        level = clamp_volume(volume)
        failures = 0
        for vol in self._volumes:  # Spotify can own one session per output device
            try:
                vol.SetMasterVolume(level, None)
            except _COM_ERRORS:
                failures += 1
        if failures:
            raise SessionLostError(f"{failures} Spotify session(s) became invalid")

    def close(self) -> None:
        self._volumes = []
        self._key = None


# ---------------------------------------------------------------------------
# Diagnostics used by the Phase 1 proof of concept (read-only).
# ---------------------------------------------------------------------------
def snapshot_all_sessions(
    session_provider: Callable[[], Iterable[Any]] = _default_session_provider,
) -> list[SessionSnapshot]:
    result: list[SessionSnapshot] = []
    for session in session_provider():
        name = session_process_name(session) or "System Sounds"
        vol_iface = session_simple_volume(session)
        volume: Optional[float] = None
        muted: Optional[bool] = None
        if vol_iface is not None:
            try:
                volume = float(vol_iface.GetMasterVolume())
                muted = bool(vol_iface.GetMute())
            except _COM_ERRORS:
                pass
        result.append(
            SessionSnapshot(name, int(getattr(session, "ProcessId", 0) or 0), volume, muted, session_state(session))
        )
    return result


def read_endpoint_master_volume() -> Optional[float]:
    """Read (never write) the default output device master volume."""
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        device = AudioUtilities.GetSpeakers()
        endpoint = getattr(device, "EndpointVolume", None)
        if endpoint is None:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL

            iface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            endpoint = cast(iface, POINTER(IAudioEndpointVolume))
        return float(endpoint.GetMasterVolumeLevelScalar())
    except Exception as exc:
        log.warning("could not read endpoint master volume", extra={"fields": {"error": exc}})
        return None
