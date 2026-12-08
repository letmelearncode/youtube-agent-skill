"""Flat icons drawn in code (spec §4.3): each in a 200 x 200 box centred on 0, from theme roles, with
the style's one darker tone for depth. No text inside icons (the glyph check stays on real text).

    Icon("factory", 600, 400, size=160).enter("pop", doc.W(3, "plant"))

ICONS lists the names. An icon's colours are roles: `main` (default primary), `alt` (secondary),
`hi` (accent); pass Icon(..., main="good") to recolour one.
"""
from __future__ import annotations

import math

import skia

from motion2d.core.node import Node

R = skia.Rect.MakeLTRB


def _rr(c, l, t, r, b, rad, p):
    c.drawRoundRect(R(l, t, r, b), rad, rad, p)


def _poly(c, pts, p, close=True):
    path = skia.Path()
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    if close:
        path.close()
    c.drawPath(path, p)


def coin(c, P):
    c.drawCircle(0, 8, 80, P("hi_dark"))
    c.drawCircle(0, 0, 80, P("hi"))
    c.drawCircle(0, 0, 56, P("hi_dark", stroke=10))
    _rr(c, -10, -32, 10, 32, 6, P("hi_dark"))


def coins(c, P):
    for i, y in enumerate((60, 30, 0, -30)):
        c.drawOval(R(-80, y - 22 + 10, 80, y + 22 + 10), P("hi_dark"))
        c.drawOval(R(-80, y - 22, 80, y + 22), P("hi"))
    c.drawOval(R(-56, -30 - 13, 56, -30 + 13), P("hi_dark", stroke=6))


def banknote(c, P):
    _rr(c, -92, -48, 92, 62, 12, P("good_dark"))
    _rr(c, -92, -58, 92, 52, 12, P("good"))
    c.drawCircle(0, -3, 30, P("good_light"))
    for sx in (-1, 1):
        c.drawCircle(sx * 64, -3, 9, P("good_light"))


def bag(c, P):
    c.drawArc(R(-38, -92, 38, -16), 180, 180, False, P("ink", stroke=12))
    _poly(c, [(-74, -50), (74, -50), (86, 92), (-86, 92)], P("main"))
    _poly(c, [(40, -50), (74, -50), (86, 92), (52, 92)], P("main_dark"))


def cart(c, P):
    _poly(c, [(-92, -70), (-66, -70), (-40, 40), (66, 40)], P("ink", stroke=12), close=False)
    _poly(c, [(-58, -44), (86, -44), (70, 20), (-44, 20)], P("main"))
    c.drawCircle(-30, 72, 16, P("ink"))
    c.drawCircle(52, 72, 16, P("ink"))


def store(c, P):
    _rr(c, -80, -10, 80, 92, 6, P("paper"))
    _rr(c, -28, 26, 28, 92, 4, P("main"))
    for i in range(5):
        x0 = -90 + i * 36
        c.drawArc(R(x0, -46, x0 + 36, -10), 0, 180, True, P("alt" if i % 2 else "paper_dark"))
        _rr(c, x0, -84, x0 + 36, -28, 0, P("alt" if i % 2 else "paper_dark"))


def factory(c, P):
    _rr(c, 40, -92, 70, 0, 4, P("alt_dark"))
    _poly(c, [(-90, 92), (-90, -20), (-40, 10), (-40, -20), (10, 10), (10, -20), (90, 10), (90, 92)], P("main"))
    for x in (-62, -12, 38):
        _rr(c, x, 36, x + 28, 64, 4, P("hi"))


def truck(c, P):
    _rr(c, -92, -60, 30, 40, 8, P("main"))
    _poly(c, [(30, -30), (66, -30), (92, 4), (92, 40), (30, 40)], P("alt"))
    _poly(c, [(42, -20), (62, -20), (80, 4), (42, 4)], P("sky"))
    for x in (-54, 56):
        c.drawCircle(x, 50, 22, P("ink"))
        c.drawCircle(x, 50, 9, P("neutral"))


