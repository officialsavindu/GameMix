"""Pure key-matching rules used by the low-level keyboard hook."""
import pytest

from core.hotkey_manager import MOD_ALT, MOD_CONTROL, MOD_SHIFT
from core.key_matcher import STALE_HOLD_MS, KeyBinding, KeyMatcher

M, B, P, VK_LCONTROL, VK_LSHIFT = ord("M"), ord("B"), ord("P"), 0xA2, 0xA0


@pytest.fixture
def km():
    m = KeyMatcher()
    m.set_bindings([KeyBinding(1, 0, M, suppress=False), KeyBinding(2, 0, B, suppress=True),
                    KeyBinding(3, MOD_CONTROL | MOD_ALT, P, suppress=True)])
    return m


def test_single_key_fires_once_on_key_down(km):
    d = km.process(M, True, 0, 1000)
    assert (d.fire_id, d.suppress) == (1, False)


def test_auto_repeat_never_refires(km):
    km.process(M, True, 0, 1000)
    for t in range(1030, 3000, 33):  # held for 2 s: Windows sends repeated key-downs
        assert km.process(M, True, 0, t).fire_id is None


def test_key_up_rearms(km):
    assert km.process(M, True, 0, 1000).fire_id == 1
    km.process(M, False, 0, 1100)
    assert km.process(M, True, 0, 1200).fire_id == 1


def test_pass_through_never_suppresses(km):
    assert not km.process(M, True, 0, 0).suppress
    assert not km.process(M, True, 0, 30).suppress
    assert not km.process(M, False, 0, 60).suppress


def test_exclusive_suppresses_down_repeats_and_up(km):
    assert km.process(B, True, 0, 0) == km.process(B, True, 0, 0).__class__(2, True)
    assert km.process(B, True, 0, 40).suppress          # repeat
    assert km.process(B, False, 0, 80).suppress         # matching key-up


def test_modifiers_must_match_exactly(km):
    assert km.process(M, True, MOD_SHIFT, 0).fire_id is None      # capital M while typing
    km.process(M, False, 0, 10)
    assert km.process(M, True, MOD_CONTROL, 20).fire_id is None   # Ctrl+M
    km.process(M, False, 0, 30)
    assert km.process(P, True, MOD_CONTROL, 40).fire_id is None   # partial combo
    km.process(P, False, 0, 50)
    d = km.process(P, True, MOD_CONTROL | MOD_ALT, 60)
    assert (d.fire_id, d.suppress) == (3, True)
    km.process(P, False, 0, 70)
    assert km.process(P, True, MOD_CONTROL | MOD_ALT | MOD_SHIFT, 80).fire_id is None


def test_unmatched_press_of_bound_key_is_not_suppressed(km):
    d = km.process(B, True, MOD_SHIFT, 0)  # Shift+B is not bound; B alone is (exclusive)
    assert (d.fire_id, d.suppress) == (None, False)
    assert not km.process(B, False, 0, 10).suppress


def test_modifier_keys_are_never_touched(km):
    for vk in (VK_LCONTROL, VK_LSHIFT, 0x11, 0x12, 0x5B):
        assert km.process(vk, True, 0, 0).suppress is False
        assert km.process(vk, False, 0, 5).suppress is False


def test_injected_events_ignored_by_default(km):
    assert km.process(M, True, 0, 0, injected=True).fire_id is None
    assert KeyMatcher(ignore_injected=False).process(M, True, 0, 0, injected=True).fire_id is None  # no bindings


def test_allow_fire_false_passes_key_through(km):
    d = km.process(B, True, 0, 0, allow_fire=False)  # GameMix's own window focused
    assert (d.fire_id, d.suppress) == (None, False)
    assert not km.process(B, True, 0, 30).suppress   # its repeats aren't suppressed either
    assert not km.process(B, False, 0, 60).suppress


def test_binding_change_while_held_keeps_suppression_consistent(km):
    assert km.process(B, True, 0, 0).suppress
    km.set_bindings([])                             # user saved new settings mid-press
    assert km.process(B, True, 0, 30).suppress      # repeat still swallowed
    assert km.process(B, False, 0, 60).suppress     # key-up still swallowed
    assert not km.process(B, True, 0, 90).suppress  # next press: no longer bound


def test_missed_key_up_does_not_leave_key_stuck(km):
    assert km.process(M, True, 0, 1000).fire_id == 1
    # key-up lost (e.g. Win+L / UAC desktop switch); next real press comes much later
    assert km.process(M, True, 0, 1000 + STALE_HOLD_MS + 50).fire_id == 1


def test_tick_count_wraparound(km):
    start = 0xFFFFFFF0
    assert km.process(M, True, 0, start).fire_id == 1
    assert km.process(M, True, 0, 20).fire_id is None  # 36 ms later after wrap: a repeat


def test_unbound_keys_are_cheap_and_ignored(km):
    assert not km.is_interesting(ord("W"))
    d = km.process(ord("W"), True, 0, 0)
    assert (d.fire_id, d.suppress) == (None, False)
    assert km.is_interesting(M)
