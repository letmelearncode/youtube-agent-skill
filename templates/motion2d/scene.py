"""motion2d starter scene: the 10-second spike ("the founder who built an empire") on the engine core.

Two worlds joined by an iris transition, a HUD title, a rigged founder, a factory with smoke,
popping coins, a bar chart with counting labels and a number card, every beat timed from
audio/timing.json with doc.L (line start) and doc.W (a spoken word).

The founder, factory, coins and chart are drawn here with plain skia calls: the phase-2 and phase-3
libraries (motion2d.lib, motion2d.chars) replace them with library items. Until the pack's fonts
exist (phase 2), the text roles are bound to a system font that has the rupee sign.

    python -m motion2d.cli probe --project templates/motion2d --times 1,2.6,4.2,5.1,7,9.5
"""
import math

import skia

from motion2d.core import ease as E
from motion2d.core.film import Film
from motion2d.core.node import Draw, Group, Node, Rect, Text, ground_shadow, paint
from motion2d.core.track import Track

BG = (243, 233, 214)
INK = (38, 41, 54)
SKIN = (214, 160, 120)
HAIR = (44, 36, 34)
SUIT = (52, 74, 112)
SUIT_D = (40, 58, 90)
SHIRT = (250, 248, 242)
TIE = (196, 62, 52)
ACC = (232, 160, 52)
GREEN = (74, 150, 110)
SKY = (176, 210, 222)
GROUND = (206, 190, 160)


# ---------------------------------------------------------------- the founder (phase 3 replaces this rig)
POSES = {
    "idle": dict(sh_l=8, el_l=-6, sh_r=-8, el_r=6, head=0),
    "wave": dict(sh_l=8, el_l=-6, sh_r=145, el_r=30, head=-4),
    "point": dict(sh_l=8, el_l=-6, sh_r=-95, el_r=-5, head=6),
}


class Founder(Node):
    kind = "character"

    def __init__(self, x, y, s, poses, walk_span, talk_span, **kw):
        super().__init__(x, y, scale=s, **kw)
        joints = list(POSES["idle"])
        self.pose = {j: Track([(t, POSES[p][j]) for t, p in poses]) for j in joints}
        self.walk_span, self.talk_span = walk_span, talk_span

    def bounds(self, t, ctx):
        return (-240, -500, 240, 20)

    def draw_self(self, c, t, ctx):
        p = {j: tr.at(t) for j, tr in self.pose.items()}
        walk = t * 2.0 if self.walk_span[0] < t < self.walk_span[1] else 0.0
        talk = 1.0 if self.talk_span[0] < t < self.talk_span[1] else 0.0
        breathe = math.sin(t * 2.2) * 2
        bob = abs(math.sin(walk * math.pi)) * -6
        ground_shadow(c, 0, 0, 150, 22)
        swing = math.sin(walk * math.pi) * 26
        for side, ang in ((-1, swing), (1, -swing)):
            c.save()
            c.translate(side * 18, -150 + bob)
            c.rotate(ang)
            c.drawRoundRect(skia.Rect.MakeXYWH(-14, 0, 28, 145), 12, 12, paint(SUIT_D))
            c.drawRoundRect(skia.Rect.MakeXYWH(-16, 135, 40, 16), 8, 8, paint(INK))
            c.restore()
        c.save()
        c.translate(0, bob)
        _arm(c, 46, -300 + breathe, p["sh_l"] + swing * 0.6, p["el_l"], SUIT_D)
        torso = skia.Path()
        torso.moveTo(-52, -320 + breathe)
        torso.cubicTo(-62, -250, -54, -190, -44, -150)
        torso.lineTo(44, -150)
        torso.cubicTo(54, -190, 62, -250, 52, -320 + breathe)
        torso.close()
        c.drawPath(torso, paint(SUIT))
        collar = skia.Path()
        collar.moveTo(-20, -322 + breathe)
        collar.lineTo(0, -270 + breathe)
        collar.lineTo(20, -322 + breathe)
        collar.close()
        c.drawPath(collar, paint(SHIRT))
        tie = skia.Path()
        for i, (tx, ty) in enumerate(((-7, -300), (7, -300), (10, -228), (0, -215), (-10, -228))):
            (tie.moveTo if i == 0 else tie.lineTo)(tx, ty + breathe)
        tie.close()
        c.drawPath(tie, paint(TIE))
        c.save()
        c.translate(0, -340 + breathe)
        c.rotate(p["head"])
        c.drawRoundRect(skia.Rect.MakeXYWH(-10, -10, 20, 24), 6, 6, paint(SKIN))
        c.drawOval(skia.Rect.MakeXYWH(-42, -100, 84, 96), paint(SKIN))
        hair = skia.Path()
        hair.moveTo(-44, -50)
        hair.cubicTo(-50, -110, 40, -125, 46, -60)
        hair.cubicTo(30, -80, -10, -84, -44, -50)
        c.drawPath(hair, paint(HAIR))
        c.drawCircle(-34, -48, 9, paint(SKIN))
        blink = 0.15 if (t % 3.1) < 0.12 else 1.0
        for ex in (2, 24):
            c.drawOval(skia.Rect.MakeXYWH(ex - 4, -58 - 5 * blink, 8, 10 * blink), paint(INK))
        mouth = 2 + 8 * abs(math.sin(t * 14)) * talk
        c.drawRoundRect(skia.Rect.MakeXYWH(6, -30, 18, mouth), 4, 4, paint((120, 50, 50)))
        c.restore()
        _arm(c, -46, -300 + breathe, p["sh_r"] - swing * 0.6, p["el_r"], SUIT)
        c.restore()


