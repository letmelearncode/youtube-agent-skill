"""morph (spec §4.5): one flat shape becomes another, a coin into a bar, a map pin into a chart dot.

Both outlines are resampled to the same number of points by arc length, b's start point is turned to
the one nearest a's (so the shape does not twist), and the points are interpolated with the
transition's ease. The fill colour moves from one to the other too. Pure function of t.

    from motion2d.fx.morph import Morph
    w.add(Morph(("circle", 80), ("rect", 120, 300, 12), t0=doc.W(3, "became"), dur=0.8,
                x=960, y=540, fill="accent", fill_to="primary"))

A shape is ("circle", r), ("rect", w, h[, radius]), ("poly", [(x, y), ...]) centred on (0, 0),
or a skia.Path.
"""
from __future__ import annotations

import math

import skia

from motion2d.core import ease as E
from motion2d.core.node import Node, rgba
from motion2d.core.track import lerp

N_POINTS = 120


def shape_path(shape) -> skia.Path:
    if isinstance(shape, skia.Path):
        return shape
    kind, *args = shape
    p = skia.Path()
    if kind == "circle":
        p.addCircle(0, 0, float(args[0]))
    elif kind == "rect":
        w, h = float(args[0]), float(args[1])
        r = float(args[2]) if len(args) > 2 else 0.0
        p.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), r, r))
    elif kind == "poly":
        pts = [skia.Point(float(x), float(y)) for x, y in args[0]]
        if len(pts) < 3:
            raise ValueError("a poly shape needs at least 3 points")
        p.addPoly(pts, True)
    else:
        raise ValueError(f"unknown morph shape {kind!r}; circle, rect, poly or a skia.Path")
    return p


def resample(path: skia.Path, n: int = N_POINTS) -> list[tuple[float, float]]:
    """n points evenly spaced by arc length along the path's first contour, clockwise."""
    m = skia.PathMeasure(path, True)
    L = m.getLength()
    if L <= 0:
        raise ValueError("a morph shape needs a closed outline with a length")
    pts = []
    for i in range(n):
        pos, _ = m.getPosTan(L * i / n)
        pts.append((pos.x(), pos.y()))
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return pts if area >= 0 else pts[::-1]


def align(a: list, b: list) -> list:
    """b turned so its points pair with a's with the least total travel."""
    n = len(b)
    best, shift = math.inf, 0
    for s in range(n):
        d = sum((ax - b[(i + s) % n][0]) ** 2 + (ay - b[(i + s) % n][1]) ** 2 for i, (ax, ay) in enumerate(a[::8]))
        if d < best:
            best, shift = d, s
    return [b[(i + shift) % n] for i in range(n)]


class Morph(Node):
    kind = "morph"

    def __init__(self, a, b, *, t0: float, dur: float = 0.8, x=0.0, y=0.0, fill="accent", fill_to=None,
                 ease: str = "in_out", cue: str | None = "whoosh", **kw):
        super().__init__(x, y, **kw)
        if dur <= 0:
            raise ValueError("a morph needs a positive duration")
        self.t0, self.dur = float(t0), float(dur)
        self.fill = (fill, fill if fill_to is None else fill_to)
        self.ease = E.get(ease)
        self.cue_kind = cue
        self.pa = resample(shape_path(a))
        self.pb = align(self.pa, resample(shape_path(b)))

    def progress(self, t: float) -> float:
        return self.ease(E.clamp((t - self.t0) / self.dur))

    def points(self, t: float) -> list[tuple[float, float]]:
        k = self.progress(t)
        return [(ax + (bx - ax) * k, ay + (by - ay) * k) for (ax, ay), (bx, by) in zip(self.pa, self.pb)]

    def bounds(self, t, ctx):
        pts = self.points(t)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def draw_self(self, c, t, ctx):
        path = skia.Path()
        path.addPoly([skia.Point(x, y) for x, y in self.points(t)], True)
        col = tuple(round(v) for v in lerp(rgba(ctx.col(self.fill[0])), rgba(ctx.col(self.fill[1])), self.progress(t)))
        c.drawPath(path, ctx.paint(col))

    def own_cues(self):
        out = super().own_cues()
        if self.cue_kind:
            out.append({"type": self.cue_kind, "t": round(self.t0, 3), "gain": 0.4})
        return out
