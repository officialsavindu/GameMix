import itertools

import pytest

from core.audio_policy import MUTE_TRANSITION_MS, AudioPolicy, decide
from models.audio_state import AudioMode, PolicyInputs
from models.profile import Profile

VALORANT = Profile("Valorant", 0.70, 0.20, 0.85, 300, ("VALORANT-Win64-Shipping.exe",))
ROBLOX = Profile("Roblox", 0.70, 0.30, 0.85, 500, ("RobloxPlayerBeta.exe",))
DEFAULT = Profile("Default", 0.70, 0.20, 0.85, 300, is_default=True)


@pytest.mark.parametrize("mute,speak,boost", list(itertools.product([False, True], repeat=3)))
def test_priority_table(mute, speak, boost):
    d = decide(PolicyInputs(mute, speak, boost), VALORANT)
    if mute:
        assert (d.mode, d.volume) == (AudioMode.MUTED, 0.0)
    elif speak:
        assert (d.mode, d.volume) == (AudioMode.DUCKING, 0.20)
    elif boost:
        assert (d.mode, d.volume) == (AudioMode.BOOSTED, 0.85)
    else:
        assert (d.mode, d.volume) == (AudioMode.NORMAL, 0.70)
    assert d.base_volume == 0.70  # base never changes


def test_brief_example_sequence():
    p = AudioPolicy(VALORANT)
    assert p.decision().volume == 0.70
    assert p.set_discord_speaking(True).volume == 0.20       # friend speaks
    assert p.set_discord_speaking(False).volume == 0.70      # stops
    assert p.toggle_boost().volume == 0.85                   # boost
    assert p.set_discord_speaking(True).volume == 0.20       # ducking overrides boost
    assert p.toggle_mute().volume == 0.0                     # mute beats everything
    assert p.set_discord_speaking(False).mode is AudioMode.MUTED
    d = p.toggle_mute()                                      # unmute -> boost still on
    assert (d.mode, d.volume) == (AudioMode.BOOSTED, 0.85)


def test_unmute_restores_ducking_if_still_speaking():
    p = AudioPolicy(VALORANT)
    p.toggle_mute()
    p.set_discord_speaking(True)
    assert p.decision().mode is AudioMode.MUTED
    assert p.toggle_mute().mode is AudioMode.DUCKING


def test_boost_is_a_toggle_and_persists_through_ducking():
    p = AudioPolicy(VALORANT)
    p.toggle_boost()
    p.set_discord_speaking(True)
    p.set_discord_speaking(False)
    assert p.decision().mode is AudioMode.BOOSTED
    assert p.toggle_boost().mode is AudioMode.NORMAL


def test_reset_clears_mute_and_boost():
    p = AudioPolicy(VALORANT)
    p.toggle_boost()
    p.toggle_mute()
    d = p.reset()
    assert (d.mode, d.volume) == (AudioMode.NORMAL, 0.70)


def test_reset_keeps_ducking_while_friend_talks():
    p = AudioPolicy(VALORANT)
    p.set_discord_speaking(True)
    p.toggle_mute()
    assert p.reset().mode is AudioMode.DUCKING


def test_profile_switch_uses_new_values():
    p = AudioPolicy(VALORANT)
    p.set_discord_speaking(True)
    d = p.set_profile(ROBLOX)
    assert (d.volume, d.transition_ms, d.profile_name) == (0.30, 500, "Roblox")
    p.set_discord_speaking(False)
    assert p.set_profile(DEFAULT).profile_name == "Default"


def test_boost_survives_profile_change_by_default_but_can_reset():
    p = AudioPolicy(VALORANT)
    p.toggle_boost()
    assert p.set_profile(ROBLOX).mode is AudioMode.BOOSTED
    q = AudioPolicy(VALORANT, boost_resets_on_profile_change=True)
    q.toggle_boost()
    assert q.set_profile(ROBLOX).mode is AudioMode.NORMAL


def test_ducking_disabled_ignores_speech():
    p = AudioPolicy(VALORANT)
    p.discord_ducking_enabled = False
    assert p.set_discord_speaking(True).mode is AudioMode.NORMAL


def test_mute_transition_is_fast():
    d = decide(PolicyInputs(manual_mute=True), ROBLOX)
    assert d.transition_ms == MUTE_TRANSITION_MS


def test_profile_validation():
    with pytest.raises(ValueError):
        Profile("Bad", normal_volume=1.5)
    with pytest.raises(ValueError):
        Profile("  ")
    with pytest.raises(ValueError):
        Profile("Slow", transition_ms=9999)
    assert Profile("X", executables=("C:\\Games\\Foo.EXE", "bar")).executables == ("bar.exe", "foo.exe")
