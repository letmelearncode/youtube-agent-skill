"""The node tree: everything on screen is a Node, drawn as a pure function of t.

A Node has a transform (x, y, scale, sx, sy, rot), opacity and z, each a constant, a Track or a
callable f(t); a life span [t_in, t_out); entrance and exit animations timed by a word; children;
local bounds; and draw_self(c, t, ctx), which subclasses override. The canvas is already in the
node's local frame when draw_self runs.

bounds(t, ctx) is the node's own drawing rectangle (l, t, r, b) in local units, or None when it
draws nothing itself. Every node that draws must report bounds that contain all its pixels: they
are what culls off-screen items (render speed) and what items_at reports (filmcheck frames). A
test renders each kind alone and checks its pixels against its bounds.
"""
from __future__ import annotations

import math

import skia

from motion2d.core import ease as E
from motion2d.core.track import value_at

# ---------------------------------------------------------------- colours and paints


def rgba(c) -> tuple[int, int, int, int]:
    """(r, g, b), (r, g, b, a) with 0-255 channels, or '#rrggbb' / '#rrggbbaa'."""
    if isinstance(c, str):
        h = c.lstrip("#")
        if len(h) not in (6, 8):
            raise ValueError(f"colour {c!r} is not #rrggbb or #rrggbbaa")
        v = [int(h[i:i + 2], 16) for i in range(0, len(h), 2)]
        return (v[0], v[1], v[2], v[3] if len(v) == 4 else 255)
    if len(c) == 3:
        return (int(c[0]), int(c[1]), int(c[2]), 255)
    return (int(c[0]), int(c[1]), int(c[2]), int(c[3]))


def resolve(c, ctx=None):
    """A colour, resolving a theme role name ("primary", "accent_dark", ...) through ctx.theme."""
    if isinstance(c, str) and not c.startswith("#"):
        theme = getattr(ctx, "theme", None)
        if theme is None:
            raise ValueError(f"colour role {c!r} needs a film theme")
        return theme[c]
    return c


def color4f(c, a: float = 1.0) -> skia.Color4f:
    r, g, b, al = rgba(c)
    return skia.Color4f(r / 255, g / 255, b / 255, al / 255 * a)


def paint(c, a: float = 1.0, stroke: float | None = None, cap=skia.Paint.kRound_Cap,
          join=skia.Paint.kRound_Join, blur: float | None = None) -> skia.Paint:
    p = skia.Paint(AntiAlias=True, Color4f=color4f(c, a))
    if stroke is not None:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(cap)
        p.setStrokeJoin(join)
    if blur:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


# ---------------------------------------------------------------- deterministic noise

_MASK = (1 << 64) - 1


def rand(*keys) -> float:
    """A repeatable pseudo-random number in [0, 1) from integer or string keys (splitmix64).

    Use it for every bit of randomness, keyed by the item id and the frame number, so that any
    frame renders the same in any worker and any order."""
    x = 0x9E3779B97F4A7C15
    for k in keys:
        if isinstance(k, str):
            k = sum((ord(ch) * 131 ** i) & _MASK for i, ch in enumerate(k))
        x = (x ^ (int(k) & _MASK)) & _MASK
        x = (x + 0x9E3779B97F4A7C15) & _MASK
        z = x
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK
        x = z ^ (z >> 31)
    return (x >> 11) / float(1 << 53)


# ---------------------------------------------------------------- rectangles


def union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def map_rect(m: skia.Matrix, r) -> tuple:
    out = m.mapRect(skia.Rect.MakeLTRB(*r))
    return (out.left(), out.top(), out.right(), out.bottom())


# ---------------------------------------------------------------- entrances and exits

ANIMS = {
    # name: (cue sound or None, default duration)
    "pop": ("pop", 0.45), "fade": (None, 0.35), "rise": ("pop", 0.5), "slide": ("slide", 0.5),
    "grow_x": (None, 0.7), "grow_y": (None, 0.7), "stamp": ("stamp", 0.3), "none": (None, 0.0),
}
SLIDE = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


