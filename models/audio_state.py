"""Audio mode / decision models shared by the policy engine and UI."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AudioMode(str, Enum):
    MUTED = "MUTED"
    DUCKING = "DUCKING"
    BOOSTED = "BOOSTED"
    NORMAL = "NORMAL"


@dataclass(frozen=True)
class PolicyInputs:
    manual_mute: bool = False
    discord_speaking: bool = False
    manual_boost: bool = False
    discord_ducking_enabled: bool = True


@dataclass(frozen=True)
class AudioDecision:
    mode: AudioMode
    volume: float          # final Spotify volume 0..1
    base_volume: float     # the profile's normal volume (never overwritten)
    transition_ms: int
    profile_name: str
