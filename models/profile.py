"""Game profile model."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

DEFAULT_PROFILE_NAME = "Default"


def _pct(value: float, name: str) -> float:
    v = float(value)
    if not 0.0 <= v <= 1.0:
        raise ValueError(f"{name} must be between 0 and 100%")
    return v


@dataclass(frozen=True)
class Profile:
    name: str
    normal_volume: float = 0.70
    duck_volume: float = 0.20
    boost_volume: float = 0.85
    transition_ms: int = 300
    executables: tuple[str, ...] = field(default_factory=tuple)
    is_default: bool = False
    id: int | None = None

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Profile name is required")
        _pct(self.normal_volume, "Normal volume")
        _pct(self.duck_volume, "Ducking volume")
        _pct(self.boost_volume, "Boost volume")
        if not 0 <= int(self.transition_ms) <= 5000:
            raise ValueError("Transition must be 0-5000 ms")
        cleaned = tuple(sorted({normalize_exe(e) for e in self.executables if e and e.strip()}))
        object.__setattr__(self, "executables", cleaned)
        object.__setattr__(self, "name", self.name.strip())

    def with_changes(self, **changes) -> "Profile":
        return replace(self, **changes)


def normalize_exe(name: str) -> str:
    n = name.strip().strip('"').replace("/", "\\").split("\\")[-1].lower()
    if n and not n.endswith(".exe"):
        n += ".exe"
    return n


BUILTIN_PROFILES: tuple[Profile, ...] = (
    Profile("Valorant", 0.70, 0.20, 0.85, 300, ("VALORANT-Win64-Shipping.exe", "VALORANT.exe")),
    Profile("Roblox", 0.70, 0.30, 0.85, 500, ("RobloxPlayerBeta.exe",)),
    Profile(DEFAULT_PROFILE_NAME, 0.70, 0.20, 0.85, 300, (), is_default=True),
)
