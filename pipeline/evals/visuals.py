"""Still-frame rubric: what code can measure on one probe still, scored 0-100.

Measured per still (pure Pillow, so it runs in the pipeline venv):

- emptiness: the share of the frame that is near the board's background colour and has no
  detail. A sparse scene of bare cards on a slate board scores high here (2026-W50's first take).
- detail: the share of the frame that carries visible detail (photo texture, document rows,
  chart marks) rather than flat board or flat card. The owner's approved rebuild of 2026-W50
  layered cards over dimmed photos; the rejected take put bare cards on a flat board.
- dead_band: the share of rows at the top and bottom of the frame with no detail at all. A
  landscape frame letterboxed into 9:16 over a blurred copy of itself scores high here
  (2026-W50's crop-mode Shorts).
- text_px: the height of the smallest line of text found, in pixels at 1080p (the short side of
  the frame scaled to 1080). Text is found without OCR: glyph-sized blobs of local contrast that
  sit in a row with matching heights and baseline.
- contrast: the lowest WCAG contrast ratio between a text line's ink and the pixels around it.
- glyph_boxes: hollow rectangles sitting in a line of text, the shape a font draws for a
  character it does not have (the rupee sign burned in as a box, 2026-W50).

score() turns these into one number. The thresholds are calibrated against the owner's
rejected and approved stills of 2026-W50 (see pipeline.evals.calibrate); they are not
industry standards. What code cannot judge (is the frame telling the line's story, does the
photo fit) is left to VISUAL_RUBRIC, a prompt for a model that can see images.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import median

from PIL import Image, ImageFilter

WORK_SHORT_SIDE = 540        # analyse at most at 540 px on the short side (960x540 for 16:9)
INK_DELTA = 38               # luma difference from the local mean that counts as ink
BG_DISTANCE = 30             # RGB distance from the background colour that counts as "near"
FLAT_DETAIL = 3.0            # mean |neighbour difference| below which a block has no detail
DETAIL_BLOCKS = 18           # detail coverage: blocks across the short side of the frame
DETAIL_MIN = 3.0             # ... and the mean |neighbour difference| a block needs to count
BAND_DETAIL = 1.6            # mean |neighbour difference| below which a row is dead (blurred)

# score() weights and ranges: (value that scores 0, value that scores 1)
FILL_RANGE = (0.80, 0.30)    # dead share (emptiness or dead band) 80% -> 0, 30% -> 1
DETAIL_RANGE = (0.10, 0.45)  # detail coverage: 10% -> 0, 45% -> 1
TEXT_RANGE = (10.0, 30.0)    # smallest text at 1080p: 10 px -> 0, 30 px -> 1
CONTRAST_RANGE = (1.5, 4.5)  # WCAG ratio: 1.5 -> 0, 4.5 (AA body text) -> 1
WEIGHTS = {"fill": 0.25, "detail": 0.35, "text": 0.15, "contrast": 0.10, "glyphs": 0.15}


@dataclass
class TextLine:
    x: int
    y: int
    w: int
    h: int                  # median glyph height, work pixels
    glyphs: int
    contrast: float


@dataclass
class StillMetrics:
    path: str
    width: int
    height: int
    emptiness: float
    detail: float
    dead_band: float
    text_px: float | None   # smallest text line height at 1080p; None when no text found
    contrast: float | None  # lowest contrast ratio of any text line
    text_lines: int
    glyph_boxes: int
    background: tuple
    components: dict = field(default_factory=dict)
    score: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["background"] = list(self.background)
        return d


# ---------------------------------------------------------------- small helpers
def _clamp01(v: float) -> float:
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def ramp(value: float, lo: float, hi: float) -> float:
    """0 at lo, 1 at hi, linear between (lo may be above hi for 'lower is better')."""
    if hi == lo:
        return 1.0 if value >= hi else 0.0
    return _clamp01((value - lo) / (hi - lo))


def _rel_lum(v: float) -> float:
    c = v / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def contrast_ratio(l1: float, l2: float) -> float:
    """WCAG contrast ratio between two grey levels (0-255)."""
    a, b = _rel_lum(l1), _rel_lum(l2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def work_image(img: Image.Image) -> Image.Image:
    img = img.convert("RGB")
    short = min(img.size)
    if short > WORK_SHORT_SIDE:
        k = WORK_SHORT_SIDE / short
        img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.BILINEAR)
    return img


# ---------------------------------------------------------------- emptiness and dead bands
def background_colour(img: Image.Image) -> tuple:
    """The board colour: the most common colour of a coarse, quantised copy of the frame."""
    small = img.resize((64, max(1, round(64 * img.height / img.width))), Image.BOX)
    bins: dict = {}
    raw = small.tobytes()
    for i in range(0, len(raw), 3):
        p = (raw[i], raw[i + 1], raw[i + 2])
        key = (p[0] // 24, p[1] // 24, p[2] // 24)
        bins.setdefault(key, []).append(p)
    best = max(bins.values(), key=len)
    n = len(best)
    return tuple(round(sum(p[i] for p in best) / n) for i in range(3))


def _block_detail(gray: Image.Image, cols: int, rows: int) -> list[list[float]]:
    """Mean absolute horizontal+vertical neighbour difference per block."""
    w, h = gray.size
    px = gray.load()
    out = []
    for by in range(rows):
        y0, y1 = by * h // rows, (by + 1) * h // rows
        row = []
        for bx in range(cols):
            x0, x1 = bx * w // cols, (bx + 1) * w // cols
            tot = n = 0
            for y in range(y0, max(y0 + 1, y1 - 1)):
                for x in range(x0, max(x0 + 1, x1 - 1)):
                    v = px[x, y]
                    tot += abs(v - px[x + 1, y]) + abs(v - px[x, y + 1])
                    n += 2
            row.append(tot / n if n else 0.0)
        out.append(row)
    return out


def emptiness(img: Image.Image, bg: tuple) -> float:
    """Share of blocks that are near the background colour and carry no detail."""
    cols = 64
    rows = max(1, round(cols * img.height / img.width))
    # detail on a half-size grey copy: film grain averages out, edges of cards and text do not
    gray = img.convert("L").resize((cols * 6, rows * 6), Image.BOX)
    detail = _block_detail(gray, cols, rows)
    colour = img.resize((cols, rows), Image.BOX).load()
    empty = 0
    for y in range(rows):
        for x in range(cols):
            c = colour[x, y]
            dist = ((c[0] - bg[0]) ** 2 + (c[1] - bg[1]) ** 2 + (c[2] - bg[2]) ** 2) ** 0.5
            if dist < BG_DISTANCE and detail[y][x] < FLAT_DETAIL:
                empty += 1
    return empty / (rows * cols)


def detail_coverage(img: Image.Image) -> float:
    """Share of coarse blocks whose grey copy has visible detail (film grain averages out)."""
    short = min(img.size)
    block = 8
    k = DETAIL_BLOCKS * block / short
    cols = max(1, round(img.width * k / block))
    rows = max(1, round(img.height * k / block))
    gray = img.convert("L").resize((cols * block, rows * block), Image.BOX)
    detail = _block_detail(gray, cols, rows)
    return sum(1 for r in detail for d in r if d > DETAIL_MIN) / (rows * cols)


def dead_band(img: Image.Image) -> float:
    """Share of the frame's rows, counted in from the top and bottom edges, with no detail."""
    gray = img.convert("L")
    w = 270
    h = max(1, round(w * img.height / img.width))
    g = gray.resize((w, h), Image.BOX)
    px = g.load()

    def row_detail(y: int) -> float:
        return sum(abs(px[x, y] - px[x + 1, y]) for x in range(w - 1)) / (w - 1)

    top = 0
    while top < h and row_detail(top) < BAND_DETAIL:
        top += 1
    bottom = 0
    while bottom < h - top and row_detail(h - 1 - bottom) < BAND_DETAIL:
        bottom += 1
    # a few dead rows are a vignette, not a band
    band = (top if top > h * 0.04 else 0) + (bottom if bottom > h * 0.04 else 0)
    return band / h


