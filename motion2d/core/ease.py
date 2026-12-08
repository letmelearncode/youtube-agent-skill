"""Easing curves on [0, 1] -> [0, 1] (back and elastic overshoot), by name or as functions.

Every curve maps 0 to 0 and 1 to 1 exactly, and clamps its input to [0, 1].
"""
import math


def clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if x < a else b if x > b else x


def linear(x: float) -> float:
    return clamp(x)


def in_cubic(x: float) -> float:
    x = clamp(x)
    return x * x * x


def out_cubic(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 3


def in_out(x: float) -> float:
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def out_quint(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 5


def out_back(x: float, s: float = 1.70158) -> float:
    x = clamp(x)
    if x in (0.0, 1.0):
        return x
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def out_elastic(x: float) -> float:
    x = clamp(x)
    if x in (0.0, 1.0):
        return x
    return 2 ** (-10 * x) * math.sin((x * 10 - 0.75) * (2 * math.pi) / 3) + 1


def hold(x: float) -> float:
    """Step: stays at the start value until the segment ends."""
    return 1.0 if x >= 1.0 else 0.0


EASES = {
    "linear": linear, "in": in_cubic, "out": out_cubic, "in_out": in_out, "out_quint": out_quint,
    "back": out_back, "elastic": out_elastic, "hold": hold,
}


def get(ease) -> callable:
    """A curve from a name in EASES or a callable."""
    if callable(ease):
        return ease
    try:
        return EASES[ease]
    except KeyError:
        raise ValueError(f"unknown ease {ease!r}; one of {', '.join(EASES)}") from None


def ramp(t: float, t0: float, dur: float) -> float:
    """0 before t0, 1 after t0 + dur, linear between (dur <= 0 is a step at t0)."""
    if dur <= 0:
        return 1.0 if t >= t0 else 0.0
    return clamp((t - t0) / dur)
