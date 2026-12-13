"""The Shorts text kit and the blueprint pieces (spec §6.1). HUD nodes, in the portrait design frame
(1080x1920), except Grid, Trace and Pill, which live in a world.

    film = Film(doc, theme="blueprint")
    w = film.world("track"); w.add(Grid())
    film.hud.add(SectionTag("THE TRACK", t_in=doc.L(1)))
    film.hud.add(StatusTag("STONES", [(doc.W(2, "fly"), "FLYING", "bad"), (doc.W(4, "fixed"), "STILL", "good")]))
    film.hud.add(Headline(doc, [
        {"line": 1, "text": "A train at three hundred twenty", "key": "twenty", "tone": "accent"},
        {"line": 2, "text": "…the stones under the track…", "key": "stones", "tone": "bad"},
        {"line": 2, "text": "…fly up", "key": "fly", "tone": "bad"},
    ]))
    film.hud.add(Watermark("@handle"))

A Headline phrase appears on its first spoken word and is replaced (not faded) by the next one. Its
words must be words the narrator says, in order, in that line of timing.json. In a kit Short the
headline is the caption: the engine burns no bottom captions for a film with a Headline (it still
writes the SRT), and `glyphs` covers every phrase through `texts`.

Lints (Film.lint, so `prepare` fails them): a phrase of more than 7 words or more than two lines at
the design size; a phrase on screen for under 0.8 s; a keyword missing from its phrase or more than
one keyword; words the narrator does not say; a falling sourced number shown in `good`.
"""
from __future__ import annotations

import re

import skia

from motion2d.core.node import Node, rgba

DESIGN_W, DESIGN_H = 1080.0, 1920.0
TONES = ("good", "bad", "accent", "neutral", "ink")
MAX_WORDS = 7
MAX_LINES = 2
MIN_ON = 0.8
HEADLINE_SIZE = 116.0        # >= 6% of the 1920 design height
HEADLINE_TOP = 0.15          # the headline band: 15% to 30% of the height (spec §6.1)
WRAP = 0.88                  # of the width
ELLIPSIS = "…"


def _words(s: str) -> list[str]:
    return re.findall(r"[\w'’₹%.,/-]+", s.replace(ELLIPSIS, " ").replace("...", " "))


def _norm(w: str) -> str:
    return re.sub(r"[^\w₹%]", "", w.lower())


def _check_tone(tone: str, where: str) -> None:
    if tone not in TONES:
        raise ValueError(f"{where}: tone is one of {', '.join(TONES)}, got {tone!r}")


# ---------------------------------------------------------------- world pieces


class Grid(Node):
    """The blueprint backdrop: a faint square grid over a large area of the world (screen-stable
    world units, so the camera's moves read against it)."""

    kind = "grid"

    def __init__(self, x=960.0, y=540.0, *, w=8000.0, h=8000.0, spacing=80.0, alpha=0.10, color="primary", **kw):
        kw.setdefault("role", "backdrop")
        kw.setdefault("z", -100)
        super().__init__(x, y, **kw)
        if spacing <= 0:
            raise ValueError("grid spacing must be positive")
        self.w, self.h, self.spacing, self.alpha, self.color = w, h, spacing, alpha, color

    def bounds(self, t, ctx):
        return (-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def draw_self(self, c, t, ctx):
        p = ctx.paint(self.color, self.alpha, stroke=2.0)
        n_x = int(self.w // self.spacing) // 2
        n_y = int(self.h // self.spacing) // 2
        for i in range(-n_x, n_x + 1):
            x = i * self.spacing
            c.drawLine(x, -self.h / 2, x, self.h / 2, p)
        for j in range(-n_y, n_y + 1):
            y = j * self.spacing
            c.drawLine(-self.w / 2, y, self.w / 2, y, p)


class Trace(Node):
    """Line art through points in a signal tone; glow=True adds the one allowed soft halo (a blurred
    copy under the stroke, never on text, never a gradient fill)."""

    kind = "trace"

    def __init__(self, points, *, tone="ink", width=6.0, glow=False, closed=False, **kw):
        super().__init__(0.0, 0.0, **kw)
        if len(points) < 2:
            raise ValueError("a trace needs at least two points")
        if glow and tone in ("ink", "neutral"):
            raise ValueError("glow is only for a signal colour (good, bad or accent)")
        self.points, self.tone, self.width, self.glow, self.closed = list(points), tone, float(width), glow, closed

    def _path(self):
        p = skia.Path()
        p.addPoly([skia.Point(float(x), float(y)) for x, y in self.points], self.closed)
        return p

    def bounds(self, t, ctx):
        pad = self.width * (4 if self.glow else 1)
        xs, ys = [p[0] for p in self.points], [p[1] for p in self.points]
        return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)

    def draw_self(self, c, t, ctx):
        path = self._path()
        if self.glow:
            halo = ctx.paint(self.tone, 0.45, stroke=self.width * 2.4)
            halo.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, self.width * 1.6))
            c.drawPath(path, halo)
        c.drawPath(path, ctx.paint(self.tone, 1.0, stroke=self.width))


