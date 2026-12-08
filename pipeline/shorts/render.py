"""Vertical 9:16 Shorts cut from an episode's finished film.

Reads meta/shorts.json, a list of {"t0": s, "t1": s, "hook": text} written by
/yt-shorts. Every span must be 15-180 s long and lie inside the film
(0 <= t0 < t1 <= film/audio/timing.json "total_duration"); all spans are
validated before anything renders. Each Short is rendered by the style's
engine (1080x1920) to out/shorts/shortN_raw.mp4, then one ffmpeg pass overlays
the hook card (a Pillow-drawn PNG, no drawtext needed) in the lower third for the first 2 s and writes out/shorts/shortN.mp4.
Finished Shorts are recorded in state.json progress ("short1", ...), so a
re-run resumes.

    python -m pipeline.shorts.render --episode SLUG [--dry-run] [--config PATH]

--dry-run prints the commands and runs nothing. The vertical size is 1080x1920,
or WxH swapped when env YTP_TEST_SIZE=WxH is set.
"""
import argparse
import json
import math
import shlex
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline import profile
from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.film import Runner, default_runner

# "native": the plugin renders 1080x1920 itself (scene.py reframes for portrait).
# "crop":   render 1920x1080, then blurred-background letterbox to 1080x1920.
# Set from the spike, see docs/specs/notes/shorts-spike.md.
MODE = "native"

MIN_LEN, MAX_LEN = 15.0, 180.0   # YouTube's 3-minute Shorts limit (genvideo spec §7.1)
EPS = 1e-6  # float slack: 16.4 - 1.4 is 14.999999999999998, not 15
HOOK_SECONDS = 2.0
# The hook card's centre, as a fraction of the frame height. Dead centre lands on the board's own
# content (a photo label, a document footer); 0.68 sits below it and above the Shorts UI at the bottom.
HOOK_Y = 0.68
FALLBACK_FONT = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
_MIX = "audio/mix.m4a"


def validate_spans(spans: list[dict], film_len: float) -> list[str]:
    """Every problem with the spans, one message each; empty list means all valid."""
    problems = []
    for n, span in enumerate(spans, 1):
        t0, t1 = span.get("t0"), span.get("t1")
        hook = span.get("hook")
        if not all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in (t0, t1)):
            problems.append(f"short {n}: t0 and t1 must be numbers (seconds)")
        else:
            if t0 < 0:
                problems.append(f"short {n}: t0 {t0:g} is before the film start (limit: t0 >= 0)")
            if t1 <= t0:
                problems.append(f"short {n}: t1 {t1:g} must be after t0 {t0:g} (limit: t0 < t1)")
            else:
                length = t1 - t0
                if length < MIN_LEN - EPS:
                    problems.append(f"short {n}: {length:g} s is too short (limit: at least {MIN_LEN:g} s)")
                if length > MAX_LEN + EPS:
                    problems.append(f"short {n}: {length:g} s is too long (limit: at most {MAX_LEN:g} s)")
            if t1 > film_len + EPS:
                problems.append(f"short {n}: t1 {t1:g} is past the end of the film "
                                f"(limit: t1 <= {film_len:g} s)")
        if not isinstance(hook, str) or not hook.strip():
            problems.append(f"short {n}: hook must be non-empty text")
    return problems


