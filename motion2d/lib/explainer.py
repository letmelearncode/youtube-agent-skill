"""Explainer pieces for the money-and-history countdown look: a scale gag, a market backdrop, stat
cards, medallions, key-word captions, chapter cards, ranked lists and a balance scale. All drawn in
code, in theme colours, with no photo of a living person and no logo.

    MoneyStack(x, y, units, per_unit=0.4, at=doc.W(1, "crore"))        a note stack that grows to a height
    DeltaCard(x, y, "mukesh", "₹7.6 lakh cr", direction="up", source="S1")
    HeatTiles(x, y, w, h, seed=3, mood=0.4)                              a market heat-map backdrop
    Medallion(x, y, r, initial="J", ring="accent")                       a round portrait frame
    KeyCaption("his tip = a rocket", x, y, key="rocket")                 a pill with one word marked
    ChapterCard(x, y, "HARSHAD MEHTA · 1992", [("The Big", "ink"), ("Bull", "accent")], at=doc.L(3))
    RankList(x, y, "THE RICHEST-EVER LIST", [("Jagat Seth", "banker, 1700s"), ...], at=doc.L(9))
    BalanceScale(x, y, w=1100, tilt=14, at=doc.W(12, "you"))             a beam that tips

Two stacks drawn with the same `per_unit` are drawn to the same scale: that is the point of the gag,
so give them one shared per_unit and let the taller one run off the top of the shot (move the camera)
instead of squeezing it. Every number on screen still needs a source: DeltaCard takes `source`.
"""
from __future__ import annotations

import math

import skia

from motion2d.core import ease as E
from motion2d.core.node import Group, Node, Text, rand
from motion2d.core.track import value_at
from motion2d.lib.photo import load_image
from motion2d.lib.shapes import Box
from motion2d.lib.theme import DARK_THEMES, shade, tint


def _mix(a, b, k: float):
    return tuple(round(x + (y - x) * k) for x, y in zip(a[:3], b[:3]))


def _on_paper(ctx):
    """The text colour that reads on a paper card: dark on every theme (ink is light on dark themes,
    where paper stays near white, so ink on paper would vanish)."""
    return ctx.col("bg") if getattr(ctx.theme, "name", None) in DARK_THEMES else ctx.col("ink")


SHADOW_BLUR, SHADOW_DY, SHADOW_A = 14.0, 12.0, 0.36
SHADOW_MARGIN = 3 * SHADOW_BLUR       # how far a blurred shadow reaches past its shape


def _shadow_rect(c, ctx, rect, radius: float, a: float = SHADOW_A):
    """A soft drop shadow under a rounded rectangle: what lifts a card off the picture behind it."""
    c.drawRoundRect(rect.makeOffset(0, SHADOW_DY), radius, radius, ctx.paint((0, 0, 0), a, blur=SHADOW_BLUR))


# ---------------------------------------------------------------- the scale gag