class Anim:
    __slots__ = ("kind", "t", "dur", "dist", "dir", "cue", "gain")

    def __init__(self, kind: str, t: float, dur: float | None = None, dist: float = 80.0,
                 dir: str = "left", cue: str | None | bool = True, gain: float = 0.5):
        if kind not in ANIMS:
            raise ValueError(f"unknown animation {kind!r}; one of {', '.join(ANIMS)}")
        if kind == "slide" and dir not in SLIDE:
            raise ValueError(f"slide dir is one of {', '.join(SLIDE)}")
        self.kind, self.t = kind, float(t)
        self.dur = ANIMS[kind][1] if dur is None else float(dur)
        self.dist, self.dir, self.gain = dist, dir, gain
        self.cue = ANIMS[kind][0] if cue is True else (cue or None)

    def apply(self, p: float, st: dict) -> None:
        """Modify the transform state for progress p in [0, 1] (1 = fully in)."""
        k = self.kind
        if k == "pop":
            s = E.out_back(p)
            st["sx"] *= s
            st["sy"] *= s
        elif k == "fade":
            st["opacity"] *= E.in_out(p)
        elif k == "rise":
            st["y"] += (1 - E.out_cubic(p)) * self.dist
            st["opacity"] *= E.out_cubic(min(1.0, p * 1.6))
        elif k == "slide":
            dx, dy = SLIDE[self.dir]
            q = 1 - E.out_cubic(p)
            st["x"] += dx * q * self.dist
            st["y"] += dy * q * self.dist
            st["opacity"] *= E.out_cubic(min(1.0, p * 1.4))
        elif k == "grow_x":
            st["sx"] *= E.out_cubic(p)
        elif k == "grow_y":
            st["sy"] *= E.out_cubic(p)
        elif k == "stamp":
            s = 1 + 0.6 * (1 - E.out_cubic(p))
            st["sx"] *= s
            st["sy"] *= s
            st["opacity"] *= E.out_cubic(min(1.0, p * 2))


# ---------------------------------------------------------------- the node


class Ctx:
    """What a node needs while drawing or measuring: fonts, layout, frame size, fps."""

    def __init__(self, fonts, width: int, height: int, layout: str, fps: float, strings=None, theme=None):
        self.fonts, self.width, self.height, self.layout, self.fps = fonts, width, height, layout, fps
        self.strings = strings          # a list to collect (role, text) into, or None
        self.theme = theme

    def col(self, c):
        return resolve(c, self)

    def paint(self, c, a: float = 1.0, **kw) -> skia.Paint:
        return paint(resolve(c, self), a, **kw)


