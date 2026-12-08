"""Animated values: Track([(t, value), (t, value, ease), ...]) and value_at(v, t) for any property.

A value may be a number, a tuple or list of numbers (positions, colours), or anything else (held,
switching at each key: strings, pose names). The ease on a key shapes the segment that ENDS at
that key; the default is in_out. Before the first key the first value holds, after the last key
the last value holds.
"""
from __future__ import annotations

from bisect import bisect_right
from numbers import Number

from motion2d.core import ease as E


def lerp(a, b, k: float):
    """Interpolate numbers or equal-length sequences of numbers; anything else switches at k >= 1."""
    if isinstance(a, Number) and isinstance(b, Number):
        return a + (b - a) * k
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)) and len(a) == len(b) \
            and all(isinstance(x, Number) for x in (*a, *b)):
        return type(a)(x + (y - x) * k for x, y in zip(a, b))
    return b if k >= 1.0 else a


class Track:
    """Keyframes over time. Keys need not be given in order; equal times are an error."""

    __slots__ = ("times", "values", "eases")

    def __init__(self, keys):
        keys = [tuple(k) for k in keys]
        if not keys:
            raise ValueError("a Track needs at least one key")
        for k in keys:
            if len(k) not in (2, 3):
                raise ValueError(f"a key is (t, value) or (t, value, ease), got {k!r}")
        keys.sort(key=lambda k: k[0])
        times = [float(k[0]) for k in keys]
        for a, b in zip(times, times[1:]):
            if a == b:
                raise ValueError(f"two keys at t={a}")
        self.times = times
        self.values = [k[1] for k in keys]
        self.eases = [E.get(k[2]) if len(k) == 3 else E.in_out for k in keys]

    def __call__(self, t: float):
        return self.at(t)

    def at(self, t: float):
        i = bisect_right(self.times, t)
        if i == 0:
            return self.values[0]
        if i == len(self.times):
            return self.values[-1]
        t0, t1 = self.times[i - 1], self.times[i]
        k = self.eases[i]((t - t0) / (t1 - t0))
        return lerp(self.values[i - 1], self.values[i], k)

    def span(self) -> tuple[float, float]:
        return self.times[0], self.times[-1]

    def __repr__(self):
        return f"Track({list(zip(self.times, self.values))!r})"


def value_at(v, t: float):
    """A property's value at t: a Track or a callable f(t) is evaluated; a constant is returned."""
    if isinstance(v, Track):
        return v.at(t)
    if callable(v):
        return v(t)
    return v


def is_animated(v) -> bool:
    return isinstance(v, Track) or callable(v)
