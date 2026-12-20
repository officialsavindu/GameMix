import pytest

from core.hotkey_manager import (MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, FakeHotkeyBackend, HotkeyError,
                                 HotkeyManager, find_conflicts, is_single_key, parse_hotkey)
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


@pytest.mark.parametrize("text", ["", "Ctrl+Alt", "Ctrl+A+B", "Ctrl+Alt+Del", "Ctrl+Foo"])
def test_parse_rejects_bad_or_reserved(text):
    with pytest.raises(HotkeyError):
        parse_hotkey(text)


@pytest.mark.parametrize("text", ["M", "W", "Shift+W"])
def test_single_keys_rejected_in_legacy_mode(text):
    with pytest.raises(HotkeyError):
        parse_hotkey(text, allow_single_key=False)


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


# ------------------------------------------------------- single-key support
@pytest.mark.parametrize("text,display,mods", [
    ("M", "M", 0), ("b", "B", 0), ("Shift+M", "Shift+M", MOD_SHIFT), ("F5", "F5", 0), ("Num5", "Num5", 0),
])
def test_single_keys_parse(text, display, mods):
    hk = parse_hotkey(text)
    assert (hk.display, hk.modifiers) == (display, mods)
    assert is_single_key(hk)


@pytest.mark.parametrize("text", ["Esc", "Enter", "Tab", "Backspace", "Shift+Tab",
                                  "Alt+Tab", "Alt+F4", "Ctrl+Esc", "Win+L", "Ctrl+Shift+Esc"])
def test_protected_and_unusable_keys_rejected(text):
    with pytest.raises(HotkeyError):
        parse_hotkey(text)


def test_combos_are_not_single_keys():
    assert not is_single_key(parse_hotkey("Ctrl+Alt+M"))
    assert not is_single_key(parse_hotkey("Win+F2"))


def test_single_key_duplicates_detected():
    errors = find_conflicts({"toggle_mute": "M", "toggle_boost": "m", "reset": "R"})
    assert set(errors) == {"toggle_mute", "toggle_boost"}
    assert find_conflicts({"toggle_mute": "M", "toggle_boost": "Shift+M"}) == {}


def test_brief_single_key_layout_registers_and_fires():
    backend, fired = FakeHotkeyBackend(), []
    mgr = HotkeyManager(backend, fired.append, debounce_s=0)
    layout = {"toggle_mute": "M", "toggle_boost": "B", "reset": "R", "play_pause": "P", "toggle_window": "Ctrl+Alt+G"}
    assert mgr.apply(layout) == {}
    for key in "MBRP":
        backend.press(0, ord(key))
    assert fired == ["toggle_mute", "toggle_boost", "reset", "play_pause"]


def test_suppress_flag_passed_to_backend():
    backend = FakeHotkeyBackend()
    mgr = HotkeyManager(backend, lambda a: None)
    mgr.apply({"toggle_mute": "M", "reset": "R"}, {"toggle_mute": True})
    by_key = {backend.active[h][1]: backend.suppressed[h] for h in backend.active}
    assert by_key == {ord("M"): True, ord("R"): False}


def test_legacy_backend_rejects_single_keys_and_never_gets_suppress():
    calls = []

    class Legacy:  # old 3-argument register(), no capability flags
        def start(self, cb): pass
        def register(self, hotkey_id, modifiers, vk):
            calls.append((modifiers, vk))
        def unregister(self, hotkey_id): pass
        def stop(self): pass

    mgr = HotkeyManager(Legacy(), lambda a: None)
    errors = mgr.apply({"toggle_mute": "M", "reset": "Ctrl+Alt+R"}, {"reset": True})
    assert list(errors) == ["toggle_mute"]
    assert len(calls) == 1


def test_backend_start_failure_reported_and_retried():
    backend = FakeHotkeyBackend(fail_start="hook refused")
    mgr = HotkeyManager(backend, lambda a: None)
    errors = mgr.apply({"toggle_mute": "M", "reset": "", "toggle_boost": "Esc"})
    assert set(errors) == {"toggle_mute", "toggle_boost"}
    assert "hook refused" in errors["toggle_mute"]
    assert "on its own" in errors["toggle_boost"]  # validation errors still shown first
    assert mgr.start_error == "hook refused"
    backend.fail_start = None  # e.g. the user presses Save again later
    assert mgr.apply({"toggle_mute": "M"}) == {}
