"""Read-only process inspection (psutil + Win32 foreground window).

Never opens game processes for memory access, never injects anything —
only enumerates process names, which is safe alongside anti-cheat (e.g. Vanguard).
"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from typing import Iterable, Optional

import psutil

log = logging.getLogger("gamemix.process_monitor")


@dataclass(frozen=True)
class ProcInfo:
    pid: int
    name: str      # lower-case exe name
    ppid: int


def list_processes() -> list[ProcInfo]:
    result: list[ProcInfo] = []
    for proc in psutil.process_iter(["pid", "name", "ppid"]):
        info = proc.info
        name = info.get("name")
        if name:
            result.append(ProcInfo(int(info["pid"]), name.lower(), int(info.get("ppid") or 0)))
    return result


def running_process_names() -> set[str]:
    return {p.name for p in list_processes()}


def find_root_processes(names: Iterable[str], processes: Optional[list[ProcInfo]] = None) -> list[ProcInfo]:
    """Processes matching `names` whose parent is NOT also a match (the tree root)."""
    wanted = {n.lower() for n in names}
    procs = processes if processes is not None else list_processes()
    by_pid = {p.pid: p for p in procs}
    roots = []
    for p in procs:
        if p.name in wanted:
            parent = by_pid.get(p.ppid)
            if parent is None or parent.name not in wanted:
                roots.append(p)
    return roots


def pid_alive(pid: int) -> bool:
    try:
        return psutil.pid_exists(pid) and psutil.Process(pid).is_running()
    except psutil.Error:
        return False


def foreground_process_name() -> Optional[str]:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return None
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return None