# ---------------------------------------------------------------- text, contrast and boxes
def _components(mask: bytes, w: int, h: int) -> list[dict]:
    """Connected components (8-way) of a 0/255 mask, by unioning runs row to row."""
    parent: list[int] = []

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    runs: list[tuple] = []   # (y, x0, x1, label)
    prev: list[tuple] = []
    for y in range(h):
        row = mask[y * w:(y + 1) * w]
        cur = []
        x = row.find(b"\xff")
        while x != -1:
            end = row.find(b"\x00", x)
            if end == -1:
                end = w
            label = len(parent)
            parent.append(label)
            for (_, px0, px1, pl) in prev:
                if px0 <= end and px1 >= x - 1:      # overlap incl. diagonal
                    a, b = find(pl), find(label)
                    if a != b:
                        parent[b] = a
            cur.append((y, x, end - 1, label))
            x = row.find(b"\xff", end)
        runs.extend(cur)
        prev = cur
    comps: dict = {}
    for (y, x0, x1, label) in runs:
        r = find(label)
        c = comps.get(r)
        if c is None:
            comps[r] = c = {"x0": x0, "x1": x1, "y0": y, "y1": y, "n": 0, "runs": []}
        c["x0"] = min(c["x0"], x0)
        c["x1"] = max(c["x1"], x1)
        c["y1"] = y
        c["n"] += x1 - x0 + 1
        c["runs"].append((y, x0, x1))
    return list(comps.values())


