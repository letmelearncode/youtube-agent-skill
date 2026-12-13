"""The outro: a dedicated end slide with its own voice-over, on every video the channel ships.

Every Short and every long video ends on it (owner's rule, 2026-12-09): the channel name, the
YouTube and Instagram handles, and a spoken ask to like, share and subscribe. It is appended after
the story ends, never laid over the last shot, and it is not covered by the "no text on video"
rule (that rule is about captions, stat cards and tags).

The voice line is made once per language and voice with one Gemini TTS call (a fraction of a cent)
and cached in <config_dir>/outro/, so the overnight run (GENVIDEO_NO_SPEND=1) never calls a paid
API: it only reuses the cached line. Appending writes <video>.outro.json beside the video with the
finished file's sha256; the upload check (pipeline.package.ready) refuses a video whose marker is
missing or stale.

    python -m pipeline.outro voice [--language en-IN]      # attended, once: makes the cached line
    python -m pipeline.outro add --episode <slug>          # appends to out/final.mp4 and out/shorts/short*.mp4
    python -m pipeline.outro add --episode <slug> --file out/shorts/short1.mp4
    python -m pipeline.outro slide --size 1080x1920 --out slide.png   # look at the slide
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from pipeline.config import REPO_ROOT, Config, load_config  # noqa: E402

FONT = REPO_ROOT / "packs" / "styles" / "motion2d" / "fonts" / "WorkSans-Bold.ttf"
BG, INK, MUTED, ACCENT, RED = (8, 16, 30), (236, 242, 248), (150, 168, 190), (246, 180, 52), (230, 33, 23)
TARGET_LUFS, TRUE_PEAK = -13.0, -1.0
LEAD_S, TAIL_S = 0.35, 0.9          # silence before the line, and the slide held after it
FADE_S = 0.3


class OutroError(Exception):
    pass


# ---------------------------------------------------------------- the line
def line(cfg: Config) -> str:
    """The spoken ask. Names the channel when config has one."""
    name = cfg.channel_name.strip()
    sub = f"subscribe to {name}" if name else "subscribe"
    tail = " And follow us on Instagram." if cfg.instagram_handle else ""
    return f"If this made you think, like it, share it, and {sub}.{tail}"


def _config_dir() -> Path:
    return Path(os.environ.get("YT_PIPELINE_CONFIG_DIR", "~/.config/yt-pipeline")).expanduser()


def _voice_name() -> str:
    from pipeline.voice.gemini_tts import default_voice
    return default_voice()


def voice_key(cfg: Config, language: str) -> str:
    return hashlib.sha256(f"{line(cfg)}|{language}|{_voice_name()}".encode()).hexdigest()[:16]


def voice_path(cfg: Config, language: str) -> Path:
    return _config_dir() / "outro" / f"{language}-{voice_key(cfg, language)}.wav"


def make_voice(cfg: Config, language: str, run=subprocess.run) -> Path:
    """The cached outro line for this language and voice; one paid TTS call when it is missing."""
    dest = voice_path(cfg, language)
    if dest.is_file():
        return dest
    if os.environ.get("GENVIDEO_NO_SPEND") == "1":
        raise OutroError(f"no outro voice at {dest}, and GENVIDEO_NO_SPEND=1 forbids the TTS call. "
                         f"Make it once, attended: python -m pipeline.outro voice --language {language}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    txt = dest.with_suffix(".txt")
    txt.write_text(line(cfg) + "\n")
    r = run([sys.executable, "-m", "pipeline.voice.gemini_tts", str(txt), str(dest), "--language", language,
             "--presentation", "short", "--mode", "take"], cwd=str(REPO_ROOT))
    if getattr(r, "returncode", 0) != 0 or not dest.is_file():
        raise OutroError("gemini_tts failed on the outro line")
    return dest


# ---------------------------------------------------------------- the slide
def _font(size: int) -> ImageFont.FreeTypeFont:
    if not FONT.is_file():
        raise OutroError(f"no font at {FONT}")
    return ImageFont.truetype(str(FONT), max(4, int(size)))


def _fit(d: ImageDraw.ImageDraw, text: str, max_w: float, start: int) -> ImageFont.FreeTypeFont:
    size = int(start)
    while size > 8 and d.textlength(text, font=_font(size)) > max_w:
        size -= 2
    return _font(size)


def _yt_icon(d, x, y, s):
    d.rounded_rectangle((x, y + s * 0.15, x + s * 1.4, y + s * 0.85), radius=int(s * 0.2), fill=(255, 0, 0))
    cx, cy = x + s * 0.7, y + s * 0.5
    d.polygon([(cx - s * 0.17, cy - s * 0.2), (cx - s * 0.17, cy + s * 0.2), (cx + s * 0.22, cy)], fill=(255, 255, 255))


def _ig_icon(d, x, y, s):
    w = max(2, int(s * 0.1))
    d.rounded_rectangle((x, y, x + s, y + s), radius=int(s * 0.28), outline=(240, 70, 120), width=w)
    d.ellipse((x + s * 0.27, y + s * 0.27, x + s * 0.73, y + s * 0.73), outline=(240, 70, 120), width=w)
    d.ellipse((x + s * 0.7, y + s * 0.15, x + s * 0.84, y + s * 0.29), fill=(240, 70, 120))


def slide_png(cfg: Config, size: tuple[int, int], out: Path) -> Path:
    """The end slide at any size (9:16 Shorts, 16:9 long videos): channel name, LIKE / SUBSCRIBE /
    SHARE, then the YouTube and Instagram handles with code-drawn icons (no logo files)."""
    w, h = size
    u = min(w, h)                                   # one unit, so 9:16 and 16:9 read the same
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    blocks = []                                     # (height, draw(y))

    def text_block(text, px, fill, icon=None):
        f = _fit(d, text, w * 0.86 - (px * 1.9 if icon else 0), px)
        asc, desc = f.getmetrics()
        hh = asc + desc

        def draw(y):
            ih = hh * 0.8
            iw = ih * (1.4 if icon is _yt_icon else 1.0) if icon else 0
            gap = ih * 0.4 if icon else 0
            x = (w - (iw + gap + d.textlength(text, font=f))) / 2
            if icon:
                icon(d, x, y + (hh - ih) / 2, ih)
            d.text((x + iw + gap, y), text, font=f, fill=fill)
        return hh, draw

    def pills(labels, px):
        f = _font(px)
        pad_x, gap = px * 0.9, px * 0.5
        widths = [d.textlength(t, font=f) + 2 * pad_x for t in labels]
        total = sum(widths) + gap * (len(labels) - 1)
        if total > w * 0.92:                        # shrink to fit narrow frames
            return pills(labels, px * (w * 0.92) / total)
        ph = px * 1.9

        def draw(y):
            x = (w - total) / 2
            asc, desc = f.getmetrics()
            for t, pw in zip(labels, widths):
                fill = RED if t == "SUBSCRIBE" else (255, 255, 255)
                ink = (255, 255, 255) if t == "SUBSCRIBE" else BG
                d.rounded_rectangle((x, y, x + pw, y + ph), radius=int(ph / 2), fill=fill)
                d.text((x + pad_x, y + (ph - asc - desc) / 2), t, font=f, fill=ink)
                x += pw + gap
        return ph, draw

    if cfg.channel_name:
        blocks.append(text_block(cfg.channel_name, u * 0.085, INK))
        blocks.append((u * 0.05, lambda y: None))
    blocks.append(pills(["LIKE", "SUBSCRIBE", "SHARE"], u * 0.042))
    blocks.append((u * 0.075, lambda y: None))
    if cfg.youtube_handle:
        blocks.append(text_block(cfg.youtube_handle, u * 0.05, INK, icon=_yt_icon))
        blocks.append((u * 0.03, lambda y: None))
    if cfg.instagram_handle:
        blocks.append(text_block(cfg.instagram_handle, u * 0.05, INK, icon=_ig_icon))
    total = sum(b[0] for b in blocks)
    y = (h - total) / 2
    d.rectangle((w * 0.42, y - u * 0.06, w * 0.58, y - u * 0.06 + max(3, u // 160)), fill=ACCENT)
    for hh, draw in blocks:
        draw(y)
        y += hh
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return out


# ---------------------------------------------------------------- appending
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def marker(video: Path) -> Path:
    return Path(video).with_suffix(".outro.json")


def has_outro(video: Path) -> bool:
    """True when the video's marker names this exact file (an edit or re-render after it is stale)."""
    m = marker(video)
    if not (Path(video).is_file() and m.is_file()):
        return False
    try:
        return json.loads(m.read_text()).get("sha256") == sha256(Path(video))
    except (OSError, ValueError):
        return False