class Pill(Node):
    """An in-diagram label: mono text in a dark rounded pill with a tone dot. A sourced number
    passes source=; trend="down" with tone "good" is refused by the lint (a fall is not good news)."""

    kind = "pill"

    def __init__(self, text: str, x, y, *, tone="accent", size=34.0, source=None, trend=None, **kw):
        kw.setdefault("role", "number" if source else "text")
        super().__init__(x, y, **kw)
        _check_tone(tone, f"Pill {text!r}")
        if trend not in (None, "up", "down"):
            raise ValueError(f"trend is up or down, got {trend!r}")
        self.text, self.tone, self.size, self.source, self.trend = text, tone, float(size), source, trend

    def _box(self, ctx):
        f = ctx.fonts.font("mono", self.size)
        w = f.measureText(self.text)
        h = self.size * 1.7
        dot = self.size * 0.55
        full = w + dot + self.size * 1.6
        return f, w, h, dot, full

    def bounds(self, t, ctx):
        _, _, h, _, full = self._box(ctx)
        return (-full / 2, -h / 2, full / 2, h / 2)

    def draw_self(self, c, t, ctx):
        f, w, h, dot, full = self._box(ctx)
        ctx.fonts.check("mono", self.text)
        if ctx.strings is not None:
            ctx.strings.append(("mono", self.text))
        bg = (8, 16, 30, 230) if ctx.theme is not None and ctx.theme.name == "blueprint" else ctx.col("ink")
        c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(-full / 2, -h / 2, full / 2, h / 2), h / 2, h / 2),
                    ctx.paint(bg))
        x = -full / 2 + self.size * 0.6
        c.drawCircle(x + dot / 2, 0, dot / 2, ctx.paint(self.tone))
        m = f.getMetrics()
        c.drawString(self.text, x + dot + self.size * 0.45, -(m.fAscent + m.fDescent) / 2, f,
                     ctx.paint((240, 244, 250)))

    def strings(self, t, ctx):
        return [("mono", self.text)]

    def figures(self):
        if self.source is None:
            return []
        return [{"text": self.text, "value": self.text, "label": "", "source": self.source}]

    def lint_problems(self, film) -> list[str]:
        if self.trend == "down" and self.tone == "good":
            return [f"pill {self.text!r}: a falling number in `good` (use bad or accent)"]
        return []


# ---------------------------------------------------------------- HUD pieces


class SectionTag(Node):
    """Top left: the section name in mono, small, after a dot in `good`. The chapter marker."""

    kind = "section_tag"

    def __init__(self, text: str, *, x=56.0, y=150.0, size=32.0, **kw):
        kw.setdefault("role", "tag")
        super().__init__(x, y, **kw)
        self.text, self.size = text, float(size)

    def bounds(self, t, ctx):
        w = ctx.fonts.font("mono", self.size).measureText(self.text)
        return (0, -self.size, self.size * 1.2 + w, self.size * 0.4)

    def draw_self(self, c, t, ctx):
        ctx.fonts.check("mono", self.text)
        if ctx.strings is not None:
            ctx.strings.append(("mono", self.text))
        r = self.size * 0.24
        c.drawCircle(r, -self.size * 0.33, r, ctx.paint("good"))
        c.drawString(self.text, self.size * 1.2, 0, ctx.fonts.font("mono", self.size), ctx.paint("ink"))

    def strings(self, t, ctx):
        return [("mono", self.text)]