def _glyphs(comps: list[dict], short: int) -> list[dict]:
    out = []
    for c in comps:
        w = c["x1"] - c["x0"] + 1
        h = c["y1"] - c["y0"] + 1
        if h < 4 or h > short * 0.2 or w > h * 2.5 or w * 12 < h:
            continue
        fill = c["n"] / (w * h)
        if not 0.12 <= fill <= 0.95:
            continue
        c["w"], c["h"], c["cx"], c["cy"] = w, h, c["x0"] + w / 2, c["y0"] + h / 2
        out.append(c)
    return out


def _lines(glyphs: list[dict], min_glyphs: int = 4) -> list[list[dict]]:
    """Chains of glyphs left to right with matching heights and baseline."""
    glyphs = sorted(glyphs, key=lambda g: g["x0"])
    used = set()
    lines = []
    for i, g in enumerate(glyphs):
        if i in used:
            continue
        chain = [g]
        last = g
        for j in range(i + 1, len(glyphs)):
            if j in used:
                continue
            o = glyphs[j]
            gap = o["x0"] - last["x1"]
            if gap > last["h"] * 1.6:
                if o["x0"] - last["x1"] > last["h"] * 6:
                    break
                continue
            if gap < -last["w"] * 0.3:
                continue
            ratio = o["h"] / last["h"]
            if not 0.6 <= ratio <= 1.67:
                continue
            if abs(o["y1"] - last["y1"]) > max(2, 0.3 * last["h"]):
                continue
            chain.append(o)
            last = o
        if len(chain) >= min_glyphs:
            hs = [c["h"] for c in chain]
            m = median(hs)
            if sum(abs(x - m) for x in hs) / len(hs) <= 0.3 * m:
                lines.append(chain)
                used.update(k for k, gg in enumerate(glyphs) if any(gg is c for c in chain))
    return lines


