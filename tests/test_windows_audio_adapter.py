"""Tests the Windows adapter's session-selection logic using fake COM objects.

These run on any OS. Real Core Audio behaviour is covered by the manual checklist."""
import pytest

from adapters.audio_session import SessionLostError
from adapters.windows_audio import WindowsSpotifyAudioAdapter, snapshot_all_sessions


class FakeVolume:
    def __init__(self, level):
        self.level = level
        self.muted = False
        self.broken = False

    def GetMasterVolume(self):
        if self.broken:
            raise OSError("AUDCLNT_E_DEVICE_INVALIDATED")
        return self.level

    def SetMasterVolume(self, level, ctx):
        if self.broken:
            raise OSError("AUDCLNT_E_DEVICE_INVALIDATED")
        self.level = level

    def GetMute(self):
        return self.muted


class FakeProcess:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name


class FakeSession:
    def __init__(self, name, pid, level, state=1, instance=None):
        self.Process = FakeProcess(name) if name else None
        self.ProcessId = pid
        self.SimpleAudioVolume = FakeVolume(level)
        self.State = state
        self.InstanceIdentifier = instance or f"{name}|{pid}"


@pytest.fixture
def sessions():
    return [
        FakeSession(None, 0, 1.0),  # System Sounds
        FakeSession("Discord.exe", 100, 1.0),
        FakeSession("VALORANT-Win64-Shipping.exe", 200, 0.8),
        FakeSession("Spotify.exe", 300, 1.0, state=0, instance="spot-a"),
        FakeSession("Spotify.exe", 300, 0.9, state=1, instance="spot-b"),
    ]


def make(sessions):
    return WindowsSpotifyAudioAdapter(session_provider=lambda: sessions, manage_com=False)


def test_only_spotify_sessions_are_written(sessions):
    adapter = make(sessions)
    assert adapter.refresh() == ("spot-a", "spot-b")
    adapter.set_volume(0.2)
    assert [s.SimpleAudioVolume.level for s in sessions] == [1.0, 1.0, 0.8, 0.2, 0.2]


def test_reads_from_active_session_first(sessions):
    adapter = make(sessions)
    adapter.refresh()
    assert adapter.get_volume() == pytest.approx(0.9)


def test_missing_spotify_returns_none_and_raises_on_use(sessions):
    adapter = make([s for s in sessions if s.Process is None or s.Process.name() != "Spotify.exe"])
    assert adapter.refresh() is None
    with pytest.raises(SessionLostError):
        adapter.get_volume()
    with pytest.raises(SessionLostError):
        adapter.set_volume(0.5)


def test_invalidated_session_raises_session_lost(sessions):
    adapter = make(sessions)
    adapter.refresh()
    sessions[3].SimpleAudioVolume.broken = True
    with pytest.raises(SessionLostError):
        adapter.set_volume(0.3)
    assert sessions[4].SimpleAudioVolume.level == 0.3  # healthy session still updated


def test_process_name_match_is_case_insensitive():
    s = [FakeSession("SPOTIFY.EXE", 1, 0.5, instance="x")]
    assert make(s).refresh() == ("x",)


def test_process_lookup_failure_is_ignored():
    class Gone(FakeSession):
        @property
        def Process(self):
            raise RuntimeError("NoSuchProcess")

        @Process.setter
        def Process(self, value):
            pass

    s = [Gone("Spotify.exe", 0, 0.5)]
    assert make(s).refresh() is None


def test_snapshot_is_read_only(sessions):
    before = [s.SimpleAudioVolume.level for s in sessions]
    snap = snapshot_all_sessions(lambda: sessions)
    assert [x.process_name for x in snap][0] == "System Sounds"
    assert [s.SimpleAudioVolume.level for s in sessions] == before
