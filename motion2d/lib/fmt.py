"""Number formatting for on-screen figures (pure Python; spec §4.6 and §13 Q2).

    inr(4200, "crore")            -> "₹4,200 crore"
    inr(120000, "crore")          -> "₹1.2 lakh crore"       (auto-promotes at 1 lakh crore)
    inr(4200, "crore", short=True)-> "₹4,200 cr"
    inr_grouped(420000000)        -> "₹42,00,00,000"         (Indian digit grouping)
    group_in(1234567)             -> "12,34,567"
    usd(4.2, "billion")           -> "$4.2 billion";  usd(4.2, "billion", short=True) -> "$4.2B"
    pct(250, sign=True)           -> "+250%"
    times(3.4)                    -> "3.4x"
    compact(4200)                 -> "4.2K"

A formatter used by a counter gets the in-between values too, so every function takes a `decimals`
that stays fixed while counting (the landing value decides it), and none of them changes unit
mid-count unless asked (auto=False keeps "crore" even past 1 lakh crore).
"""
from __future__ import annotations

import math

RUPEE = "₹"


def _decimals_for(v: float) -> int:
    """Enough decimals to show v exactly up to 2 places (4200 -> 0, 1.2 -> 1, 0.25 -> 2)."""
    for d in (0, 1, 2):
        if abs(round(v, d) - v) < 1e-9:
            return d
    return 2


def group_intl(v: float, decimals: int = 0) -> str:
    return f"{v:,.{decimals}f}"


def group_in(v: float, decimals: int = 0) -> str:
    """Indian digit grouping: the last three digits, then pairs (12,34,567)."""
    neg = v < 0
    s = f"{abs(v):.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        if head:
            pairs.insert(0, head)
        whole = ",".join(pairs + [tail])
    out = whole + ("." + frac if frac else "")
    return ("-" if neg else "") + out


def inr(v: float, unit: str | None = "crore", decimals: int | None = None, short: bool = False,
        auto: bool = True) -> str:
    """Rupees in a unit: None (plain rupees, international grouping), "lakh", "crore", "lakh crore"."""
    units = {None: ("", ""), "lakh": (" lakh", " L"), "crore": (" crore", " cr"),
             "lakh crore": (" lakh crore", " L cr")}
    if unit not in units:
        raise ValueError(f"unit is one of {list(units)}, got {unit!r}")
    if auto and unit == "crore" and abs(v) >= 100000:
        v, unit = v / 100000, "lakh crore"
    d = _decimals_for(v) if decimals is None else decimals
    num = group_intl(v, d)
    return f"{'-' if v < 0 else ''}{RUPEE}{num.lstrip('-')}{units[unit][1 if short else 0]}"


def inr_grouped(v: float, decimals: int = 0) -> str:
    return f"{'-' if v < 0 else ''}{RUPEE}{group_in(abs(v), decimals)}"


def usd(v: float, unit: str | None = None, decimals: int | None = None, short: bool = False) -> str:
    units = {None: ("", ""), "thousand": (" thousand", "K"), "million": (" million", "M"),
             "billion": (" billion", "B"), "trillion": (" trillion", "T")}
    if unit not in units:
        raise ValueError(f"unit is one of {list(units)}, got {unit!r}")
    d = _decimals_for(v) if decimals is None else decimals
    return f"{'-' if v < 0 else ''}${group_intl(abs(v), d)}{units[unit][1 if short else 0]}"


def pct(v: float, decimals: int | None = None, sign: bool = False) -> str:
    d = _decimals_for(v) if decimals is None else decimals
    s = f"{v:.{d}f}%"
    return ("+" + s) if sign and v > 0 else s


def times(v: float, decimals: int | None = None) -> str:
    d = _decimals_for(v) if decimals is None else decimals
    return f"{v:.{d}f}x"


def compact(v: float, decimals: int = 1) -> str:
    """4200 -> 4.2K, 1.5e6 -> 1.5M (international); 950 -> 950."""
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            x = v / div
            d = 0 if abs(x - round(x)) < 1e-9 else decimals
            return f"{x:.{d}f}{suf}"
    return f"{v:.0f}" if abs(v - round(v)) < 1e-9 else f"{v:.{decimals}f}"


def counter(fn, final: float, **kw):
    """A formatter for a count toward `final`: fixes the decimals from the final value, and for rupees
    the unit too, so the in-between numbers keep the landing shape ("₹0.6 lakh crore" counting to
    "₹1.2 lakh crore", never "₹60,000.0 crore")."""
    if fn is inr and kw.get("auto", True) and kw.get("unit", "crore") == "crore" and abs(final) >= 100000:
        d = kw.pop("decimals", None)
        d = _decimals_for(final / 100000) if d is None else d
        kw.update(unit="lakh crore", auto=False, decimals=d)
        return lambda v: inr(v / 100000, **kw)
    if "decimals" not in kw:
        kw["decimals"] = _decimals_for(final)
    return lambda v: fn(v, **kw)


def nice_max(v: float) -> float:
    """A round axis maximum at or above v (1, 2, 2.5, 5 times a power of ten)."""
    if v <= 0:
        return 1.0
    p = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if m * p >= v - 1e-9:
            return m * p
    return 10 * p