def _arm(c, x, y, sh, el, rgb):
    c.save()
    c.translate(x, y)
    c.rotate(sh)
    c.drawRoundRect(skia.Rect.MakeXYWH(-13, -6, 26, 92), 13, 13, paint(rgb))
    c.translate(0, 80)
    c.rotate(el)
    c.drawRoundRect(skia.Rect.MakeXYWH(-12, -6, 24, 84), 12, 12, paint(rgb))
    c.drawCircle(0, 86, 14, paint(SKIN))
    c.restore()


# ---------------------------------------------------------------- props (phase 2 replaces these)
def draw_factory(c, t, ctx, node):
    ground_shadow(c, 0, 0, 520, 40)
    c.drawRect(skia.Rect.MakeLTRB(-230, -220, 230, 0), paint((196, 92, 70)))
    saw = skia.Path()
    saw.moveTo(-230, -220)
    for i in range(4):
        x0 = -230 + i * 115
        saw.lineTo(x0 + 115, -300)
        saw.lineTo(x0 + 115, -220)
    saw.close()
    c.drawPath(saw, paint((168, 74, 58)))
    c.drawRect(skia.Rect.MakeLTRB(120, -440, 170, -260), paint((150, 66, 52)))
    for i in range(5):
        c.drawRoundRect(skia.Rect.MakeXYWH(-200 + i * 85, -170, 56, 70), 6, 6, paint((252, 214, 120)))
    c.drawRoundRect(skia.Rect.MakeXYWH(-40, -110, 80, 110), 8, 8, paint(INK))
    for i in range(4):
        ph = (t * 0.6 + i / 4) % 1.0
        r = 20 + 40 * ph
        c.drawCircle(145 + 30 * math.sin(ph * 6 + i), -460 - 220 * ph, r, paint((230, 226, 220), 1 - ph))


def draw_clouds(c, t, ctx, node):
    for i, (cx, cy, r) in enumerate([(300, 220, 70), (1500, 170, 90), (1100, 300, 55)]):
        dx = (t * 12 * (1 + i * 0.4)) % 2400 - 200
        for ox, oy, rr in ((0, 0, r), (r * 0.9, 10, r * 0.8), (-r * 0.9, 12, r * 0.75)):
            c.drawCircle(cx + dx * 0.2 + ox, cy + oy, rr, paint((250, 250, 248), 0.9))


def coin(x, y, r, t_in):
    def draw(c, t, ctx, node):
        c.drawCircle(0, 6, r, paint((196, 130, 30)))
        c.drawCircle(0, 0, r, paint(ACC))
        c.drawCircle(0, 0, r * 0.74, paint((246, 196, 90)))
    n = Draw(draw, (-r, -r, r, r + 6), x, lambda t: y - 40 * math.sin(E.clamp((t - t_in) / 0.45) * math.pi))
    n.add(Text("₹", 0, r * 0.36, r, font="label", fill=(150, 96, 20)))
    return n.enter("pop", t_in)


DATA = [("FY20", 1200, "S1"), ("FY21", 1900, "S1"), ("FY22", 2600, "S1"), ("FY23", 3400, "S1"), ("FY24", 4200, "S1")]


class SpikeBars(Node):
    """The spike's bar chart: bars grow one after another, labels count with them."""

    kind = "chart"

    def __init__(self, x, y, t0, **kw):
        super().__init__(x, y, **kw)
        self.t0 = t0
        self.bw, self.gap, self.hmax = 120, 46, 420
        self.total = len(DATA) * self.bw + (len(DATA) - 1) * self.gap
        for i, (lab, v, _) in enumerate(DATA):
            bx = -self.total / 2 + i * (self.bw + self.gap) + self.bw / 2
            self.add(Text(lab, bx, 48, 34, font="label", fill=INK, opacity=0.8).enter("none", self._t(i)))
            self.add(Text(self._label(i), bx, self._label_y(i), 36, font="label", fill=INK,
                          opacity=self._label_alpha(i)).enter("none", self._t(i)))

    def _t(self, i):
        return self.t0 + i * 0.28

    def _k(self, i, t):
        return E.out_cubic((t - self._t(i)) / 0.7)

    def _label(self, i):
        return lambda t: f"₹{int(DATA[i][1] * self._k(i, t)):,}"

    def _label_y(self, i):
        return lambda t: -self.hmax * DATA[i][1] / 4200 * self._k(i, t) - 18

    def _label_alpha(self, i):
        return lambda t: E.clamp(self._k(i, t) * 2)

    def bounds(self, t, ctx):
        x0 = -self.total / 2
        return (x0 - 33, -self.hmax - 3, x0 + self.total + 33, 3)

    def draw_self(self, c, t, ctx):
        x0 = -self.total / 2
        c.drawLine(x0 - 30, 0, x0 + self.total + 30, 0, paint(INK, 0.8, stroke=6))
        for i, (lab, v, _) in enumerate(DATA):
            k = self._k(i, t)
            if k <= 0:
                continue
            h = self.hmax * v / 4200 * k
            bx = x0 + i * (self.bw + self.gap)
            rgb = GREEN if i == len(DATA) - 1 else SUIT
            c.drawRoundRect(skia.Rect.MakeLTRB(bx, -h, bx + self.bw, 0), 14, 14, paint(rgb))
            c.drawRect(skia.Rect.MakeLTRB(bx, -min(h, 14), bx + self.bw, 0), paint(rgb))


