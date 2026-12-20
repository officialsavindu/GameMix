from core.game_detector import GameDetector, select_game_profile
from models.profile import Profile
from adapters.process_monitor import ProcInfo, find_root_processes

VAL = Profile("Valorant", executables=("VALORANT-Win64-Shipping.exe",), id=1)
ROB = Profile("Roblox", 0.7, 0.3, 0.85, 500, ("RobloxPlayerBeta.exe",), id=2)
MAP = {"valorant-win64-shipping.exe": VAL, "robloxplayerbeta.exe": ROB}


def test_no_games_returns_none():
    assert select_game_profile({"explorer.exe", "discord.exe"}, None, MAP) is None


def test_single_game_detected_case_insensitive():
    assert select_game_profile({"VALORANT-Win64-Shipping.exe"}, None, MAP) is VAL


def test_foreground_game_wins():
    running = {"valorant-win64-shipping.exe", "robloxplayerbeta.exe"}
    assert select_game_profile(running, "robloxplayerbeta.exe", MAP, previous=VAL) is ROB


def test_keeps_previous_when_foreground_is_not_a_game():
    running = {"valorant-win64-shipping.exe", "robloxplayerbeta.exe"}
    assert select_game_profile(running, "discord.exe", MAP, previous=ROB) is ROB


def test_falls_back_to_other_running_game_when_previous_closes():
    assert select_game_profile({"valorant-win64-shipping.exe"}, None, MAP, previous=ROB) is VAL


class Procs:
    def __init__(self):
        self.running = set()
        self.fg = None


def test_detector_emits_changes_only():
    procs, events = Procs(), []
    det = GameDetector(lambda: MAP, lambda p, exe: events.append((p.name if p else None, exe)),
                       process_lister=lambda: procs.running, foreground_provider=lambda: procs.fg)
    det.check_once()
    assert events == []  # Default -> Default: nothing
    procs.running = {"valorant-win64-shipping.exe"}
    det.check_once()
    det.check_once()
    assert events == [("Valorant", "valorant-win64-shipping.exe")]
    procs.running = {"valorant-win64-shipping.exe", "robloxplayerbeta.exe"}
    procs.fg = "robloxplayerbeta.exe"
    det.check_once()
    procs.running, procs.fg = set(), None
    det.check_once()
    assert events[1:] == [("Roblox", "robloxplayerbeta.exe"), (None, None)]


def test_detector_survives_scan_errors():
    def boom():
        raise RuntimeError("access denied")

    det = GameDetector(lambda: MAP, lambda p, e: None, process_lister=boom, foreground_provider=lambda: None)
    assert det.check_once() is None


def test_detector_thread_start_stop():
    det = GameDetector(lambda: MAP, lambda p, e: None, process_lister=set, foreground_provider=lambda: None,
                       interval_s=0.05)
    det.start()
    det.poke()
    det.stop()


def test_discord_root_process_found():
    procs = [ProcInfo(10, "explorer.exe", 1), ProcInfo(100, "discord.exe", 10),
             ProcInfo(101, "discord.exe", 100), ProcInfo(102, "discord.exe", 100)]
    roots = find_root_processes(("discord.exe",), procs)
    assert [r.pid for r in roots] == [100]