class StatusTag(Node):
    """Top right: a tiny mono label over a status word in its tone's colour. states is
    [(t, word, tone), ...]; each change is a `tick` cue."""

    kind = "status_tag"

    def __init__(self, label: str, states, *, x=DESIGN_W - 56.0, y=130.0, size=26.0, **kw):
        kw.setdefault("role", "tag")
        super().__init__(x, y, **kw)
        if not states:
            raise ValueError("a status tag needs at least one state")
        states = sorted(((float(t), str(w), tone) for t, w, tone in states), key=lambda s: s[0])
        for _, w, tone in states:
            _check_tone(tone, f"StatusTag {label!r} {w!r}")
        self.label, self.states, self.size = label, states, float(size)
        if self.t_in == float("-inf"):
            self.t_in = states[0][0]

    def current(self, t: float):
        cur = self.states[0]
        for s in self.states:
            if s[0] <= t:
                cur = s
        return cur

    def bounds(self, t, ctx):
        _, word, _ = self.current(t)
        w = max(ctx.fonts.font("mono", self.size).measureText(self.label),
                ctx.fonts.font("display", self.size * 2).measureText(word))
        return (-w, -self.size, 0, self.size * 2.4)

    def draw_self(self, c, t, ctx):
        _, word, tone = self.current(t)
        for role, s in (("mono", self.label), ("display", word)):
            ctx.fonts.check(role, s)
            if ctx.strings is not None:
                ctx.strings.append((role, s))
        f1, f2 = ctx.fonts.font("mono", self.size), ctx.fonts.font("display", self.size * 2)
        c.drawString(self.label, -f1.measureText(self.label), 0, f1, ctx.paint("neutral"))
        c.drawString(word, -f2.measureText(word), self.size * 2.2, f2, ctx.paint(tone))

    def strings(self, t, ctx):
        return [("mono", self.label), ("display", self.current(t)[1])]

    def own_cues(self):
        return super().own_cues() + [{"type": "tick", "t": round(t, 3), "gain": 0.35} for t, _, _ in self.states[1:]]


class Watermark(Node):
    """The channel handle, bottom centre, above the band YouTube's own UI covers."""

    kind = "watermark"

    def __init__(self, handle: str, *, y=DESIGN_H * 0.68, size=30.0, **kw):
        kw.setdefault("role", "tag")
        super().__init__(DESIGN_W / 2, y, **kw)
        self.handle, self.size = handle, float(size)

    def bounds(self, t, ctx):
        w = ctx.fonts.font("mono", self.size).measureText(self.handle)
        return (-w / 2, -self.size, w / 2, self.size * 0.3)

    def draw_self(self, c, t, ctx):
        ctx.fonts.check("mono", self.handle)
        if ctx.strings is not None:
            ctx.strings.append(("mono", self.handle))
        f = ctx.fonts.font("mono", self.size)
        c.drawString(self.handle, -f.measureText(self.handle) / 2, 0, f, ctx.paint("neutral", 0.8))

    def strings(self, t, ctx):
        return [("mono", self.handle)]