def _is_box(c: dict, mask: bytes, w: int) -> bool:
    """A hollow rectangle: all four edges fully inked, the middle mostly empty.

    Real glyphs fail on at least one edge (rounded corners, open sides); a font's missing-glyph
    box does not. Boxes under 10 work pixels high (20 px at 1080p) are too small to tell apart
    from a square letter and are not counted."""
    bw, bh = c["w"], c["h"]
    if bh < 10 or bw < 6 or not 1.0 <= bh / bw <= 2.4:
        return False
    x0, y0, x1, y1 = c["x0"], c["y0"], c["x1"], c["y1"]

    def fill(points) -> float:
        pts = list(points)
        return sum(1 for (x, y) in pts if mask[y * w + x] == 255) / len(pts)

    # an anti-aliased fringe one or two pixels outside the box is not its edge
    for _ in range(2):
        if fill((x, y0) for x in range(x0, x1 + 1)) < 0.5:
            y0 += 1
        if fill((x, y1) for x in range(x0, x1 + 1)) < 0.5:
            y1 -= 1
        if fill((x0, y) for y in range(y0, y1 + 1)) < 0.5:
            x0 += 1
        if fill((x1, y) for y in range(y0, y1 + 1)) < 0.5:
            x1 -= 1
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    if bh < 10 or bw < 6 or not 1.0 <= bh / bw <= 2.4:
        return False

    def best(edges) -> float:
        return max(fill(e) for e in edges)

    edges = (
        best([[(x, y0 + d) for x in range(x0, x1 + 1)] for d in (0, 1)]),
        best([[(x, y1 - d) for x in range(x0, x1 + 1)] for d in (0, 1)]),
        best([[(x0 + d, y) for y in range(y0, y1 + 1)] for d in (0, 1)]),
        best([[(x1 - d, y) for y in range(y0, y1 + 1)] for d in (0, 1)]),
    )
    if min(edges) < 0.95:
        return False
    corners = ((x0, y0), (x1, y0), (x0, y1), (x1, y1))      # square letters round at least one
    if not all(mask[y * w + x] == 255 for x, y in corners):
        return False
    inner = fill((x, y) for y in range(y0 + bh // 4, y1 - bh // 4 + 1)
                 for x in range(x0 + bw // 4, x1 - bw // 4 + 1))
    return inner < 0.6


def _in_text_row(c: dict, glyphs: list[dict]) -> bool:
    """A box only counts when it sits in a row of text: a glyph neighbour of similar height."""
    for o in glyphs:
        if o is not c and 0.6 <= o["h"] / c["h"] <= 1.67 and abs(o["cy"] - c["cy"]) < 0.4 * c["h"] \
                and abs(o["cx"] - c["cx"]) < 3 * c["h"]:
            return True
    return False


def _holds_letters(c: dict, other: list[dict]) -> bool:
    """A highlight behind a word is a filled rectangle with full-height letters of the other
    polarity inside; a missing-glyph box holds nothing that tall. (The darker-than-average
    inside of a light box shows up in the other mask too, but as one blob nearly as wide as the
    box, which a letter is not.)"""
    for o in other:
        if o["x0"] >= c["x0"] and o["x1"] <= c["x1"] and o["y0"] >= c["y0"] and o["y1"] <= c["y1"] \
                and o["h"] >= 0.6 * c["h"] and o["w"] < 0.6 * c["w"] \
                and o["n"] / (o["w"] * o["h"]) <= 0.9:
            return True
    return False


def _dedupe(lines: list) -> list:
    """Drop a line that mostly overlaps a line of higher contrast.

    The gaps between dark letters are themselves light blobs in a row; they overlap the real
    line and have little contrast, so the real line wins."""
    keep = []
    for ln in sorted(lines, key=lambda l: -l.contrast):
        a = ln.w * max(1, ln.h)
        clash = False
        for k in keep:
            ix = min(ln.x + ln.w, k.x + k.w) - max(ln.x, k.x)
            iy = min(ln.y + ln.h * 1.4, k.y + k.h * 1.4) - max(ln.y, k.y)
            if ix > 0 and iy > 0 and ix * iy > 0.4 * min(a, k.w * max(1, k.h)):
                clash = True
                break
        if not clash:
            keep.append(ln)
    return keep


def _line_contrast(chain: list[dict], gray: Image.Image, mask_set: set) -> float:
    px = gray.load()
    gw, gh = gray.size
    x0 = max(0, min(c["x0"] for c in chain) - 2)
    x1 = min(gw - 1, max(c["x1"] for c in chain) + 2)
    y0 = max(0, min(c["y0"] for c in chain) - 2)
    y1 = min(gh - 1, max(c["y1"] for c in chain) + 2)
    ink, other = [], []
    for c in chain:
        for (y, a, b) in c["runs"]:
            for x in range(a, b + 1):
                ink.append(px[x, y])
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1, 2):
            if (x, y) not in mask_set:
                other.append(px[x, y])
    if not ink or not other:
        return 1.0
    return contrast_ratio(median(ink), median(other))


def text_and_boxes(img: Image.Image) -> tuple[list[TextLine], int, float]:
    """Text lines (with contrast) and glyph boxes found in a work-size image.

    Returns (lines, boxes, scale) where scale converts work pixels to 1080p pixels."""
    gray = img.convert("L")
    w, h = gray.size
    short = min(w, h)
    blur = gray.filter(ImageFilter.BoxBlur(max(3, short // 40)))
    g, b = gray.tobytes(), blur.tobytes()
    light = bytes(255 if g[i] > b[i] + INK_DELTA else 0 for i in range(len(g)))
    dark = bytes(255 if g[i] < b[i] - INK_DELTA else 0 for i in range(len(g)))
    lines: list[TextLine] = []
    boxes = 0
    masks = (light, dark)
    glyph_sets = [_glyphs(_components(m, w, h), short) for m in masks]
    for k, mask in enumerate(masks):
        glyphs = glyph_sets[k]
        for chain in _lines(glyphs):
            pts = {(x, y) for c in chain for (y, a, bb) in c["runs"] for x in range(a, bb + 1)}
            lx0 = min(c["x0"] for c in chain)
            ly0 = min(c["y0"] for c in chain)
            lines.append(TextLine(lx0, ly0, max(c["x1"] for c in chain) - lx0 + 1,
                                  int(median(c["h"] for c in chain)), len(chain),
                                  round(_line_contrast(chain, gray, pts), 2)))
        for c in glyphs:
            if _is_box(c, mask, w) and _in_text_row(c, glyphs) \
                    and not _holds_letters(c, glyph_sets[1 - k]):
                boxes += 1
    return _dedupe(lines), boxes, 1080 / short


# ---------------------------------------------------------------- one still
def score(m: StillMetrics) -> tuple[float, dict]:
    dead = max(m.emptiness, m.dead_band)
    comp = {
        "fill": ramp(dead, *FILL_RANGE),
        "detail": ramp(m.detail, *DETAIL_RANGE),
        "text": ramp(m.text_px, *TEXT_RANGE) if m.text_px is not None else 1.0,
        "contrast": ramp(m.contrast, *CONTRAST_RANGE) if m.contrast is not None else 1.0,
        "glyphs": 0.0 if m.glyph_boxes else 1.0,
    }
    total = sum(WEIGHTS[k] * v for k, v in comp.items()) * 100
    return round(total, 1), {k: round(v, 3) for k, v in comp.items()}


def measure(img: Image.Image, path: str = "") -> StillMetrics:
    w0, h0 = img.size
    work = work_image(img)
    bg = background_colour(work)
    lines, boxes, scale = text_and_boxes(work)
    # captions and headlines are a few lines; ignore lines whose glyphs are mostly 2 px blobs
    real = [ln for ln in lines if ln.h * scale >= 6]
    m = StillMetrics(
        path=path, width=w0, height=h0,
        emptiness=round(emptiness(work, bg), 3),
        detail=round(detail_coverage(work), 3),
        dead_band=round(dead_band(work), 3),
        text_px=round(min(ln.h for ln in real) * scale, 1) if real else None,
        contrast=round(min(ln.contrast for ln in real), 2) if real else None,
        text_lines=len(real), glyph_boxes=boxes, background=bg)
    m.score, m.components = score(m)
    return m


def measure_file(path: Path) -> StillMetrics:
    with Image.open(path) as img:
        return measure(img, str(path))


VISUAL_RUBRIC = """\
You are judging one still from a narrated business case-study film (a faceless channel). The
owner rejects frames that look sparse or cheap and approves frames that look like a dense,
designed evidence board. Score each criterion 1-5 and give one sentence of evidence for each.

1. density: Is the frame full? Layered over a dimmed photo, real document rows, data with
   labels: 5. Bare cards or a lone number on an empty slate board: 1.
2. story: Does what is on screen show what the narration line says (given below)? 5 = the key
   number or claim of the line is the visual focus; 1 = unrelated or generic.
3. legibility: Would every number and word be readable on a phone held upright? Anything under
   roughly 2% of the frame height is a 2 at best.
4. integrity: Every symbol drawn (no empty boxes in place of a character such as the rupee
   sign), nothing overlapping, nothing cut off by the frame edge, no blurred bands above or
   below the picture. Any one of these failures is a 1.
5. craft: Would this frame pass for a professional explainer channel's? 5 = yes; 1 = a slide.

Narration line: {line}

Reply as JSON only: {{"density": n, "story": n, "legibility": n, "integrity": n, "craft": n,
"evidence": {{"density": "...", "story": "...", "legibility": "...", "integrity": "...",
"craft": "..."}}}}
"""


def model_score(reply: dict) -> float | None:
    """A 0-100 score from a model's rubric reply (the five criteria, 1-5 each)."""
    keys = ("density", "story", "legibility", "integrity", "craft")
    try:
        vals = [float(reply[k]) for k in keys]
    except (KeyError, TypeError, ValueError):
        return None
    if any(not 1 <= v <= 5 for v in vals):
        return None
    return round(sum(v - 1 for v in vals) / (4 * len(vals)) * 100, 1)
