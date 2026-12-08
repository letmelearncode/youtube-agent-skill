"""Flat maps from Natural Earth (spec §4.4): countries filled from the theme, highlights fading in on
cue, pins and routes that draw on with a travelling dot.

    m = film_world.add(Map(960, 540, 1500, 860, bbox=(95, -9, 122, 17.5)))
    m.highlight("THA", "accent", t=doc.W(2, "Thailand"))
    m.pin(100.5, 13.75, "Bangkok", t=...)
    m.route([(100.5, 13.75), (103.8, 1.35)], t=..., dur=1.2)

India's boundaries: Natural Earth's default edition draws the de facto lines, which are not India's
official boundaries. A map whose view includes India, Pakistan or China is refused (MapError)
unless the data is India's own point-of-view edition (a GeoJSON with "pov": "IND"), passed as
`data=`. This is deliberate: never work around it by trimming the view to hide the error.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import skia

from motion2d.core import ease as E
from motion2d.core.node import Group, Node, Text
from motion2d.core.track import value_at
from motion2d.lib.icons import Icon
from motion2d.lib.shapes import Arrow

DATA = Path(__file__).resolve().parents[2] / "packs" / "styles" / "motion2d" / "data" / "ne_110m_countries.geojson"
SENSITIVE = {"IND": "India", "PAK": "Pakistan", "CHN": "China"}
_CACHE: dict[str, dict] = {}


class MapError(ValueError):
    pass


def load(path=None) -> dict:
    p = str(Path(path or DATA).resolve())
    if p not in _CACHE:
        try:
            d = json.loads(Path(p).read_text())
        except FileNotFoundError:
            raise MapError(f"map data {p} not found") from None
        if d.get("type") != "FeatureCollection":
            raise MapError(f"{p} is not a GeoJSON FeatureCollection")
        _CACHE[p] = d
    return _CACHE[p]


def _rings(geom):
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    if geom["type"] == "MultiPolygon":
        return [r for poly in geom["coordinates"] for r in poly]
    return []


def _bbox(rings):
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return (min(xs), min(ys), max(xs), max(ys))


def _mercator_y(lat):
    lat = max(-85.0, min(85.0, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


class Map(Node):
    """Countries inside bbox = (lon0, lat0, lon1, lat1), fitted into w x h (centred, aspect kept, the
    rest ocean). proj: mercator | equirect. Use highlight / pin / route / label to add to it."""

    kind = "map"

    def __init__(self, x, y, w, h, bbox, *, proj="mercator", data=None, land="muted", border="paper",
                 ocean="sky", radius=28.0, border_w=2.5, **kw):
        super().__init__(x, y, **kw)
        if proj not in ("mercator", "equirect"):
            raise MapError("proj is mercator or equirect")
        lon0, lat0, lon1, lat1 = bbox
        if not (lon0 < lon1 and lat0 < lat1):
            raise MapError(f"bbox {bbox} must be (west, south, east, north)")
        self.w, self.h, self.bbox, self.proj = w, h, bbox, proj
        self.land, self.border, self.ocean, self.radius, self.border_w = land, border, ocean, radius, border_w
        self.data = load(data)
        self.pov = self.data.get("pov", "default")
        self.features = []
        for f in self.data["features"]:
            rings = _rings(f["geometry"])
            if not rings:
                continue
            fb = _bbox(rings)
            if fb[2] < lon0 or fb[0] > lon1 or fb[3] < lat0 or fb[1] > lat1:
                continue
            self.features.append((f["properties"], rings))
        # projection fitted to the frame
        px0, py0 = self._raw(lon0, lat0)
        px1, py1 = self._raw(lon1, lat1)
        self.k = min(w / (px1 - px0), h / (py1 - py0))
        self.cx, self.cy = (px0 + px1) / 2, (py0 + py1) / 2
        self.paths = {}
        for props, rings in self.features:
            p = skia.Path()
            for r in rings:
                for i, (lo, la) in enumerate(r):
                    (p.moveTo if i == 0 else p.lineTo)(*self.point(lo, la))
                p.close()
            key = props.get("ADM0_A3") or props.get("NAME")
            if key in self.paths:
                self.paths[key].addPath(p)
            else:
                self.paths[key] = p
        # India's boundaries: refuse a view that shows any part of India, Pakistan or China unless the
        # data is India's point-of-view edition. Countries whose bounding box overlaps the view but
        # whose shape stays outside the frame are dropped (they draw nothing).
        frame = skia.Path()
        frame.addRect(skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2))
        bad = []
        for code in sorted(SENSITIVE.keys() & self.paths.keys()):
            inter = skia.Op(self.paths[code], frame, skia.PathOp.kIntersect_PathOp)
            if inter is None or inter.isEmpty() or inter.computeTightBounds().isEmpty():
                del self.paths[code]
            else:
                bad.append(SENSITIVE[code])
        if bad and self.pov != "IND":
            raise MapError(
                f"this map view shows {', '.join(bad)}; the map data's point of view is {self.pov!r}, "
                "which does not draw India's official boundaries. Use India's own point-of-view edition "
                "(a GeoJSON with \"pov\": \"IND\") as data=, or choose a view that leaves these countries out.")
        self.features = [(pr, rg) for pr, rg in self.features if (pr.get("ADM0_A3") or pr.get("NAME")) in self.paths]
        self.names = {(props.get("NAME") or "").lower(): props.get("ADM0_A3") for props, _ in self.features}
        self.highlights: list[tuple[str, object, float, float]] = []
        self._pic = None
        self._pic_theme = None

    # -- geometry
    def _raw(self, lon, lat):
        return (lon, _mercator_y(lat) if self.proj == "mercator" else lat)

    def point(self, lon, lat):
        """Local (x, y) of a longitude and latitude."""
        rx, ry = self._raw(lon, lat)
        return ((rx - self.cx) * self.k, -(ry - self.cy) * self.k)

    def _key(self, country):
        if country in self.paths:
            return country
        k = self.names.get(str(country).lower())
        if k is None or k not in self.paths:
            raise MapError(f"{country!r} is not in this map's view (codes: {', '.join(sorted(self.paths))})")
        return k

    # -- building
    def highlight(self, country, fill="accent", t=float("-inf"), dur=0.5):
        """Fill a country (ISO A3 code or Natural Earth name) with a role colour, fading in at t."""
        self.highlights.append((self._key(country), fill, t, dur))
        return self

    def pin(self, lon, lat, text=None, *, t, size=90.0, fill="bad", label_size=36.0, side="right"):
        x, y = self.point(lon, lat)
        g = self.add(Group(x, y, id=f"pin:{text or ''}").enter("pop", t))
        g.add(Icon("pin", 0, -size * 0.47, size, main=fill))
        if text:
            dx = size * 0.45 if side == "right" else -size * 0.45
            g.add(Text(text, dx, -size * 0.5, label_size, font="label", align="left" if side == "right" else "right"))
        return g

    def route(self, points, *, t, dur=1.2, fill="secondary", width=10.0, bend=0.18, dashed=True, trim=26.0):
        """A route through [(lon, lat), ...] drawing on from t over dur, head riding the tip. trim
        stops it that many units short of the last point (so the head meets a pin's tip), and it
        draws under pins."""
        pts = [self.point(lo, la) for lo, la in points]
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        L = math.hypot(x1 - x0, y1 - y0)
        if trim and L > trim * 2:
            pts[-1] = (x1 - (x1 - x0) * trim / L, y1 - (y1 - y0) * trim / L)
        a = self.add(Arrow(pts, fill=fill, width=width, head=width * 3.2, bend=bend if len(pts) == 2 else 0.0,
                           dashed=dashed, z=-0.5))
        a.draw_on(t, dur, "in_out")
        a.cue_t = t
        return a

    def label(self, lon, lat, text, *, t=float("-inf"), size=34.0, fill="ink"):
        x, y = self.point(lon, lat)
        n = self.add(Text(text, x, y, size, font="label", fill=fill))
        if t != float("-inf"):
            n.enter("fade", t, cue=False)
        return n

    # -- drawing
    def bounds(self, t, ctx):
        return (-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def _picture(self, ctx):
        if self._pic is None or self._pic_theme is not ctx.theme:
            rec = skia.PictureRecorder()
            c = rec.beginRecording(skia.Rect.MakeLTRB(*self.bounds(0, ctx)))
            land, edge = ctx.paint(self.land), ctx.paint(self.border, stroke=self.border_w)
            for p in self.paths.values():
                c.drawPath(p, land)
                c.drawPath(p, edge)
            self._pic = rec.finishRecordingAsPicture()
            self._pic_theme = ctx.theme
        return self._pic

    def draw_self(self, c, t, ctx):
        frame = skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(*self.bounds(t, ctx)), self.radius, self.radius)
        c.save()
        c.clipRRect(frame, doAntiAlias=True)
        c.drawRRect(frame, ctx.paint(self.ocean))
        c.drawPicture(self._picture(ctx))
        for key, fill, t0, dur in self.highlights:
            a = E.in_out(E.ramp(t, t0, dur)) if t0 != float("-inf") else 1.0
            if a > 0:
                c.drawPath(self.paths[key], ctx.paint(value_at(fill, t), a))
                c.drawPath(self.paths[key], ctx.paint(self.border, a, stroke=self.border_w))
        c.restore()

    def own_cues(self):
        out = super().own_cues()
        for ch in self.children:
            if isinstance(ch, Arrow) and hasattr(ch, "cue_t"):
                out.append({"type": "whoosh", "t": round(ch.cue_t, 3), "gain": 0.35})
        return out

    def figures(self):
        return []