class MoneyStack(Node):
    """A stack of notes drawn as an isometric prism, standing on its base centre (x, y). `units` x
    `per_unit` is its height in world units. With `at`, it grows from nothing and is full at `at`
    (it grows for `dur` seconds before); without, it stands at full height."""

    kind = "money_stack"

    def __init__(self, x, y, units: float, *, per_unit: float = 1.0, w: float = 240.0, at: float | None = None,
                 dur: float = 1.4, fill="good", band: float = 16.0, ease: str = "out", **kw):
        super().__init__(x, y, **kw)
        if w <= 0 or per_unit <= 0 or units < 0:
            raise ValueError("MoneyStack needs w > 0, per_unit > 0 and units >= 0")
        self.units, self.per_unit, self.w, self.at, self.dur = float(units), float(per_unit), float(w), at, dur
        self.fill, self.band, self.curve = fill, float(band), E.get(ease)
        self.full = self.units * self.per_unit

    def height(self, t: float) -> float:
        if self.at is None:
            return self.full
        return self.full * self.curve(E.ramp(t, self.at - self.dur, self.dur))

    def bounds(self, t, ctx):
        a, h = self.w / 2, self.full          # the full height, so the growing stack's bounds never move
        m = SHADOW_MARGIN * 1.3
        return (-a * 1.15 - m, -h - a * 0.5, a * 1.15 + m, a * 0.5 * 2.3 + 6 + m)

    def draw_self(self, c, t, ctx):
        a, h = self.w / 2, self.height(t)
        dy = a * 0.5
        base = ctx.col(self.fill)
        top, left, right = tint(base, 0.35), base, shade(base, 0.22)
        c.drawOval(skia.Rect.MakeLTRB(-a * 1.15, -dy * 0.3, a * 1.15, dy * 2.3 + 6), ctx.paint((0, 0, 0), 0.32, blur=SHADOW_BLUR))

        def poly(pts, colour, alpha=1.0):
            p = skia.Path()
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            p.close()
            c.drawPath(p, ctx.paint(colour, alpha))

        poly([(-a, 0), (0, dy), (0, dy - h), (-a, -h)], left)
        poly([(a, 0), (0, dy), (0, dy - h), (a, -h)], right)
        # bands: one thin line per note-bundle, on both faces, with a lighter edge on the front corner
        band = self.band
        while h / band > 150:
            band *= 2
        n = int(h // band)
        line_l, line_r = shade(left, 0.28), shade(right, 0.28)
        for i in range(1, n + 1):
            y = -i * band
            c.drawLine(-a, y, 0, y + dy, ctx.paint(line_l, 0.9, stroke=2.0))
            c.drawLine(a, y, 0, y + dy, ctx.paint(line_r, 0.9, stroke=2.0))
        c.drawLine(0, dy, 0, dy - h, ctx.paint(tint(base, 0.5), 0.9, stroke=3.0))
        poly([(0, dy - h), (a, -h), (0, -dy - h), (-a, -h)], top)


# ---------------------------------------------------------------- numbers on cards


class _Tri(Node):
    """A solid triangle, up or down, centred on (x, y): the arrow of a DeltaCard, drawn, not a glyph."""

    def __init__(self, x, y, size, up: bool, fill, **kw):
        super().__init__(x, y, **kw)
        self.size, self.up, self.fill = size, up, fill

    def bounds(self, t, ctx):
        s = self.size
        return (-s, -s, s, s)

    def draw_self(self, c, t, ctx):
        s, k = self.size, (-1 if self.up else 1)
        p = skia.Path()
        p.moveTo(0, k * s * 0.8)
        p.lineTo(-s, -k * s * 0.7)
        p.lineTo(s, -k * s * 0.7)
        p.close()
        c.drawPath(p, ctx.paint(self.fill))


class _Card(Node):
    """A rounded card with its darker tone under it: paper on light themes, the muted tone on dark ones,
    so green and red values keep their contrast on both."""

    def __init__(self, x, y, w, h, radius, depth, fill=None, stroke=None, **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.radius, self.depth, self.fill, self.stroke = w, h, radius, depth, fill, stroke

    def bounds(self, t, ctx):
        m = SHADOW_MARGIN
        return (-self.w / 2 - m, -self.h / 2 - m, self.w / 2 + m, self.h / 2 + self.depth + SHADOW_DY + m)

    def draw_self(self, c, t, ctx):
        dark = getattr(ctx.theme, "name", None) in DARK_THEMES
        fill = ctx.col(self.fill if self.fill is not None else ("muted" if dark else "paper"))
        stroke = self.stroke if self.stroke is not None else ("secondary" if dark else None)
        rect = skia.Rect.MakeLTRB(-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)
        _shadow_rect(c, ctx, rect, self.radius)
        c.drawRoundRect(rect.makeOffset(0, self.depth), self.radius, self.radius, ctx.paint(shade(fill)))
        c.drawRoundRect(rect, self.radius, self.radius, ctx.paint(fill))
        if stroke:
            c.drawRoundRect(rect, self.radius, self.radius, ctx.paint(stroke, stroke=3.0))


class DeltaCard(Group):
    """A card with a small name and a value in green with an up arrow or red with a down arrow
    (direction=None: no arrow, in the secondary colour). The value is a figure and needs a `source`."""

    kind = "delta_card"

    def __init__(self, x, y, name: str, value: str, *, direction: str | None = "up", w: float = 360.0,
                 size: float = 60.0, source: str | None = None, num: float | None = None, **kw):
        super().__init__(x, y, **kw)
        if direction not in ("up", "down", None):
            raise ValueError("direction is 'up', 'down' or None")
        self.value_text, self.name_text, self.source, self.num = value, name, source, num
        h = size * 2.35
        colour = {"up": "good", "down": "bad", None: "secondary"}[direction]
        self.add(_Card(0, 0, w, h, size * 0.38, size * 0.14, z=-1))
        pad = size * 0.5
        self.add(Text(name, 0, -h * 0.22, size * 0.42, font="label", fill="neutral", fit=w - 2 * pad))
        left = -w / 2 + pad
        if direction:
            self.add(_Tri(left + size * 0.38, h * 0.16, size * 0.38, direction == "up", colour))
            left += size * 1.0
        self.add(Text(value, left, h * 0.3, size, font="display", fill=colour, align="left", role="number",
                      fit=w / 2 - pad - left))

    def figures(self):
        return [{"text": self.value_text, "value": self.num, "label": self.name_text, "source": self.source}]


class HeatTiles(Node):
    """A market heat-map: a grid of tiles in muted greens and reds, a few brighter than the rest, with a
    slow shimmer. Centred on (x, y); a backdrop (z = -10 by default). `mood` is the share of green."""

    kind = "heat_tiles"

    def __init__(self, x, y, w, h, *, cols: int = 14, rows: int = 8, seed: int = 3, mood: float = 0.35,
                 gap: float = 8.0, radius: float = 14.0, **kw):
        kw.setdefault("role", "backdrop")
        kw.setdefault("z", -10)
        super().__init__(x, y, **kw)
        self.w, self.h, self.cols, self.rows, self.seed = w, h, cols, rows, seed
        self.mood, self.gap, self.radius = mood, gap, radius

    def bounds(self, t, ctx):
        return (-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def draw_self(self, c, t, ctx):
        cw, ch = self.w / self.cols, self.h / self.rows
        dark, good, bad = ctx.col("muted"), ctx.col("good"), ctx.col("bad")
        g = self.gap / 2
        for j in range(self.rows):
            for i in range(self.cols):
                r1, r2 = rand(self.seed, i, j), rand(self.seed, j, i, 7)
                strength = 0.18 + 0.5 * r2 + 0.06 * math.sin(t * 0.7 + r1 * 6.28)
                colour = _mix(dark, good if r1 < self.mood else bad, min(1.0, max(0.0, strength)))
                rect = skia.Rect.MakeXYWH(-self.w / 2 + i * cw + g, -self.h / 2 + j * ch + g, cw - 2 * g, ch - 2 * g)
                c.drawRoundRect(rect, self.radius, self.radius, ctx.paint(colour))


# ---------------------------------------------------------------- people and captions


class Medallion(Node):
    """A round portrait frame: a ring in `ring`, with a photo cropped to the circle, or a coloured disc
    with an `initial` when there is no photo. Never a stand-in for a living person's likeness: use a
    Commons or public-domain portrait, or the initial."""

    kind = "medallion"

    def __init__(self, x, y, r: float, *, photo=None, initial: str | None = None, ring="accent",
                 ring_w: float = 12.0, fill="primary", focus=(0.5, 0.4), **kw):
        super().__init__(x, y, **kw)
        if photo is None and not initial:
            raise ValueError("a Medallion needs a photo or an initial")
        self.r, self.ring, self.ring_w, self.fill, self.photo_path = r, ring, ring_w, fill, photo
        self.image = load_image(photo) if photo is not None else None
        if self.image is not None:
            iw, ih = self.image.width(), self.image.height()
            side = min(iw, ih)
            fx = min(max(focus[0] * iw - side / 2, 0), iw - side)
            fy = min(max(focus[1] * ih - side / 2, 0), ih - side)
            self.src = skia.Rect.MakeXYWH(fx, fy, side, side)
        if initial:
            self.add(Text(initial, 0, r * 0.36, r * 1.05, font="display", fill="paper"))

    def label(self):
        return self.id or (self.photo_path.name if self.photo_path else "medallion")

    def bounds(self, t, ctx):
        R = self.r + self.ring_w
        return (-R - SHADOW_MARGIN, -R - SHADOW_MARGIN, R + SHADOW_MARGIN, R + SHADOW_MARGIN + SHADOW_DY)

    def draw_self(self, c, t, ctx):
        c.drawCircle(0, SHADOW_DY, self.r + self.ring_w, ctx.paint((0, 0, 0), 0.34, blur=SHADOW_BLUR))
        c.drawCircle(0, 0, self.r + self.ring_w, ctx.paint(self.ring))
        if self.image is None:
            c.drawCircle(0, 0, self.r, ctx.paint(self.fill))
            return
        c.save()
        clip = skia.Path()
        clip.addCircle(0, 0, self.r)
        c.clipPath(clip, doAntiAlias=True)
        from motion2d.lib.photo import SAMPLING
        c.drawImageRect(self.image, self.src, skia.Rect.MakeLTRB(-self.r, -self.r, self.r, self.r), SAMPLING,
                        skia.Paint(AntiAlias=True))
        c.restore()


class KeyCaption(Node):
    """A paper pill with a line of text and one word (`key`) marked with an accent swash behind it:
    'his tip = a [rocket]'. The caption the explainer puts over footage, centred on (x, y). The text is
    dark on the paper pill on every theme unless `ink` is given."""

    kind = "key_caption"

    def __init__(self, text: str, x, y, *, key: str | None = None, size: float = 64.0, font: str = "display",
                 fill="paper", ink=None, mark="accent", pad: float = 0.6, **kw):
        kw.setdefault("role", "text")
        super().__init__(x, y, **kw)
        if key is not None and key not in text:
            raise ValueError(f"key {key!r} is not in the caption {text!r}")
        self.text, self.key, self.size, self.font = text, key, size, font
        self.fill, self.ink, self.mark, self.pad = fill, ink, mark, pad

    def _geometry(self, ctx):
        f = ctx.fonts.font(self.font, self.size)
        w = f.measureText(self.text)
        m = f.getMetrics()
        return f, w, m.fAscent, m.fDescent

    def bounds(self, t, ctx):
        _, w, asc, desc = self._geometry(ctx)
        p = self.pad * self.size
        h = self.size * 1.5
        m = SHADOW_MARGIN
        return (-w / 2 - p - m, -h / 2 - m, w / 2 + p + m, h / 2 + self.size * 0.14 + SHADOW_DY + m)

    def draw_self(self, c, t, ctx):
        ctx.fonts.check(self.font, self.text)
        if ctx.strings is not None:
            ctx.strings.append((self.font, self.text))
        f, w, asc, desc = self._geometry(ctx)
        p, h = self.pad * self.size, self.size * 1.5
        l, top, r, b = -w / 2 - p, -h / 2, w / 2 + p, h / 2 + self.size * 0.14
        paper = ctx.col(self.fill)
        rad = self.size * 0.5
        _shadow_rect(c, ctx, skia.Rect.MakeLTRB(l, top, r, b - self.size * 0.14), rad)
        c.drawRoundRect(skia.Rect.MakeLTRB(l, top + self.size * 0.14, r, b), rad, rad, ctx.paint(shade(paper)))
        c.drawRoundRect(skia.Rect.MakeLTRB(l, top, r, b - self.size * 0.14), rad, rad, ctx.paint(paper))
        base = -(asc + desc) / 2
        x0 = -w / 2
        if self.key:
            i = self.text.index(self.key)
            kx = x0 + f.measureText(self.text[:i])
            kw_ = f.measureText(self.key)
            c.drawRoundRect(skia.Rect.MakeXYWH(kx - 6, base - self.size * 0.2, kw_ + 12, self.size * 0.32), 6, 6,
                            ctx.paint(self.mark, 0.9))
        c.drawString(self.text, x0, base, f, ctx.paint(self.ink if self.ink is not None else _on_paper(ctx)))

    def strings(self, t, ctx):
        return [(self.font, self.text)]


# ---------------------------------------------------------------- chapters, lists, the scale


class ChapterCard(Group):
    """A chapter title: a small tracked kicker, an accent bar, then the title in big type one line at a
    time, each line in its own colour role. `lines` = [("The Big", "ink"), ("Bull", "accent")]. Left
    aligned with the kicker's left edge at x unless align='center'."""

    kind = "chapter_card"

    def __init__(self, x, y, kicker: str, lines, *, at: float, size: float = 190.0, step: float = 0.25,
                 align: str = "left", **kw):
        super().__init__(x, y, **kw)
        if not lines:
            raise ValueError("a ChapterCard needs at least one title line")
        self.add(Text(kicker, 0, 0, size * 0.17, font="mono", fill="accent", align=align, track=size * 0.03)
                 .enter("fade", at, cue=False))
        bar_x = 0 if align == "center" else size * 0.5
        self.add(Box(bar_x, size * 0.17, size * 1.0, 8, fill="accent", radius=4).enter("rise", at + 0.1, cue=False))
        for i, (line, colour) in enumerate(lines):
            self.add(Text(line, 0, size * (0.28 + 0.95 * (i + 1)), size, font="display", fill=colour, align=align)
                     .enter("rise", at + 0.2 + step * i, cue=i == 0))


class RankList(Group):
    """A ranked panel: a title, then one row per entry (rank, name, a small tag), rows rising in one
    after another from `at`. rows = [(name, tag), ...] in rank order. `mystery`: a last, greyed row
    with a question mark that never resolves ('beyond math')."""

    kind = "rank_list"

    def __init__(self, x, y, title: str, rows, *, at: float, subtitle: str | None = None, w: float = 1180.0,
                 row_h: float = 132.0, step: float = 0.42, mystery: str | None = None, **kw):
        super().__init__(x, y, **kw)
        self.add(Text(title, -w / 2, 0, row_h * 0.52, font="display", fill="ink", align="left")
                 .enter("fade", at - 0.2, cue=False))
        top = row_h * 0.35
        if subtitle:
            self.add(Text(subtitle, -w / 2, top, row_h * 0.22, font="mono", fill="accent", align="left")
                     .enter("fade", at - 0.1, cue=False))
            top += row_h * 0.45
        entries = [(n, tg, False) for n, tg in rows]
        if mystery:
            entries.append((mystery, "", True))
        for i, (name, tag, ghost) in enumerate(entries):
            cy = top + row_h * (i + 0.6)
            row = Group(0, cy, opacity=0.55 if ghost else 1.0)
            row.add(_Card(0, 0, w, row_h * 0.86, row_h * 0.2, row_h * 0.05, fill="muted", stroke="secondary", z=-1))
            if not ghost:
                row.add(Text(f"#{i + 1}", w / 2 - row_h * 0.55, row_h * 0.17, row_h * 0.5, font="display",
                             fill="accent", align="center"))
            row.add(Medallion(-w / 2 + row_h * 0.58, 0, row_h * 0.3, initial="?" if ghost else name[:1],
                              ring="accent", ring_w=6.0, fill="primary" if not ghost else "neutral"))
            row.add(Text(name, -w / 2 + row_h * 1.08, row_h * (0.1 if tag else 0.12) - (row_h * 0.12 if tag else 0),
                         row_h * 0.36, font="display", fill="ink", align="left", fit=w - row_h * 2.5))
            if tag:
                row.add(Text(tag, -w / 2 + row_h * 1.08, row_h * 0.27, row_h * 0.19, font="mono", fill="neutral",
                             align="left", fit=w - row_h * 2.5))
            row.enter("rise", at + step * i, cue=i == 0)
            self.add(row)


class BalanceScale(Group):
    """A beam balance. The beam tips from level at `at` to `tilt` degrees over `dur` (positive: the
    right pan goes down). self.left_pan and self.right_pan are Groups that follow the pans: add
    things to them at y = 0 and they sit on the pan, tipping with it."""

    kind = "balance_scale"

    def __init__(self, x, y, *, w: float = 1100.0, tilt: float = 12.0, at: float, dur: float = 1.6,
                 ease: str = "in_out", **kw):
        super().__init__(x, y, **kw)
        self.w, self.tilt, self.at, self.dur, self.curve = float(w), float(tilt), float(at), float(dur), E.get(ease)
        self.drop = w * 0.34
        self.post = w * 0.36
        self.left_pan = self.add(Group(lambda t: self._end(t)[0][0], lambda t: self._end(t)[0][1] + self.drop))
        self.right_pan = self.add(Group(lambda t: self._end(t)[1][0], lambda t: self._end(t)[1][1] + self.drop))

    def angle(self, t: float) -> float:
        return self.tilt * self.curve(E.ramp(t, self.at, self.dur))

    def _end(self, t: float):
        a = math.radians(self.angle(t))
        dx, dy = self.w / 2 * math.cos(a), self.w / 2 * math.sin(a)
        return (-dx, -dy), (dx, dy)

    def bounds(self, t, ctx):
        reach = self.w / 2 + self.w * 0.16
        sink = self.w / 2 * abs(math.sin(math.radians(self.tilt))) + self.drop + self.w * 0.12
        return (-reach, -self.w * 0.06 - self.w / 2 * abs(math.sin(math.radians(self.tilt))), reach,
                max(self.post + self.w * 0.05, sink))

    def draw_self(self, c, t, ctx):
        ink, gold = ctx.col("ink"), ctx.col("accent")
        w = self.w
        stroke = max(6.0, w * 0.008)
        # post and base
        post = skia.Path()
        post.moveTo(-w * 0.03, self.post)
        post.lineTo(w * 0.03, self.post)
        post.lineTo(w * 0.012, 0)
        post.lineTo(-w * 0.012, 0)
        post.close()
        c.drawPath(post, ctx.paint(shade(gold, 0.15)))
        c.drawRoundRect(skia.Rect.MakeLTRB(-w * 0.12, self.post, w * 0.12, self.post + w * 0.04), 10, 10,
                        ctx.paint(shade(gold, 0.35)))
        (lx, ly), (rx, ry) = self._end(t)
        for (ex, ey) in ((lx, ly), (rx, ry)):             # chains to the pans
            pan_y = ey + self.drop
            for k in (-1, 1):
                c.drawLine(ex, ey, ex + k * w * 0.13, pan_y, ctx.paint(ink, 0.7, stroke=stroke * 0.35))
            bowl = skia.Path()
            bowl.moveTo(ex - w * 0.15, pan_y)
            bowl.quadTo(ex, pan_y + w * 0.1, ex + w * 0.15, pan_y)
            bowl.close()
            c.drawPath(bowl, ctx.paint(gold))
        c.drawLine(lx, ly, rx, ry, ctx.paint(shade(gold, 0.1), stroke=stroke * 1.4, cap=skia.Paint.kRound_Cap))
        c.drawCircle(0, 0, w * 0.022, ctx.paint(shade(gold, 0.3)))


__all__ = ["MoneyStack", "DeltaCard", "HeatTiles", "Medallion", "KeyCaption", "ChapterCard", "RankList",
           "BalanceScale"]
