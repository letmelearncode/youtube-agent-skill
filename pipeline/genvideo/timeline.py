"""The genvideo timeline: one beat per narration line, the HUD and caption layout, and items_at.

A beat covers its line's window, from the line's start to the next line's start (the first from 0,
the last to the end of the narration), so the picture changes with the voice. Its picture is the
line's clip (film/assets/clips/<id>.mp4) for a hero or i2v beat, or a code-drawn plate for a hud
beat. A line with `typed` text gets a stat card; an archival_recreation beat gets a RECREATION tag.

The layout is in fractions of the frame and is the same for render, probe and items_at, so the
checks judge what the render draws. Portrait keeps out of the Shorts UI zones (top 14%, bottom
30%, right 12%); the RECREATION tag is a `tag` and may sit in the top band.
"""
from __future__ import annotations

import re
from pathlib import Path

from pipeline.genvideo import lines

CUT_UNSETTLED = 0.2          # seconds either side of a cut that count as moving
CAPTION_WORDS = 6
CAPTION_CHARS = 28
CARD_DELAY = 0.2
END_CARD_SECONDS = 3.0      # the end card covers the last beat's final seconds

LAYOUT = {
    "portrait": {"card": (0.08, 0.20, 0.86, 0.31), "caption": (0.08, 0.57, 0.86, 0.68),
                 "tag": (0.04, 0.045, 0.40, 0.085), "endcard": (0.08, 0.325, 0.86, 0.555)},
    "landscape": {"card": (0.05, 0.08, 0.50, 0.22), "caption": (0.10, 0.78, 0.90, 0.92),
                  "tag": (0.03, 0.04, 0.22, 0.09), "endcard": (0.30, 0.26, 0.70, 0.74)},
}


def layout(size: tuple[int, int]) -> dict:
    return LAYOUT["portrait" if size[1] > size[0] else "landscape"]


def px(rect, size) -> list[float]:
    w, h = size
    return [round(rect[0] * w, 2), round(rect[1] * h, 2), round(rect[2] * w, 2), round(rect[3] * h, 2)]


def beats(script: dict, timing: dict, clips_dir: Path | None = None) -> list[dict]:
    segs = sorted(timing["segments"], key=lambda s: float(s["start"]))
    by_id = {ln.get("id"): ln for ln in lines(script)}
    total = float(timing["total_duration"])
    out = []
    for i, s in enumerate(segs):
        ln = by_id.get(int(s["id"]), {})
        t0 = 0.0 if i == 0 else float(s["start"])
        t1 = total if i == len(segs) - 1 else float(segs[i + 1]["start"])
        tier = ln.get("provider_tier", "i2v")
        # a hud plate draws only its own plate_text: the stat card already shows `typed`
        clip = clips_dir / f"{int(s['id'])}.mp4" if clips_dir is not None and tier != "hud" else None
        out.append({"id": int(s["id"]), "t0": round(t0, 3), "t1": round(t1, 3), "tier": tier,
                    "archetype": ln.get("shot_archetype", "hud_stat_card"), "typed": ln.get("typed"),
                    "plate": ln.get("plate_text") or "", "clip": clip,
                    "start": float(s["start"]), "end": float(s["end"]), "vo": s.get("vo", "")})
    return out


def beat_at(bs: list[dict], t: float) -> dict | None:
    for b in bs:
        if b["t0"] <= t < b["t1"]:
            return b
    return bs[-1] if bs and t >= bs[-1]["t0"] else None


def phrases(timing: dict, words: int = CAPTION_WORDS) -> list[dict]:
    """Caption phrases of at most `words` words (and about CAPTION_CHARS letters), timed by their share of the line's letters."""
    out = []
    for s in sorted(timing["segments"], key=lambda s: float(s["start"])):
        text = (s.get("caption") or s.get("vo") or "").split()
        if not text:
            continue
        # as few phrases as keep each within `words` words and CAPTION_CHARS letters, the words spread
        # evenly: no orphan of one or two words, and no long phrase the caption box has to shrink
        n = max(-(-len(text) // words), -(-len(" ".join(text)) // CAPTION_CHARS))
        n = min(n, len(text))
        starts = [sum(len(w) + 1 for w in text[:k]) for k in range(len(text) + 1)]
        cuts = [0]
        for i in range(1, n):       # cut at the word start nearest each even share of the letters
            goal = i * starts[-1] / n
            k = min(range(cuts[-1] + 1, len(text) - (n - i) + 1), key=lambda k: abs(starts[k] - goal))
            cuts.append(k)
        cuts.append(len(text))
        chunks = [text[a:b] for a, b in zip(cuts, cuts[1:])]
        letters = [len(re.sub(r"\W", "", " ".join(c))) or 1 for c in chunks]
        t, span = float(s["start"]), float(s["end"]) - float(s["start"])
        for c, n in zip(chunks, letters):
            d = span * n / sum(letters)
            out.append({"line": int(s["id"]), "text": " ".join(c), "t0": round(t, 3), "t1": round(t + d, 3)})
            t += d
    return out


def end_card_window(bs: list[dict]) -> tuple[float, float] | None:
    """(t0, t1) of the end card: the last END_CARD_SECONDS of the last beat."""
    if not bs:
        return None
    last = bs[-1]
    return max(last["t0"], last["t1"] - END_CARD_SECONDS), last["t1"]


def items_at(bs: list[dict], caps: list[dict], t: float, size: tuple[int, int], burned: bool = True,
             end_card: dict | None = None) -> dict:
    """The items_at moment (profiles spec §4.3): screen px, view = the frame."""
    w, h = size
    lay = layout(size)
    items = []
    b = beat_at(bs, t)
    if b is not None:
        kind = "plate" if b["tier"] == "hud" else "clip"
        # the picture moves (a clip plays, a plate pushes in), so its id carries the time
        items.append({"id": f"{kind}-{b['id']}@{t:.2f}", "kind": kind, "role": "backdrop", "text": None,
                      "rect": [0.0, 0.0, float(w), float(h)], "z": -10, "opacity": 1.0})
        if b["typed"] and t >= b["t0"] + CARD_DELAY:
            items.append({"id": f"card-{b['id']}", "kind": "card", "role": "stat", "text": b["typed"],
                          "rect": px(lay["card"], size), "z": 5, "opacity": 1.0})
        if b["archetype"] == "archival_recreation":
            items.append({"id": f"tag-{b['id']}", "kind": "tag", "role": "tag", "text": "RECREATION",
                          "rect": px(lay["tag"], size), "z": 6, "opacity": 1.0})
    win = end_card_window(bs) if end_card else None
    if win and win[0] <= t <= win[1]:
        items.append({"id": "endcard", "kind": "card", "role": "endcard",
                      "text": " · ".join(v for v in end_card.values() if v),
                      "rect": px(lay["endcard"], size), "z": 7, "opacity": 1.0})
    if burned:
        for c in caps:
            if c["t0"] <= t < c["t1"]:
                items.append({"id": f"cap-{c['line']}-{c['t0']}", "kind": "caption", "role": "caption",
                              "text": c["text"], "rect": px(lay["caption"], size), "z": 8, "opacity": 1.0})
    settled = all(abs(t - x["t0"]) > CUT_UNSETTLED for x in bs[1:])
    return {"t": round(t, 3), "size": [w, h], "view": [0, 0, w, h], "settled": settled, "items": items}