def ship(c, P):
    _rr(c, -30, -80, 10, -30, 4, P("alt"))
    _rr(c, -60, -40, 50, 0, 6, P("paper_dark"))
    _poly(c, [(-92, 0), (92, 0), (64, 56), (-70, 56)], P("main"))
    path = skia.Path()
    path.moveTo(-96, 82)
    for i in range(6):
        path.quadTo(-80 + i * 32, 66, -64 + i * 32, 82)
    c.drawPath(path, P("sky_dark", stroke=8))


def plane(c, P):
    c.save()
    c.rotate(-30)
    _rr(c, -90, -14, 90, 14, 14, P("paper_dark"))
    _poly(c, [(-10, -10), (20, -10), (-20, -86), (-40, -86)], P("main"))
    _poly(c, [(-10, 10), (20, 10), (-20, 86), (-40, 86)], P("main"))
    _poly(c, [(-70, -8), (-56, -8), (-74, -40), (-86, -40)], P("main_dark"))
    c.restore()


def phone(c, P):
    _rr(c, -52, -94, 52, 94, 18, P("ink"))
    _rr(c, -42, -74, 42, 70, 6, P("sky"))
    c.drawCircle(0, 82, 6, P("neutral"))


def laptop(c, P):
    _rr(c, -70, -70, 70, 30, 10, P("ink"))
    _rr(c, -58, -58, 58, 20, 4, P("sky"))
    _poly(c, [(-92, 40), (92, 40), (80, 64), (-80, 64)], P("neutral"))


def chart_up(c, P):
    for i, h in enumerate((50, 90, 130)):
        x = -80 + i * 58
        _rr(c, x, 80 - h, x + 42, 80, 6, P("main" if i < 2 else "good"))
    _poly(c, [(-86, -6), (-30, -40), (10, -20), (80, -82)], P("hi", stroke=12), close=False)
    _poly(c, [(86, -88), (52, -84), (82, -56)], P("hi"))


def chart_down(c, P):
    for i, h in enumerate((130, 90, 50)):
        x = -80 + i * 58
        _rr(c, x, 80 - h, x + 42, 80, 6, P("main" if i < 2 else "bad"))
    _poly(c, [(-86, -84), (-30, -50), (10, -60), (78, 6)], P("bad", stroke=12), close=False)
    _poly(c, [(86, 14), (52, 10), (82, -18)], P("bad"))


def pie(c, P):
    c.drawCircle(0, 0, 84, P("main"))
    c.drawArc(R(-84, -84, 84, 84), -90, 110, True, P("hi"))
    c.drawArc(R(-84, -84, 84, 84), 20, 70, True, P("alt"))


def gear(c, P):
    p = skia.Path()
    n = 8
    for i in range(n * 2):
        a = math.pi * i / n
        r = 88 if i % 2 == 0 else 70
        for da in (-0.14, 0.14):
            x, y = math.cos(a + da) * r, math.sin(a + da) * r
            (p.moveTo if (i == 0 and da < 0) else p.lineTo)(x, y)
    p.close()
    c.drawPath(p, P("neutral"))
    c.drawCircle(0, 0, 30, P("paper"))


def bulb(c, P):
    c.drawCircle(0, -24, 62, P("hi"))
    _poly(c, [(-34, 20), (34, 20), (24, 50), (-24, 50)], P("hi"))
    _rr(c, -26, 54, 26, 70, 5, P("neutral"))
    _rr(c, -20, 74, 20, 90, 6, P("neutral_dark"))
    c.drawArc(R(-36, -60, 10, -14), 180, 90, False, P("paper", stroke=9))


def globe(c, P):
    c.drawCircle(0, 0, 86, P("sky"))
    for blob in ([(-60, -40), (-10, -60), (0, -20), (-30, 10), (-60, 0)], [(10, 10), (60, 0), (50, 50), (20, 70)]):
        _poly(c, blob, P("good"))
    c.drawCircle(0, 0, 86, P("main", stroke=8))


def pin(c, P):
    p = skia.Path()
    p.moveTo(0, 94)
    p.cubicTo(-30, 40, -70, 10, -70, -24)
    p.cubicTo(-70, -64, -38, -94, 0, -94)
    p.cubicTo(38, -94, 70, -64, 70, -24)
    p.cubicTo(70, 10, 30, 40, 0, 94)
    c.drawPath(p, P("bad"))
    c.drawCircle(0, -26, 26, P("paper"))


