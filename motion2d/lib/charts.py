"""Animated charts (spec §4.6): bars, lines, donuts, waffles, versus cards, timelines, share bars,
ladders and tables. All drawn in code from the theme, all growing in on a cue time `t`.

Rules the charts enforce:
  - bars start from zero; a chart that starts its axis anywhere else must say broken_axis=True,
    and then it draws the break mark on the axis so the viewer sees it;
  - every value label counts with its bar and lands on the formatted value, never between shapes;
  - every chart reports its numbers through figures(), with the `source` id, for pipeline.sources;
    `credit` puts the visible source line ("Source: annual report FY24") under the chart.

Each chart is a Group centred on (x, y) with a plot area w x h; labels sit outside the plot area.
"""
from __future__ import annotations

import math

import skia

from motion2d.core import ease as E
from motion2d.core.node import Group, Node, Text
from motion2d.core.track import value_at
from motion2d.lib import fmt as F
from motion2d.lib.numbers import Stat, counting
from motion2d.lib.shapes import Box, SourceTag, partial, tangent_at_end
from motion2d.lib.theme import tint

SERIES = ("primary", "secondary", "accent", "good", "sky", "neutral")


class ChartError(ValueError):
    pass


def _prog(t, t0, dur, ease="out"):
    return E.get(ease)(E.ramp(t, t0, dur))


class _Chart(Group):
    kind = "chart"

    def __init__(self, x, y, *, source=None, credit=None, **kw):
        super().__init__(x, y, **kw)
        self.source, self.credit = source, credit
        self._figs: list[dict] = []

    def _fig(self, text, value, label=None):
        self._figs.append({"text": text, "value": value, "label": label, "source": self.source})

    def figures(self):
        return list(self._figs)

    def _credit_at(self, x, y, t):
        if self.credit:
            tag = SourceTag(self.credit, x, y, size=24.0)
            tag.enter("fade", t, cue=False)
            self.add(tag)


# ---------------------------------------------------------------- bars


class _Bar(Node):
    """A bar growing from its base: vertical (up from y=0) or horizontal (right from x=0)."""

    kind = "bar"

    def __init__(self, x, y, thick, length, t0, dur, fill, horizontal=False, radius=10.0, **kw):
        super().__init__(x, y, **kw)
        self.thick, self.length, self.t0, self.dur = thick, length, t0, dur
        self.fill, self.horizontal, self.radius = fill, horizontal, radius
        self.t_in = t0

    def current(self, t):
        return self.length * _prog(t, self.t0, self.dur)

    def bounds(self, t, ctx):
        L = max(self.current(t), 0.5)
        h = self.thick / 2
        return (0, -h, L, h) if self.horizontal else (-h, -L, h, 0)

    def draw_self(self, c, t, ctx):
        L = self.current(t)
        if L <= 0.5:
            return
        l, tp, r, b = self.bounds(t, ctx)
        rad = min(self.radius, self.thick / 2, L / 2)
        rr = skia.RRect.MakeRect(skia.Rect.MakeLTRB(l, tp, r, b))
        # round only the far end
        if self.horizontal:
            radii = [skia.Point(0, 0), skia.Point(rad, rad), skia.Point(rad, rad), skia.Point(0, 0)]
        else:
            radii = [skia.Point(rad, rad), skia.Point(rad, rad), skia.Point(0, 0), skia.Point(0, 0)]
        rr.setRectRadii(skia.Rect.MakeLTRB(l, tp, r, b), radii)
        c.drawRRect(rr, ctx.paint(value_at(self.fill, t)))


class _Break(Node):
    """The broken-axis mark: two short slanted strokes across the axis."""

    kind = "axis-break"

    def __init__(self, x, y, size=26.0, horizontal=False, **kw):
        super().__init__(x, y, **kw)
        self.size, self.horizontal = size, horizontal

    def bounds(self, t, ctx):
        s = self.size
        return (-s, -s, s, s)

    def draw_self(self, c, t, ctx):
        s = self.size * 0.55
        if self.horizontal:
            c.rotate(90)
        for dx in (-s * 0.35, s * 0.35):
            c.drawLine(dx - s * 0.5, s * 0.7, dx + s * 0.5, -s * 0.7, ctx.paint("bg", stroke=s * 0.55))
            c.drawLine(dx - s * 0.5, s * 0.7, dx + s * 0.5, -s * 0.7, ctx.paint("ink", stroke=4.0))


