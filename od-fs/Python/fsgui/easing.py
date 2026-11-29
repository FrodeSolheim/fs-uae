"""Easing functions: progress from 0 to 1 mapped to eased progress from 0 to 1."""


def ease_in_out_cubic(t: float) -> float:
    """Slow at both ends, fastest in the middle. Progress outside 0 to 1 is clamped."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    if t < 0.5:
        return 4.0 * t * t * t
    u = -2.0 * t + 2.0
    return 1.0 - u * u * u / 2.0
