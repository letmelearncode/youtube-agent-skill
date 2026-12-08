"""Shapes drawn in code (spec §4.3): boxes, pills, blobs, rings, arrows, bubbles, badges, ribbons,
bursts, shadows, dashed lines, and the source and recreation tags.

Every shape is centred on (x, y) in world units, takes colours as theme roles or literals, and
reports bounds that contain all of its pixels. Shapes that draw on (arrows, rings, dashed lines)
take `draw` = a 0..1 value, Track or f(t), or use .draw_on(t, dur).
"""
from __future__ import annotations

import math

import skia

from motion2d.core import ease as E
from motion2d.core.node import Node, Text, rand
from motion2d.core.track import Track, value_at


def _draw_progress(node, t):
    return E.clamp(value_at(node.draw, t))


class _DrawOn:
    def draw_on(self, t: float, dur: float = 0.6, ease: str = "out"):
        """Draw from nothing at t to complete at t + dur (and become visible at t)."""
        self.draw = Track([(t, 0.0), (t + dur, 1.0, ease)])
        self.t_in = max(self.t_in, t) if self.t_in != float("-inf") else t
        return self


def partial(path: skia.Path, p: float) -> skia.Path:
    """The first fraction p of a path's length."""
    if p >= 1.0:
        return path
    out = skia.Path()
    if p <= 0:
        return out
    meas = skia.PathMeasure(path, False)
    total, contours = 0.0, []
    while True:
        contours.append(meas.getLength())
        total += contours[-1]
        if not meas.nextContour():
            break
    want = total * p
    meas = skia.PathMeasure(path, False)
    for length in contours:
        take = min(length, want)
        if take > 0:
            meas.getSegment(0, take, out, True)
        want -= take
        if want <= 0 or not meas.nextContour():
            break
    return out


def tangent_at_end(path: skia.Path, p: float):
    """(x, y, angle_deg) at fraction p along a single-contour path."""
    meas = skia.PathMeasure(path, False)
    L = meas.getLength()
    r = meas.getPosTan(max(0.0, min(L, L * p)))
    if not r:
        return 0.0, 0.0, 0.0
    pos, tan = r
    return pos.x(), pos.y(), math.degrees(math.atan2(tan.y(), tan.x()))


class Box(Node):
    """A rounded rectangle (a pill when radius >= h / 2), with an optional stroke and drop tone:
    `depth` draws the darker tone of the fill under it, offset down by depth units (the flat style's
    only shading)."""

    kind = "box"

    def __init__(self, x, y, w, h, fill="paper", radius=24.0, stroke=None, stroke_w=6.0, depth=0.0, **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.fill, self.radius = w, h, fill, radius
        self.stroke, self.stroke_w, self.depth = stroke, stroke_w, depth

    def bounds(self, t, ctx):
        w, h = value_at(self.w, t), value_at(self.h, t)
        s = self.stroke_w / 2 if self.stroke else 0
        return (-w / 2 - s, -h / 2 - s, w / 2 + s, h / 2 + s + self.depth)

    def draw_self(self, c, t, ctx):
        w, h = value_at(self.w, t), value_at(self.h, t)
        rad = min(value_at(self.radius, t), w / 2, h / 2)
        rect = skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2)
        fill = ctx.col(value_at(self.fill, t))
        if self.depth:
            c.drawRoundRect(rect.makeOffset(0, self.depth), rad, rad, ctx.paint(_shade(fill)))
        c.drawRoundRect(rect, rad, rad, ctx.paint(fill))
        if self.stroke:
            c.drawRoundRect(rect, rad, rad, ctx.paint(self.stroke, stroke=self.stroke_w))


def Pill(x, y, w, h, fill="primary", **kw):
    return Box(x, y, w, h, fill, radius=h / 2, **kw)


def _shade(rgb, k=0.18):
    from motion2d.lib.theme import shade
    return shade(rgb, k)


