"""The genvideo NLE (spec §4): render, probe, strip, captions, and the fonts and glyphs checks.

This ffmpeg has neither drawtext nor subtitles, so every piece of text (stat cards, the RECREATION
tag, hud plates, captions) is a PNG drawn with Pillow and laid over the picture with
`overlay=enable='between(t,a,b)'`.

render: each beat becomes a segment at the render size: a clip is time-fitted to its window (sped
or slowed within 0.85x-1.15x; trimmed when longer; its last frame held when still too short) and
cropped to fill the frame (never letterboxed); a hud beat is a code-drawn plate with a slow push-in.
Clip audio is always dropped. The segments are joined, the cards and tags laid over, and the
narration mix muxed in.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline.genvideo import FPS, GenVideoError, PACK_DIR, REPO_ROOT, load_script, load_timing
from pipeline.genvideo import timeline as TL

SPEED = (0.85, 1.15)
NAVY, INK, ACCENT, GRID = (14, 26, 46), (236, 242, 248), (246, 180, 52), (40, 62, 94)
ROLE_FILES = {"caption": "BricolageGrotesque-Bold.ttf", "label": "WorkSans-Bold.ttf"}
FONT_SRC = REPO_ROOT / "packs" / "styles" / "motion2d" / "fonts"


# ---------------------------------------------------------------- fonts
def ensure_fonts(project: Path) -> list[str]:
    """film/fonts/<role>.ttf for caption and label: the language pack's (copied by filmcheck fonts)
    when present, else the shared OFL faces. Returns what it copied."""
    dest = Path(project) / "fonts"
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for role, name in ROLE_FILES.items():
        f = dest / f"{role}.ttf"
        if not f.is_file():
            src = FONT_SRC / name
            if not src.is_file():
                raise GenVideoError(f"no font for {role}: {src} is missing")
            shutil.copyfile(src, f)
            copied.append(f.name)
    return copied


def font(project: Path, role: str, size: int) -> ImageFont.FreeTypeFont:
    path = Path(project) / "fonts" / f"{role}.ttf"
    if not path.is_file():
        raise GenVideoError(f"no {path}: run the fonts check (python -m pipeline.filmcheck fonts)")
    return ImageFont.truetype(str(path), size)


def missing_glyphs(fnt: ImageFont.FreeTypeFont, text: str) -> list[str]:
    """Characters the font draws as its .notdef box (compared with a private-use code point)."""
    def ink(ch: str) -> bytes:
        im = Image.new("L", (fnt.size * 3, fnt.size * 3), 0)
        ImageDraw.Draw(im).text((fnt.size, fnt.size // 2), ch, font=fnt, fill=255)
        return im.tobytes()

    tofu = ink("\ue000")
    out = []
    for ch in sorted(set(text)):
        if ch.isspace() or ch in out:
            continue
        if ink(ch) == tofu:
            out.append(ch)
    return out


def all_texts(project: Path) -> list[tuple[str, str]]:
    """(role, text) for every string genvideo draws."""
    script, timing = load_script(project), load_timing(project)
    out = [("caption", c["text"]) for c in TL.phrases(timing)]
    for b in TL.beats(script, timing):
        if b["typed"]:
            out.append(("label", b["typed"]))
        if b["tier"] == "hud" and b["plate"]:
            out.append(("label", b["plate"]))
        if b["archetype"] == "archival_recreation":
            out.append(("label", "RECREATION"))
    return out


def glyph_problems(project: Path) -> list[str]:
    out = []
    for role, text in all_texts(project):
        miss = missing_glyphs(font(project, role, 48), text)
        if miss:
            cps = " ".join(f"U+{ord(c):04X}" for c in miss)
            out.append(f"{role} text {text!r}: no glyph for {''.join(miss)!r} ({cps}) in fonts/{role}.ttf")
    return out


# ---------------------------------------------------------------- drawing
def _fit(draw, text, fnt_for, max_w, start):
    size = max(4, start)
    while size > 4:
        f = fnt_for(size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 1 if size <= 14 else 2
    return fnt_for(4)


def card_png(project: Path, text: str, rect_px, out: Path) -> Path:
    l, t, r, b = rect_px
    w, h = int(r - l), int(b - t)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=int(h * 0.18), fill=(8, 16, 30, 232))
    d.rectangle((0, int(h * 0.15), int(max(4, h * 0.06)), int(h * 0.85)), fill=ACCENT)
    f = _fit(d, text, lambda s: font(project, "label", s), w * 0.86, int(h * 0.5))
    tw = d.textlength(text, font=f)
    asc, desc = f.getmetrics()
    d.text(((w - tw) / 2 + h * 0.04, (h - asc - desc) / 2), text, font=f, fill=INK)
    im.save(out)
    return out


def tag_png(project: Path, text: str, rect_px, out: Path) -> Path:
    l, t, r, b = rect_px
    w, h = int(r - l), int(b - t)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = _fit(d, text, lambda s: font(project, "label", s), max(1, w - h * 0.9), int(h * 0.55))
    tw = d.textlength(text, font=f)
    d.rounded_rectangle((0, 0, min(w - 1, int(tw + h * 0.9)), h - 1), radius=h // 2, fill=(236, 72, 64, 235))
    asc, desc = f.getmetrics()
    d.text((h * 0.45, (h - asc - desc) / 2), text, font=f, fill=(255, 255, 255))
    im.save(out)
    return out


def plate_png(project: Path, text: str, size, out: Path) -> Path:
    """A hud beat's plate: the blueprint navy with a faint grid and the plate text, drawn in code."""
    w, h = size
    im = Image.new("RGB", (w, h), NAVY)
    d = ImageDraw.Draw(im)
    step = max(8, w // 14)
    for x in range(0, w, step):
        d.line((x, 0, x, h), fill=GRID, width=max(1, w // 540))
    for y in range(0, h, step):
        d.line((0, y, w, y), fill=GRID, width=max(1, w // 540))
    if text:
        f = _fit(d, text, lambda s: font(project, "label", s), w * 0.8, int(min(w, h) * 0.11))
        tw = d.textlength(text, font=f)
        d.text(((w - tw) / 2, h * 0.42), text, font=f, fill=INK)
    im.save(out)
    return out


def caption_png(project: Path, text: str, rect_px, out: Path) -> Path:
    l, t, r, b = rect_px
    w, h = int(r - l), int(b - t)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = h * 0.12
    stroke = max(1, h // 60)
    f = _fit(d, text, lambda s: font(project, "caption", s), max(1, w - 2 * pad - 2 * stroke), int(h * 0.42))
    tw = d.textlength(text, font=f)
    asc, desc = f.getmetrics()
    x, y = (w - tw) / 2, (h - asc - desc) / 2
    d.rounded_rectangle((max(0, x - pad), max(0, y - pad * 0.4), min(w - 1, x + tw + pad), min(h - 1, y + asc + desc + pad * 0.4)),
                        radius=int(pad), fill=(0, 0, 0, 150))
    d.text((x, y), text, font=f, fill=INK, stroke_width=stroke, stroke_fill=(0, 0, 0))
    im.save(out)
    return out


# ---------------------------------------------------------------- render
def duration(path: Path, run=subprocess.run) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise GenVideoError(f"cannot read the duration of {path}") from None


def _ff(cmd, run=subprocess.run):
    r = run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise GenVideoError(f"ffmpeg failed: {r.stderr.strip()[-500:]}")


def _cover(size):
    w, h = size
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def fit_plan(clip_s: float, window: float) -> dict:
    """How a clip of clip_s seconds fills a window: speed factor within SPEED, then a held last frame."""
    f = clip_s / window
    speed = min(SPEED[1], max(SPEED[0], f))
    played = clip_s / speed
    return {"speed": round(speed, 4), "hold": round(max(0.0, window - played), 3)}


def segment(project: Path, b: dict, size, out: Path, run=subprocess.run) -> Path:
    window = b["t1"] - b["t0"]
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an"]
    if b["tier"] == "hud":
        png = plate_png(project, b["plate"], size, out.with_suffix(".png"))
        n = max(1, round(window * FPS))
        w, h = size
        _ff(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(png), "-vf",
             f"zoompan=z='min(1+0.0009*on,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={w}x{h}:fps={FPS}",
             "-frames:v", str(n), *enc, str(out)], run)
        return out
    clip = b["clip"]
    if clip is None or not Path(clip).is_file():
        raise GenVideoError(f"beat {b['id']}: no clip at {clip} (make it in the attended clips step)")
    plan = fit_plan(duration(clip, run), window)
    vf = f"setpts=PTS/{plan['speed']},{_cover(size)},fps={FPS}"
    if plan["hold"] > 0:
        vf += f",tpad=stop_mode=clone:stop_duration={plan['hold'] + 0.1:.3f}"
    _ff(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-vf", vf, "-t", f"{window:.3f}", *enc, str(out)], run)
    return out


def overlays(project: Path, bs: list[dict], size, work: Path) -> list[tuple[Path, list[float], float, float]]:
    """(png, rect px, t0, t1) for every card and tag."""
    lay = TL.layout(size)
    out = []
    for b in bs:
        if b["typed"]:
            r = TL.px(lay["card"], size)
            out.append((card_png(project, b["typed"], r, work / f"card_{b['id']}.png"), r, b["t0"] + TL.CARD_DELAY, b["t1"]))
        if b["archetype"] == "archival_recreation":
            r = TL.px(lay["tag"], size)
            out.append((tag_png(project, "RECREATION", r, work / f"tag_{b['id']}.png"), r, b["t0"], b["t1"]))
    return out


def lay_over(video: Path, items, out: Path, audio: Path | None, t0: float | None, t1: float | None,
             run=subprocess.run) -> Path:
    inputs, chain, last = ["-i", str(video)], [], "0:v"
    for i, (png, r, a, b) in enumerate(items, 1):
        inputs += ["-i", str(png)]
        tag = f"v{i}"
        chain.append(f"[{last}][{i}:v]overlay={int(r[0])}:{int(r[1])}:enable='between(t,{a:.3f},{b:.3f})'[{tag}]")
        last = tag
    n = len(items) + 1
    amap = []
    if audio is not None:
        inputs += ["-i", str(audio)]
        amap = ["-map", f"{n}:a", "-c:a", "aac", "-b:a", "256k"]
    vmap = ["-map", f"[{last}]"] if chain else ["-map", "0:v"]
    trim = []
    if t0 is not None:
        trim += ["-ss", f"{t0:.3f}"]
    if t1 is not None:
        trim += ["-to", f"{t1:.3f}"]
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs]
    if chain:
        cmd += ["-filter_complex", ";".join(chain)]
    cmd += [*vmap, *amap, *trim, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-shortest", str(out)]
    _ff(cmd, run)
    return out


def render(project: Path, out: Path, size, t0=None, t1=None, audio=None, run=subprocess.run) -> Path:
    project = Path(project).resolve()
    script, timing = load_script(project), load_timing(project)
    ensure_fonts(project)
    bs = TL.beats(script, timing, project / "assets" / "clips")
    work = project / "out" / "gv"
    work.mkdir(parents=True, exist_ok=True)
    segs = [segment(project, b, size, work / f"seg_{i:03d}.mp4", run) for i, b in enumerate(bs)]
    lst = work / "segments.txt"
    lst.write_text("".join(f"file '{s}'\n" for s in segs))
    joined = work / "timeline.mp4"
    _ff(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)], run)
    audio = Path(audio) if audio else project / "audio" / "mix.m4a"
    audio = audio if audio.is_absolute() else project / audio
    out = Path(out)
    out = out if out.is_absolute() else project / out
    out.parent.mkdir(parents=True, exist_ok=True)
    return lay_over(joined, overlays(project, bs, size, work), out, audio if audio.is_file() else None, t0, t1, run)


def write_srt(project: Path, out: Path) -> Path:
    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    caps = TL.phrases(load_timing(project))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"{i}\n{ts(c['t0'])} --> {ts(c['t1'])}\n{c['text']}\n\n" for i, c in enumerate(caps, 1)))
    return out


def captions(project: Path, out: Path, srt_only=False, video=None, audio=None, run=subprocess.run) -> Path:
    project = Path(project).resolve()
    out = Path(out) if Path(out).is_absolute() else project / out
    if srt_only:
        return write_srt(project, out)
    ensure_fonts(project)
    video = Path(video) if Path(video).is_absolute() else project / video
    audio = Path(audio) if Path(audio).is_absolute() else project / audio
    w, h = (int(v) for v in subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=s=x:p=0", str(video)], capture_output=True, text=True).stdout.strip().split("x"))
    size = (w, h)
    rect = TL.px(TL.layout(size)["caption"], size)
    work = project / "out" / "gv" / "captions"
    work.mkdir(parents=True, exist_ok=True)
    items = [(caption_png(project, c["text"], rect, work / f"c{i:04d}.png"), rect, c["t0"], c["t1"])
             for i, c in enumerate(TL.phrases(load_timing(project)))]
    out.parent.mkdir(parents=True, exist_ok=True)
    return lay_over(video, items, out, audio if audio.is_file() else None, None, None, run)


# ---------------------------------------------------------------- probe and strip
def frame(project: Path, t: float, size, run=subprocess.run) -> Image.Image:
    """The picture at t (before captions), built from the beat's clip or plate plus its overlays."""
    project = Path(project).resolve()
    script, timing = load_script(project), load_timing(project)
    ensure_fonts(project)
    bs = TL.beats(script, timing, project / "assets" / "clips")
    b = TL.beat_at(bs, t)
    if b is None:
        raise GenVideoError(f"no beat at {t}s")
    work = project / "out" / "gv"
    work.mkdir(parents=True, exist_ok=True)
    if b["tier"] == "hud":
        base = Image.open(plate_png(project, b["plate"], size, work / f"plate_{b['id']}.png")).convert("RGB")
        k = min(1.12, 1 + 0.0009 * (t - b["t0"]) * FPS)
        w, h = size
        cw, ch = int(w / k), int(h / k)
        base = base.crop(((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch)).resize(size)
    else:
        clip = b["clip"]
        if clip is None or not Path(clip).is_file():
            raise GenVideoError(f"beat {b['id']}: no clip at {clip}")
        d = duration(clip, run)
        plan = fit_plan(d, b["t1"] - b["t0"])
        # past the clip's end the render holds its last frame: seek a little before the end, since
        # a seek to the very last frame can return nothing
        off = min(max(0.0, d - 0.2), (t - b["t0"]) * plan["speed"])
        png = work / f"probe_src_{b['id']}.png"
        png.unlink(missing_ok=True)
        _ff(["ffmpeg", "-v", "error", "-y", "-ss", f"{off:.3f}", "-i", str(clip), "-frames:v", "1",
             "-vf", _cover(size), str(png)], run)
        if not png.is_file():
            _ff(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.5", "-i", str(clip), "-update", "1",
                 "-vf", _cover(size), str(png)], run)
        if not png.is_file():
            raise GenVideoError(f"beat {b['id']}: could not read a frame of {clip} at {off:.2f}s")
        base = Image.open(png).convert("RGB")
    for png, r, a, z in overlays(project, [b], size, work):
        if a <= t < z:
            im = Image.open(png).convert("RGBA")
            base.paste(im, (int(r[0]), int(r[1])), im)
    return base


def probe(project: Path, times, size, run=subprocess.run) -> list[Path]:
    d = Path(project).resolve() / "out" / "probe"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for t in times:
        p = d / f"t{float(t):07.2f}.png"
        frame(project, float(t), size, run).save(p)
        out.append(p)
    return out


def strip(project: Path, t0: float, t1: float, n: int, size, run=subprocess.run) -> Path:
    ims = [frame(project, t0 + (t1 - t0) * i / max(1, n - 1), size, run) for i in range(n)]
    cols = 4
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), (0, 0, 0))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * w, (i // cols) * h))
    p = Path(project).resolve() / "out" / "probe" / f"strip_{t0:06.2f}_{t1:06.2f}.jpg"
    p.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(p, quality=88)
    return p


def items(project: Path, times, size) -> list[dict]:
    project = Path(project).resolve()
    script, timing = load_script(project), load_timing(project)
    bs = TL.beats(script, timing, project / "assets" / "clips")
    caps = TL.phrases(timing)
    return [TL.items_at(bs, caps, float(t), size) for t in times]


def dumps(moments) -> str:
    return "\n".join(json.dumps(m, ensure_ascii=False) for m in moments)


__all__ = ["render", "captions", "probe", "strip", "items", "glyph_problems", "ensure_fonts", "PACK_DIR"]
