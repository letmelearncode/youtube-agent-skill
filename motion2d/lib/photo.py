"""Photo frames (spec §4.5): a real photo (Commons or the owner's own) cropped to cover w x h around a
focus point, with rounded corners, a paper border with the style's one darker tone, and its credit.

    Photo(doc.dir / "images/mill_1932.jpg", 960, 520, 900, 600, credit="Photo: J. Doe / CC BY-SA 4.0")

The image is decoded once per worker, mipmapped, and drawn with linear mipmap sampling, so a photo
shrinking under a camera move stays smooth. A missing or unreadable file fails when the scene is
built, not at render time.
"""
from __future__ import annotations

from pathlib import Path

import skia

from motion2d.core.node import Node
from motion2d.lib.shapes import SourceTag
from motion2d.lib.theme import shade

_IMAGES: dict[str, skia.Image] = {}
SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)


class PhotoError(ValueError):
    pass


def load_image(path) -> skia.Image:
    p = Path(path)
    if not p.is_absolute():
        raise PhotoError(f"photo path {p} must be absolute (use doc.dir / 'images/...')")
    key = str(p.resolve())
    if key not in _IMAGES:
        if not p.is_file():
            raise PhotoError(f"photo {p} not found")
        img = skia.Image.open(key)
        if img is None:
            raise PhotoError(f"photo {p} could not be decoded")
        _IMAGES[key] = img.withDefaultMipmaps()
    return _IMAGES[key]


class Photo(Node):
    """A framed photo centred on (x, y), w x h of picture plus `border` of paper on every side.
    focus (0..1, 0..1) is the point of the image kept in view when cropping to cover."""

    kind = "photo"

    def __init__(self, path, x, y, w, h, *, focus=(0.5, 0.5), radius=18.0, border=14.0, fill="paper",
                 depth=10.0, credit=None, credit_size=22.0, **kw):
        super().__init__(x, y, **kw)
        self.path, self.w, self.h, self.focus = Path(path), w, h, focus
        self.radius, self.border, self.fill, self.depth = radius, border, fill, depth
        self.image = load_image(self.path)
        iw, ih = self.image.width(), self.image.height()
        s = max(w / iw, h / ih)                  # cover
        cw, ch = w / s, h / s                    # the source rectangle that fills the frame
        fx = min(max(focus[0] * iw - cw / 2, 0), iw - cw)
        fy = min(max(focus[1] * ih - ch / 2, 0), ih - ch)
        self.src = skia.Rect.MakeXYWH(fx, fy, cw, ch)
        self.credit = credit
        if credit:
            b = border
            self.add(SourceTag(credit, -w / 2 - b + 12, h / 2 + b + depth + credit_size * 1.4, size=credit_size))

    def label(self):
        return self.id or self.path.name

    def bounds(self, t, ctx):
        b = self.border
        return (-self.w / 2 - b, -self.h / 2 - b, self.w / 2 + b, self.h / 2 + b + self.depth)

    def draw_self(self, c, t, ctx):
        b, w, h = self.border, self.w, self.h
        outer = skia.Rect.MakeLTRB(-w / 2 - b, -h / 2 - b, w / 2 + b, h / 2 + b)
        r_out = self.radius + b * 0.6
        paper = ctx.col(self.fill)
        if self.depth:
            c.drawRoundRect(outer.makeOffset(0, self.depth), r_out, r_out, ctx.paint(shade(paper)))
        c.drawRoundRect(outer, r_out, r_out, ctx.paint(paper))
        inner = skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2)
        c.save()
        c.clipRRect(skia.RRect.MakeRectXY(inner, self.radius, self.radius), doAntiAlias=True)
        c.drawImageRect(self.image, self.src, inner, SAMPLING, skia.Paint(AntiAlias=True))
        c.restore()
