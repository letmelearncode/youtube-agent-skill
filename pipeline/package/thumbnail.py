"""Thumbnail: one probe still from the film plus up to three words of text.

Reads meta/thumbnail.json ({"t": seconds, "text": "MAX THREE WORDS"}), renders
a 1280x720 probe still with the cinematic-film renderer, overlays the text in
white condensed caps on a dark bar and saves out/thumbnail.jpg (<= 2 MB).

    python -m pipeline.package.thumbnail --episode <slug>

Triptych layout, for a "who was richer" countdown: two to four portraits side by side, each under one
big number on its own colour, in white with a black outline (the layout the 61K-view reference video
used: $1T, $236B, $90B). No probe still is rendered; the photos come from the episode folder:

    {"layout": "triptych", "panels": [
        {"image": "film/assets/photos/P01.jpg", "text": "$1T", "bg": "#1f5fa8", "focus": [0.5, 0.3]},
        {"image": "film/assets/photos/P02.jpg", "text": "$236B", "bg": "#b3202a"},
        {"image": "film/assets/photos/P03.jpg", "text": "$90B", "bg": "#111111"}]}

Each text is at most 8 characters, each bg a #rrggbb colour, each image a file inside the episode folder.
Use Commons or public-domain portraits: no AI portrait of a real person, no press photo.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline import profile
from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.film import Runner, default_runner

SIZE = (1280, 720)
MAX_BYTES = 2 * 1024 * 1024
MAX_WORDS = 3
PANELS = (2, 4)               # the fewest and most portraits in a triptych
PANEL_CHARS = 8               # the longest number text on a panel
BAND = 190                    # height of the number band above each portrait
GAP = 8                       # the white gap between panels
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_SYSTEM_FONTS = (
    Path("~/Library/Fonts/BebasNeue-Regular.ttf").expanduser(),
    Path("/Library/Fonts/BebasNeue-Regular.ttf"),
    Path("/usr/share/fonts/truetype/bebas-neue/BebasNeue-Regular.ttf"),
)


def _font(project: Path, size: int) -> ImageFont.ImageFont:
    """Bebas Neue from the project's fonts/cond.ttf (get_fonts.py) or the system; else Pillow's default."""
    for path in (project / "fonts" / "cond.ttf", *_SYSTEM_FONTS):
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def _probe_path(project: Path, t: float) -> Path:
    # render.py names stills f"t{ts:07.2f}.png" in <project>/out/probe/
    return project / "out" / "probe" / f"t{t:07.2f}.png"


def _overlay(img: Image.Image, text: str, project: Path) -> Image.Image:
    img = img.convert("RGB").resize(SIZE)
    draw = ImageDraw.Draw(img, "RGBA")
    text = text.upper()
    size = 220
    while size > 40:
        font = _font(project, size)
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        if right - left <= SIZE[0] - 120:
            break
        size -= 10
    w, h = right - left, bottom - top
    pad = 28
    bar_top = SIZE[1] - h - 2 * pad - 60
    draw.rectangle((0, bar_top, SIZE[0], bar_top + h + 2 * pad), fill=(10, 10, 10, 215))
    draw.text(((SIZE[0] - w) // 2 - left, bar_top + pad - top), text, font=font, fill="white")
    return img


def triptych_problems(ep: Episode, spec: dict) -> list[str]:
    """What is wrong with a triptych spec; [] when it can be drawn."""
    panels = spec.get("panels")
    lo, hi = PANELS
    if not isinstance(panels, list) or not lo <= len(panels) <= hi:
        return [f"a triptych needs {lo} to {hi} panels"]
    folder = ep.folder.resolve()
    problems = []
    for i, p in enumerate(panels, 1):
        if not isinstance(p, dict):
            problems.append(f"panel {i}: must be an object with image, text and bg")
            continue
        text = str(p.get("text", "")).strip()
        if not text or len(text) > PANEL_CHARS:
            problems.append(f"panel {i}: text must be 1 to {PANEL_CHARS} characters, got {text!r}")
        if not _HEX.match(str(p.get("bg", ""))):
            problems.append(f"panel {i}: bg must be a #rrggbb colour, got {p.get('bg')!r}")
        image = (folder / str(p.get("image", ""))).resolve()
        if folder not in image.parents:
            problems.append(f"panel {i}: image must be a file inside the episode folder, got {p.get('image')!r}")
        elif not image.is_file():
            problems.append(f"panel {i}: image {p.get('image')!r} not found")
        focus = p.get("focus", [0.5, 0.35])
        if not (isinstance(focus, list) and len(focus) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1
                                                                      for v in focus)):
            problems.append(f"panel {i}: focus must be [x, y] between 0 and 1")
    return problems


def _cover(img: Image.Image, size: tuple[int, int], focus) -> Image.Image:
    """The image scaled to cover `size`, cropped around the focus point (0..1, 0..1)."""
    w, h = size
    s = max(w / img.width, h / img.height)
    big = img.convert("RGB").resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)
    x = min(max(round(focus[0] * big.width - w / 2), 0), big.width - w)
    y = min(max(round(focus[1] * big.height - h / 2), 0), big.height - h)
    return big.crop((x, y, x + w, y + h))


def _triptych(ep: Episode, spec: dict) -> Image.Image:
    problems = triptych_problems(ep, spec)
    if problems:
        raise ValueError("; ".join(problems))
    panels = spec["panels"]
    n = len(panels)
    pw = (SIZE[0] - GAP * (n - 1)) // n
    canvas = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(canvas)
    project = ep.folder / "film"
    # one size for every number, the largest at which all of them fit: unequal sizes read as unequal worth
    size = 150
    while size > 40:
        font = _font(project, size)
        widest = max(draw.textbbox((0, 0), str(p["text"]).strip(), font=font, stroke_width=max(4, size // 9))[2]
                     for p in panels)
        if widest <= pw - 30:
            break
        size -= 6
    font, stroke = _font(project, size), max(4, size // 9)
    for i, p in enumerate(panels):
        x0 = i * (pw + GAP)
        canvas.paste(Image.new("RGB", (pw, SIZE[1]), p["bg"]), (x0, 0))
        with Image.open((ep.folder / p["image"]).resolve()) as src:
            canvas.paste(_cover(src, (pw, SIZE[1] - BAND), p.get("focus", [0.5, 0.35])), (x0, BAND))
        draw.text((x0 + pw / 2, BAND / 2 + 4), str(p["text"]).strip(), font=font, fill="white", anchor="mm",
                  stroke_width=stroke, stroke_fill="black")
    return canvas


def _save(img: Image.Image, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    for quality in (92, 85, 75, 65):
        img.save(out, "JPEG", quality=quality)
        if out.stat().st_size <= MAX_BYTES:
            return out
    raise EpisodeError(f"{out} is still over 2 MB at quality 65")


def make(ep: Episode, cfg: Config, runner: Runner = default_runner) -> Path:
    path = ep.folder / "meta" / "thumbnail.json"
    if not path.is_file():
        raise EpisodeError(f"{path} not found; /yt-package writes it")
    spec = json.loads(path.read_text())
    if spec.get("layout") == "triptych":
        return _save(_triptych(ep, spec), ep.folder / "out" / "thumbnail.jpg")
    if spec.get("layout") not in (None, "probe"):
        raise ValueError(f"unknown thumbnail layout {spec.get('layout')!r}; use 'probe' (the default) or 'triptych'")
    text = str(spec["text"]).strip()
    t = float(spec["t"])
    if not text or len(text.split()) > MAX_WORDS:
        raise ValueError(f"thumbnail text must be 1 to {MAX_WORDS} words, got {text!r}")
    project = ep.folder / "film"
    [(_, probe_cmd)] = profile.load(ep).engine(cfg).probe(project, [t], f"{SIZE[0]}x{SIZE[1]}")
    runner(probe_cmd)
    probe = _probe_path(project, t)
    if not probe.is_file():
        raise EpisodeError(f"render.py did not produce {probe}")
    with Image.open(probe) as src:
        img = _overlay(src, text, project)
    return _save(img, ep.folder / "out" / "thumbnail.jpg")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.package.thumbnail",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        print(make(Episode.load(cfg, args.episode), cfg))
    except (EpisodeError, ValueError) as e:
        print(e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
