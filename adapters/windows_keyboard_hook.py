"""Global shortcuts via a Windows low-level keyboard hook (WH_KEYBOARD_LL).

Why a hook instead of RegisterHotKey:
  * single keys (M, B, R, P) work without Ctrl/Alt/Win
  * no "already registered by another app" failures - every app still sees keys
  * per-shortcut choice: pass the key through to the game, or block it

Threads
-------
HookThread      installs the hook and runs the Win32 message loop that Windows
                needs in order to call it. The callback does a dict lookup and a
                queue.put_nowait() - nothing else - because Windows silently
                removes hooks whose callbacks are too slow (LowLevelHooksTimeout).
HotkeyDispatch  takes fired hotkey ids off the queue and calls the manager, which
                calls the controller. Qt is only reached via the controller's
                queued UI signal, never from these threads.

Limits (see docs/HOTKEYS.md): keys typed into an app running as administrator are
invisible unless GameMix is elevated too; Ctrl+Alt+Del / Win+L never reach hooks.
"""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import sys
import threading
from ctypes import wintypes
from typing import Callable, Optional

from core.hotkey_manager import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, MOD_WIN, HotkeyBackendError
from core.key_matcher import KeyBinding, KeyDecision, KeyMatcher

log = logging.getLogger("gamemix.keyboard_hook")

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10
LLKHF_LOWER_IL_INJECTED = 0x02
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C
_DOWN_MESSAGES = (WM_KEYDOWN, WM_SYSKEYDOWN)
_STOP = object()

LRESULT = ctypes.c_ssize_t  # pointer-sized, like LPARAM


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", ctypes.c_uint32),
        ("scanCode", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),  # ULONG_PTR
    ]