class Blob(Node):
    """An organic closed shape: radius r wobbling by `wobble` (0..0.4), seeded, optionally breathing."""

    kind = "blob"

    def __init__(self, x, y, r, fill="muted", wobble=0.18, lobes=7, seed=1, breathe=0.0, **kw):
        super().__init__(x, y, **kw)
        self.r, self.fill, self.wobble, self.lobes, self.seed, self.breathe = r, fill, wobble, lobes, seed, breathe

    def bounds(self, t, ctx):
        R = self.r * (1 + self.wobble + self.breathe) * 1.12
        return (-R, -R, R, R)

    def _path(self, t):
        n = self.lobes
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            k = 1 + self.wobble * (2 * rand(self.seed, i) - 1)
            k += self.breathe * math.sin(t * 1.3 + i)
            pts.append((math.cos(a) * self.r * k, math.sin(a) * self.r * k))
        p = skia.Path()
        for i in range(n):          # Catmull-Rom through the points, as cubics
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            if i == 0:
                p.moveTo(*p1)
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            p.cubicTo(*c1, *c2, *p2)
        p.close()
        return p

    def draw_self(self, c, t, ctx):
        c.drawPath(self._path(t), ctx.paint(self.fill))


class Ring(_DrawOn, Node):
    """A ring or arc of radius r and stroke width; `draw` (0..1) sweeps it on from `start` degrees
    (-90 = 12 o'clock) clockwise. A full ring when draw = 1 and sweep = 360."""

    kind = "ring"

    def __init__(self, x, y, r, width=24.0, fill="primary", start=-90.0, sweep=360.0, draw=1.0, track=None, **kw):
        super().__init__(x, y, **kw)
        self.r, self.width, self.fill, self.start, self.sweep, self.draw = r, width, fill, start, sweep, draw
        self.track = track          # an optional background ring colour

    def bounds(self, t, ctx):
        R = self.r + self.width / 2 + 1
        return (-R, -R, R, R)

    def draw_self(self, c, t, ctx):
        oval = skia.Rect.MakeLTRB(-self.r, -self.r, self.r, self.r)
        if self.track:
            c.drawArc(oval, 0, 360, False, ctx.paint(self.track, stroke=self.width, cap=skia.Paint.kButt_Cap))
        p = _draw_progress(self, t)
        if p > 0:
            c.drawArc(oval, self.start, self.sweep * p, False,
                      ctx.paint(self.fill, stroke=self.width, cap=skia.Paint.kRound_Cap if self.sweep < 360 else skia.Paint.kButt_Cap))


class Arrow(_DrawOn, Node):
    """An arrow along points [(x, y), ...] (local units, relative to the node): straight segments,
    or one smooth curve with bend (a fraction of the length, + bends left of the direction).
    `draw` grows it from the start; the head rides the tip."""

    kind = "arrow"

    def __init__(self, points, fill="ink", width=12.0, head=34.0, bend=0.0, draw=1.0, dashed=False, **kw):
        super().__init__(0.0, 0.0, **kw)
        if len(points) < 2:
            raise ValueError("an arrow needs at least two points")
        self.points, self.fill, self.width, self.head, self.bend = list(points), fill, width, head, bend
        self.draw, self.dashed = draw, dashed
        self._path = self._build()

    def _build(self):
        p = skia.Path()
        pts = self.points
        p.moveTo(*pts[0])
        if len(pts) == 2 and self.bend:
            (x0, y0), (x1, y1) = pts
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy) or 1.0
            nx, ny = dy / L, -dx / L
            p.quadTo(mx + nx * self.bend * L, my + ny * self.bend * L, x1, y1)
        else:
            for q in pts[1:]:
                p.lineTo(*q)
        return p

    def bounds(self, t, ctx):
        b = self._path.computeTightBounds()
        m = self.head + self.width
        return (b.left() - m, b.top() - m, b.right() + m, b.bottom() + m)

    def draw_self(self, c, t, ctx):
        prog = _draw_progress(self, t)
        if prog <= 0:
            return
        pnt = ctx.paint(self.fill, stroke=self.width)
        if self.dashed:
            pnt.setPathEffect(skia.DashPathEffect.Make([self.width * 2.2, self.width * 1.6], 0))
        # stop the shaft short of the tip so the head covers its end
        x, y, ang = tangent_at_end(self._path, prog)
        c.drawPath(partial(self._path, max(0.0, prog - self.head * 0.5 / max(1.0, _length(self._path)))), pnt)
        h = self.head * min(1.0, prog * 4)
        head = skia.Path()
        head.moveTo(h * 0.9, 0)
        head.lineTo(-h * 0.6, -h * 0.62)
        head.lineTo(-h * 0.6, h * 0.62)
        head.close()
        c.save()
        c.translate(x, y)
        c.rotate(ang)
        c.drawPath(head, ctx.paint(self.fill))
        c.restore()


