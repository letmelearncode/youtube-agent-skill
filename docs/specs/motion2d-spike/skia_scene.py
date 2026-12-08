"""Spike A: a 10-second flat motion-graphics test scene drawn with skia-python.

Same scene as spike B (Remotion): a founder character walks in, waves and points at a factory;
coins pop; a circle-wipe transition; a bar chart grows with counting labels; a big rupee number
counts up; the camera pushes in and pans. Everything is a pure function of t (random access),
so any frame can be rendered alone, in any order, by any worker.

  python scene.py --probe 1,4,6,9 --size 1920x1080
  python scene.py --out a.mp4 --size 1920x1080 --workers 6
"""
import argparse
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time

import numpy as np
import skia

W0, H0 = 1920, 1080          # design space; the camera maps it to the render size
FPS = 30
DUR = 10.0

# palette: muted flat, warm (Business Casual-ish without copying it)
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


# ---------------------------------------------------------------- easing and keys
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def ease_out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out_back(x, s=1.70158):
    x = clamp(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def keys(t, pts, ease=ease_in_out):
    """Piecewise interpolation over [(t, value), ...] (values may be tuples)."""
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            k = ease((t - t0) / (t1 - t0))
            if isinstance(v0, tuple):
                return tuple(a + (b - a) * k for a, b in zip(v0, v1))
            return v0 + (v1 - v0) * k
    return pts[-1][1]


def col(rgb, a=1.0):
    return skia.Color4f(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, a)


def paint(rgb, a=1.0, stroke=None, cap=skia.Paint.kRound_Cap):
    p = skia.Paint(AntiAlias=True, Color4f=col(rgb, a))
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


FONT_CACHE = {}


def font(size, family="Helvetica Neue", bold=True):
    key = (family, bold)
    if key not in FONT_CACHE:
        FONT_CACHE[key] = skia.Typeface(family, skia.FontStyle.Bold() if bold else skia.FontStyle.Normal())
    f = skia.Font(FONT_CACHE[key], size)
    f.setSubpixel(True)
    f.setEdging(skia.Font.Edging.kSubpixelAntiAlias)
    return f


def text(c, s, x, y, size, rgb=INK, a=1.0, align="center", family="Helvetica Neue"):
    f = font(size, family)
    w = f.measureText(s)
    dx = {"left": 0, "center": -w / 2, "right": -w}[align]
    c.drawString(s, x + dx, y, f, paint(rgb, a))
    return w


def shadow(c, x, y, w, h, a=0.12):
    c.drawOval(skia.Rect.MakeXYWH(x - w / 2, y - h / 2, w, h), paint(INK, a))


# ---------------------------------------------------------------- character rig
class Founder:
    """A flat founder figure: torso, head, two-bone arms and legs, blink, mouth.

    Pose = dict of joint angles (degrees). Poses are blended by keys(); a walk cycle and
    breathing are procedural on top."""

    POSES = {
        "idle":  dict(sh_l=8, el_l=-6, sh_r=-8, el_r=6, head=0),
        "wave":  dict(sh_l=8, el_l=-6, sh_r=145, el_r=30, head=-4),
        "point": dict(sh_l=8, el_l=-6, sh_r=-95, el_r=-5, head=6),
    }

    def pose(self, t, track):
        """track: [(t, pose_name), ...] -> blended joint angles."""
        names = list(self.POSES["idle"])
        return {j: keys(t, [(tt, self.POSES[p][j]) for tt, p in track]) for j in names}

    def draw(self, c, t, x, y, s, pose, walk=0.0, talk=0.0):
        c.save()
        c.translate(x, y)
        c.scale(s, s)
        breathe = math.sin(t * 2.2) * 2
        bob = abs(math.sin(walk * math.pi)) * -6
        shadow(c, 0, 0, 150, 22)
        # legs
        swing = math.sin(walk * math.pi) * 26
        for side, ang in ((-1, swing), (1, -swing)):
            c.save()
            c.translate(side * 18, -150 + bob)
            c.rotate(ang)
            c.drawRoundRect(skia.Rect.MakeXYWH(-14, 0, 28, 145), 12, 12, paint(SUIT_D))
            c.drawRoundRect(skia.Rect.MakeXYWH(-16, 135, 40, 16), 8, 8, paint(INK))
            c.restore()
        c.translate(0, bob)
        # back arm
        self._arm(c, 46, -300 + breathe, pose["sh_l"] + swing * 0.6, pose["el_l"], SUIT_D)
        # torso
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
        tie.moveTo(-7, -300 + breathe)
        tie.lineTo(7, -300 + breathe)
        tie.lineTo(10, -228 + breathe)
        tie.lineTo(0, -215 + breathe)
        tie.lineTo(-10, -228 + breathe)
        tie.close()
        c.drawPath(tie, paint(TIE))
        # head
        c.save()
        c.translate(0, -340 + breathe)
        c.rotate(pose["head"])
        c.drawRoundRect(skia.Rect.MakeXYWH(-10, -10, 20, 24), 6, 6, paint(SKIN))      # neck
        c.drawOval(skia.Rect.MakeXYWH(-42, -100, 84, 96), paint(SKIN))
        hair = skia.Path()
        hair.moveTo(-44, -50)
        hair.cubicTo(-50, -110, 40, -125, 46, -60)
        hair.cubicTo(30, -80, -10, -84, -44, -50)
        c.drawPath(hair, paint(HAIR))
        c.drawCircle(-34, -48, 9, paint(SKIN))                                        # ear
        blink = 0.15 if (t % 3.1) < 0.12 else 1.0
        for ex in (2, 24):
            c.drawOval(skia.Rect.MakeXYWH(ex - 4, -58 - 5 * blink, 8, 10 * blink), paint(INK))
        mouth = 2 + 8 * abs(math.sin(t * 14)) * talk
        c.drawRoundRect(skia.Rect.MakeXYWH(6, -30, 18, mouth), 4, 4, paint((120, 50, 50)))
        c.restore()
        # front arm
        self._arm(c, -46, -300 + breathe, pose["sh_r"] - swing * 0.6, pose["el_r"], SUIT)
        c.restore()

    def _arm(self, c, x, y, sh, el, rgb):
        c.save()
        c.translate(x, y)
        c.rotate(sh)
        c.drawRoundRect(skia.Rect.MakeXYWH(-13, -6, 26, 92), 13, 13, paint(rgb))
        c.translate(0, 80)
        c.rotate(el)
        c.drawRoundRect(skia.Rect.MakeXYWH(-12, -6, 24, 84), 12, 12, paint(rgb))
        c.drawCircle(0, 86, 14, paint(SKIN))
        c.restore()


# ---------------------------------------------------------------- props
def factory(c, x, y, s, t, a=1.0):
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    shadow(c, 0, 0, 520, 40)
    c.drawRect(skia.Rect.MakeLTRB(-230, -220, 230, 0), paint((196, 92, 70), a))
    saw = skia.Path()
    saw.moveTo(-230, -220)
    for i in range(4):
        x0 = -230 + i * 115
        saw.lineTo(x0 + 115, -300)
        saw.lineTo(x0 + 115, -220)
    saw.close()
    c.drawPath(saw, paint((168, 74, 58), a))
    c.drawRect(skia.Rect.MakeLTRB(120, -440, 170, -260), paint((150, 66, 52), a))
    for i in range(5):
        c.drawRoundRect(skia.Rect.MakeXYWH(-200 + i * 85, -170, 56, 70), 6, 6, paint((252, 214, 120), a))
    c.drawRoundRect(skia.Rect.MakeXYWH(-40, -110, 80, 110), 8, 8, paint(INK, a))
    # smoke puffs drift up
    for i in range(4):
        ph = (t * 0.6 + i / 4) % 1.0
        r = 20 + 40 * ph
        c.drawCircle(145 + 30 * math.sin(ph * 6 + i), -460 - 220 * ph, r, paint((230, 226, 220), a * (1 - ph)))
    c.restore()


def coin(c, x, y, r, t_in, t, label="₹"):
    k = ease_out_back((t - t_in) / 0.45)
    if k <= 0:
        return
    c.save()
    c.translate(x, y - 40 * math.sin(clamp((t - t_in) / 0.45) * math.pi))
    c.scale(k, k)
    c.drawCircle(0, 6, r, paint((196, 130, 30)))
    c.drawCircle(0, 0, r, paint(ACC))
    c.drawCircle(0, 0, r * 0.74, paint((246, 196, 90)))
    text(c, label, 0, r * 0.36, r, rgb=(150, 96, 20))
    c.restore()


def bar_chart(c, x, y, t, t0):
    """Revenue bars that grow one after another, value labels counting with them."""
    data = [("FY20", 1200), ("FY21", 1900), ("FY22", 2600), ("FY23", 3400), ("FY24", 4200)]
    top = 4200
    bw, gap, hmax = 120, 46, 420
    total = len(data) * bw + (len(data) - 1) * gap
    x0 = x - total / 2
    c.drawLine(x0 - 30, y, x0 + total + 30, y, paint(INK, 0.8, stroke=6))
    for i, (lab, v) in enumerate(data):
        k = ease_out_cubic((t - (t0 + i * 0.28)) / 0.7)
        if k <= 0:
            continue
        h = hmax * v / top * k
        bx = x0 + i * (bw + gap)
        rgb = GREEN if i == len(data) - 1 else SUIT
        c.drawRoundRect(skia.Rect.MakeLTRB(bx, y - h, bx + bw, y), 14, 14, paint(rgb))
        c.drawRect(skia.Rect.MakeLTRB(bx, y - min(h, 14), bx + bw, y), paint(rgb))
        text(c, lab, bx + bw / 2, y + 48, 34, rgb=INK, a=0.8)
        text(c, f"₹{int(v * k):,}", bx + bw / 2, y - h - 18, 36, rgb=INK, a=clamp(k * 2))


# ---------------------------------------------------------------- scenes
FOUNDER = Founder()


def scene_one(c, t):
    """0-5.4 s: a sky and ground, the founder walks in, waves, points at the factory, coins pop."""
    c.clear(col(SKY))
    c.drawRect(skia.Rect.MakeLTRB(-2000, 720, 4000, 2400), paint(GROUND))
    for i, (cx, cy, r) in enumerate([(300, 220, 70), (1500, 170, 90), (1100, 300, 55)]):
        dx = (t * 12 * (1 + i * 0.4)) % 2400 - 200
        for ox, oy, rr in ((0, 0, r), (r * 0.9, 10, r * 0.8), (-r * 0.9, 12, r * 0.75)):
            c.drawCircle(cx + dx * 0.2 + ox, cy + oy, rr, paint((250, 250, 248), 0.9))
    factory(c, 1300, 720, 1.0, t)
    walk_x = keys(t, [(0.2, -200), (1.8, 620)], ease=lambda k: k)
    walking = 0.2 < t < 1.8
    pose = FOUNDER.pose(t, [(1.8, "idle"), (2.1, "wave"), (3.0, "wave"), (3.3, "point"), (5.4, "point")])
    FOUNDER.draw(c, t, walk_x, 760, 1.15, pose, walk=(t * 2.0) if walking else 0.0,
                 talk=1.0 if 2.0 < t < 4.6 else 0.0)
    for i in range(5):
        coin(c, 1050 + i * 120, 560 - (i % 2) * 60, 44, 3.6 + i * 0.12, t)


def scene_two(c, t):
    """5-10 s: the bar chart grows; a big number counts up; an arrow lands."""
    c.clear(col(BG))
    for i in range(12):
        c.drawCircle(160 * i - 100, 980 + 30 * math.sin(i), 90, paint((236, 222, 196)))
    text(c, "REVENUE, ₹ CRORE", 960, 170, 64, rgb=INK)
    bar_chart(c, 960, 820, t, 5.6)
    v = int(4200 * ease_out_cubic((t - 7.4) / 1.4))
    if t > 7.3:
        k = ease_out_back((t - 7.3) / 0.5)
        c.save()
        c.translate(1560, 360)
        c.scale(k, k)
        c.drawRoundRect(skia.Rect.MakeXYWH(-210, -110, 420, 190), 28, 28, paint(GREEN))
        text(c, f"₹{v:,} cr", 0, 10, 82, rgb=SHIRT)
        text(c, "+250% in 4 years", 0, 62, 34, rgb=SHIRT, a=0.9)
        c.restore()
    if t > 8.4:
        p = ease_out_cubic((t - 8.4) / 0.6)
        path = skia.Path()
        path.moveTo(1380, 420)
        path.quadTo(1300, 520, 1250, 560 * p + 420 * (1 - p))
        c.drawPath(path, paint(INK, 0.85, stroke=10))


def hud(c, t):
    """Screen-space layer (not moved by the camera): the lower-third title."""
    title = "THE FOUNDER WHO BUILT A ₹4,200 CR EMPIRE"
    n = int(clamp((t - 0.4) / 1.6) * len(title))
    a = 1.0 - clamp((t - 4.4) / 0.4)
    if n and a > 0:
        c.drawRoundRect(skia.Rect.MakeXYWH(120, 70, 1060, 92), 18, 18, paint(INK, 0.92 * a))
        text(c, title[:n], 150, 135, 46, rgb=SHIRT, a=a, align="left")


def camera(t):
    """(cx, cy, zoom) in design space: settle, push in on the founder, then on the chart."""
    if t < 5.0:
        return keys(t, [(0, (960, 540, 1.0)), (2.0, (960, 540, 1.0)), (4.2, (880, 520, 1.18)), (5.0, (900, 520, 1.2))])
    return keys(t, [(5.0, (960, 540, 1.08)), (6.0, (960, 540, 1.0)), (8.6, (1060, 500, 1.06)), (10, (1080, 490, 1.08))])


class Renderer:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.surf = skia.Surface(w, h)
        self.tmp = skia.Surface(w, h)
        self.portrait = h > w

    def _scene(self, surf, t, fn):
        c = surf.getCanvas()
        c.save()
        cx, cy, z = camera(t)
        k = min(self.w / W0, self.h / H0) if not self.portrait else self.h / H0 * 0.62
        c.translate(self.w / 2, self.h / 2)
        c.scale(k * z, k * z)
        c.translate(-cx, -cy)
        fn(c, t)
        c.restore()
        if fn is scene_one:
            c.save()
            k = self.w / W0
            c.scale(k, k)
            hud(c, t)
            c.restore()

    def frame(self, n):
        t = n / FPS
        c = self.surf.getCanvas()
        if t < 4.8:
            self._scene(self.surf, t, scene_one)
        elif t > 5.4:
            self._scene(self.surf, t, scene_two)
        else:   # circle-wipe transition: scene two grows out of a dot over scene one
            self._scene(self.surf, t, scene_one)
            self._scene(self.tmp, t, scene_two)
            r = ease_in_out((t - 4.8) / 0.6) * math.hypot(self.w, self.h) * 0.55
            img = self.tmp.makeImageSnapshot()
            clip = skia.Path()
            clip.addCircle(self.w * 0.68, self.h * 0.45, max(r, 0.1))
            c.save()
            c.clipPath(clip, doAntiAlias=True)
            c.drawImage(img, 0, 0)
            c.restore()
            c.drawCircle(self.w * 0.68, self.h * 0.45, max(r, 0.1), paint(ACC, 1.0, stroke=10 * self.h / H0))
        return self.surf.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)[:, :, :3]