class Headline(Node):
    """The narration as phrases of 2-7 words, at most two lines, one keyword in a tone colour each."""

    kind = "headline"

    def __init__(self, doc, phrases, *, size=HEADLINE_SIZE, font="display", width=DESIGN_W * WRAP, **kw):
        kw.setdefault("role", "text")
        super().__init__(DESIGN_W / 2, DESIGN_H * HEADLINE_TOP, **kw)
        if not phrases:
            raise ValueError("a headline needs phrases")
        if size < DESIGN_H * 0.06:
            raise ValueError(f"headline size {size} is under 6% of the frame height ({DESIGN_H * 0.06:g})")
        self.size, self.font, self.width = float(size), font, float(width)
        self.problems: list[str] = []
        self.phrases = []
        for n, ph in enumerate(phrases, 1):
            text, line = ph["text"], int(ph["line"])
            keys = ph.get("key")
            keys = [keys] if isinstance(keys, str) else list(keys or [])
            tone = ph.get("tone", "accent")
            _check_tone(tone, f"headline phrase {n}")
            words = _words(text)
            first = next((w for w in words if _norm(w)), None)
            if first is None:
                raise ValueError(f"headline phrase {n} has no words")
            # "word" (and "nth") pick the spoken word the phrase lands on, when its first word is a
            # common one ("to", "a") that doc.W would find earlier in the line
            t0 = doc.W(line, ph.get("word") or first.strip(".,"), int(ph.get("nth", 0)))
            self.phrases.append({"n": n, "text": text, "line": line, "keys": keys, "tone": tone,
                                 "trend": ph.get("trend"), "source": ph.get("source"), "t0": t0,
                                 "words": words, "vo": doc._line(line)["vo"], "line_end": doc.E(line)})
        self.phrases.sort(key=lambda p: p["t0"])
        for a, b in zip(self.phrases, self.phrases[1:]):
            a["t1"] = b["t0"]
        last = self.phrases[-1]
        last["t1"] = min(float(doc.duration), last["line_end"] + 0.6)
        if self.t_in == float("-inf"):
            self.t_in = self.phrases[0]["t0"]
        self.t_out = min(self.t_out, last["t1"])

    def current(self, t: float):
        for p in self.phrases:
            if p["t0"] <= t < p["t1"]:
                return p
        return None

    def _lines(self, p, ctx) -> list[list[str]]:
        """Greedy wrap of the phrase's words at the design width."""
        f = ctx.fonts.font(self.font, self.size)
        space = f.measureText(" ")
        lines, cur, w = [], [], 0.0
        for word in p["text"].split():
            ww = f.measureText(word)
            if cur and w + space + ww > self.width:
                lines.append(cur)
                cur, w = [word], ww
            else:
                w = ww if not cur else w + space + ww
                cur.append(word)
        if cur:
            lines.append(cur)
        return lines

    def bounds(self, t, ctx):
        p = self.current(t)
        if p is None:
            return None
        f = ctx.fonts.font(self.font, self.size)
        lines = self._lines(p, ctx)
        w = max(f.measureText(" ".join(ln)) for ln in lines)
        m = f.getMetrics()
        lead = self.size * 1.08
        return (-w / 2, m.fAscent, w / 2, m.fDescent + lead * (len(lines) - 1))

    def _is_key(self, word: str, p) -> bool:
        return any(_norm(word) == _norm(k) for k in p["keys"])

    def draw_self(self, c, t, ctx):
        p = self.current(t)
        if p is None:
            return
        ctx.fonts.check(self.font, p["text"])
        if ctx.strings is not None:
            ctx.strings.append((self.font, p["text"]))
        f = ctx.fonts.font(self.font, self.size)
        space = f.measureText(" ")
        lead = self.size * 1.08
        for i, ln in enumerate(self._lines(p, ctx)):
            x = -f.measureText(" ".join(ln)) / 2
            for word in ln:
                col = p["tone"] if self._is_key(word, p) else "ink"
                c.drawString(word, x, i * lead, f, ctx.paint(col))
                x += f.measureText(word) + space

    def strings(self, t, ctx):
        p = self.current(t)
        return [(self.font, p["text"])] if p else []

    def figures(self):
        return [{"text": p["text"], "value": p["text"], "label": "", "source": p["source"]}
                for p in self.phrases if p["source"]]

    def lint_problems(self, film) -> list[str]:
        out = []
        ctx = film.ctx(int(DESIGN_W), int(DESIGN_H))
        for p in self.phrases:
            where = f"headline phrase {p['n']} {p['text']!r}"
            words = [w for w in p["words"] if _norm(w)]
            if len(words) > MAX_WORDS:
                out.append(f"{where}: {len(words)} words (at most {MAX_WORDS})")
            try:
                n_lines = len(self._lines(p, ctx))
            except Exception as e:                 # a missing font is prepare's other check
                n_lines = 0
                out.append(f"{where}: cannot measure ({e})")
            if n_lines > MAX_LINES:
                out.append(f"{where}: {n_lines} lines at the design size (at most {MAX_LINES})")
            on = p["t1"] - p["t0"]
            if on < MIN_ON - 1e-9:
                out.append(f"{where}: on screen {on:.2f}s (at least {MIN_ON}s)")
            if len(p["keys"]) > 1:
                out.append(f"{where}: {len(p['keys'])} keywords (one per phrase)")
            for k in p["keys"]:
                if not any(_norm(w) == _norm(k) for w in words):
                    out.append(f"{where}: keyword {k!r} is not in the phrase")
            spoken = [_norm(w) for w in _words(p["vo"])]
            said = [_norm(w) for w in words]
            if not any(spoken[i:i + len(said)] == said for i in range(len(spoken) - len(said) + 1)):
                out.append(f"{where}: not the narrator's words in line {p['line']} ({p['vo']!r})")
            if p["trend"] == "down" and p["tone"] == "good":
                out.append(f"{where}: a falling number in `good` (use bad or accent)")
        return out


def is_kit(film) -> bool:
    """A kit Short: the film draws a Headline, which is its caption."""
    return any(isinstance(n, Headline) for n in film.hud.all_nodes())


def contrast_ok(fg, bg, minimum: float = 4.5) -> bool:
    """WCAG contrast of two colours, for the theme test."""
    def lum(c):
        r, g, b, _ = rgba(c)
        def ch(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05) >= minimum