def _length(path):
    meas = skia.PathMeasure(path, False)
    total = 0.0
    while True:
        total += meas.getLength()
        if not meas.nextContour():
            break
    return total


class DashedLine(_DrawOn, Node):
    kind = "line"

    def __init__(self, x0, y0, x1, y1, fill="neutral", width=6.0, dash=18.0, gap=14.0, draw=1.0, **kw):
        super().__init__(0.0, 0.0, **kw)
        self.p = (x0, y0, x1, y1)
        self.fill, self.width, self.dash, self.gap, self.draw = fill, width, dash, gap, draw

    def bounds(self, t, ctx):
        x0, y0, x1, y1 = self.p
        m = self.width
        return (min(x0, x1) - m, min(y0, y1) - m, max(x0, x1) + m, max(y0, y1) + m)

    def draw_self(self, c, t, ctx):
        k = _draw_progress(self, t)
        if k <= 0:
            return
        x0, y0, x1, y1 = self.p
        pnt = ctx.paint(self.fill, stroke=self.width)
        if self.dash:
            pnt.setPathEffect(skia.DashPathEffect.Make([self.dash, self.gap], 0))
        c.drawLine(x0, y0, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, pnt)


class Bubble(Node):
    """A speech bubble w x h with a tail toward `tail` = (dx, dy) from the bottom centre."""

    kind = "bubble"

    def __init__(self, x, y, w, h, fill="paper", tail=(-60, 90), radius=40.0, **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.fill, self.tail, self.radius = w, h, fill, tail, radius

    def bounds(self, t, ctx):
        tx, ty = self.tail
        return (min(-self.w / 2, tx) - 2, -self.h / 2 - 2, max(self.w / 2, tx) + 2, max(self.h / 2, self.h / 2 + ty) + 2)

    def draw_self(self, c, t, ctx):
        w, h = self.w, self.h
        p = skia.Path()
        p.addRoundRect(skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2), self.radius, self.radius)
        tx, ty = self.tail
        tail = skia.Path()
        tail.moveTo(-w * 0.08, h / 2 - 2)
        tail.lineTo(tx, h / 2 + ty)
        tail.lineTo(w * 0.08, h / 2 - 2)
        tail.close()
        c.drawPath(p, ctx.paint(self.fill))
        c.drawPath(tail, ctx.paint(self.fill))


class Burst(Node):
    """A starburst of n points, radius r (inner radius r * inner), slowly turning if spin != 0."""

    kind = "burst"

    def __init__(self, x, y, r, fill="accent", n=12, inner=0.72, spin=0.0, **kw):
        super().__init__(x, y, **kw)
        self.r, self.fill, self.n, self.inner, self.spin = r, fill, n, inner, spin

    def bounds(self, t, ctx):
        return (-self.r - 1, -self.r - 1, self.r + 1, self.r + 1)

    def draw_self(self, c, t, ctx):
        p = skia.Path()
        a0 = math.radians(self.spin * t)
        for i in range(self.n * 2):
            rr = self.r if i % 2 == 0 else self.r * self.inner
            a = a0 + math.pi * i / self.n
            (p.moveTo if i == 0 else p.lineTo)(math.cos(a) * rr, math.sin(a) * rr)
        p.close()
        c.drawPath(p, ctx.paint(self.fill))