def film_length(ep: Episode) -> float:
    path = ep.folder / "film" / "audio" / "timing.json"
    try:
        return float(json.loads(path.read_text())["total_duration"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise EpisodeError(f"cannot read the film length from {path}: {e!r}") from e


def load_spans(ep: Episode) -> list[dict]:
    path = ep.folder / "meta" / "shorts.json"
    if not path.is_file():
        raise EpisodeError(f"{path} is missing; run /yt-shorts to write it")
    try:
        spans = json.loads(path.read_text())
    except ValueError as e:
        raise EpisodeError(f"{path} is not valid JSON: {e}") from e
    if not isinstance(spans, list) or not spans or not all(isinstance(s, dict) for s in spans):
        raise EpisodeError(f'{path} must be a non-empty list of {{"t0", "t1", "hook"}} objects')
    return spans


def vertical_size() -> str:
    """1080x1920 by default; under YTP_TEST_SIZE=WxH, the same size with width and height swapped."""
    return _swap(_landscape_size())


def _landscape_size() -> str:
    from pipeline.overnight import render_size  # lazy: overnight imports this module
    return render_size()


def _swap(size: str) -> str:
    w, h = size.split("x")
    return f"{h}x{w}"


def _font_path(ep: Episode) -> Path:
    fonts = sorted((ep.folder / "film" / "fonts").glob("*.[ot]tf"))
    return fonts[0] if fonts else FALLBACK_FONT


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """Greedy word wrap so every line is at most max_w pixels wide (a single long word stays whole)."""
    lines: list[str] = []
    for word in text.split():
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(trial, font=font) <= max_w:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


def write_hook_card(hook: str, font_path: Path, frame_w: int, out: Path) -> None:
    """Hook text as a transparent RGBA PNG, white with a black outline, at most 90% of frame_w wide."""
    max_w = int(frame_w * 0.9)
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    size = max(frame_w // 12, 12)
    while True:
        font = ImageFont.truetype(str(font_path), size)
        stroke = max(size // 12, 1)
        lines = _wrap(draw, hook.strip(), font, max_w - 2 * stroke)
        if size <= 12 or all(draw.textlength(ln, font=font) <= max_w - 2 * stroke for ln in lines):
            break
        size -= 4  # a single word too wide even on its own line: shrink
    text = "\n".join(lines)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), text, font=font, stroke_width=stroke,
                                                       spacing=size // 4, align="center")
    img = Image.new("RGBA", (min(math.ceil(right - left), max_w) + 2, math.ceil(bottom - top) + 2), (0, 0, 0, 0))
    ImageDraw.Draw(img).multiline_text((1 - left, 1 - top), text, font=font, fill="white", stroke_width=stroke,
                                       stroke_fill="black", spacing=size // 4, align="center")
    img.save(out)


def _commands(ep: Episode, cfg: Config, n: int, span: dict) -> list[list[str]]:
    """The render.py command and the ffmpeg hook pass for short number n."""
    project = ep.folder.resolve() / "film"
    shorts = ep.folder.resolve() / "out" / "shorts"
    raw, final, card = shorts / f"short{n}_raw.mp4", shorts / f"short{n}.mp4", shorts / f"short{n}_hook.png"
    vw, vh = (int(v) for v in vertical_size().split("x"))
    size = vertical_size() if MODE == "native" else _landscape_size()
    engine = profile.load(ep).engine(cfg)
    [(_, render)] = engine.render(project, raw, size, t0=float(span["t0"]), t1=float(span["t1"]), audio=_MIX)
    burn = f"overlay=(W-w)/2:H*{HOOK_Y:g}-h/2:enable='lt(t,{HOOK_SECONDS:g})'"

    if MODE == "native":
        graph = f"[0:v][1:v]{burn}[v]"
    else:
        graph = (f"[0:v]split[a][b];"
                 f"[a]scale={vw}:{vh}:force_original_aspect_ratio=increase,crop={vw}:{vh},boxblur=30:5[bg];"
                 f"[b]scale={vw}:-2[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2[base];[base][1:v]{burn}[v]")
    ffmpeg = ["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-i", str(card),
              "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
              "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", str(final)]
    return [render, ffmpeg]


def render_all(ep: Episode, cfg: Config, runner: Runner = default_runner) -> list[Path]:
    """Render every Short in meta/shorts.json; returns out/shorts/short1.mp4..shortN.mp4.

    Validates all spans first. Shorts already in ep.progress with a file on disk are skipped.
    """
    spans = load_spans(ep)
    problems = validate_spans(spans, film_length(ep))
    if problems:
        raise EpisodeError("invalid meta/shorts.json:\n  " + "\n  ".join(problems))
    shorts = ep.folder.resolve() / "out" / "shorts"
    shorts.mkdir(parents=True, exist_ok=True)
    width = int(vertical_size().split("x")[0])
    outputs = []
    for n, span in enumerate(spans, 1):
        final = shorts / f"short{n}.mp4"
        outputs.append(final)
        if f"short{n}" in ep.progress and final.is_file():
            continue
        write_hook_card(span["hook"], _font_path(ep), width, shorts / f"short{n}_hook.png")
        for command in _commands(ep, cfg, n, span):
            runner(command)
        (shorts / f"short{n}_raw.mp4").unlink(missing_ok=True)
        ep.mark_progress(f"short{n}")
    return outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.shorts.render",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True, help="slug or folder name")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        if args.dry_run:
            spans = load_spans(ep)
            problems = validate_spans(spans, film_length(ep))
            if problems:
                raise EpisodeError("invalid meta/shorts.json:\n  " + "\n  ".join(problems))
            for n, span in enumerate(spans, 1):
                for command in _commands(ep, cfg, n, span):
                    print(shlex.join(command))
            return 0
        paths = render_all(ep, cfg)
    except (EpisodeError, FileNotFoundError) as e:
        print(e)
        return 1
    for p in paths:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