def house(c, P):
    _poly(c, [(-92, -4), (0, -88), (92, -4)], P("alt"))
    _rr(c, -70, -10, 70, 90, 4, P("paper"))
    _rr(c, -20, 30, 20, 90, 4, P("main"))
    _rr(c, 34, 6, 58, 30, 3, P("sky"))


def office(c, P):
    _rr(c, -70, -92, 30, 92, 6, P("main"))
    _rr(c, 30, -40, 86, 92, 6, P("main_dark"))
    for r in range(5):
        for k in range(3):
            _rr(c, -56 + k * 28, -76 + r * 30, -40 + k * 28, -60 + r * 30, 3, P("sky"))


def bank(c, P):
    _poly(c, [(-94, -40), (0, -92), (94, -40)], P("main"))
    _rr(c, -90, 70, 90, 92, 3, P("main"))
    for k in range(4):
        x = -70 + k * 46
        _rr(c, x, -30, x + 28, 66, 3, P("paper_dark"))


def person(c, P):
    c.drawCircle(0, -50, 38, P("skin"))
    c.drawArc(R(-78, 0, 78, 156), 180, 180, True, P("main"))


def people(c, P):
    for x, col, s in ((-46, "alt", 0.8), (46, "hi", 0.8), (0, "main", 1.0)):
        c.save()
        c.translate(x, 10 * (1 - s) + 6)
        c.scale(s, s)
        c.drawCircle(0, -50, 34, P("skin"))
        c.drawArc(R(-64, -6, 64, 122), 180, 180, True, P(col))
        c.restore()


def clock(c, P):
    c.drawCircle(0, 0, 86, P("paper"))
    c.drawCircle(0, 0, 86, P("main", stroke=12))
    c.drawLine(0, 0, 0, -52, P("ink", stroke=10))
    c.drawLine(0, 0, 38, 20, P("ink", stroke=10))
    c.drawCircle(0, 0, 8, P("hi"))


def calendar(c, P):
    _rr(c, -84, -66, 84, 88, 12, P("paper"))
    _rr(c, -84, -66, 84, -22, 12, P("alt"))
    _rr(c, -84, -34, 84, -22, 0, P("alt"))
    for x in (-44, 44):
        _rr(c, x - 7, -88, x + 7, -50, 6, P("ink"))
    for r in range(3):
        for k in range(4):
            _rr(c, -66 + k * 36, -4 + r * 30, -44 + k * 36, 16 + r * 30, 3, P("hi" if (r, k) == (1, 2) else "muted"))


def lock(c, P):
    c.drawArc(R(-46, -92, 46, 0), 180, 180, False, P("neutral", stroke=18))
    _rr(c, -46, -46, -28, -4, 0, P("neutral"))
    _rr(c, 28, -46, 46, -4, 0, P("neutral"))
    _rr(c, -72, -20, 72, 90, 14, P("hi"))
    c.drawCircle(0, 24, 14, P("ink"))
    _rr(c, -6, 24, 6, 58, 4, P("ink"))


def shield(c, P):
    p = skia.Path()
    p.moveTo(0, -92)
    p.lineTo(78, -62)
    p.cubicTo(78, 10, 50, 60, 0, 92)
    p.cubicTo(-50, 60, -78, 10, -78, -62)
    p.close()
    c.drawPath(p, P("main"))
    _poly(c, [(-32, 0), (-8, 26), (38, -24)], P("paper", stroke=16), close=False)


def warning(c, P):
    p = skia.Path()
    p.moveTo(0, -86)
    p.lineTo(92, 80)
    p.lineTo(-92, 80)
    p.close()
    c.drawPath(p, P("hi", stroke=16))
    c.drawPath(p, P("hi"))
    _rr(c, -9, -30, 9, 30, 8, P("ink"))
    c.drawCircle(0, 56, 10, P("ink"))


def check(c, P):
    c.drawCircle(0, 0, 86, P("good"))
    _poly(c, [(-40, 2), (-10, 34), (44, -28)], P("paper", stroke=20), close=False)


def cross(c, P):
    c.drawCircle(0, 0, 86, P("bad"))
    c.drawLine(-34, -34, 34, 34, P("paper", stroke=20))
    c.drawLine(34, -34, -34, 34, P("paper", stroke=20))


