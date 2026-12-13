"""Thumbnail: one probe still from the film plus up to three words of text.

Reads meta/thumbnail.json ({"t": seconds, "text": "MAX THREE WORDS"}), renders
a 1280x720 probe still with the cinematic-film renderer, overlays the text in
white condensed caps on a dark bar and saves out/thumbnail.jpg (<= 2 MB).

    python -m pipeline.package.thumbnail --episode <slug>
"""
import argparse
import json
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


def make(ep: Episode, cfg: Config, runner: Runner = default_runner) -> Path:
    path = ep.folder / "meta" / "thumbnail.json"
    if not path.is_file():
        raise EpisodeError(f"{path} not found; /yt-package writes it")
    spec = json.loads(path.read_text())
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
    out = ep.folder / "out" / "thumbnail.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(probe) as src:
        img = _overlay(src, text, project)
    for quality in (92, 85, 75, 65):
        img.save(out, "JPEG", quality=quality)
        if out.stat().st_size <= MAX_BYTES:
            return out
    raise EpisodeError(f"{out} is still over 2 MB at quality 65")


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
