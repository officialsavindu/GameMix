"""Pure audio priority policy. No I/O, no threads — fully unit-tested.

Priority (highest first):
  1. Manual mute        -> 0%
  2. Discord speech     -> profile ducking volume
  3. Manual boost       -> profile boost volume
  4. Active game profile-> profile normal volume
  5. Default profile    -> default normal volume
(4 and 5 are the same rule: the *active* profile is either the game's or Default.)
"""
from __future__ import annotations

from models.audio_state import AudioDecision, AudioMode, PolicyInputs
from models.profile import Profile

MUTE_TRANSITION_MS = 120  # mute should feel instant but not click


def decide(inputs: PolicyInputs, profile: Profile) -> AudioDecision:
    if inputs.manual_mute:
        mode, volume = AudioMode.MUTED, 0.0
        transition = min(profile.transition_ms, MUTE_TRANSITION_MS)
    elif inputs.discord_speaking and inputs.discord_ducking_enabled:
        mode, volume, transition = AudioMode.DUCKING, profile.duck_volume, profile.transition_ms
    elif inputs.manual_boost:
        mode, volume, transition = AudioMode.BOOSTED, profile.boost_volume, profile.transition_ms
    else:
        mode, volume, transition = AudioMode.NORMAL, profile.normal_volume, profile.transition_ms
    return AudioDecision(mode, volume, profile.normal_volume, transition, profile.name)


class AudioPolicy:
    """Small stateful wrapper holding the toggles; still I/O free."""

    def __init__(self, profile: Profile, *, boost_resets_on_profile_change: bool = False) -> None:
        self.profile = profile
        self.manual_mute = False
        self.manual_boost = False
        self.discord_speaking = False
        self.discord_ducking_enabled = True
        self.boost_resets_on_profile_change = boost_resets_on_profile_change

    def inputs(self) -> PolicyInputs:
        return PolicyInputs(self.manual_mute, self.discord_speaking, self.manual_boost, self.discord_ducking_enabled)

    def decision(self) -> AudioDecision:
        return decide(self.inputs(), self.profile)

    def toggle_mute(self) -> AudioDecision:
        self.manual_mute = not self.manual_mute
        return self.decision()

    def toggle_boost(self) -> AudioDecision:
        self.manual_boost = not self.manual_boost
        return self.decision()

    def reset(self) -> AudioDecision:
        """Back to the profile's normal volume: clears mute and boost."""
        self.manual_mute = False
        self.manual_boost = False
        return self.decision()

    def set_discord_speaking(self, speaking: bool) -> AudioDecision:
        self.discord_speaking = speaking
        return self.decision()

    def set_profile(self, profile: Profile) -> AudioDecision:
        changed = profile.name != self.profile.name
        self.profile = profile
        if changed and self.boost_resets_on_profile_change:
            self.manual_boost = False
        return self.decision()
