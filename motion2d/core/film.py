"""The film: worlds (each with its own camera), a screen-space HUD, transitions and sound cues.

    film = Film(doc, bg="#b0d2de")
    w = film.world("mill")                 # a section's illustrated world, in its own coordinates
    w.add(Rect(...)); w.camera.shot(doc.L(2), 960, 540, 1.1)
    film.hud.add(Text(...))                # screen space: 1920x1080 design units (1080x1920 portrait)
    film.transition(doc.L(5), "iris", w, w2, at=(0.68, 0.45))
    film.cue(doc.W(3, "boom"), "impact")

A world is alive between its t_in and t_out. Outside a transition, at most one world should be
alive at a time (lint() reports overlaps). A transition sets a.t_out and b.t_in itself.
"""
from __future__ import annotations

import math

from motion2d.core.camera import DESIGN, Camera
from motion2d.core.node import Ctx, Group, Node
from motion2d.core.text import Fonts

# name -> its sound cue (spec §4.5). morph is not here: it is a node (motion2d.fx.morph.Morph) inside
# one world, a shape becoming another, not a change of world.
TRANSITIONS = {"cut": None, "iris": "whoosh", "push": "whoosh", "fade": None, "whip": "whoosh",
               "zoom_through": "whoosh", "paper": "slide"}
REFRAME_FILL = 0.86          # spec §6 item 2: the hero's bounds fill 86% of the portrait width
PORTRAIT_ZOOM = (0.7, 1.9)   # spec §6 item 1: a reframed shot zooms to about 1.6-1.9
SETTLE_S = 0.3               # spec §6 item 2: a Short starts on a camera settled this long


def life(node) -> tuple[float, float]:
    """The span a node can be seen in: its own [t_in, t_out) narrowed by every ancestor's."""
    t_in, t_out = node.t_in, node.t_out
    p = node.parent
    while p is not None:
        t_in, t_out = max(t_in, p.t_in), min(t_out, p.t_out)
        p = p.parent
    return t_in, t_out


class World(Group):
    kind = "world"

    def __init__(self, name: str, layout: str, bg=None, **kw):
        super().__init__(0.0, 0.0, id=name, **kw)
        self.name = name
        self.camera = Camera(layout)
        self.bg = bg
        self.adapt = "custom"          # how the world meets portrait: stack | reframe | custom (spec §6)
        self.reframe_fill = REFRAME_FILL

    def shot(self, *a, **kw) -> "World":
        self.camera.shot(*a, **kw)
        return self

    def reframe(self, fill: float = REFRAME_FILL) -> "World":
        """In portrait, keep the world and re-aim each camera key at the heroes live at that key, zoomed
        so their bounds fill `fill` of the frame's width (spec §6 items 1-2). Landscape is untouched.
        A key with no hero live stays as written. For a hand-made portrait camera, write the keys in an
        `if doc.portrait:` branch instead (adapt "custom")."""
        if not 0.2 <= fill <= 1.0:
            raise ValueError(f"reframe fill is 0.2-1.0, got {fill}")
        self.adapt, self.reframe_fill = "reframe", float(fill)
        return self

    def stack(self) -> "World":
        """Mark the world as laid out by the library's Row/Column/Grid helpers, which stack by layout."""
        self.adapt = "stack"
        return self


class Transition:
    def __init__(self, t: float, dur: float, kind: str, a: World, b: World, at=(0.5, 0.5),
                 ring=None, ring_width: float = 10.0, dir: str = "left", cue: str | None | bool = True,
                 sheet="primary", edge="accent", blur: int = 6):
        if kind not in TRANSITIONS:
            raise ValueError(f"unknown transition {kind!r}; one of {', '.join(TRANSITIONS)}")
        if dur < 0 or (kind != "cut" and dur == 0):
            raise ValueError(f"transition {kind!r} needs a positive duration")
        self.t, self.dur, self.kind, self.a, self.b = float(t), float(dur), kind, a, b
        if dir not in ("left", "right", "up", "down"):
            raise ValueError(f"transition dir is left, right, up or down, got {dir!r}")
        if not 4 <= blur <= 8:
            raise ValueError(f"whip blur is 4-8 sub-frames (spec §4.5), got {blur}")
        self.at, self.ring, self.ring_width, self.dir = at, ring, ring_width, dir
        self.sheet, self.edge, self.blur = sheet, edge, int(blur)
        self.cue = TRANSITIONS[kind] if cue is True else (cue or None)

    def active(self, t: float) -> bool:
        return self.kind != "cut" and self.t <= t < self.t + self.dur