def star(c, P):
    p = skia.Path()
    for i in range(10):
        a = -math.pi / 2 + math.pi * i / 5
        r = 92 if i % 2 == 0 else 40
        (p.moveTo if i == 0 else p.lineTo)(math.cos(a) * r, math.sin(a) * r + 6)
    p.close()
    c.drawPath(p, P("hi"))


def heart(c, P):
    p = skia.Path()
    p.moveTo(0, 84)
    p.cubicTo(-100, 10, -90, -80, -40, -80)
    p.cubicTo(-14, -80, 0, -60, 0, -44)
    p.cubicTo(0, -60, 14, -80, 40, -80)
    p.cubicTo(90, -80, 100, 10, 0, 84)
    c.drawPath(p, P("bad"))


def fire(c, P):
    p = skia.Path()
    p.moveTo(0, 92)
    p.cubicTo(-70, 92, -84, 30, -50, -20)
    p.cubicTo(-40, 10, -20, 10, -20, 10)
    p.cubicTo(-30, -40, 0, -70, 10, -94)
    p.cubicTo(30, -50, 80, -20, 70, 40)
    p.cubicTo(64, 76, 34, 92, 0, 92)
    c.drawPath(p, P("alt"))
    c.drawOval(R(-30, 20, 30, 90), P("hi"))


def leaf(c, P):
    p = skia.Path()
    p.moveTo(-70, 70)
    p.cubicTo(-80, -40, 0, -90, 86, -86)
    p.cubicTo(80, 0, 30, 80, -70, 70)
    c.drawPath(p, P("good"))
    c.drawLine(-84, 86, 40, -40, P("good_dark", stroke=8))


def drop(c, P):
    p = skia.Path()
    p.moveTo(0, -92)
    p.cubicTo(30, -40, 70, 0, 70, 30)
    p.cubicTo(70, 70, 38, 92, 0, 92)
    p.cubicTo(-38, 92, -70, 70, -70, 30)
    p.cubicTo(-70, 0, -30, -40, 0, -92)
    c.drawPath(p, P("sky_dark"))
    c.drawArc(R(-44, 10, 0, 64), 100, 80, False, P("paper", stroke=9))


def package(c, P):
    _poly(c, [(0, -86), (86, -44), (0, -2), (-86, -44)], P("ground_light"))
    _poly(c, [(-86, -44), (0, -2), (0, 92), (-86, 50)], P("ground"))
    _poly(c, [(86, -44), (0, -2), (0, 92), (86, 50)], P("ground_dark"))
    _poly(c, [(-44, -65), (42, -23), (42, 8)], P("paper", stroke=10), close=False)


def document(c, P):
    _poly(c, [(-66, -92), (36, -92), (70, -58), (70, 92), (-66, 92)], P("paper"))
    _poly(c, [(36, -92), (70, -58), (36, -58)], P("paper_dark"))
    for i, w in enumerate((100, 80, 100, 60)):
        _rr(c, -46, -36 + i * 30, -46 + w, -24 + i * 30, 5, P("muted_dark"))


def magnifier(c, P):
    c.drawLine(30, 30, 84, 84, P("ink", stroke=24))
    c.drawCircle(-14, -14, 62, P("sky_light"))
    c.drawCircle(-14, -14, 62, P("main", stroke=16))


def mail(c, P):
    _rr(c, -90, -60, 90, 64, 10, P("paper"))
    _poly(c, [(-90, -52), (0, 14), (90, -52)], P("alt", stroke=12), close=False)


def rocket(c, P):
    c.save()
    c.rotate(40)
    p = skia.Path()
    p.moveTo(0, -94)
    p.cubicTo(36, -60, 34, 20, 26, 50)
    p.lineTo(-26, 50)
    p.cubicTo(-34, 20, -36, -60, 0, -94)
    c.drawPath(p, P("paper"))
    c.drawCircle(0, -26, 16, P("sky"))
    _poly(c, [(-26, 10), (-52, 50), (-26, 50)], P("alt"))
    _poly(c, [(26, 10), (52, 50), (26, 50)], P("alt"))
    _poly(c, [(-16, 54), (16, 54), (0, 90)], P("hi"))
    c.restore()


