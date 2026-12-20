"""Legacy Win32 RegisterHotKey backend with a dedicated message-loop thread.

GameMix now uses adapters/windows_keyboard_hook.py by default. This backend is
kept as an alternative: it needs Ctrl/Alt/Win combos and always consumes the key.

RegisterHotKey(NULL, ...) posts WM_HOTKEY to the *registering thread's* queue,
so all register/unregister calls are marshalled onto one thread here.
"""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
from concurrent.futures import Future
from ctypes import wintypes
from typing import Any, Callable, Optional

from core.hotkey_manager import ERROR_HOTKEY_ALREADY_REGISTERED

log = logging.getLogger("gamemix.win_hotkeys")

WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000


class Win32HotkeyBackend:
    supports_single_keys = False
    supports_suppress = False  # RegisterHotKey always consumes the combination

    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u = self._user32
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.RegisterHotKey.restype = wintypes.BOOL
        u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u.UnregisterHotKey.restype = wintypes.BOOL
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u.GetMessageW.restype = wintypes.BOOL
        u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u.PeekMessageW.restype = wintypes.BOOL
        u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostThreadMessageW.restype = wintypes.BOOL
        self._thread: Optional[threading.Thread] = None
        self._tid = 0
        self._ready = threading.Event()
        self._calls: "queue.Queue[tuple[Callable[[], Any], Future]]" = queue.Queue()
        self._on_hotkey: Optional[Callable[[int], None]] = None
        self._active: set[int] = set()

    def start(self, on_hotkey: Callable[[int], None]) -> None:
        self._on_hotkey = on_hotkey
        self._thread = threading.Thread(target=self._run, name="HotkeyLoop", daemon=True)
        self._thread.start()
        if not self._ready.wait(3):
            raise RuntimeError("hotkey thread failed to start")

    def _run(self) -> None:
        self._tid = self._kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        self._user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the queue
        self._ready.set()
        while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and self._on_hotkey:
                try:
                    self._on_hotkey(int(msg.wParam))
                except Exception:
                    log.exception("hotkey callback failed")
            elif msg.message == WM_APP:
                self._drain_calls()
        self._drain_calls()
        for hid in list(self._active):
            self._user32.UnregisterHotKey(None, hid)
        self._active.clear()

    def _drain_calls(self) -> None:
        while True:
            try:
                fn, fut = self._calls.get_nowait()
            except queue.Empty:
                return
            try:
                fut.set_result(fn())
            except BaseException as exc:
                fut.set_exception(exc)

    def _call(self, fn: Callable[[], Any]) -> Any:
        if threading.current_thread() is self._thread:
            return fn()
        fut: Future = Future()
        self._calls.put((fn, fut))
        self._user32.PostThreadMessageW(self._tid, WM_APP, 0, 0)
        return fut.result(timeout=3)

    def register(self, hotkey_id: int, modifiers: int, vk: int, suppress: bool = False) -> Optional[str]:
        def do() -> Optional[str]:
            if self._user32.RegisterHotKey(None, hotkey_id, modifiers, vk):
                self._active.add(hotkey_id)
                return None
            err = ctypes.get_last_error()
            if err == ERROR_HOTKEY_ALREADY_REGISTERED:
                return "Already used by another application"
            return f"Windows refused this shortcut (error {err})"

        return self._call(do)

    def unregister(self, hotkey_id: int) -> None:
        def do() -> None:
            if hotkey_id in self._active:
                self._user32.UnregisterHotKey(None, hotkey_id)
                self._active.discard(hotkey_id)

        self._call(do)

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._thread.join(3)
        self._thread = None