class BarChart(_Chart):
    """values with labels, growing one after another from t (stagger seconds apart, each over dur).

    highlight: an index (or list) drawn in `accent`, the rest in `fill`; dim_at dims the others to
    `muted` from that time. start: the axis value at the base (0, unless broken_axis=True).
    horizontal: bars grow right from a left axis, labels on the left (a ranking)."""

    def __init__(self, x, y, w, h, values, labels=(), *, t, dur=0.7, stagger=0.15, fmt=None, fmt_kw=None,
                 vmax=None, start=0.0, broken_axis=False, horizontal=False, fill="primary",
                 highlight=None, hl_fill="accent", dim_at=None, value_labels=True, label_size=34.0,
                 value_size=40.0, gap=0.38, axis=True, source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        values = [float(v) for v in values]
        if not values:
            raise ChartError("a bar chart needs values")
        if labels and len(labels) != len(values):
            raise ChartError(f"{len(labels)} labels for {len(values)} values")
        if min(values) < 0:
            raise ChartError("bar values must be >= 0 in v1 (draw losses as a separate chart)")
        if start != 0 and not broken_axis:
            raise ChartError("bars start from zero; to start the axis at another value pass broken_axis=True "
                             "(the chart then draws the break)")
        if start < 0 or start >= min(values):
            raise ChartError(f"start {start} must be >= 0 and below the smallest value")
        top = float(vmax) if vmax is not None else F.nice_max(max(values))
        if top < max(values):
            raise ChartError(f"vmax {top} is below the largest value {max(values)}")
        self.w, self.h, self.values, self.labels = w, h, values, list(labels)
        hl = set([highlight] if isinstance(highlight, int) else (highlight or ()))
        n = len(values)
        span = (h if horizontal else w)
        slot = span / n
        thick = slot * (1 - gap)
        length_max = (w if horizontal else h)
        f = counting(fmt, max(values), **(fmt_kw or {}))
        self.fmt = f
        if axis:
            if horizontal:
                self.add(_AxisLine(-w / 2, -h / 2, -w / 2, h / 2, t - 0.15, 0.4))
            else:
                self.add(_AxisLine(-w / 2, h / 2, w / 2, h / 2, t - 0.15, 0.4))
        if broken_axis:
            bx, by = (-w / 2, h / 2 - 30) if horizontal else (-w / 2 + 30, h / 2)
            self.add(_Break(bx, by, horizontal=horizontal)).enter("fade", t - 0.15, cue=False)
        for i, v in enumerate(values):
            t0 = t + i * stagger
            L = length_max * (v - start) / (top - start)
            col = hl_fill if i in hl else fill
            if dim_at is not None and hl and i not in hl:
                col = _switch(fill, "muted", dim_at)
            if horizontal:
                cy = -h / 2 + slot * (i + 0.5)
                bar = self.add(_Bar(-w / 2, cy, thick, L, t0, dur, col, horizontal=True))
                if self.labels:
                    self.add(Text(self.labels[i], -w / 2 - 22, cy + label_size * 0.36, label_size, font="label",
                                  align="right").enter("fade", t0, cue=False))
                if value_labels:
                    self.add(Text(_count_text(f, v, start, t0, dur), _tip_x(bar, 16), cy + value_size * 0.36,
                                  value_size, font="label", align="left", role="number").enter("fade", t0, 0.2, cue=False))
            else:
                cx = -w / 2 + slot * (i + 0.5)
                bar = self.add(_Bar(cx, h / 2, thick, L, t0, dur, col))
                if self.labels:
                    self.add(Text(self.labels[i], cx, h / 2 + label_size * 1.4, label_size, font="label", fit=slot * 0.96)
                             .enter("fade", t0, cue=False))
                if value_labels:
                    self.add(Text(_count_text(f, v, start, t0, dur), cx, _tip_y(bar, 18), value_size,
                                  font="label", role="number", fit=slot * 0.96, fit_ref=f(v))
                             .enter("fade", t0, 0.2, cue=False))
            self._fig(f(v), v, self.labels[i] if self.labels else None)
        self.t_done = t + (n - 1) * stagger + dur
        self.want_cue = (t, n, stagger)
        self._credit_at(-w / 2 if not horizontal else -w / 2 - 200, h / 2 + label_size * 2.9, self.t_done)

    def own_cues(self):
        t, n, stagger = self.want_cue
        return super().own_cues() + [{"type": "pop", "t": round(t + i * stagger, 3), "gain": 0.25} for i in range(n)]


def _switch(a, b, at):
    return lambda t: a if t < at else b


def _count_text(f, v, start, t0, dur):
    def text(t):
        if t >= t0 + dur:
            return f(v)
        return f(start + (v - start) * _prog(t, t0, dur))
    return text


def _tip_y(bar, pad):
    return lambda t: bar.y - bar.current(t) - pad


def _tip_x(bar, pad):
    return lambda t: bar.x + bar.current(t) + pad


class _AxisLine(Node):
    kind = "axis"

    def __init__(self, x0, y0, x1, y1, t0, dur, fill="ink", width=5.0, **kw):
        super().__init__(0.0, 0.0, **kw)
        self.p, self.t0, self.dur, self.fill, self.width = (x0, y0, x1, y1), t0, dur, fill, width
        self.t_in = t0

    def bounds(self, t, ctx):
        x0, y0, x1, y1 = self.p
        m = self.width
        return (min(x0, x1) - m, min(y0, y1) - m, max(x0, x1) + m, max(y0, y1) + m)

    def draw_self(self, c, t, ctx):
        k = _prog(t, self.t0, self.dur)
        x0, y0, x1, y1 = self.p
        if k > 0:
            c.drawLine(x0, y0, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k,
                       ctx.paint(self.fill, stroke=self.width, cap=skia.Paint.kButt_Cap))


def Ladder(x, y, w, rows, *, t, row_h=86.0, **kw):
    """A ranking: rows [(label, value), ...] sorted high to low as horizontal bars, rank numbers in
    the labels ("1  Mumbai")."""
    rows = sorted(rows, key=lambda r: -r[1])
    labels = [f"{i + 1}   {r[0]}" for i, r in enumerate(rows)]
    return BarChart(x, y, w, row_h * len(rows), [r[1] for r in rows], labels, t=t, horizontal=True,
                    gap=kw.pop("gap", 0.3), **kw)


# ---------------------------------------------------------------- lines


class _Line(Node):
    kind = "line-series"

    def __init__(self, pts, base_y, t0, dur, fill, width, area, dot, **kw):
        super().__init__(0.0, 0.0, **kw)
        self.pts, self.base_y, self.t0, self.dur = pts, base_y, t0, dur
        self.fill, self.width, self.area, self.dot = fill, width, area, dot
        p = skia.Path()
        p.moveTo(*pts[0])
        for q in pts[1:]:
            p.lineTo(*q)
        self.path = p
        self.t_in = t0

    def progress(self, t):
        return _prog(t, self.t0, self.dur, "in_out")

    def bounds(self, t, ctx):
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts] + ([self.base_y] if self.area else [])
        m = self.width + (self.width * 1.4 if self.dot else 0)
        return (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)

    def draw_self(self, c, t, ctx):
        k = self.progress(t)
        if k <= 0:
            return
        x, y, _ = tangent_at_end(self.path, k)
        if self.area:
            a = skia.Path(self.path)
            a.lineTo(self.pts[-1][0], self.base_y)
            a.lineTo(self.pts[0][0], self.base_y)
            a.close()
            c.save()
            c.clipRect(skia.Rect.MakeLTRB(self.pts[0][0] - 1, -1e5, x, 1e5))
            c.drawPath(a, ctx.paint(tint(ctx.col(self.fill), 0.6), 0.7))
            c.restore()
        c.drawPath(partial(self.path, k), ctx.paint(self.fill, stroke=self.width))
        if self.dot:
            c.drawCircle(x, y, self.width * 1.3, ctx.paint(self.fill))
            c.drawCircle(x, y, self.width * 0.6, ctx.paint("paper"))