# ---------------------------------------------------------------- the film
def build_film(doc):
    film = Film(doc, bg=BG)
    film.fonts.bind("display", "system:Helvetica Neue:bold")
    film.fonts.bind("label", "system:Helvetica Neue:bold")

    # world one: the founder and his mill
    a = film.world("mill", bg=SKY)
    a.add(Rect(1000, 1560, 6000, 1680, GROUND, role="backdrop", z=-10))
    a.add(Draw(draw_clouds, (-200, 70, 2300, 380), role="backdrop", z=-9))
    a.add(Draw(draw_factory, (-260, -790, 260, 20), 1300, 720, id="mill"))
    walk0, walk1 = doc.L(1), doc.L(2)
    wave = doc.W(2, "waved") - 0.05
    a.add(Founder(Track([(walk0, -200.0), (walk1, 620.0, "linear")]), 760, 1.15,
                  poses=[(walk1, "idle"), (wave, "wave"), (wave + 0.9, "wave"), (wave + 1.2, "point"),
                         (doc.E(2) + 0.8, "point")],
                  walk_span=(walk0, walk1), talk_span=(walk1 + 0.2, doc.E(2)), id="founder", hero=True))
    money = doc.W(2, "money") - 0.2
    for i in range(5):
        a.add(coin(1050 + i * 120, 560 - (i % 2) * 60, 44, money + i * 0.12))
    a.shot(0.0, 960, 540, 1.0).shot(walk1 + 0.2, 960, 540, 1.0).shot(doc.E(2) - 0.4, 880, 520, 1.18)
    a.shot(5.0, 900, 520, 1.2)

    # world two: the growth chart
    b = film.world("growth", bg=BG)
    b.add(Draw(lambda c, t, ctx, n: [c.drawCircle(160 * i - 100, 980 + 30 * math.sin(i), 90, paint((236, 222, 196)))
                                     for i in range(12)], (-190, 860, 1770, 1100), role="backdrop", z=-9))
    b.add(Text("REVENUE, ₹ CRORE", 960, 170, 64, font="display", fill=INK, id="chart-title"))
    b.add(SpikeBars(960, 820, doc.L(3), id="revenue", hero=True))
    card_t = doc.L(4)
    card = b.add(Group(1560, 360, id="card").enter("pop", card_t, 0.5))
    card.add(Rect(0, -15, 420, 190, GREEN, radius=28))
    card.add(Text(lambda t: f"₹{int(4200 * E.out_cubic((t - card_t - 0.1) / 1.4)):,} cr", 0, 10, 82,
                  font="display", fill=SHIRT, role="number"))
    card.add(Text("+250% in 4 years", 0, 62, 34, font="label", fill=SHIRT, opacity=0.9))
    arrow_t = doc.W(4, "up")

    def arrow(c, t, ctx, n):
        p = E.out_cubic((t - arrow_t) / 0.6)
        path = skia.Path()
        path.moveTo(1380, 420)
        path.quadTo(1300, 520, 1250, 560 * p + 420 * (1 - p))
        c.drawPath(path, paint(INK, 0.85, stroke=10))
    b.add(Draw(arrow, (1240, 410, 1390, 570)).enter("none", arrow_t))
    b.shot(5.0, 960, 540, 1.08).shot(6.0, 960, 540, 1.0).shot(8.6, 1060, 500, 1.06).shot(10.0, 1080, 490, 1.08)

    film.transition(4.8, "iris", a, b, dur=0.6, at=(0.68, 0.45), ring=ACC)

    # HUD: the title types on over line 1 and fades before the transition
    title = "THE FOUNDER WHO BUILT A ₹4,200 CR EMPIRE"
    hud = film.hud.add(Group(0, 0, id="title", opacity=Track([(4.4, 1.0), (4.8, 0.0, "linear")]),
                             t_in=0.4 + 1.6 / len(title), t_out=4.8))
    hud.add(Rect(680, 116, 1120, 92, INK + (235,), radius=18))
    hud.add(Text(title, 150, 135, 46, font="label", fill=SHIRT, align="left",
                 reveal=Track([(0.4, 0.0), (2.0, 1.0, "linear")])))
    return film
