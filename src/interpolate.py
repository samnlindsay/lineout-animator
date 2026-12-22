"""
Interpolation: turns a sparse list of Keyframes into a smooth value at any
time t. Used by preview_render.py once per player per frame, so keep it cheap.
"""

import math
from bisect import bisect_left

from src.models import Position


def _ease(name: str, u: float) -> float:
    u = max(0.0, min(1.0, u))
    if name == "ease_in_out":
        return 0.5 - 0.5 * math.cos(math.pi * u)
    return u  # linear


def sample(keyframes: list, t: float) -> tuple:
    """
    Given a sorted list[Keyframe] (by .t) for one player, return
    (Position, scale) at time t. Holds the first keyframe's value before
    t0, and the last keyframe's value after the last t.
    """
    if not keyframes:
        raise ValueError("Cannot sample an empty keyframe list")

    if t <= keyframes[0].t:
        kf = keyframes[0]
        return kf.pos, kf.scale

    if t >= keyframes[-1].t:
        kf = keyframes[-1]
        return kf.pos, kf.scale

    index = bisect_left(keyframes, t, key=lambda frame: frame.t)
    a, b = keyframes[index - 1], keyframes[index]
    span = b.t - a.t
    u = 0.0 if span == 0 else (t - a.t) / span
    u = _ease(b.ease, u)
    x = a.pos.x + (b.pos.x - a.pos.x) * u
    y = a.pos.y + (b.pos.y - a.pos.y) * u
    facing = a.pos.facing_deg + (b.pos.facing_deg - a.pos.facing_deg) * u
    scale = a.scale + (b.scale - a.scale) * u
    return Position(x, y, facing), scale
