r"""GameMix Phase 1 proof of concept: per-application Spotify volume control.

Usage (from this folder, in Command Prompt, with the venv active):
    python tools\spotify_volume_poc.py list            show every audio session + volume
    python tools\spotify_volume_poc.py get             show Spotify's session volume
    python tools\spotify_volume_poc.py set 40          set Spotify to 40% (instant)
    python tools\spotify_volume_poc.py fade 20 --ms 300
    python tools\spotify_volume_poc.py verify          70 -> 20 -> 85 -> 0 -> 70 test, proves nothing else changed
    python tools\spotify_volume_poc.py watch           live status; close/reopen Spotify to test reconnect
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.logging_setup import setup_logging  # noqa: E402

log = logging.getLogger("gamemix.poc")


def require_windows() -> None:
    if sys.platform != "win32":
        print("This proof of concept uses Windows Core Audio and must run on Windows.")
        sys.exit(2)


def pct(v: float | None) -> str:
    return "  n/a" if v is None else f"{v * 100:5.1f}%"


def cmd_list() -> int:
    from adapters.windows_audio import read_endpoint_master_volume, snapshot_all_sessions

    print(f"Windows master volume (read-only): {pct(read_endpoint_master_volume())}\n")
    print(f"{'PROCESS':<36}{'PID':>8}  {'VOLUME':>7}  {'MUTED':>5}  STATE")
    for s in snapshot_all_sessions():
        state = {0: "inactive", 1: "ACTIVE", 2: "expired"}.get(s.state, "?")
        print(f"{s.process_name:<36}{s.pid:>8}  {pct(s.volume):>7}  {str(s.muted):>5}  {state}")
    return 0


def _engine(base: float | None = None, transition_ms: int = 300):
    from adapters.windows_audio import WindowsSpotifyAudioAdapter
    from core.audio_engine import AudioEngine

    probe = WindowsSpotifyAudioAdapter(manage_com=False)
    if probe.refresh() is None:
        print("Spotify audio session not found. Open Spotify Desktop and play a song first.")
        return None
    start = probe.get_volume() if base is None else base
    engine = AudioEngine(WindowsSpotifyAudioAdapter(), base_volume=start, transition_ms=transition_ms)
    engine.start()
    deadline = time.monotonic() + 5
    while not engine.status().connected and time.monotonic() < deadline:
        time.sleep(0.05)
    return engine


def _wait_settled(engine, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    time.sleep(0.05)
    while engine.status().fading and time.monotonic() < deadline:
        time.sleep(0.02)


def cmd_get() -> int:
    from adapters.windows_audio import WindowsSpotifyAudioAdapter

    adapter = WindowsSpotifyAudioAdapter(manage_com=False)
    key = adapter.refresh()
    if key is None:
        print("Spotify audio session not found (Spotify closed, or hasn't played audio yet).")
        return 1
    print(f"Spotify sessions: {len(key)}  volume: {pct(adapter.get_volume())}")
    return 0


def cmd_fade(percent: float, ms: int) -> int:
    engine = _engine(transition_ms=ms)
    if engine is None:
        return 1
    try:
        engine.set_base_volume(percent / 100.0, transition_ms=ms)
        _wait_settled(engine)
        print(f"Spotify volume now {pct(engine.status().current_volume)}")
    finally:
        engine.stop()
    return 0


def cmd_verify() -> int:
    from adapters.windows_audio import read_endpoint_master_volume, snapshot_all_sessions

    def others():
        return {
            (s.process_name, s.pid, i): (s.volume, s.muted)
            for i, s in enumerate(snapshot_all_sessions())
            if s.process_name.lower() != "spotify.exe"
        }

    master_before, others_before = read_endpoint_master_volume(), others()
    engine = _engine()
    if engine is None:
        return 1
    original = engine.status().current_volume or 0.7
    steps = [("NORMAL", 0.70), ("DUCKING", 0.20), ("NORMAL", 0.70), ("BOOSTED", 0.85), ("MUTED", 0.0)]
    ok = True
    try:
        engine.set_base_volume(0.70)
        _wait_settled(engine)
        for label, vol in steps:
            engine.apply_override(vol)
            _wait_settled(engine)
            got = engine.status().current_volume
            good = got is not None and abs(got - vol) < 0.01
            ok &= good
            print(f"  {label:<8} target {pct(vol)}  read-back {pct(got)}  {'OK' if good else 'FAIL'}")
            time.sleep(1.0)  # so you can hear it
        engine.clear_override()
        engine.set_base_volume(original)
        _wait_settled(engine)
    finally:
        engine.stop()

    master_after, others_after = read_endpoint_master_volume(), others()
    master_ok = master_before == master_after
    changed = [k for k in others_before if k in others_after and others_before[k] != others_after[k]]
    print(f"\nWindows master volume unchanged: {'OK' if master_ok else 'FAIL'} ({pct(master_before)} -> {pct(master_after)})")
    print(f"Other app sessions unchanged:    {'OK' if not changed else 'FAIL ' + str(changed)}")
    print(f"Spotify restored to original:    {pct(original)}")
    ok = ok and master_ok and not changed
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_watch() -> int:
    from adapters.windows_audio import WindowsSpotifyAudioAdapter
    from core.audio_engine import AudioEngine

    engine = AudioEngine(WindowsSpotifyAudioAdapter(), base_volume=0.70)
    last = None

    def on_status(s):
        nonlocal last
        line = (s.connected, None if s.current_volume is None else round(s.current_volume, 2), s.fading)
        if line != last and not s.fading:
            last = line
            state = "CONNECTED" if s.connected else "WAITING FOR SPOTIFY"
            print(f"[{time.strftime('%H:%M:%S')}] {state:<20} volume {pct(s.current_volume)}  target {pct(s.target_volume)}")

    engine.add_listener(on_status)
    engine.start()
    print("Watching Spotify (target 70%). Close/reopen Spotify to test reconnect. Ctrl+C to quit.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GameMix Phase 1 Spotify volume PoC")
    parser.add_argument("--debug", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("get")
    p_set = sub.add_parser("set")
    p_set.add_argument("percent", type=float)
    p_fade = sub.add_parser("fade")
    p_fade.add_argument("percent", type=float)
    p_fade.add_argument("--ms", type=int, default=300)
    sub.add_parser("verify")
    sub.add_parser("watch")
    args = parser.parse_args(argv)

    setup_logging(logging.DEBUG if args.debug else logging.WARNING)
    require_windows()
    import comtypes

    comtypes.CoInitialize()
    try:
        if args.cmd == "list":
            return cmd_list()
        if args.cmd == "get":
            return cmd_get()
        if args.cmd == "set":
            return cmd_fade(args.percent, 0)
        if args.cmd == "fade":
            return cmd_fade(args.percent, args.ms)
        if args.cmd == "verify":
            return cmd_verify()
        return cmd_watch()
    finally:
        comtypes.CoUninitialize()


if __name__ == "__main__":
    sys.exit(main())