class LowLevelKeyboardHookBackend:
    supports_single_keys = True
    supports_suppress = True

    def __init__(
        self,
        *,
        ignore_injected: bool = True,
        ignore_own_process: bool = True,
        modifier_state: Optional[Callable[[], int]] = None,
        own_process_focused: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._matcher = KeyMatcher(ignore_injected=ignore_injected)
        self._ignore_own = ignore_own_process
        self._bindings: dict[int, KeyBinding] = {}
        self._bind_lock = threading.Lock()
        self._queue: "queue.SimpleQueue[object]" = queue.SimpleQueue()
        self._on_hotkey: Optional[Callable[[int], None]] = None
        self._dispatcher: Optional[threading.Thread] = None
        self._hook_thread: Optional[threading.Thread] = None
        self._hook_tid = 0
        self._hook_handle = None
        self._hook_proc_ref = None  # MUST stay referenced while the hook is installed
        self._ready = threading.Event()
        self._install_error: Optional[str] = None
        self._user32 = None
        self._modifier_state = modifier_state
        self._own_focused = own_process_focused
        self.callback_errors = 0

    # ------------------------------------------------------------- lifecycle
    def start(self, on_hotkey: Callable[[int], None]) -> None:
        self._on_hotkey = on_hotkey
        self._start_dispatcher()
        if sys.platform != "win32":
            raise HotkeyBackendError("Keyboard hook is only available on Windows")
        self._ready.clear()
        self._install_error = None
        self._hook_thread = threading.Thread(target=self._hook_loop, name="KeyboardHook", daemon=True)
        self._hook_thread.start()
        if not self._ready.wait(5):
            self._install_error = "Keyboard hook thread did not start"
        if self._install_error:
            self.stop()
            raise HotkeyBackendError(self._install_error)
        log.info("low-level keyboard hook installed")

    def stop(self) -> None:
        thread = self._hook_thread
        if thread is not None and thread.is_alive() and self._user32 is not None and self._hook_tid:
            self._user32.PostThreadMessageW(self._hook_tid, WM_QUIT, 0, 0)
            thread.join(3)
            if thread.is_alive():
                log.error("keyboard hook thread did not stop in time")
        self._hook_thread = None
        if self._dispatcher is not None:
            self._queue.put(_STOP)
            self._dispatcher.join(3)
            self._dispatcher = None
        self._matcher.reset()

    # ---------------------------------------------------------- registration
    def register(self, hotkey_id: int, modifiers: int, vk: int, suppress: bool = False) -> Optional[str]:
        mods = modifiers & ~MOD_NOREPEAT
        with self._bind_lock:
            for other in self._bindings.values():
                if (other.modifiers, other.vk) == (mods, vk) and other.hotkey_id != hotkey_id:
                    return "Already assigned to another GameMix action"
            self._bindings[hotkey_id] = KeyBinding(hotkey_id, mods, vk, bool(suppress))
            self._matcher.set_bindings(self._bindings.values())
        return None

    def unregister(self, hotkey_id: int) -> None:
        with self._bind_lock:
            if self._bindings.pop(hotkey_id, None) is not None:
                self._matcher.set_bindings(self._bindings.values())

    # ------------------------------------------------------- event handling
    def handle_event(self, vk: int, is_down: bool, flags: int, time_ms: int) -> KeyDecision:
        """Everything the hook callback does, minus the Win32 plumbing (testable)."""
        if not self._matcher.is_interesting(vk):
            return KeyDecision()
        mods = self._read_modifiers() if is_down else 0
        allow = not (is_down and self._ignore_own and self._is_own_process_focused())
        injected = bool(flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED))
        decision = self._matcher.process(vk, is_down, mods, time_ms, injected=injected, allow_fire=allow)
        if decision.fire_id is not None:
            self._queue.put_nowait(decision.fire_id)
        return decision

    def _start_dispatcher(self) -> None:
        if self._dispatcher is None or not self._dispatcher.is_alive():
            self._dispatcher = threading.Thread(target=self._dispatch_loop, name="HotkeyDispatch", daemon=True)
            self._dispatcher.start()

    def _dispatch_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            try:
                if self._on_hotkey:
                    self._on_hotkey(int(item))
            except Exception:
                log.exception("hotkey action failed")

    # --------------------------------------------------------- Win32 helpers
    def _read_modifiers(self) -> int:
        if self._modifier_state is not None:
            return self._modifier_state()
        gaks = self._user32.GetAsyncKeyState
        mods = 0
        if gaks(VK_CONTROL) & 0x8000:
            mods |= MOD_CONTROL
        if gaks(VK_MENU) & 0x8000:
            mods |= MOD_ALT
        if gaks(VK_SHIFT) & 0x8000:
            mods |= MOD_SHIFT
        if (gaks(VK_LWIN) | gaks(VK_RWIN)) & 0x8000:
            mods |= MOD_WIN
        return mods

    def _is_own_process_focused(self) -> bool:
        if self._own_focused is not None:
            return self._own_focused()
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def _hook_loop(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                        wintypes.UINT]
        user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        self._user32 = user32
        self._hook_tid = kernel32.GetCurrentThreadId()

        def callback(n_code: int, w_param: int, l_param: int) -> int:
            # Keep this tiny: Windows drops hooks that take too long.
            if n_code == HC_ACTION:
                try:
                    kb = KBDLLHOOKSTRUCT.from_address(l_param)
                    decision = self.handle_event(kb.vkCode, w_param in _DOWN_MESSAGES, kb.flags, kb.time)
                    if decision.suppress:
                        return 1  # swallow: the foreground app never receives this key
                except Exception:
                    self.callback_errors += 1  # never let an exception escape into Windows
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._hook_proc_ref = HOOKPROC(callback)
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # make sure this thread has a queue
        handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc_ref, kernel32.GetModuleHandleW(None), 0)
        if not handle:
            err = ctypes.get_last_error()
            self._install_error = f"Keyboard hook could not be installed (Windows error {err})"
            self._ready.set()
            return
        self._hook_handle = handle
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass  # hook callbacks are delivered while we wait in GetMessage
        finally:
            user32.UnhookWindowsHookEx(handle)
            self._hook_handle = None
            log.info("low-level keyboard hook removed")
