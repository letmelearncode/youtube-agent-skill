"""Plates: a real photograph filling the frame behind the graphics, with a slow camera move, a colour
grade, a vignette and film grain. This is the picture layer the cards, captions and lists sit on.

    p = Plate(doc.dir / "images/bombay_1870.jpg", grade="archive", dim=0.25)
    p.ken(doc.L(4), doc.E(5), zoom=(1.0, 1.14), focus=((0.4, 0.5), (0.55, 0.45)))
    w.add(p)

A plate is a backdrop (z = -20) drawn from the image's own pixels, never a stand-in for a person:
use Wikimedia Commons or public-domain photographs and credit them in film/credits.md. It is bigger
than the frame (2112 x 1188 by default, 1.1x) so that a drift or push never shows an edge. Every frame
is a pure function of t: the grain is a field of noise seeded by the frame number, so any frame renders the
same in any worker and any order.

Grades are colour matrices over the photo: "archive" (warm, soft, desaturated: old photographs),
"noir" (cool, hard, nearly mono), "mono", "vivid" and "none". `dim` darkens the photo so that cards and
type read on it; `blur` defocuses it (a plate behind a card). `vignette` darkens the corners.
"""
from __future__ import annotations

import numpy as np
import skia

from motion2d.core import ease as E
from motion2d.core.node import Node, rand
from motion2d.lib.photo import SAMPLING, load_image

# (saturation, contrast, brightness, (r, g, b) multipliers)
GRADES = {
    "none": (1.0, 1.0, 0.0, (1.0, 1.0, 1.0)),
    "archive": (0.35, 1.06, -0.015, (1.0, 0.93, 0.80)),
    "noir": (0.18, 1.28, -0.05, (0.86, 0.95, 1.06)),
    "mono": (0.0, 1.14, 0.0, (1.0, 1.0, 1.0)),
    "vivid": (1.18, 1.08, 0.0, (1.0, 1.0, 1.0)),
}
_LUMA = (0.2126, 0.7152, 0.0722)


def grade_matrix(sat: float, contrast: float, bright: float, tint) -> list[float]:
    """A 4x5 colour matrix (skia's row-major order, offsets in 0..1) for saturation, then contrast about
    mid grey, then brightness, then a per-channel tint."""
    rows = []
    for ch in range(3):
        row = [_LUMA[c] * (1 - sat) + (sat if c == ch else 0.0) for c in range(3)]
        k = contrast * tint[ch]
        rows.append([v * k for v in row] + [0.0, tint[ch] * (0.5 * (1 - contrast) + bright)])
    rows.append([0.0, 0.0, 0.0, 1.0, 0.0])
    return [v for r in rows for v in r]


