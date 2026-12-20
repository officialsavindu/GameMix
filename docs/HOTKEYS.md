# Global shortcuts: low-level keyboard hook

GameMix uses a Windows low-level keyboard hook (`WH_KEYBOARD_LL`) for global shortcuts
(`adapters/windows_keyboard_hook.py`). The older `RegisterHotKey` backend
(`adapters/windows_hotkeys.py`) is still in the project but no longer used by default.

## What it allows
- Single keys (`M`, `B`, `R`, `P`) as well as combinations (`Ctrl+Alt+G`).
- No "already used by another application" failures: every app still sees keys.
- Per-shortcut **Block key** option (off by default) that stops the key reaching other apps.

## How it works
| Thread | Job |
|---|---|
| `KeyboardHook` | Installs the hook with `SetWindowsHookExW` and runs the Win32 message loop Windows needs to call it. The callback only looks the key up and queues the action, then calls `CallNextHookEx` (or returns 1 to block). `UnhookWindowsHookEx` runs when the loop ends. |
| `HotkeyDispatch` | Takes queued actions and calls `HotkeyManager` → controller. The show/hide action reaches Qt through the existing queued signal; no widget is touched from these threads. |

The rules for when an action fires live in `core/key_matcher.py` (pure Python, unit-tested):
- fires once on the first key-down; auto-repeat key-downs never re-fire; key-up re-arms
- modifiers must match exactly (`M` doesn't fire on `Shift+M` or `Ctrl+M`)
- Ctrl/Alt/Shift/Win keys are never blocked
- if a key-down was blocked, its repeats and key-up are blocked too (even if settings change mid-press)
- a key-down more than 1.1 s after the last event for that key counts as a new press, so a lost key-up can't leave a key stuck
- simulated keys from other programs (`LLKHF_INJECTED`) are ignored
- nothing fires while GameMix's own window is focused

## Windows limitations
1. **Callback time limit.** Windows silently removes a low-level hook whose callback is too slow
   (`LowLevelHooksTimeout`, up to ~1 s on Windows 7+), with no notification. The callback does no I/O and
   no locking beyond a dict lookup; if shortcuts ever stop working until restart, this is the likely cause.
2. **Python GIL.** The callback needs Python's lock. Long-running Python work on another thread could
   delay keystrokes system-wide; GameMix's audio work runs in short chunks, but this is worth watching.
3. **Elevated apps (UIPI).** Keys typed into a program running as administrator are not delivered to a
   non-elevated hook. GameMix does not ask for admin rights.
4. **Protected shortcuts.** Ctrl+Alt+Del and Win+L never reach hooks. GameMix also refuses
   Ctrl+Shift+Esc, Ctrl+Esc, Alt+Tab, Alt+Shift+Tab, Alt+F4, Alt+Esc and Win+Tab, and won't accept
   Esc, Enter, Tab or Backspace on their own.
5. **Typing.** A single-key shortcut also fires while you type in game chat or Discord (lower-case only).
6. **Win-key combos with Block key** may open the Start menu when Win is released.
7. **Anti-cheat.** Discord's push-to-talk uses the same kind of hook, so games generally tolerate it, but
   this can't be guaranteed for every anti-cheat system.
