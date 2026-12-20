"""Spotify playback control (play/pause) without the Web API.

Sends WM_APPCOMMAND(MEDIA_PLAY_PAUSE) straight to Spotify's own window, so it
can't accidentally pause a YouTube tab or game. Falls back to the global
media key only if Spotify's window can't be found.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Optional

log = logging.getLogger("gamemix.spotify")

WM_APPCOMMAND = 0x0319
APPCOMMAND_MEDIA_PLAY_PAUSE = 14
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def spotify_pids() -> set[int]:
    import psutil

    pids = set()
    for proc in psutil.process_iter(["pid", "name"]):
        if (proc.info.get("name") or "").lower() == "spotify.exe":
            pids.add(proc.info["pid"])
    return pids


def _find_spotify_window(pids: set[int]) -> Optional[int]:
    user32 = ctypes.windll.user32
    found: list[tuple[int, int]] = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            has_title = user32.GetWindowTextLengthW(hwnd) > 0
            score = (2 if cls.value == "Chrome_WidgetWin_0" else 0) + (1 if has_title else 0)
            if score:
                found.append((score, hwnd))
        return True

    user32.EnumWindows(proc_type(callback), 0)
    if not found:
        return None
    return max(found)[1]


class SpotifyControl:
    def play_pause(self) -> str:
        if sys.platform != "win32":
            return "unsupported"
        pids = spotify_pids()
        if not pids:
            log.info("play/pause ignored: Spotify not running")
            return "not-running"
        hwnd = _find_spotify_window(pids)
        user32 = ctypes.windll.user32
        if hwnd:
            user32.PostMessageW(hwnd, WM_APPCOMMAND, hwnd, APPCOMMAND_MEDIA_PLAY_PAUSE << 16)
            return "window"
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
        user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_KEYUP, 0)
        log.warning("Spotify window not found; sent global media key")
        return "media-key"


class NullSpotifyControl:
    def __init__(self) -> None:
        self.calls = 0

    def play_pause(self) -> str:
        self.calls += 1
        return "noop"