class Node:
    kind = "node"

    def __init__(self, x=0.0, y=0.0, *, id: str | None = None, scale=1.0, sx=1.0, sy=1.0, rot=0.0,
                 opacity=1.0, z: float = 0.0, t_in: float = float("-inf"), t_out: float = float("inf"),
                 role: str = "item", hero: bool = False, children=None):
        self.id = id
        self.x, self.y, self.scale, self.sx, self.sy, self.rot, self.opacity = x, y, scale, sx, sy, rot, opacity
        self.z = z
        self.t_in, self.t_out = float(t_in), float(t_out)
        self.role = role              # item | backdrop | text | number | hud
        self.hero = hero
        self.children: list[Node] = []
        self.parent: Node | None = None
        self.enters: list[Anim] = []
        self.exits: list[Anim] = []
        for c in children or ():
            self.add(c)

    # -- building
    def add(self, child: "Node") -> "Node":
        if child.parent is not None:
            raise ValueError(f"{child!r} already has a parent")
        child.parent = self
        self.children.append(child)
        return child

    def enter(self, kind: str, t: float, dur: float | None = None, **kw) -> "Node":
        """Appear at t with an entrance animation; the node is invisible before t."""
        a = Anim(kind, t, dur, **kw)
        self.enters.append(a)
        self.t_in = a.t if self.t_in == float("-inf") else max(self.t_in, a.t)
        return self

    def exit(self, kind: str, t: float, dur: float | None = None, **kw) -> "Node":
        """Leave from t with an exit animation; invisible after t + dur."""
        a = Anim(kind, t, dur, cue=kw.pop("cue", None), **kw)
        self.exits.append(a)
        self.t_out = min(self.t_out, a.t + a.dur)
        return self

    def during(self, t0: float, t1: float) -> "Node":
        self.t_in, self.t_out = float(t0), float(t1)
        return self

    # -- time
    def alive(self, t: float) -> bool:
        return self.t_in <= t < self.t_out

    def state(self, t: float) -> dict:
        sc = value_at(self.scale, t)
        st = {"x": value_at(self.x, t), "y": value_at(self.y, t), "sx": sc * value_at(self.sx, t),
              "sy": sc * value_at(self.sy, t), "rot": value_at(self.rot, t),
              "opacity": value_at(self.opacity, t)}
        for a in self.enters:
            if t < a.t + a.dur:
                a.apply(E.ramp(t, a.t, a.dur), st)
        for a in self.exits:
            if t >= a.t:
                a.apply(1 - E.ramp(t, a.t, a.dur), st)
        return st

    def matrix(self, t: float, st: dict | None = None) -> skia.Matrix:
        st = st or self.state(t)
        m = skia.Matrix.Translate(st["x"], st["y"])
        if st["rot"]:
            m.preRotate(st["rot"])
        if st["sx"] != 1 or st["sy"] != 1:
            m.preScale(st["sx"], st["sy"])
        return m

    # -- drawing (override bounds and draw_self)
    def bounds(self, t: float, ctx: Ctx):
        return None

    def draw_self(self, c: skia.Canvas, t: float, ctx: Ctx) -> None:
        pass

    def subtree_bounds(self, t: float, ctx: Ctx):
        """Local rectangle of this node and its live children, or None."""
        r = self.bounds(t, ctx)
        for ch in self.children:
            if ch.alive(t):
                cb = ch.subtree_bounds(t, ctx)
                if cb is not None:
                    r = union(r, map_rect(ch.matrix(t), cb))
        return r

    def render(self, c: skia.Canvas, t: float, ctx: Ctx, clip=None) -> None:
        """Draw this node and its children; clip is the device rectangle to cull against."""
        if not self.alive(t):
            return
        st = self.state(t)
        op = st["opacity"]
        if op <= 0.0 or st["sx"] == 0 or st["sy"] == 0:
            return
        c.save()
        c.concat(self.matrix(t, st))
        sb = self.subtree_bounds(t, ctx) if (clip is not None or op < 0.999) else None
        if clip is not None:
            if sb is not None:
                dev = map_rect(c.getTotalMatrix(), sb)
                if dev[2] < clip[0] or dev[0] > clip[2] or dev[3] < clip[1] or dev[1] > clip[3]:
                    c.restore()
                    return
        layered = op < 0.999
        if layered:
            alpha = max(0, min(255, round(255 * op)))
            c.saveLayerAlpha(skia.Rect.MakeLTRB(*sb) if sb is not None else None, alpha)
        self.draw_self(c, t, ctx)
        for ch in sorted(self.children, key=lambda n: n.z):
            ch.render(c, t, ctx, clip)
        if layered:
            c.restore()
        c.restore()

    # -- walking (items_at, texts, cues)
    def walk(self, t: float, m: skia.Matrix, opacity: float = 1.0):
        """Yield (node, matrix to the root's space, effective opacity) for every live node."""
        if not self.alive(t):
            return
        st = self.state(t)
        op = opacity * st["opacity"]
        if op <= 0.0 or st["sx"] == 0 or st["sy"] == 0:
            return
        mm = skia.Matrix.Concat(m, self.matrix(t, st))
        yield self, mm, op
        for ch in sorted(self.children, key=lambda n: n.z):
            yield from ch.walk(t, mm, op)

    def all_nodes(self):
        yield self
        for ch in self.children:
            yield from ch.all_nodes()

    def strings(self, t: float, ctx: Ctx) -> list[tuple[str, str]]:
        """(role, text) this node draws at t; text nodes override."""
        return []

    def figures(self) -> list[dict]:
        """Sourced on-screen numbers this node shows: [{"text", "value", "label", "source"}]. Charts
        and stats override; pipeline.sources checks each one has a source (spec §4.6)."""
        return []

    def own_cues(self) -> list[dict]:
        out = []
        for a in self.enters + self.exits:
            if a.cue:
                out.append({"type": a.cue, "t": round(a.t, 3), "gain": a.gain})
        return out

    def label(self) -> str:
        return self.id or ""

    def __repr__(self):
        return f"{type(self).__name__}({self.id or ''})"


class Group(Node):
    kind = "group"


class Draw(Node):
    """A node drawn by a function: Draw(fn, bounds, ...) with fn(c, t, ctx, node) in local units and
    bounds a rectangle (l, t, r, b) or a function f(t) returning one. The bridge for one-off art
    before it becomes a library item."""

    kind = "draw"

    def __init__(self, fn, bounds, x=0.0, y=0.0, **kw):
        super().__init__(x, y, **kw)
        self.fn = fn
        self._bounds = bounds

    def bounds(self, t, ctx):
        return self._bounds(t) if callable(self._bounds) else self._bounds

    def draw_self(self, c, t, ctx):
        self.fn(c, t, ctx, self)

    def __repr__(self):
        return f"Draw({self.id or getattr(self.fn, '__name__', '?')})"


