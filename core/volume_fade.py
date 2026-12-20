"""Pure, time-based volume transition maths (no I/O, fully unit-testable)."""
from __future__ import annotations

from dataclasses import dataclass


def clamp_volume(value: float) -> float:
    """Clamp a volume scalar to the 0.0 - 1.0 range Windows expects."""
    if value != value:  # NaN guard
        return 0.0
    return max(0.0, min(1.0, float(value)))


@dataclass(frozen=True)
class VolumeFade:
    start: float
    target: float
    started_at: float
    duration_s: float

    def progress(self, now: float) -> float:
        if self.duration_s <= 0:
            return 1.0
        return max(0.0, min(1.0, (now - self.started_at) / self.duration_s))

    def value_at(self, now: float) -> float:
        p = self.progress(now)
        if p >= 1.0:
            return self.target
        eased = p * p * (3.0 - 2.0 * p)  # smoothstep: soft start and end
        return self.start + (self.target - self.start) * eased

    def is_done(self, now: float) -> bool:
        return self.progress(now) >= 1.0
