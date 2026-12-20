import pytest

from core.hotkey_manager import (MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, FakeHotkeyBackend, HotkeyError,
                                 HotkeyManager, find_conflicts, parse_hotkey)
from core.settings_store import DEFAULT_HOTKEYS


def test_parse_defaults():
    hk = parse_hotkey("Ctrl+Alt+M")
    assert (hk.modifiers, hk.vk, hk.display) == (MOD_CONTROL | MOD_ALT, ord("M"), "Ctrl+Alt+M")
    for text in DEFAULT_HOTKEYS.values():
        parse_hotkey(text)


@pytest.mark.parametrize("text,display", [
    ("alt+ctrl+m", "Ctrl+Alt+M"), ("Meta+F5", "Win+F5"), ("Ctrl+Shift+PgUp", "Ctrl+Shift+PgUp"),
    ("F13", "F13"), ("Ctrl+Alt+Num5", "Ctrl+Alt+Num5"), ("Ctrl + Alt + 1", "Ctrl+Alt+1"),
])
def test_parse_variants(text, display):
    assert parse_hotkey(text).display == display


@pytest.mark.parametrize("text", ["", "M", "W", "Shift+W", "Ctrl+Alt", "Ctrl+A+B", "Ctrl+Alt+Del", "Ctrl+Foo"])
def test_parse_rejects_bad_or_game_breaking(text):
    with pytest.raises(HotkeyError):
        parse_hotkey(text)


def test_internal_duplicate_conflict_reported_for_both():
    errors = find_conflicts({"toggle_mute": "Ctrl+Alt+M", "toggle_boost": "alt+ctrl+m", "reset": "Ctrl+Alt+R"})
    assert set(errors) == {"toggle_mute", "toggle_boost"}


def test_manager_registers_and_dispatches():
    backend, fired = FakeHotkeyBackend(), []
    mgr = HotkeyManager(backend, fired.append, debounce_s=0)
    assert mgr.apply(DEFAULT_HOTKEYS) == {}
    backend.press(MOD_CONTROL | MOD_ALT, ord("M"))
    backend.press(MOD_CONTROL | MOD_ALT, ord("G"))
    assert fired == ["toggle_mute", "toggle_window"]


def test_external_conflict_reported_and_others_still_work():
    backend = FakeHotkeyBackend(taken={(MOD_CONTROL | MOD_ALT, ord("D"))})
    fired = []
    mgr = HotkeyManager(backend, fired.append, debounce_s=0)
    errors = mgr.apply(DEFAULT_HOTKEYS)
    assert list(errors) == ["toggle_boost"] and "another application" in errors["toggle_boost"]
    backend.press(MOD_CONTROL | MOD_ALT, ord("R"))
    assert fired == ["reset"]


def test_reapply_replaces_old_bindings_and_stop_releases():
    backend, fired = FakeHotkeyBackend(), []
    mgr = HotkeyManager(backend, fired.append, debounce_s=0)
    mgr.apply(DEFAULT_HOTKEYS)
    mgr.apply({**DEFAULT_HOTKEYS, "toggle_mute": "Ctrl+Shift+F9"})
    backend.press(MOD_CONTROL | MOD_ALT, ord("M"))
    backend.press(MOD_CONTROL | MOD_SHIFT, 0x78)
    assert fired == ["toggle_mute"]
    assert len(backend.active) == 5
    mgr.stop()
    assert backend.active == {} and backend.stopped


def test_debounce():
    backend, fired = FakeHotkeyBackend(), []
    mgr = HotkeyManager(backend, fired.append, debounce_s=10)
    mgr.apply({"toggle_mute": "Win+F2"})
    backend.press(MOD_WIN, 0x71)
    backend.press(MOD_WIN, 0x71)
    assert fired == ["toggle_mute"]


def test_empty_binding_disables_action():
    backend = FakeHotkeyBackend()
    mgr = HotkeyManager(backend, lambda a: None)
    assert mgr.apply({"toggle_mute": "", "reset": "Ctrl+Alt+R"}) == {}
    assert list(mgr.registered) == ["reset"]