def _probe(video: Path, run=subprocess.run) -> dict:
    r = run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate",
             "-of", "json", str(video)], capture_output=True, text=True)
    streams = json.loads(r.stdout or "{}").get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        raise OutroError(f"{video}: no video stream")
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {"w": int(v["width"]), "h": int(v["height"]), "fps": v.get("r_frame_rate") or "30/1",
            "audio": a is not None, "rate": int(a.get("sample_rate", 48000)) if a else 48000}


def _seconds(path: Path, run=subprocess.run) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True)
    return float(r.stdout.strip())


def _ff(cmd: list[str], run=subprocess.run) -> None:
    r = run(cmd, capture_output=True, text=True)
    if getattr(r, "returncode", 0) != 0:
        raise OutroError(f"ffmpeg failed: {(getattr(r, 'stderr', '') or '')[-400:]}")


def add(video: Path, cfg: Config, language: str, run=subprocess.run) -> Path:
    """Append the outro to `video` in place and write its marker. A video that already ends on this
    outro (marker current) is left alone, so re-running is safe."""
    video = Path(video).resolve()
    if has_outro(video):
        return video
    voice = make_voice(cfg, language, run)
    info = _probe(video, run)
    w, h, fps, rate = info["w"], info["h"], info["fps"], info["rate"]
    dur = LEAD_S + _seconds(voice, run) + TAIL_S
    with tempfile.TemporaryDirectory(prefix="outro-") as tmp:
        tmp = Path(tmp)
        png = slide_png(cfg, (w, h), tmp / "slide.png")
        seg = tmp / "outro.mp4"
        _ff(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", fps, "-t", f"{dur:.3f}", "-i", str(png),
             "-i", str(voice),
             "-filter_complex",
             f"[0:v]format=yuv420p,fade=t=in:st=0:d={FADE_S}[v];"
             f"[1:a]adelay={int(LEAD_S * 1000)}:all=1,apad,atrim=0:{dur:.3f},"
             f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA=7,aresample={rate},"
             f"aformat=sample_fmts=fltp:channel_layouts=stereo[a]",
             "-map", "[v]", "-map", "[a]", "-r", fps, "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-t", f"{dur:.3f}", str(seg)], run)
        if not info["audio"]:
            raise OutroError(f"{video}: no audio stream to join the outro to")
        joined = tmp / "joined.mp4"
        _ff(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(seg), "-filter_complex",
             f"[0:v]setsar=1,format=yuv420p[v0];[1:v]setsar=1,format=yuv420p[v1];"
             f"[0:a]aresample={rate},aformat=sample_fmts=fltp:channel_layouts=stereo[a0];"
             f"[1:a]aformat=sample_fmts=fltp:channel_layouts=stereo[a1];"
             f"[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]",
             "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(joined)], run)
        shutil.move(str(joined), str(video))
    marker(video).write_text(json.dumps({"sha256": sha256(video), "outro_seconds": round(dur, 3),
                                         "line": line(cfg), "voice": voice.name}, indent=1) + "\n")
    return video


def episode_videos(ep) -> list[Path]:
    """The videos an episode ships: out/final.mp4 (long form) and out/shorts/short*.mp4."""
    out = ep.folder.resolve() / "out"
    vids = [] if ep.standalone_short else [out / "final.mp4"]
    vids += sorted(p for p in (out / "shorts").glob("short*.mp4") if p.stem[5:].isdigit())
    return [v for v in vids if v.is_file()]


def missing(ep) -> list[str]:
    """Problems for the upload check: every shipped video must end on a current outro."""
    return [f"{v.relative_to(ep.folder.resolve())} has no end slide (outro): "
            f"python -m pipeline.outro add --episode {ep.folder.name}"
            for v in episode_videos(ep) if not has_outro(v)]


def language_of(ep) -> str:
    try:
        return ep.profile().language.name
    except Exception:
        return "en-IN"


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.outro", description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("voice", "add", "slide"))
    ap.add_argument("--episode")
    ap.add_argument("--file", action="append", help="add: a video under the episode folder (repeatable)")
    ap.add_argument("--language", default="en-IN")
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--out")
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_config(Path(a.config) if a.config else None)
    try:
        if a.command == "voice":
            p = make_voice(cfg, a.language)
            print(f"ok   {p} ({_seconds(p):.2f}s): {line(cfg)!r}")
            return 0
        if a.command == "slide":
            w, h = (int(x) for x in a.size.lower().split("x"))
            print(f"ok   {slide_png(cfg, (w, h), Path(a.out or 'outro_slide.png'))}")
            return 0
        if not a.episode:                           # the overnight plan: absolute --file paths
            if not a.file:
                raise OutroError("add needs --episode or --file")
            for f in a.file:
                add(Path(f), cfg, a.language)
                print(f"ok   {f}: ends on the outro")
            return 0
        from pipeline.episode import Episode
        ep = Episode.load(cfg, a.episode)
        vids = [ep.folder.resolve() / f for f in a.file] if a.file else episode_videos(ep)
        if not vids:
            raise OutroError(f"{ep.folder.name}: no video to add the outro to")
        lang = language_of(ep)
        for v in vids:
            done = has_outro(v)
            add(v, cfg, lang)
            print(f"ok   {v.relative_to(ep.folder.resolve())}: {'already ends on the outro' if done else 'outro added'}")
        return 0
    except Exception as e:  # noqa: BLE001 - one line for the overnight log
        print(f"outro: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