def work(args):
    size, f0, f1, out = args
    w, h = map(int, size.split("x"))
    r = Renderer(w, h)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
                           "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    t0 = time.time()
    for n in range(f0, f1):
        ff.stdin.write(np.ascontiguousarray(r.frame(n)).tobytes())
    ff.stdin.close()
    ff.wait()
    return f1 - f0, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--probe", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--bench", action="store_true", help="time frames without encoding")
    a = ap.parse_args()
    w, h = map(int, a.size.split("x"))
    if a.probe:
        from PIL import Image
        r = Renderer(w, h)
        for ts in a.probe.split(","):
            t0 = time.time()
            img = r.frame(round(float(ts) * FPS))
            Image.fromarray(img).save(f"probe_{a.size}_{float(ts):05.2f}.png")
            print(f"t={ts}: {time.time() - t0:.3f}s")
        return
    if a.bench:
        r = Renderer(w, h)
        t0 = time.time()
        for n in range(0, int(DUR * FPS)):
            r.frame(n)
        dt = time.time() - t0
        print(f"bench {a.size}: {int(DUR * FPS)} frames in {dt:.1f}s = {DUR * FPS / dt:.1f} fps, {1000 * dt / (DUR * FPS):.1f} ms/frame")
        return
    n = int(DUR * FPS)
    k = a.workers
    b = [n * i // k for i in range(k + 1)]
    jobs = [(a.size, b[i], b[i + 1], f"chunk{i}.mp4") for i in range(k)]
    t0 = time.time()
    with mp.get_context("spawn").Pool(k) as pool:
        list(pool.imap_unordered(work, jobs))
    with open("list.txt", "w") as f:
        f.writelines(f"file '{j[3]}'\n" for j in jobs)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", a.out], check=True)
    print(f"wrote {a.out}: {n} frames at {a.size} on {k} workers in {time.time() - t0:.1f}s wall")


if __name__ == "__main__":
    main()
