"""Pure keyboard-event matching for the low-level keyboard hook backend.

No Win32 calls and no I/O, so the logic the hook relies on is fully unit-testable.
The Windows backend feeds every key event in here and acts on the KeyDecision:
fire an action, and/or swallow the key so the foreground app never sees it.

Rules
-----
* An action fires once, on the first key-down. Auto-repeat key-downs (Windows
  sends them with no "repeat" flag to low-level hooks) never re-fire it.
* Key-up re-arms the key.
* Modifiers must match exactly: "M" does not fire on Shift+M or Ctrl+M, and
  "Ctrl+Alt+M" does not fire on Ctrl+Alt+Shift+M.
* Modifier keys themselves (Ctrl/Alt/Shift/Win) are never swallowed.
* If a key-down was swallowed, its repeats and its key-up are swallowed too,
  so the foreground app never sees an orphaned key-up. This holds even if the
  bindings change while the key is held.
* Missed key-ups (e.g. UAC prompt, Win+L, desktop switch) can't leave a key
  stuck: a key-down arriving more than STALE_HOLD_MS after the last event for
  that key counts as a new press.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

# Win32 virtual-key codes for modifier keys (generic and left/right variants).
MODIFIER_VKS = frozenset({
    0x10, 0x11, 0x12,        # VK_SHIFT, VK_CONTROL, VK_MENU (Alt)
    0xA0, 0xA1, 0xA2, 0xA3,  # VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL
    0xA4, 0xA5,              # VK_LMENU, VK_RMENU
    0x5B, 0x5C,              # VK_LWIN, VK_RWIN
})

# Windows auto-repeat starts after at most ~1 s and then repeats every <=400 ms.
STALE_HOLD_MS = 1100


@dataclass(frozen=True)
class KeyBinding:
    hotkey_id: int
    modifiers: int  # MOD_ALT | MOD_CONTROL | MOD_SHIFT | MOD_WIN (no MOD_NOREPEAT)
    vk: int
    suppress: bool = False


@dataclass(frozen=True)
class KeyDecision:
    fire_id: Optional[int] = None
    suppress: bool = False


PASS = KeyDecision()


@dataclass
class _Held:
    binding: Optional[KeyBinding]  # binding matched on the initial key-down (None = unmatched)
    suppressed: bool
    last_ms: int


class KeyMatcher:
    """Not thread-safe by itself; the hook backend calls it from one thread only.

    `set_bindings` swaps an immutable dict reference, so it may be called from
    another thread while the hook is running.
    """

    def __init__(self, *, ignore_injected: bool = True) -> None:
        self.ignore_injected = ignore_injected
        self._bindings: dict[tuple[int, int], KeyBinding] = {}
        self._bound_vks: frozenset[int] = frozenset()
        self._held: dict[int, _Held] = {}

    # ------------------------------------------------------------ bindings
    def set_bindings(self, bindings: Iterable[KeyBinding]) -> None:
        table = {(b.modifiers, b.vk): b for b in bindings}
        self._bound_vks = frozenset(vk for _, vk in table)
        self._bindings = table  # single reference swap

    def is_interesting(self, vk: int) -> bool:
        """Cheap pre-check so the hook only does extra work for relevant keys."""
        return vk in self._bound_vks or vk in self._held

    def reset(self) -> None:
        self._held.clear()

    # -------------------------------------------------------------- events
    def process(self, vk: int, is_down: bool, modifiers: int, time_ms: int,
                *, injected: bool = False, allow_fire: bool = True) -> KeyDecision:
        if vk in MODIFIER_VKS:
            return PASS
        if injected and self.ignore_injected:
            return PASS
        if is_down:
            return self._down(vk, modifiers, time_ms, allow_fire)
        return self._up(vk)

    def _down(self, vk: int, modifiers: int, time_ms: int, allow_fire: bool) -> KeyDecision:
        held = self._held.get(vk)
        if held is not None and _elapsed(held.last_ms, time_ms) <= STALE_HOLD_MS:
            held.last_ms = time_ms  # auto-repeat: never re-fire
            return KeyDecision(None, held.suppressed)
        binding = self._bindings.get((modifiers, vk)) if allow_fire else None
        suppressed = bool(binding and binding.suppress)
        if binding is None and vk not in self._bound_vks:
            self._held.pop(vk, None)  # nothing to track for keys we don't care about
            return PASS
        self._held[vk] = _Held(binding, suppressed, time_ms)
        if binding is None:
            return PASS
        return KeyDecision(binding.hotkey_id, suppressed)

    def _up(self, vk: int) -> KeyDecision:
        held = self._held.pop(vk, None)
        return KeyDecision(None, bool(held and held.suppressed))


def _elapsed(earlier_ms: int, now_ms: int) -> int:
    # KBDLLHOOKSTRUCT.time is a 32-bit millisecond tick count that wraps (~49.7 days).
    return (now_ms - earlier_ms) & 0xFFFFFFFF
