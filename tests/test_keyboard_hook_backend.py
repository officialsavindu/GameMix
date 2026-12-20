"""LowLevelKeyboardHookBackend event handling, without the Win32 hook itself."""
import ctypes
import sys
import threading

import pytest

from adapters.windows_keyboard_hook import (LLKHF_INJECTED, KBDLLHOOKSTRUCT, LowLevelKeyboardHookBackend)
from core.hotkey_manager import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, HotkeyBackendError, HotkeyManager
from tests.helpers import wait_until

M, R = ord("M"), ord("R")


@pytest.fixture
def rig():
    state = {"mods": 0, "own": False}
    fired = []
    backend = LowLevelKeyboardHookBackend(modifier_state=lambda: state["mods"],
                                          own_process_focused=lambda: state["own"])
    backend._on_hotkey = fired.append
    backend._start_dispatcher()  # everything except installing the real hook
    yield backend, state, fired
    backend.stop()


def test_struct_layout_matches_windows():
    expected = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 20
    assert ctypes.sizeof(KBDLLHOOKSTRUCT) == expected


def test_event_dispatched_on_worker_thread_not_hook_thread(rig):
    backend, _, _ = rig
    seen = []
    backend._on_hotkey = lambda hid: seen.append((hid, threading.current_thread().name))
    backend.register(1, MOD_NOREPEAT, M)
    backend.handle_event(M, True, 0, 0)
    assert wait_until(lambda: seen == [(1, "HotkeyDispatch")])


def test_single_key_and_repeat_and_suppress(rig):
    backend, _, fired = rig
    backend.register(1, MOD_NOREPEAT, M, suppress=True)
    assert backend.handle_event(M, True, 0, 0).suppress
    assert backend.handle_event(M, True, 0, 40).suppress     # auto-repeat
    assert backend.handle_event(M, False, 0, 80).suppress    # key-up
    assert wait_until(lambda: fired == [1])


def test_combo_uses_live_modifier_state(rig):
    backend, state, fired = rig
    backend.register(5, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, R)
    backend.handle_event(R, True, 0, 0)
    backend.handle_event(R, False, 0, 10)
    state["mods"] = MOD_CONTROL | MOD_ALT
    backend.handle_event(R, True, 0, 20)
    assert wait_until(lambda: fired == [5])


def test_ignored_while_gamemix_window_focused(rig):
    backend, state, fired = rig
    backend.register(1, MOD_NOREPEAT, M, suppress=True)
    state["own"] = True
    d = backend.handle_event(M, True, 0, 0)
    assert (d.fire_id, d.suppress) == (None, False)


def test_injected_keys_ignored(rig):
    backend, _, _ = rig
    backend.register(1, MOD_NOREPEAT, M)
    assert backend.handle_event(M, True, LLKHF_INJECTED, 0).fire_id is None


def test_unregister_and_duplicate(rig):
    backend, _, _ = rig
    assert backend.register(1, MOD_NOREPEAT, M) is None
    assert "another GameMix action" in backend.register(2, 0, M)
    backend.unregister(1)
    assert backend.handle_event(M, True, 0, 0).fire_id is None


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows failure path")
def test_start_fails_cleanly_off_windows():
    backend = LowLevelKeyboardHookBackend()
    with pytest.raises(HotkeyBackendError):
        backend.start(lambda hid: None)
    backend.stop()


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows failure path")
def test_manager_reports_hook_failure_for_every_shortcut():
    mgr = HotkeyManager(LowLevelKeyboardHookBackend(), lambda a: None)
    errors = mgr.apply({"toggle_mute": "M", "reset": "Ctrl+Alt+R", "play_pause": ""})
    assert set(errors) == {"toggle_mute", "reset"}
    assert all("Shortcuts unavailable" in e for e in errors.values())
    mgr.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="installs a real hook (Windows only)")
def test_real_hook_installs_and_removes():
    backend = LowLevelKeyboardHookBackend()
    backend.start(lambda hid: None)
    assert backend._hook_handle
    backend.stop()
    assert backend._hook_handle is None
