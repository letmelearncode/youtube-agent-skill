"""The 2D camera: shot keys over time, and the world-to-screen mapping. Pure Python.

A camera state is (cx, cy, zoom, rot): the world point at the centre of the frame, the zoom over the
design scale, and a roll in degrees. The design frame is 1920x1080 world units in landscape and
1080x1920 in portrait, so at zoom 1 a landscape render shows 1920 world units across whatever its
pixel size.

shot(t, x, y, zoom) adds a key; the move INTO a key is eased by that key's ease (default in_out),
so a camera holds at the previous key until the segment starts. hold=s keeps the previous framing
for s seconds before the move begins (a key is inserted).
"""
from __future__ import annotations

import math

from motion2d.core.track import Track

DESIGN = {"landscape": (1920.0, 1080.0), "portrait": (1080.0, 1920.0)}


class Camera:
    def __init__(self, layout: str = "landscape"):
        if layout not in DESIGN:
            raise ValueError(f"layout is landscape or portrait, got {layout!r}")
        self.layout = layout
        self.design = DESIGN[layout]
        self.keys: list[tuple] = []          # (t, (x, y, zoom, rot), ease)
        self._track: Track | None = None

    def shot(self, t: float, x: float, y: float, zoom: float = 1.0, rot: float = 0.0,
             ease: str = "in_out", hold: float | None = None) -> "Camera":
        if zoom <= 0:
            raise ValueError(f"zoom must be positive, got {zoom}")
        if any(abs(k[0] - t) < 1e-9 for k in self.keys):
            raise ValueError(f"two camera keys at t={t}")
        if hold:
            prev = self.state(t - hold)
            self.keys.append((t - hold, prev, "hold"))
        self.keys.append((float(t), (float(x), float(y), float(zoom), float(rot)), ease))
        self._track = None
        return self

    def _get_track(self) -> Track:
        if self._track is None:
            if not self.keys:
                w, h = self.design
                self._track = Track([(0.0, (w / 2, h / 2, 1.0, 0.0))])
            else:
                self._track = Track(self.keys)
        return self._track

    def state(self, t: float) -> tuple[float, float, float, float]:
        return tuple(self._get_track().at(t))

    def scale(self, width: int, zoom: float) -> float:
        """Screen pixels per world unit."""
        return width / self.design[0] * zoom

    def to_screen(self, t: float, width: int, height: int, x: float, y: float) -> tuple[float, float]:
        cx, cy, z, rot = self.state(t)
        k = self.scale(width, z)
        dx, dy = (x - cx) * k, (y - cy) * k
        if rot:
            a = math.radians(rot)
            dx, dy = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
        return width / 2 + dx, height / 2 + dy

    def view_rect(self, t: float, width: int, height: int) -> tuple[float, float, float, float]:
        """World rectangle (l, t, r, b) in view (ignoring roll; a rolled view is a bit larger)."""
        cx, cy, z, rot = self.state(t)
        k = self.scale(width, z)
        hw, hh = width / 2 / k, height / 2 / k
        if rot:
            a = abs(math.radians(rot))
            hw, hh = hw * math.cos(a) + hh * math.sin(a), hw * math.sin(a) + hh * math.cos(a)
        return (cx - hw, cy - hh, cx + hw, cy + hh)

    def screen_speed(self, t: float, fps: float = 30.0, width: int = 3840) -> float:
        """How far the picture moves in one frame, in screen pixels at `width` (4K by default, the
        unit pipeline.filmcheck.SETTLED_SPEED uses): the largest displacement of the frame's centre
        and corners between t and t + 1/fps."""
        height = width * self.design[1] / self.design[0]
        dt = 1.0 / fps
        a, b = self.state(t), self.state(t + dt)
        if a == b:
            return 0.0
        worst = 0.0
        for sx, sy in ((0.5, 0.5), (0, 0), (1, 0), (0, 1), (1, 1)):
            px, py = sx * width, sy * height
            wa = self._from_screen(a, width, height, px, py)
            pb = self._to_screen_state(b, width, height, *wa)
            worst = max(worst, math.hypot(pb[0] - px, pb[1] - py))
        return worst

    def _to_screen_state(self, st, width, height, x, y):
        cx, cy, z, rot = st
        k = self.scale(width, z)
        dx, dy = (x - cx) * k, (y - cy) * k
        if rot:
            a = math.radians(rot)
            dx, dy = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
        return width / 2 + dx, height / 2 + dy

    def _from_screen(self, st, width, height, px, py):
        cx, cy, z, rot = st
        k = self.scale(width, z)
        dx, dy = px - width / 2, py - height / 2
        if rot:
            a = -math.radians(rot)
            dx, dy = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
        return cx + dx / k, cy + dy / k

    def lint(self, duration: float, min_gap: float = 0.4, zoom_range=(0.7, 1.6)) -> list[str]:
        """Spec §4.8 rules: keys at least min_gap apart; zoom inside zoom_range."""
        out = []
        ts = sorted(k[0] for k in self.keys if k[2] != "hold")
        for a, b in zip(ts, ts[1:]):
            if b - a < min_gap - 1e-9:
                out.append(f"camera keys at {a:.2f}s and {b:.2f}s are {b - a:.2f}s apart (min {min_gap}s)")
        for t, (x, y, z, r), _ in self.keys:
            if not zoom_range[0] <= z <= zoom_range[1]:
                out.append(f"camera zoom {z} at {t:.2f}s is outside {zoom_range[0]}-{zoom_range[1]}")
        return out
