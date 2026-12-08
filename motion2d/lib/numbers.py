"""Counting numbers (spec §4.6): a Stat counts up and lands exactly on its value at the cue word.

    Stat(4200, 960, 540, at=doc.W(4, "crore"), fmt=fmt.inr, label="REVENUE FY24", source="S3")

The count runs for `dur` seconds and ends at `at`; from `at` on, the text is the formatted final
value, so the number on screen when the narrator says it is exactly the sourced figure. A formatter
from motion2d.lib.fmt is wrapped with fmt.counter, so the in-between numbers keep the final shape.
"""
from __future__ import annotations

from motion2d.core import ease as E
from motion2d.core.node import Group, Text
from motion2d.lib import fmt as F

_FMT_FUNCS = (F.inr, F.inr_grouped, F.usd, F.pct, F.times)


def counting(fn, final: float, **kw):
    """A formatter for counting toward `final`: fmt functions get fixed decimals, others pass."""
    if fn is None:
        d = F._decimals_for(final)
        return lambda v: f"{v:,.{d}f}"
    if fn in _FMT_FUNCS:
        return F.counter(fn, final, **kw)
    return (lambda v: fn(v, **kw)) if kw else fn


class Stat(Group):
    """A big number that counts from `start` to `value`, landing at `at`, with an optional label
    under it. `enter` is the entrance at the start of the count (None for none)."""

    kind = "stat"

    def __init__(self, value: float, x, y, *, at: float, fmt=None, fmt_kw=None, start: float = 0.0,
                 dur: float = 1.2, size: float = 150.0, label: str | None = None, label_size=None,
                 fill="ink", label_fill="ink", font="display", source: str | None = None,
                 ease="out", enter: str | None = "pop", cue: bool = True, fit: float | None = None, **kw):
        super().__init__(x, y, **kw)
        self.value, self.at, self.dur, self.start = float(value), float(at), float(dur), float(start)
        self.label_text, self.source = label, source
        self.fmt = counting(fmt, self.value, **(fmt_kw or {}))
        self.t0 = self.at - self.dur
        curve = E.get(ease)
        f, v0, v1, t0, d, at_ = self.fmt, self.start, self.value, self.t0, self.dur, self.at

        def text(t):
            if t >= at_:
                return f(v1)
            return f(v0 + (v1 - v0) * curve(E.ramp(t, t0, d)))

        self.number = self.add(Text(text, 0, 0, size, font=font, fill=fill, role="number", fit=fit,
                                    fit_ref=f(v1) if fit else None))
        if label:
            ls = label_size or size * 0.3
            self.label_node = self.add(Text(label, 0, size * 0.32 + ls * 1.1, ls, font="label", fill=label_fill))
        if enter:
            self.enter(enter, self.t0, cue=False)
        self.want_cue = cue

    def final_text(self) -> str:
        return self.fmt(self.value)

    def figures(self):
        return [{"text": self.final_text(), "value": self.value, "label": self.label_text, "source": self.source}]

    def own_cues(self):
        out = super().own_cues()
        if self.want_cue:
            if self.dur >= 0.4:
                out.append({"type": "ticks", "t": round(self.t0, 3), "gain": 0.35, "dur": round(self.dur, 3)})
            out.append({"type": "impact", "t": round(self.at, 3), "gain": 0.45})
        return out


def Counter(value, x, y, *, at, **kw):
    """A Stat without a label: just the number."""
    kw.pop("label", None)
    return Stat(value, x, y, at=at, **kw)