def crown(c, P):
    _poly(c, [(-86, -40), (-44, 0), (0, -70), (44, 0), (86, -40), (70, 50), (-70, 50)], P("hi"))
    _rr(c, -70, 50, 70, 74, 4, P("hi_dark"))
    for x in (-86, 0, 86):
        c.drawCircle(x, -48 if x else -78, 12, P("hi"))


def target(c, P):
    for r, col in ((88, "bad"), (64, "paper"), (40, "bad"), (16, "paper")):
        c.drawCircle(0, 0, r, P(col))


def trophy(c, P):
    c.drawArc(R(-86, -76, -20, -8), 90, 180, False, P("hi_dark", stroke=12))
    c.drawArc(R(20, -76, 86, -8), -90, 180, False, P("hi_dark", stroke=12))
    p = skia.Path()
    p.moveTo(-56, -86)
    p.lineTo(56, -86)
    p.cubicTo(56, -10, 30, 10, 0, 14)
    p.cubicTo(-30, 10, -56, -10, -56, -86)
    c.drawPath(p, P("hi"))
    _rr(c, -10, 10, 10, 50, 0, P("hi_dark"))
    _rr(c, -48, 50, 48, 86, 8, P("main"))


def scale(c, P):
    _rr(c, -6, -74, 6, 80, 4, P("neutral"))
    _rr(c, -50, 76, 50, 90, 6, P("neutral_dark"))
    c.drawLine(-74, -60, 74, -60, P("neutral", stroke=10))
    for x in (-62, 62):
        c.drawLine(x, -60, x - 22, 0, P("neutral", stroke=4))
        c.drawLine(x, -60, x + 22, 0, P("neutral", stroke=4))
        c.drawArc(R(x - 30, -20, x + 30, 20), 0, 180, True, P("hi"))


def handshake(c, P):
    c.save()
    c.rotate(-12)
    _rr(c, -96, -30, -44, 34, 8, P("main"))            # left sleeve
    _rr(c, 44, -30, 96, 34, 8, P("alt"))               # right sleeve
    _rr(c, -50, -24, 40, 22, 20, P("skin"))            # the clasped hands
    _rr(c, -20, -6, 50, 30, 18, P("skin"))
    for x in (-4, 14, 32):
        c.drawLine(x, -2, x - 6, 22, P("ink", 0.25, stroke=5))
    c.restore()


ICONS = {f.__name__: f for f in (
    coin, coins, banknote, bag, cart, store, factory, truck, ship, plane, phone, laptop, chart_up, chart_down,
    pie, gear, bulb, globe, pin, house, office, bank, person, people, clock, calendar, lock, shield, warning,
    check, cross, star, heart, fire, leaf, drop, package, document, magnifier, mail, rocket, crown, target,
    trophy, scale, handshake)}


class Icon(Node):
    """A library icon at (x, y), `size` world units across (the 200-unit box scaled)."""

    kind = "icon"

    def __init__(self, name, x, y, size=160.0, *, main="primary", alt="secondary", hi="accent", skin=None, **kw):
        if name not in ICONS:
            raise ValueError(f"unknown icon {name!r}; one of {', '.join(sorted(ICONS))}")
        super().__init__(x, y, **kw)
        self.name, self.size = name, size
        self.roles = {"main": main, "alt": alt, "hi": hi, "skin": skin}

    def label(self):
        return self.id or self.name

    def bounds(self, t, ctx):
        h = self.size / 2 * 1.06     # strokes may reach just past the 200-unit box
        return (-h, -h, h, h)

    def _role(self, ctx, role):
        base, _, suf = role.partition("_")
        if base in self.roles:
            mapped = self.roles[base]
            if base == "skin" and mapped is None:
                return ctx.theme.skin[1]
            role = mapped + ("_" + suf if suf else "")
            if base == "skin":
                return mapped
        return ctx.col(role)

    def draw_self(self, c, t, ctx):
        k = self.size / 200.0
        c.save()
        c.scale(k, k)

        def P(role, a=1.0, stroke=None):
            return ctx.paint(self._role(ctx, role), a, stroke=stroke)

        ICONS[self.name](c, P)
        c.restore()