class LineChart(_Chart):
    """One or more series over shared x labels, drawing on from t over dur with a travelling dot.

    events: [(index, "text"), ...] markers that pop when the line reaches them (first series).
    end_label: show the last value of each series at its end once drawn."""

    def __init__(self, x, y, w, h, series, labels=(), *, t, dur=2.0, fmt=None, fmt_kw=None, vmax=None,
                 colors=SERIES, area=False, dot=True, width=9.0, events=(), end_label=True, label_size=30.0,
                 names=None, label_every=1, source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        if series and not isinstance(series[0], (list, tuple)):
            series = [series]
        n = len(series[0])
        if n < 2 or any(len(s) != n for s in series):
            raise ChartError("each series needs the same number (>= 2) of values")
        if labels and len(labels) != n:
            raise ChartError(f"{len(labels)} labels for {n} values")
        lo = min(min(s) for s in series)
        if lo < 0:
            raise ChartError("line values must be >= 0 in v1")
        top = float(vmax) if vmax is not None else F.nice_max(max(max(s) for s in series))
        self.w, self.h = w, h
        f = counting(fmt, max(max(s) for s in series), **(fmt_kw or {}))

        def pt(i, v):
            return (-w / 2 + w * i / (n - 1), h / 2 - h * v / top)

        self.add(_AxisLine(-w / 2, h / 2, w / 2, h / 2, t - 0.2, 0.4))
        for i, lab in enumerate(labels):
            if i % label_every == 0 or i == n - 1:
                self.add(Text(lab, pt(i, 0)[0], h / 2 + label_size * 1.5, label_size, font="label",
                              fill="ink").enter("fade", t + dur * i / (n - 1) * 0.9, cue=False))
        self.lines = []
        for k, s in enumerate(series):
            pts = [pt(i, v) for i, v in enumerate(s)]
            col = colors[k % len(colors)]
            ln = self.add(_Line(pts, h / 2, t + k * 0.25, dur, col, width, area and k == 0, dot))
            self.lines.append(ln)
            for i, v in enumerate(s):
                self._fig(f(v), v, (names[k] + " " if names else "") + (labels[i] if labels else str(i)))
            if end_label:
                ex, ey = pts[-1]
                lab = f(s[-1]) if not names else f"{names[k]}  {f(s[-1])}"
                self.add(Text(lab, ex + 28, ey + 14, label_size * 1.25, font="label", fill=col, align="left",
                              role="number").enter("pop", t + k * 0.25 + dur, cue=False))
        # events on the first series, timed by when the drawn length reaches them
        first = series[0]
        cum = [0.0]
        pts0 = [pt(i, v) for i, v in enumerate(first)]
        for a, b in zip(pts0, pts0[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        for idx, text in events:
            frac = cum[idx] / cum[-1]
            te = t + dur * _inv_in_out(frac)
            ex, ey = pts0[idx]
            g = self.add(Group(ex, ey).enter("pop", te))
            g.add(_Dot(0, 0, 16, "accent"))
            g.add(Text(text, 0, -40, label_size, font="label", fill="ink"))
        self.t_done = t + dur
        self._credit_at(-w / 2, h / 2 + label_size * 3.0, self.t_done)

    def own_cues(self):
        return super().own_cues() + [{"type": "whoosh", "t": round(ln.t0, 3), "gain": 0.3} for ln in self.lines[:1]]


def _inv_in_out(y):
    """Inverse of ease.in_out on [0, 1] by bisection (to time an event on a drawing line)."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if E.in_out(mid) < y:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


class _Dot(Node):
    kind = "dot"

    def __init__(self, x, y, r, fill, ring="paper", **kw):
        super().__init__(x, y, **kw)
        self.r, self.fill, self.ring = r, fill, ring

    def bounds(self, t, ctx):
        R = self.r + 5
        return (-R, -R, R, R)

    def draw_self(self, c, t, ctx):
        c.drawCircle(0, 0, self.r + 4, ctx.paint(self.ring))
        c.drawCircle(0, 0, self.r, ctx.paint(self.fill))


# ---------------------------------------------------------------- parts of a whole


class _Seg(Node):
    """One donut segment: from a0 sweeping `sweep` degrees, drawn on from t0 over dur."""

    kind = "segment"

    def __init__(self, r, width, a0, sweep, t0, dur, fill, gap=1.2, **kw):
        super().__init__(0.0, 0.0, **kw)
        self.r, self.width, self.a0, self.sweep, self.t0, self.dur, self.fill, self.gap = r, width, a0, sweep, t0, dur, fill, gap
        self.t_in = t0

    def bounds(self, t, ctx):
        R = self.r + self.width / 2 + 1
        return (-R, -R, R, R)

    def draw_self(self, c, t, ctx):
        k = _prog(t, self.t0, self.dur, "in_out")
        sw = max(0.0, self.sweep - self.gap) * k
        if sw <= 0:
            return
        oval = skia.Rect.MakeLTRB(-self.r, -self.r, self.r, self.r)
        c.drawArc(oval, self.a0 + self.gap / 2, sw, False,
                  ctx.paint(self.fill, stroke=self.width, cap=skia.Paint.kButt_Cap))


class Donut(_Chart):
    """parts [(label, value), ...] as a donut of radius r, sweeping on from 12 o'clock in turn over
    dur, with a legend on the right (label and percent) and an optional centre text."""

    def __init__(self, x, y, r, parts, *, t, dur=1.4, width=None, colors=SERIES, legend=True, center=None,
                 center_size=None, label_size=34.0, decimals=0, source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        if not parts or any(v < 0 for _, v in parts):
            raise ChartError("a donut needs parts with values >= 0")
        total = float(sum(v for _, v in parts))
        if total <= 0:
            raise ChartError("donut parts sum to zero")
        width = width or r * 0.42
        a, tt = -90.0, t
        self.add(_Track(r, width, "muted", t - 0.2))
        for i, (lab, v) in enumerate(parts):
            sweep = 360.0 * v / total
            d = dur * v / total
            col = colors[i % len(colors)]
            self.add(_Seg(r, width, a, sweep, tt, max(d, 0.12), col))
            pc = F.pct(100 * v / total, decimals)
            self._fig(pc, v, lab)
            if legend:
                ly = -r * 0.6 + i * label_size * 1.9
                g = self.add(Group(r + width + 60, ly).enter("fade", tt, cue=False))
                g.add(_Dot(0, -label_size * 0.32, label_size * 0.36, col, ring=col))
                g.add(Text(f"{lab}  {pc}", label_size * 0.9, 0, label_size, font="label", align="left"))
            a += sweep
            tt += d
        if center:
            cs = center_size or r * 0.38
            self.add(Text(center, 0, cs * 0.36, cs, font="display", role="number", fit=(r - width / 2) * 1.7)
                     .enter("pop", t + dur))
        self.t_done = t + dur
        self._credit_at(-r, r + width / 2 + 60, self.t_done)


class _Track(Node):
    kind = "ring-track"

    def __init__(self, r, width, fill, t0, **kw):
        super().__init__(0.0, 0.0, **kw)
        self.r, self.width, self.fill = r, width, fill
        self.enter("fade", t0, 0.3, cue=False)

    def bounds(self, t, ctx):
        R = self.r + self.width / 2 + 1
        return (-R, -R, R, R)

    def draw_self(self, c, t, ctx):
        oval = skia.Rect.MakeLTRB(-self.r, -self.r, self.r, self.r)
        c.drawArc(oval, 0, 360, False, ctx.paint(self.fill, stroke=self.width, cap=skia.Paint.kButt_Cap))


class Waffle(Node):
    """`filled` of `cells` squares (default 100: one per percent) filling in order from t over dur,
    in rows of `cols`."""

    kind = "waffle"

    def __init__(self, x, y, filled, cells=100, cols=10, cell=46.0, gap=10.0, *, t, dur=1.2, fill="primary",
                 empty="muted", source=None, label=None, **kw):
        super().__init__(x, y, **kw)
        if not 0 <= filled <= cells:
            raise ChartError(f"filled {filled} is outside 0..{cells}")
        self.filled, self.cells, self.cols, self.cell, self.gap = filled, cells, cols, cell, gap
        self.t0, self.dur, self.fill, self.empty, self.source, self.label_text = t, dur, fill, empty, source, label
        rows = math.ceil(cells / cols)
        self.W = cols * cell + (cols - 1) * gap
        self.H = rows * cell + (rows - 1) * gap
        self.enter("fade", t - 0.3, 0.3, cue=False)

    def bounds(self, t, ctx):
        return (-self.W / 2, -self.H / 2, self.W / 2, self.H / 2)

    def draw_self(self, c, t, ctx):
        k = _prog(t, self.t0, self.dur, "in_out") * self.filled
        full = ctx.paint(self.fill)
        emp = ctx.paint(self.empty)
        for i in range(self.cells):
            r, col = divmod(i, self.cols)
            x = -self.W / 2 + col * (self.cell + self.gap)
            y = -self.H / 2 + r * (self.cell + self.gap)
            rect = skia.Rect.MakeXYWH(x, y, self.cell, self.cell)
            c.drawRoundRect(rect, self.cell * 0.18, self.cell * 0.18, emp)
            if i < k:
                s = min(1.0, k - i)        # the cell being filled grows from its centre
                rr = skia.Rect.MakeXYWH(x + self.cell * (1 - s) / 2, y + self.cell * (1 - s) / 2, self.cell * s, self.cell * s)
                c.drawRoundRect(rr, self.cell * 0.18, self.cell * 0.18, full)

    def figures(self):
        return [{"text": f"{self.filled} of {self.cells}", "value": self.filled, "label": self.label_text,
                 "source": self.source}]

    def own_cues(self):
        return super().own_cues() + [{"type": "ticks", "t": round(self.t0, 3), "gain": 0.25, "dur": round(self.dur, 3)}]


class _Part(Node):
    """A share-bar part: a rectangle growing right from its left edge."""

    kind = "part"

    def __init__(self, x, y, w, h, t0, dur, fill, round_l=False, round_r=False, **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.t0, self.dur, self.fill, self.rl, self.rr = w, h, t0, dur, fill, round_l, round_r
        self.t_in = t0

    def bounds(self, t, ctx):
        k = _prog(t, self.t0, self.dur, "in_out")
        return (0, -self.h / 2, max(0.5, self.w * k), self.h / 2)

    def draw_self(self, c, t, ctx):
        l, tp, r, b = self.bounds(t, ctx)
        rad = min(self.h * 0.28, (r - l) / 2)
        rect = skia.Rect.MakeLTRB(l, tp, r, b)
        rr = skia.RRect()
        z, q = skia.Point(0, 0), skia.Point(rad, rad)
        rr.setRectRadii(rect, [q if self.rl else z, q if self.rr else z, q if self.rr else z, q if self.rl else z])
        c.drawRRect(rr, ctx.paint(self.fill))


class ShareBar(_Chart):
    """A 100% bar of parts [(label, value), ...] filling left to right from t over dur, each part's
    label and percent under it."""

    def __init__(self, x, y, w, parts, *, t, h=90.0, dur=1.4, colors=SERIES, label_size=32.0, decimals=0,
                 source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        total = float(sum(v for _, v in parts))
        if not parts or total <= 0 or any(v < 0 for _, v in parts):
            raise ChartError("a share bar needs parts with values >= 0 summing above zero")
        x0, tt = -w / 2, t
        for i, (lab, v) in enumerate(parts):
            pw = w * v / total
            d = dur * v / total
            col = colors[i % len(colors)]
            self.add(_Part(x0, 0, pw, h, tt, max(d, 0.1), col, round_l=i == 0, round_r=i == len(parts) - 1))
            pc = F.pct(100 * v / total, decimals)
            self._fig(pc, v, lab)
            ty = h / 2 + label_size * 1.5
            self.add(Text(pc, x0 + pw / 2, ty, label_size * 1.15, font="label", fill=col, role="number",
                          fit=pw * 0.95).enter("fade", tt + d * 0.5, cue=False))
            self.add(Text(lab, x0 + pw / 2, ty + label_size * 1.2, label_size * 0.8, font="body", fit=pw * 0.95)
                     .enter("fade", tt + d * 0.5, cue=False))
            x0 += pw
            tt += d
        self.t_done = t + dur
        self._credit_at(-w / 2, h / 2 + label_size * 4.2, self.t_done)


# ---------------------------------------------------------------- comparisons and sequences


class Versus(_Chart):
    """Two cards side by side with a VS badge: left / right = dict(label, value, fmt?, fill?)."""

    def __init__(self, x, y, left: dict, right: dict, *, t, w=1400.0, h=460.0, step=0.35, number_size=120.0,
                 source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        cw = (w - 140) / 2
        for i, (side, d) in enumerate(((-1, left), (1, right))):
            cx = side * (cw / 2 + 70)
            t0 = t + i * step
            card = self.add(Group(cx, 0).enter("rise", t0))
            card.add(Box(0, 0, cw, h, fill=d.get("fill", "paper"), radius=36, depth=14))
            card.add(Text(d["label"], 0, -h / 2 + 90, 48, font="label", fill=d.get("ink", "ink"), fit=cw * 0.86))
            stat = card.add(Stat(d["value"], 0, 70, at=t0 + 1.0, dur=0.9, fmt=d.get("fmt"),
                                 fmt_kw=d.get("fmt_kw"), size=number_size, fill=d.get("ink", "ink"),
                                 label=d.get("sub"), source=source, enter=None, cue=False, fit=cw * 0.86))
            stat.t_in = t0
        vs = self.add(Group(0, 0).enter("stamp", t + step + 0.4))
        vs.add(_Dot(0, 0, 70, "accent", ring="ink"))
        vs.add(Text("VS", 0, 22, 62, font="display", fill="ink"))
        self.t_done = t + step + 1.0
        self._credit_at(-w / 2, h / 2 + 70, self.t_done)


class Timeline(_Chart):
    """events [(when, text), ...] along a line w wide, drawn on from t; each dot, `when` above and
    text below, pops as the line reaches it (step seconds apart, or at its own time with times=)."""

    def __init__(self, x, y, w, events, *, t, step=0.6, times=None, when_size=48.0, text_size=30.0,
                 fill="primary", source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        n = len(events)
        if n < 2:
            raise ChartError("a timeline needs at least two events")
        times = list(times) if times is not None else [t + 0.3 + i * step for i in range(n)]
        if len(times) != n:
            raise ChartError("one time per event")
        xs = [-w / 2 + w * (i + 0.5) / n for i in range(n)]
        self.add(_AxisLine(-w / 2, 0, w / 2, 0, t, max(0.4, times[-1] - t), fill="neutral", width=8.0))
        for i, ((when, text), te) in enumerate(zip(events, times)):
            g = self.add(Group(xs[i], 0).enter("pop", te))
            g.add(_Dot(0, 0, 20, fill))
            g.add(Text(str(when), 0, -54, when_size, font="display", fill=fill))
            for j, line in enumerate(str(text).split("\n")):
                g.add(Text(line, 0, 70 + j * text_size * 1.25, text_size, font="body"))
        self.t_done = times[-1] + 0.5
        self._credit_at(-w / 2, 70 + text_size * 4, self.t_done)


class Table(_Chart):
    """rows of strings (the first the header) in columns `widths`, rows rising in from t, step apart.
    align: one per column (left | center | right); highlight: a body row index drawn in accent."""

    def __init__(self, x, y, rows, widths, *, t, step=0.25, row_h=78.0, size=32.0, align=None, highlight=None,
                 header=True, source=None, credit=None, **kw):
        super().__init__(x, y, source=source, credit=credit, **kw)
        if not rows or any(len(r) != len(widths) for r in rows):
            raise ChartError("every row needs one cell per column width")
        align = align or ["left"] + ["right"] * (len(widths) - 1)
        W = sum(widths)
        H = row_h * len(rows)
        for i, row in enumerate(rows):
            is_head = header and i == 0
            cy = -H / 2 + row_h * (i + 0.5)
            g = self.add(Group(0, cy).enter("rise", t + i * step, dist=24, cue=False))
            bg = "ink" if is_head else ("accent_light" if highlight is not None and i - (1 if header else 0) == highlight
                                        else ("paper" if i % 2 else "muted_light"))
            g.add(Box(0, 0, W, row_h - 6, fill=bg, radius=12))
            x0 = -W / 2
            for j, (cell, cw) in enumerate(zip(row, widths)):
                a = align[j]
                tx = {"left": x0 + 24, "center": x0 + cw / 2, "right": x0 + cw - 24}[a]
                g.add(Text(str(cell), tx, size * 0.36, size, font="label" if is_head or j == 0 else "body",
                           fill="paper" if is_head else "ink", align=a))
                if not is_head and any(ch.isdigit() for ch in str(cell)):
                    self._fig(str(cell), None, f"{row[0]} / {rows[0][j] if header else j}")
                x0 += cw
        self.t_done = t + (len(rows) - 1) * step + 0.5
        self._credit_at(-W / 2, H / 2 + 50, self.t_done)