class Film:
    def __init__(self, doc, fps: int = 30, bg=None, duration: float | None = None, theme="ledger"):
        from motion2d.lib.theme import Theme
        self.doc = doc
        self.theme = theme if isinstance(theme, Theme) else Theme(theme)
        bg = "bg" if bg is None else bg
        self.fps = fps
        self.layout = doc.layout
        self.design = DESIGN[self.layout]
        self.duration = float(duration if duration is not None else doc.duration)
        self.bg = bg
        self.worlds: list[World] = []
        self.hud = Group(id="hud", role="hud")
        self.transitions: list[Transition] = []
        self.sfx: list[dict] = []
        self.room_tone: list[list[float]] = []
        self.fonts = Fonts(doc.dir / "fonts")

    # -- building
    def world(self, name: str, t_in: float = float("-inf"), t_out: float = float("inf"), bg=None) -> World:
        if any(w.name == name for w in self.worlds):
            raise ValueError(f"two worlds named {name!r}")
        w = World(name, self.layout, bg=bg, t_in=t_in, t_out=t_out)
        self.worlds.append(w)
        return w

    def transition(self, t: float, kind: str, a: World, b: World, dur: float = 0.6, **kw) -> Transition:
        tr = Transition(t, 0.0 if kind == "cut" else dur, kind, a, b, **kw)
        a.t_out = tr.t + tr.dur
        b.t_in = tr.t
        self.transitions.append(tr)
        return tr

    def finish(self) -> "Film":
        """Called by the loader after build_film: applies portrait reframing (spec §6 item 2). It
        changes nothing in landscape, so the landscape film is the one the author wrote."""
        if self.layout == "portrait":
            for w in self.worlds:
                if w.adapt == "reframe":
                    self._reframe(w)
        return self

    def _reframe(self, w: World) -> None:
        from motion2d.core.node import map_rect, union
        import skia
        ctx = self.ctx(int(self.design[0]), int(self.design[1]))
        keys = []
        for t, (x, y, z, rot), ease in w.camera.keys:
            if ease == "hold":
                keys.append((t, (x, y, z, rot), ease))
                continue
            box = None
            for node, m, _ in w.walk(t + 1e-3, skia.Matrix()):
                if node.hero and node is not w:
                    b = node.bounds(t + 1e-3, ctx)
                    if b is not None:
                        box = union(box, map_rect(m, b))
            if box is None:
                keys.append((t, (x, y, z, rot), ease))
                continue
            l, tp, r, b = box
            width = max(1.0, r - l)
            zoom = min(PORTRAIT_ZOOM[1], max(PORTRAIT_ZOOM[0], self.design[0] * w.reframe_fill / width))
            keys.append((t, ((l + r) / 2, (tp + b) / 2, zoom, rot), ease))
        w.camera.keys = keys
        w.camera._track = None

    def settle(self, t0: float, hold: float = SETTLE_S) -> None:
        """Make every world's camera still over [t0 - hold, t0], so a Short cut at t0 opens on a settled
        frame (spec §6 item 2). Used for a portrait span render only."""
        for w in self.worlds:
            cam = w.camera
            if not cam.keys or t0 - hold <= 0:
                continue
            st = cam.state(t0)
            keys = [k for k in cam.keys if not (t0 - hold - 1e-9 <= k[0] <= t0 + 1e-9)]
            keys += [(t0 - hold, st, "in_out"), (t0, st, "hold")]
            cam.keys = sorted(keys, key=lambda k: k[0])
            cam._track = None

    def cue(self, t: float, kind: str, gain: float = 0.5, **kw) -> None:
        self.sfx.append({"type": kind, "t": round(float(t), 3), "gain": gain, **kw})

    def col(self, c):
        from motion2d.core.node import resolve
        return resolve(c, self)

    # -- time
    def active_transition(self, t: float) -> Transition | None:
        for tr in self.transitions:
            if tr.active(t):
                return tr
        return None

    def live_worlds(self, t: float) -> list[World]:
        return [w for w in self.worlds if w.alive(t)]

    def screen_speed(self, t: float) -> float:
        """Fastest camera among the live worlds, in 4K screen pixels per frame (filmcheck's unit).
        A frame inside a transition counts as moving."""
        if self.active_transition(t):
            return float("inf")
        return max((w.camera.screen_speed(t, self.fps) for w in self.live_worlds(t)), default=0.0)

    def n_frames(self) -> int:
        return int(round(self.duration * self.fps))

    # -- reports
    def ctx(self, width: int, height: int, strings=None) -> Ctx:
        return Ctx(self.fonts, width, height, self.layout, self.fps, strings, self.theme)

    def all_nodes(self):
        for w in self.worlds:
            yield from w.all_nodes()
        yield from self.hud.all_nodes()

    def all_cues(self) -> list[dict]:
        cues = list(self.sfx)

        def near(kind, t):
            return any(c["type"] == kind and abs(c["t"] - t) < 0.15 for c in cues)

        for n in self.all_nodes():
            for c in n.own_cues():
                if 0 <= c["t"] <= self.duration and not near(c["type"], c["t"]):
                    cues.append(c)
        for tr in self.transitions:
            if tr.cue and not near(tr.cue, tr.t):
                cues.append({"type": tr.cue, "t": round(max(0.0, tr.t - 0.1), 3), "gain": 0.45})
        return sorted(cues, key=lambda c: c["t"])

    def figures(self) -> list[dict]:
        """Every sourced number on screen, with the node id and when it first shows."""
        out = []
        for n in self.all_nodes():
            for f in n.figures():
                out.append({"id": n.id, "kind": n.kind, "t": round(max(0.0, life(n)[0]), 3), **f})
        return sorted(out, key=lambda f: f["t"])

    def cue_doc(self) -> dict:
        """sfx_cues.json in the cinematic plugin's format, so its build_sfx.py runs unchanged."""
        return {"duration": self.duration, "cues": self.all_cues(), "room_tone": self.room_tone}

    def texts(self, width: int = 1920, height: int = 1080) -> list[dict]:
        """Every distinct (role, string) the film draws, sampling dynamic text at every frame of its
        life: counters and formatted numbers included (spec §7.1)."""
        from motion2d.core.node import Text
        ctx = self.ctx(width, height)
        seen: dict[tuple[str, str], float] = {}
        for n in self.all_nodes():
            if not isinstance(n, Text):
                continue
            t_in, t_out = life(n)
            if t_in >= t_out or t_in > self.duration:
                continue
            if isinstance(n.text, str):
                seen.setdefault((n.font, n.text), max(0.0, t_in))
                continue
            f0 = max(0, int(math.ceil(max(0.0, t_in) * self.fps)))
            f1 = min(self.n_frames(), int(math.ceil(min(self.duration, t_out) * self.fps)))
            for f in range(f0, f1):
                t = f / self.fps
                for role, s in n.strings(t, ctx):
                    seen.setdefault((role, s), t)
        return [{"role": r, "text": s, "t": round(t, 3)} for (r, s), t in sorted(seen.items(), key=lambda kv: kv[1])]

    def lint(self) -> list[str]:
        out = []
        for n in self.all_nodes():
            if hasattr(n, "lint_problems"):          # the Shorts text kit's own rules (spec §6.1)
                out += n.lint_problems(self)
        for w in self.worlds:
            zr = PORTRAIT_ZOOM if self.layout == "portrait" else (0.7, 1.6)
            out += [f"world {w.name}: {m}" for m in w.camera.lint(self.duration, zoom_range=zr)]
        n = self.n_frames()
        step = max(1, self.fps // 2)
        reported = set()
        for f in range(0, n, step):
            t = f / self.fps
            live = self.live_worlds(t)
            if len(live) > 1 and not self.active_transition(t):
                key = tuple(w.name for w in live)
                if key not in reported:
                    reported.add(key)
                    out.append(f"worlds {', '.join(key)} are alive together at {t:.2f}s outside a transition")
        return out
