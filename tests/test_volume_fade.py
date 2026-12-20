import math

from core.volume_fade import VolumeFade, clamp_volume


def test_clamp_volume_bounds_and_nan():
    assert clamp_volume(-0.5) == 0.0
    assert clamp_volume(1.7) == 1.0
    assert clamp_volume(0.42) == 0.42
    assert clamp_volume(math.nan) == 0.0


def test_fade_endpoints_and_midpoint():
    fade = VolumeFade(start=0.7, target=0.2, started_at=10.0, duration_s=0.3)
    assert fade.value_at(10.0) == 0.7
    assert abs(fade.value_at(10.15) - 0.45) < 1e-9  # smoothstep is symmetric
    assert fade.value_at(10.3) == 0.2
    assert fade.value_at(99.0) == 0.2
    assert fade.is_done(10.3) and not fade.is_done(10.2)


def test_fade_is_monotonic():
    fade = VolumeFade(0.2, 0.85, 0.0, 0.5)
    values = [fade.value_at(t / 100) for t in range(0, 60)]
    assert all(b >= a for a, b in zip(values, values[1:]))


def test_zero_duration_is_instant():
    fade = VolumeFade(0.7, 0.0, 5.0, 0.0)
    assert fade.value_at(5.0) == 0.0
    assert fade.is_done(5.0)