class Shadow(Node):
    """The one soft ground shadow (spec §2 rule 2)."""

    kind = "shadow"

    def __init__(self, x, y, w, h=None, a=0.12, **kw):
        kw.setdefault("role", "backdrop")
        super().__init__(x, y, **kw)
        self.w, self.h, self.a = w, h if h is not None else w * 0.12, a

    def bounds(self, t, ctx):
        return (-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def draw_self(self, c, t, ctx):
        c.drawOval(skia.Rect.MakeXYWH(-self.w / 2, -self.h / 2, self.w, self.h), ctx.paint("ink", self.a))


class Badge(Node):
    """A pill sized to its label: Badge("DEMO", x, y)."""

    kind = "badge"

    def __init__(self, text, x, y, size=44.0, fill="accent", text_fill="ink", font="label", pad=0.75, **kw):
        super().__init__(x, y, **kw)
        self.text, self.size, self.fill, self.font, self.pad = text, size, fill, font, pad
        self.add(Text(text, 0, size * 0.36, size, font=font, fill=text_fill))

    def bounds(self, t, ctx):
        w = ctx.fonts.font(self.font, self.size).measureText(self.text) + 2 * self.pad * self.size
        h = self.size * 1.8
        w = max(w, h)
        return (-w / 2, -h / 2, w / 2, h / 2)

    def draw_self(self, c, t, ctx):
        l, tt, r, b = self.bounds(t, ctx)
        rad = (b - tt) / 2
        c.drawRoundRect(skia.Rect.MakeLTRB(l, tt, r, b), rad, rad, ctx.paint(self.fill))


class Ribbon(Node):
    """A banner with notched ends and the darker tone folded behind: Ribbon("CHAPTER 2", x, y, w)."""

    kind = "ribbon"

    def __init__(self, text, x, y, w, h=110.0, fill="secondary", text_fill="paper", size=None, font="display", **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.fill = w, h, fill
        self.add(Text(text, 0, (size or h * 0.48) * 0.36, size or h * 0.48, font=font, fill=text_fill))

    def bounds(self, t, ctx):
        return (-self.w / 2 - self.h * 0.6, -self.h / 2, self.w / 2 + self.h * 0.6, self.h / 2 + self.h * 0.25)

    def draw_self(self, c, t, ctx):
        w, h = self.w, self.h
        fill = ctx.col(self.fill)
        dark = _shade(fill, 0.3)
        for side in (-1, 1):
            tail = skia.Path()
            x0 = side * (w / 2 - h * 0.2)
            x1 = side * (w / 2 + h * 0.6)
            tail.moveTo(x0, -h / 2 + h * 0.25)
            tail.lineTo(x1, -h / 2 + h * 0.25)
            tail.lineTo(x1 - side * h * 0.3, h * 0.25 / 2 + h * 0.06)
            tail.lineTo(x1, h / 2 + h * 0.25)
            tail.lineTo(x0, h / 2 + h * 0.25)
            tail.close()
            c.drawPath(tail, ctx.paint(dark))
        c.drawRect(skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2), ctx.paint(fill))


class SourceTag(Node):
    """'Source: S3 · Annual report FY24' in small type on a paper chip (HUD or world), spec §4.6."""

    kind = "source"

    def __init__(self, text, x, y, size=26.0, fill="paper", text_fill="ink", align="left", **kw):
        kw.setdefault("role", "text")
        super().__init__(x, y, **kw)
        self.text, self.size, self.fill, self.text_fill, self.align = text, size, fill, text_fill, align
        self.label_node = self.add(Text(text, 0, 0, size, font="body", fill=text_fill, align=align, opacity=0.85))

    def bounds(self, t, ctx):
        f = ctx.fonts.font("body", self.size)
        w = f.measureText(self.text)
        x0 = {"left": 0, "center": -w / 2, "right": -w}[self.align]
        p = self.size * 0.45
        return (x0 - p, -self.size * 0.95 - p * 0.4, x0 + w + p, self.size * 0.3 + p * 0.6)

    def draw_self(self, c, t, ctx):
        l, tt, r, b = self.bounds(t, ctx)
        c.drawRoundRect(skia.Rect.MakeLTRB(l, tt, r, b), self.size * 0.4, self.size * 0.4, ctx.paint(self.fill, 0.85))


def RecreationTag(x, y, **kw):
    """The tag every drawn document, screenshot or UI carries (spec §2 rule 8)."""
    return SourceTag("RECREATION", x, y, size=24.0, fill="ink", text_fill="paper", **kw)