class Rect(Node):
    """A filled rectangle centred on (x, y), optionally rounded."""

    kind = "rect"

    def __init__(self, x, y, w, h, fill, radius=0.0, **kw):
        super().__init__(x, y, **kw)
        self.w, self.h, self.fill, self.radius = w, h, fill, radius

    def bounds(self, t, ctx):
        w, h = value_at(self.w, t), value_at(self.h, t)
        return (-w / 2, -h / 2, w / 2, h / 2)

    def draw_self(self, c, t, ctx):
        l, tt, r, b = self.bounds(t, ctx)
        rad = min(value_at(self.radius, t), (r - l) / 2, (b - tt) / 2)
        c.drawRoundRect(skia.Rect.MakeLTRB(l, tt, r, b), rad, rad, ctx.paint(value_at(self.fill, t)))


class Circle(Node):
    kind = "circle"

    def __init__(self, x, y, r, fill, **kw):
        super().__init__(x, y, **kw)
        self.r, self.fill = r, fill

    def bounds(self, t, ctx):
        r = value_at(self.r, t)
        return (-r, -r, r, r)

    def draw_self(self, c, t, ctx):
        c.drawCircle(0, 0, value_at(self.r, t), ctx.paint(value_at(self.fill, t)))


class Text(Node):
    """Text in a role's font. text may be a string or f(t) -> string (counters, formatted numbers);
    reveal (0..1, constant, Track or f(t)) types it on by characters. align: left | center | right,
    with (x, y) on the baseline."""

    kind = "text"

    def __init__(self, text, x, y, size, *, font: str = "display", fill="ink", align="center",
                 reveal=1.0, track: float = 0.0, fit: float | None = None, fit_ref: str | None = None, **kw):
        kw.setdefault("role", "text")
        super().__init__(x, y, **kw)
        if align not in ("left", "center", "right"):
            raise ValueError(f"align is left, center or right, got {align!r}")
        if not isinstance(size, (int, float)):
            raise ValueError("Text size is a number; animate the node's scale instead")
        self.text, self.size, self.font, self.fill, self.align = text, float(size), font, fill, align
        self.reveal, self.track = reveal, track
        # fit: the widest the text may be; it shrinks to fit. fit_ref: the string to measure instead
        # (a counter's final value), so a counting number keeps one size the whole count.
        self.fit, self.fit_ref = fit, fit_ref

    def _size(self, s: str, ctx: Ctx) -> float:
        if not self.fit:
            return self.size
        ref = self.fit_ref if self.fit_ref is not None else s
        w = ctx.fonts.font(self.font, self.size).measureText(ref) + self.track * max(0, len(ref) - 1)
        return self.size if w <= self.fit else self.size * self.fit / w

    def string(self, t: float) -> str:
        return str(value_at(self.text, t))

    def _shown(self, t: float) -> str:
        s = self.string(t)
        k = E.clamp(value_at(self.reveal, t))
        return s if k >= 1 else s[: int(len(s) * k)]

    def _metrics(self, s: str, ctx: Ctx):
        f = ctx.fonts.font(self.font, self._size(s, ctx))
        w = f.measureText(s) + self.track * max(0, len(s) - 1)
        m = f.getMetrics()
        return f, w, m.fAscent, m.fDescent

    def _x0(self, w: float) -> float:
        return {"left": 0.0, "center": -w / 2, "right": -w}[self.align]

    def bounds(self, t, ctx):
        s = self.string(t)               # bounds of the full string, so a typing line does not jump
        if not s:
            return None
        f, w, asc, desc = self._metrics(s, ctx)
        x0 = self._x0(w)
        pad = f.getSize() * 0.08     # glyph overhang (italics, round letters)
        return (x0 - pad, asc - pad, x0 + w + pad, desc + pad)

    def draw_self(self, c, t, ctx):
        full = self.string(t)
        ctx.fonts.check(self.font, full)
        if ctx.strings is not None:
            ctx.strings.append((self.font, full))
        s = self._shown(t)
        if not s:
            return
        f, w_full, _, _ = self._metrics(full, ctx)
        x = self._x0(w_full)
        p = ctx.paint(value_at(self.fill, t))
        if not self.track:
            c.drawString(s, x, 0, f, p)
            return
        for ch in s:
            c.drawString(ch, x, 0, f, p)
            x += f.measureText(ch) + self.track

    def strings(self, t, ctx):
        return [(self.font, self.string(t))]

    def label(self):
        return self.id or (self.text if isinstance(self.text, str) else "")


def ground_shadow(c: skia.Canvas, x: float, y: float, w: float, h: float, ink=(38, 41, 54), a: float = 0.12):
    """The style's one soft shadow under a standing thing (spec §2 rule 2)."""
    c.drawOval(skia.Rect.MakeXYWH(x - w / 2, y - h / 2, w, h), paint(ink, a))


def deg(rad: float) -> float:
    return rad * 180.0 / math.pi