class Plate(Node):
    """A photograph covering w x h, centred on (x, y). See the module docstring."""

    kind = "plate"

    def __init__(self, path, x=960.0, y=540.0, w=2112.0, h=1188.0, *, grade: str = "archive", dim: float = 0.0,
                 vignette: float = 0.5, grain: float = 0.06, blur: float = 0.0, focus=(0.5, 0.5),
                 zoom: float = 1.0, **kw):
        kw.setdefault("role", "backdrop")
        kw.setdefault("z", -20)
        super().__init__(x, y, **kw)
        if grade not in GRADES:
            raise ValueError(f"unknown grade {grade!r}; one of {', '.join(GRADES)}")
        for name, v in (("dim", dim), ("vignette", vignette), ("grain", grain)):
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"{name} is 0..1, got {v!r}")
        if blur < 0 or zoom < 1.0:
            raise ValueError("blur is >= 0 and zoom is >= 1")
        self.path, self.w, self.h = path, float(w), float(h)
        self.grade, self.dim, self.vignette, self.grain, self.blur = grade, dim, vignette, grain, blur
        self.image = load_image(path)
        self._focus, self._zoom = (tuple(focus), tuple(focus)), (zoom, zoom)
        self._move = None
        iw, ih = self.image.width(), self.image.height()
        self._cover = max(self.w / iw, self.h / ih)            # source pixels -> frame units, at zoom 1

    def label(self):
        return self.id or getattr(self.path, "name", str(self.path))

    def ken(self, t0: float, t1: float, *, zoom=(1.0, 1.12), focus=((0.5, 0.5), (0.5, 0.5)), ease: str = "in_out"):
        """A slow camera move over the photo from t0 to t1: zoom (z0, z1) and focus ((x0, y0), (x1, y1)),
        both fractions of the image. Before t0 the plate holds the first pose, after t1 the last."""
        if t1 <= t0 or min(zoom) < 1.0:
            raise ValueError("ken needs t1 > t0 and zooms >= 1")
        self._move = (float(t0), float(t1), E.get(ease))
        self._zoom, self._focus = tuple(zoom), tuple(tuple(f) for f in focus)
        return self

    def _pose(self, t: float):
        k = 0.0
        if self._move:
            t0, t1, curve = self._move
            k = curve(E.ramp(t, t0, t1 - t0))
        z = self._zoom[0] + (self._zoom[1] - self._zoom[0]) * k
        fx = self._focus[0][0] + (self._focus[1][0] - self._focus[0][0]) * k
        fy = self._focus[0][1] + (self._focus[1][1] - self._focus[0][1]) * k
        return z, fx, fy

    def source_rect(self, t: float) -> skia.Rect:
        """The part of the photo shown at t, in image pixels."""
        z, fx, fy = self._pose(t)
        iw, ih = self.image.width(), self.image.height()
        cw, ch = self.w / (self._cover * z), self.h / (self._cover * z)
        x = min(max(fx * iw - cw / 2, 0), iw - cw)
        y = min(max(fy * ih - ch / 2, 0), ih - ch)
        return skia.Rect.MakeXYWH(x, y, cw, ch)

    def bounds(self, t, ctx):
        return (-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def draw_self(self, c, t, ctx):
        frame = skia.Rect.MakeLTRB(-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)
        sat, con, bri, tint = GRADES[self.grade]
        paint = skia.Paint(AntiAlias=True)
        if self.grade != "none":
            paint.setColorFilter(skia.ColorFilters.Matrix(grade_matrix(sat, con, bri, tint)))
        if self.blur:
            paint.setImageFilter(skia.ImageFilters.Blur(self.blur, self.blur))
        c.save()
        c.clipRect(frame, doAntiAlias=True)
        c.drawImageRect(self.image, self.source_rect(t), frame, SAMPLING, paint)
        if self.dim:
            c.drawRect(frame, skia.Paint(Color4f=skia.Color4f(0, 0, 0, self.dim)))
        if self.vignette:
            r = (self.w ** 2 + self.h ** 2) ** 0.5 / 2
            shader = skia.GradientShader.MakeRadial(
                (0, 0), r, [skia.ColorSetARGB(0, 0, 0, 0), skia.ColorSetARGB(0, 0, 0, 0),
                            skia.ColorSetARGB(int(255 * self.vignette), 0, 0, 0)], [0.0, 0.5, 1.0])
            c.drawRect(frame, skia.Paint(Shader=shader))
        if self.grain:
            # One fresh field of noise per frame number, seeded by that number: a pure function of the frame
            # (any worker, any order), one device pixel per grain at any render size, drawn on the screen so
            # the camera never drags it. (A tiled noise image drawn through a shader went flat at 1080p.)
            n = round(t * ctx.fps)
            g = np.random.default_rng(1_000_003 * n + 17).integers(0, 256, size=(ctx.height, ctx.width), dtype=np.uint8)
            rgba = np.empty((ctx.height, ctx.width, 4), np.uint8)
            rgba[..., :3] = g[..., None]
            rgba[..., 3] = 255
            noise = skia.Image.fromarray(rgba, colorType=skia.ColorType.kRGBA_8888_ColorType)
            gp = skia.Paint()
            gp.setAlphaf(self.grain)
            gp.setBlendMode(skia.BlendMode.kSoftLight)
            c.resetMatrix()
            c.drawImage(noise, 0, 0, skia.SamplingOptions(), gp)
        c.restore()


__all__ = ["Plate", "GRADES", "grade_matrix"]
