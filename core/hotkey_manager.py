"""Global hotkeys: parsing, conflict detection and registration management.

Platform registration lives in the Windows adapters:
  * adapters/windows_keyboard_hook.py  - WH_KEYBOARD_LL hook (default; single keys,
                                          optional key blocking)
  * adapters/windows_hotkeys.py        - legacy RegisterHotKey backend (combos only)
This module is pure logic plus a backend-agnostic manager so it is fully unit-testable.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

log = logging.getLogger("gamemix.hotkeys")

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_MOD_NAMES = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN, "meta": MOD_WIN, "windows": MOD_WIN,
}
_MOD_ORDER = [(MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift"), (MOD_WIN, "Win")]

_SPECIAL_KEYS: dict[str, tuple[int, str]] = {
    "space": (0x20, "Space"), "pgup": (0x21, "PgUp"), "pageup": (0x21, "PgUp"),
    "pgdown": (0x22, "PgDown"), "pagedown": (0x22, "PgDown"), "end": (0x23, "End"),
    "home": (0x24, "Home"), "left": (0x25, "Left"), "up": (0x26, "Up"), "right": (0x27, "Right"),
    "down": (0x28, "Down"), "ins": (0x2D, "Insert"), "insert": (0x2D, "Insert"),
    "del": (0x2E, "Delete"), "delete": (0x2E, "Delete"), "pause": (0x13, "Pause"),
    "scrolllock": (0x91, "ScrollLock"), "backspace": (0x08, "Backspace"), "tab": (0x09, "Tab"),
    "enter": (0x0D, "Enter"), "return": (0x0D, "Enter"), "esc": (0x1B, "Esc"), "escape": (0x1B, "Esc"),
    ",": (0xBC, ","), ".": (0xBE, "."), "-": (0xBD, "-"), "=": (0xBB, "="), ";": (0xBA, ";"),
    "/": (0xBF, "/"), "`": (0xC0, "`"), "[": (0xDB, "["), "]": (0xDD, "]"), "'": (0xDE, "'"), "\\": (0xDC, "\\"),
}
# Protected / system shortcuts GameMix must never try to take over.
# (Ctrl+Alt+Del and Win+L never even reach keyboard hooks.)
_RESERVED = {
    (MOD_CONTROL | MOD_ALT, 0x2E),   # Ctrl+Alt+Del
    (MOD_WIN, ord("L")),             # Win+L (lock)
    (MOD_CONTROL | MOD_SHIFT, 0x1B), # Ctrl+Shift+Esc (Task Manager)
    (MOD_CONTROL, 0x1B),             # Ctrl+Esc (Start)
    (MOD_ALT, 0x09),                 # Alt+Tab
    (MOD_ALT | MOD_SHIFT, 0x09),     # Alt+Shift+Tab
    (MOD_ALT, 0x73),                 # Alt+F4
    (MOD_ALT, 0x1B),                 # Alt+Esc
    (MOD_WIN, 0x09),                 # Win+Tab
}
# Keys that make a single-key binding unusable or dangerous on its own.
_NO_SINGLE = {0x1B: "Esc", 0x0D: "Enter", 0x09: "Tab", 0x08: "Backspace"}


class HotkeyError(ValueError):
    pass


@dataclass(frozen=True)
class Hotkey:
    modifiers: int
    vk: int
    display: str


def parse_hotkey(text: str, allow_single_key: bool = True) -> Hotkey:
    """Parse "Ctrl+Alt+M" / "M" / "F13" etc.

    allow_single_key=False restores the old RegisterHotKey rules (Ctrl/Alt/Win
    required, except F13-F24)."""
    if not text or not text.strip():
        raise HotkeyError("Shortcut is empty")
    parts = [p.strip() for p in text.replace(" ", "").split("+")]
    if text.strip().endswith("++"):  # e.g. "Ctrl++"
        parts = parts[:-2] + ["="]
    if any(p == "" for p in parts):
        raise HotkeyError(f"Invalid shortcut: {text}")
    mods, key_parts = 0, []
    for part in parts:
        flag = _MOD_NAMES.get(part.lower())
        if flag:
            mods |= flag
        else:
            key_parts.append(part)
    if len(key_parts) != 1:
        raise HotkeyError(f"Shortcut needs exactly one non-modifier key: {text}")
    key = key_parts[0]
    low = key.lower()
    if len(key) == 1 and key.isalnum():
        vk, name = ord(key.upper()), key.upper()
    elif low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
        n = int(low[1:])
        vk, name = 0x70 + n - 1, f"F{n}"
    elif low.startswith("num") and low[3:].isdigit() and len(low) == 4:
        vk, name = 0x60 + int(low[3]), f"Num{low[3]}"
    elif low in _SPECIAL_KEYS:
        vk, name = _SPECIAL_KEYS[low]
    else:
        raise HotkeyError(f"Unsupported key '{key}'")
    is_high_f = 0x7C <= vk <= 0x87  # F13-F24 are never used by games
    if not allow_single_key:
        if mods == 0 and not is_high_f:
            raise HotkeyError("This shortcut mode needs Ctrl, Alt or Win")
        if mods == MOD_SHIFT and not is_high_f:
            raise HotkeyError("Shift alone is too easy to hit in-game; add Ctrl or Alt")
    if mods in (0, MOD_SHIFT) and vk in _NO_SINGLE:
        raise HotkeyError(f"{_NO_SINGLE[vk]} can't be used on its own; add Ctrl, Alt or Win")
    if (mods, vk) in _RESERVED:
        raise HotkeyError(f"{text} is reserved by Windows")
    display = "+".join([n for f, n in _MOD_ORDER if mods & f] + [name])
    return Hotkey(mods, vk, display)


def is_single_key(hotkey: Hotkey) -> bool:
    """True when the shortcut has no Ctrl/Alt/Win (Shift+key counts as single: it's just a capital)."""
    return not hotkey.modifiers & (MOD_CONTROL | MOD_ALT | MOD_WIN)


def find_conflicts(bindings: dict[str, str], allow_single_key: bool = True) -> dict[str, str]:
    """Return {action: error} for invalid or duplicate shortcuts inside GameMix."""
    errors: dict[str, str] = {}
    seen: dict[tuple[int, int], str] = {}
    for action, text in bindings.items():
        if not text:
            continue  # empty = disabled
        try:
            hk = parse_hotkey(text, allow_single_key)
        except HotkeyError as exc:
            errors[action] = str(exc)
            continue
        key = (hk.modifiers, hk.vk)
        if key in seen:
            msg = f"{hk.display} is used twice"
            errors[action] = msg
            errors.setdefault(seen[key], msg)
        else:
            seen[key] = action
    return errors


class HotkeyBackendError(RuntimeError):
    """The backend could not start (e.g. the keyboard hook could not be installed)."""


class HotkeyBackend(Protocol):
    # Optional capability flags (read with getattr; default False for old backends):
    #   supports_single_keys - may register keys without Ctrl/Alt/Win
    #   supports_suppress    - can stop the key reaching the foreground app
    def start(self, on_hotkey: Callable[[int], None]) -> None:
        """Raise HotkeyBackendError (or any exception) if the backend can't start."""
    def register(self, hotkey_id: int, modifiers: int, vk: int, suppress: bool = False) -> Optional[str]:
        """Return None on success, otherwise a human readable error."""
    def unregister(self, hotkey_id: int) -> None: ...
    def stop(self) -> None: ...


class HotkeyManager:
    def __init__(
        self,
        backend: HotkeyBackend,
        on_action: Callable[[str], None],
        *,
        debounce_s: float = 0.15,
    ) -> None:
        self._backend = backend
        self._on_action = on_action
        self._debounce = debounce_s
        self._lock = threading.Lock()
        self._ids: dict[int, str] = {}
        self._last_fire: dict[str, float] = {}
        self._started = False
        self._start_error: Optional[str] = None
        self.errors: dict[str, str] = {}
        self.registered: dict[str, str] = {}

    @property
    def supports_single_keys(self) -> bool:
        return bool(getattr(self._backend, "supports_single_keys", False))

    @property
    def supports_suppress(self) -> bool:
        return bool(getattr(self._backend, "supports_suppress", False))

    @property
    def start_error(self) -> Optional[str]:
        return self._start_error

    def start(self) -> bool:
        """Start the backend. Never raises; returns False and keeps the error on failure."""
        if self._started:
            return True
        try:
            self._backend.start(self._handle)
        except Exception as exc:
            self._start_error = str(exc) or exc.__class__.__name__
            log.error("hotkey backend failed to start", extra={"fields": {"error": self._start_error}})
            return False
        self._started = True
        self._start_error = None
        return True

    def apply(self, bindings: dict[str, str], suppress: Optional[dict[str, bool]] = None) -> dict[str, str]:
        """(Re)register all shortcuts. Returns {action: error} for those that failed.

        `suppress` maps action -> True to stop that key reaching other apps
        (only honoured by backends with supports_suppress)."""
        suppress = suppress or {}
        errors = find_conflicts(bindings, self.supports_single_keys)
        if not self.start():
            msg = f"Shortcuts unavailable: {self._start_error}"
            errors = {a: errors.get(a, msg) for a, t in bindings.items() if t}
            with self._lock:
                self._ids.clear()
                self.registered = {}
            self.errors = errors
            return errors
        can_suppress = self.supports_suppress
        with self._lock:
            for hid in list(self._ids):
                self._backend.unregister(hid)
            self._ids.clear()
            self.registered = {}
            next_id = 1
            for action, text in bindings.items():
                if not text or action in errors:
                    continue
                hk = parse_hotkey(text, self.supports_single_keys)
                block = bool(suppress.get(action)) and can_suppress
                if block:
                    err = self._backend.register(next_id, hk.modifiers | MOD_NOREPEAT, hk.vk, suppress=True)
                else:  # keep the old 3-argument call so legacy backends still work
                    err = self._backend.register(next_id, hk.modifiers | MOD_NOREPEAT, hk.vk)
                if err:
                    errors[action] = err
                else:
                    self._ids[next_id] = action
                    self.registered[action] = hk.display
                next_id += 1
        self.errors = errors
        for action, err in errors.items():
            log.warning("hotkey not registered", extra={"fields": {"action": action, "error": err}})
        return errors

    def _handle(self, hotkey_id: int) -> None:
        with self._lock:
            action = self._ids.get(hotkey_id)
            if action is None:
                return
            now = time.monotonic()
            if now - self._last_fire.get(action, 0.0) < self._debounce:
                return
            self._last_fire[action] = now
        try:
            self._on_action(action)
        except Exception:
            log.exception("hotkey action failed", extra={"fields": {"action": action}})

    def stop(self) -> None:
        with self._lock:
            for hid in list(self._ids):
                try:
                    self._backend.unregister(hid)
                except Exception:
                    log.exception("unregister failed")
            self._ids.clear()
        if self._started:
            self._backend.stop()
            self._started = False


class FakeHotkeyBackend:
    """Test/demo backend.

    `taken` simulates combos owned by other apps, `fail_start` simulates a hook
    that can't be installed, and `single_keys` toggles low-level-hook capabilities."""

    def __init__(self, taken: Optional[set[tuple[int, int]]] = None, *, single_keys: bool = True,
                 fail_start: Optional[str] = None) -> None:
        self.taken = taken or set()
        self.active: dict[int, tuple[int, int]] = {}
        self.suppressed: dict[int, bool] = {}
        self._cb: Optional[Callable[[int], None]] = None
        self.stopped = False
        self.supports_single_keys = single_keys
        self.supports_suppress = single_keys
        self.fail_start = fail_start

    def start(self, on_hotkey: Callable[[int], None]) -> None:
        if self.fail_start:
            raise HotkeyBackendError(self.fail_start)
        self._cb = on_hotkey

    def register(self, hotkey_id: int, modifiers: int, vk: int, suppress: bool = False) -> Optional[str]:
        if (modifiers & ~MOD_NOREPEAT, vk) in self.taken:
            return "Already used by another application"
        self.active[hotkey_id] = (modifiers, vk)
        self.suppressed[hotkey_id] = suppress
        return None

    def unregister(self, hotkey_id: int) -> None:
        self.active.pop(hotkey_id, None)
        self.suppressed.pop(hotkey_id, None)

    def stop(self) -> None:
        self.stopped = True

    def press(self, modifiers: int, vk: int) -> None:
        for hid, (m, v) in list(self.active.items()):
            if (m & ~MOD_NOREPEAT, v) == (modifiers, vk) and self._cb:
                self._cb(hid)
