"""Checks on a film project that catch what this pipeline once shipped by mistake.

Two checks, each run in the cinematic venv by a tool in tools/film/ (they need skia and the
plugin's engine), with the plain-Python parts here so they are tested in the pipeline venv:

- glyphs: every character the captions and the scene draw exists in the font that draws it.
  Burned captions run in their own process and never load scene.py, so a font role patched in
  scene.py does not reach them; the rupee sign came out as a box that way (2026-W50).
- frames: on a vertical (Shorts) render, no card, chart or headline runs off the left or right
  edge while the camera is settled. Wide boards rendered at 9:16 clipped exactly that way. The
  check asks the episode's style engine for the items on screen (`items_at`, one JSON line per
  sampled moment) and judges them here, so any style gets the same check.

    python -m pipeline.filmcheck glyphs --episode <slug>
    python -m pipeline.filmcheck frames --episode <slug>      # the spans in meta/shorts.json, 9:16
    python -m pipeline.filmcheck fonts --episode <slug>       # export scene fonts for the captions
    python -m pipeline.filmcheck idle --episode <slug>        # no still stretch over 4 s while the voice runs
    python -m pipeline.filmcheck safe --episode <slug> [--size 1920x1080]   # heroes and numbers out of the UI zones

`fonts` and `glyphs` run the episode's style's own tool (CHECK_TOOLS): the documentary's tools in
tools/film/, motion2d's `fonts` and `texts --check` (every string the film draws, runtime ones
included). `frames`, `idle` and `safe` read the style engine's `items_at` and judge here, so they
work for any style. `idle` samples the whole film every 0.5 s; `safe` samples the Shorts spans at
9:16 (top 14%, bottom 30%, right 12% are YouTube's UI) and the whole film at 16:9 (the bottom 26%
caption band). Only heroes (an item flagged `hero`) and numbers (text with a digit) count for
`safe`, plus any role in the pack's `[safe_zone] checked_roles`; role "backdrop" and role "tag"
items (the Shorts kit's section and status tags) never do. The 9:16 zones come from the style
pack's `[safe_zone]` table when it has one.

`fonts` first copies the fonts of the episode's language pack (packs/languages/<L>/fonts/, one
file per role, e.g. body.ttf) into film/fonts/, then exports the scene's roles; a pack with no
fonts (en-IN) leaves film/fonts/ to the scene, as before profiles.

Each prints one line per problem and exits 1 when there is any, 0 when clean, 2 on an error.
"""
import argparse
import ast
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from pipeline.config import REPO_ROOT, Config, load_config

TOOLS = REPO_ROOT / "tools" / "film"
CAPTION_ROLES = {"highlighter": "cond", "clean": "labelm", "paper": "mono", "redbar": "cond"}
SCENE_ROLES = ("cond", "label", "labelm", "mono", "serif")
H_TOLERANCE = 0.04     # an item may overhang a side by 4% of its own width before it counts as clipped
MIN_VISIBLE = 0.15     # less of an item than this in view is a neighbour's edge, not a clipped item
SETTLED_SPEED = 12.0   # 4K screen px per frame: above this the camera is mid-move and crops are expected


# ---------------------------------------------------------------- text the film draws
def caption_text(timing: dict) -> str:
    """Every caption and voice-over string in a timing.json."""
    out = []
    for seg in timing.get("segments", []):
        for key in ("caption", "vo"):
            if isinstance(seg.get(key), str):
                out.append(seg[key])
    return "\n".join(out)


def script_text(script: dict) -> str:
    """Every on-screen string of script.json lines: text, typed and hero."""
    out = []
    for take in script.get("takes", []):
        for line in take.get("lines", []):
            for key in ("text", "typed", "hero"):
                if isinstance(line.get(key), str):
                    out.append(line[key])
    return "\n".join(out)


def scene_literals(source: str) -> str:
    """The string literals in scene.py, docstrings left out (they are never drawn)."""
    tree = ast.parse(source)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docs.add(id(body[0].value))
    return "\n".join(n.value for n in ast.walk(tree)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs)


def missing_chars(text: str, has_glyph) -> list[str]:
    """Sorted distinct non-whitespace characters of text for which has_glyph(char) is false."""
    return sorted({c for c in text if not c.isspace() and not has_glyph(c)})


def describe(chars: list[str]) -> str:
    return " ".join(f"{c!r} (U+{ord(c):04X})" for c in chars)


# ---------------------------------------------------------------- geometry
def view_rect(cx: float, cy: float, zoom: float, width: int, height: int) -> tuple:
    """World rectangle (l, t, r, b) a Renderer of width x height shows at camera (cx, cy, zoom)."""
    k = zoom * width / 3840.0
    hw, hh = width / 2 / k, height / 2 / k
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def centred_rect(x: float, y: float, w: float, h: float) -> tuple:
    return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def h_overflow(item: tuple, view: tuple) -> dict:
    """How far an item runs past the view's left and right edges, as fractions of its width.

    Only items that are at least partly in view count; an item entirely outside is not clipped,
    it is simply elsewhere on the board."""
    l, t, r, b = item
    vl, vt, vr, vb = view
    w = r - l
    if w <= 0 or r <= vl or l >= vr or b <= vt or t >= vb:
        return {}
    out = {}
    if l < vl:
        out["left"] = (vl - l) / w
    if r > vr:
        out["right"] = (r - vr) / w
    return out


def clipped(item: tuple, view: tuple, tolerance: float = H_TOLERANCE,
            min_visible: float = MIN_VISIBLE) -> dict:
    """The sides on which item overhangs the view by more than tolerance.

    An item with less than min_visible of its width in view is a neighbour's edge peeking in,
    not a clipped item, and is ignored."""
    over = h_overflow(item, view)
    if not over or 1 - sum(over.values()) < min_visible:
        return {}
    return {side: f for side, f in over.items() if f > tolerance}


FRAME_STEP = 0.25      # seconds between sampled moments in a Short's span
IDLE_STEP = 0.5        # seconds between sampled moments for idle and 16:9 safe
IDLE_LIMIT = 4.0       # longest still stretch allowed while the voice runs (motion2d spec §2 rule 5)
PORTRAIT_ZONES = {"top": 0.14, "bottom": 0.30, "right": 0.12}    # Shorts UI (motion2d spec §6 item 3)
LANDSCAPE_ZONES = {"bottom": 0.26}                               # the burned caption band


def sample_times(spans: list[dict], step: float = FRAME_STEP) -> list[tuple[int, float]]:
    """(short number, t) for every sampled moment of every span, t0 to t1 inclusive."""
    out = []
    for n, span in enumerate(spans, 1):
        t0, t1 = float(span["t0"]), float(span["t1"])
        k = 0
        while t0 + k * step <= t1 + 1e-9:
            out.append((n, round(t0 + k * step, 3)))
            k += 1
    return out


def frame_problems(samples: list[tuple[int, float]], moments: list[dict]) -> list[str]:
    """One FAIL line per clipped item and Short, at its worst moment, from items_at's JSON lines.

    Moments while the camera moves are skipped, and so are backdrops and items with no rectangle."""
    by_t = {round(float(m["t"]), 3): m for m in moments}
    found: dict = {}
    for n, t in samples:
        m = by_t.get(round(t, 3))
        if m is None or not m.get("settled"):
            continue
        for item in m.get("items", []):
            if item.get("role") == "backdrop" or not item.get("rect"):
                continue
            sides = clipped(tuple(item["rect"]), tuple(m["view"]))
            if not sides:
                continue
            what = f"{item.get('kind', 'item')} {str(item.get('text') or '')[:40]!r}".strip()
            key = (n, what)
            worst = max(sides.values())
            if key not in found or worst > found[key][1]:
                found[key] = (t, worst, "/".join(sorted(sides)))
    return [f"FAIL short {n} at {t:.2f}s: {what} runs off the {sides} edge by {worst:.0%} of its width"
            for (n, what), (t, worst, sides) in sorted(found.items(), key=lambda kv: (kv[0][0], kv[1][0]))]


def voiced_spans(timing: dict) -> list[tuple[float, float]]:
    """(start, end) of every segment of timing.json with words in it."""
    out = []
    for seg in timing.get("segments", []):
        vo = seg.get("vo") or seg.get("caption") or ""
        start, end = seg.get("start"), seg.get("end")
        if isinstance(vo, str) and vo.strip() and isinstance(start, (int, float)) \
                and isinstance(end, (int, float)) and end > start:
            out.append((float(start), float(end)))
    return out


def even_times(duration: float, step: float = IDLE_STEP) -> list[float]:
    n = int(duration / step + 1e-9)
    return [round(k * step, 3) for k in range(n + 1)]


def _signature(m: dict) -> tuple:
    """What a viewer sees change: every item's kind, text, rectangle and opacity, and the camera."""
    items = tuple(sorted((str(i.get("id") or i.get("kind")), str(i.get("text") or ""),
                          tuple(round(float(v), 1) for v in (i.get("rect") or ())),
                          round(float(i.get("opacity", 1.0)), 2))
                         for i in m.get("items", [])))
    return items, tuple(round(float(v), 1) for v in m.get("view", ()))


def idle_stretches(moments: list[dict], voiced: list[tuple[float, float]],
                   limit: float = IDLE_LIMIT) -> list[tuple[float, float]]:
    """(t0, t1) of every stretch longer than limit in which nothing on screen changes and the camera
    holds, counting only the time the voice is running."""
    ms = sorted(moments, key=lambda m: float(m["t"]))
    out = []
    start = None
    for a, b in zip(ms, ms[1:]):
        still = _signature(a) == _signature(b) and a.get("settled", True) and b.get("settled", True)
        if still and start is None:
            start = float(a["t"])
        if (not still or b is ms[-1]) and start is not None:
            end = float(b["t"]) if still else float(a["t"])
            talking = sum(max(0.0, min(end, v1) - max(start, v0)) for v0, v1 in voiced)
            if talking > limit:
                out.append((start, end))
            start = None
    return out


def _counts_for_safe(item: dict, roles: tuple | None = None) -> bool:
    role = item.get("role")
    if role in ("backdrop", "tag") or not item.get("rect"):
        return False
    if role == "caption":
        return roles is not None and "caption" in roles
    if roles is not None and role in roles:
        return True
    return bool(item.get("hero")) or any(ch.isdigit() for ch in str(item.get("text") or ""))


def pack_zones(style) -> tuple[dict, tuple | None]:
    """The style pack's [safe_zone] (top/bottom/right fractions, checked_roles), else the defaults."""
    table = style.get("safe_zone") if style is not None else None
    if not isinstance(table, dict):
        return dict(PORTRAIT_ZONES), None
    zones = {k: float(table[k]) for k in ("top", "bottom", "right") if isinstance(table.get(k), (int, float))}
    roles = table.get("checked_roles")
    return zones or dict(PORTRAIT_ZONES), tuple(roles) if isinstance(roles, list) else None


def safe_problems(moments: list[dict], zones: dict, label=lambda t: f"{t:.2f}s",
                  roles: tuple | None = None) -> list[str]:
    """One FAIL line per hero or number that reaches into a UI zone while the camera is settled.

    zones: fractions of the view, e.g. {"top": 0.14, "bottom": 0.30, "right": 0.12}; roles: item
    roles that always count (a pack's checked_roles), besides heroes and numbers."""
    found: dict = {}
    for m in sorted(moments, key=lambda m: float(m["t"])):
        if not m.get("settled"):
            continue
        vl, vt, vr, vb = (float(v) for v in m["view"])
        w, h = vr - vl, vb - vt
        for item in m.get("items", []):
            if not _counts_for_safe(item, roles):
                continue
            l, t, r, b = (float(v) for v in item["rect"])
            if r <= vl or l >= vr or b <= vt or t >= vb:
                continue
            hit = []
            if "top" in zones and t < vt + zones["top"] * h:
                hit.append("top")
            if "bottom" in zones and b > vb - zones["bottom"] * h:
                hit.append("bottom")
            if "right" in zones and r > vr - zones["right"] * w:
                hit.append("right")
            what = f"{item.get('kind', 'item')} {str(item.get('text') or item.get('id') or '')[:40]!r}".strip()
            if hit and what not in found:
                found[what] = (float(m["t"]), "/".join(hit))
    return [f"FAIL {label(t)}: {what} is in the {zones_hit} safe zone"
            for what, (t, zones_hit) in sorted(found.items(), key=lambda kv: kv[1][0])]


# ---------------------------------------------------------------- running the tools
def tool_cmd(cfg: Config, tool: str, project: Path, *args: str) -> list[str]:
    """The command that runs tools/film/<tool> in the cinematic venv against film/."""
    path = TOOLS / tool
    if not path.is_file():
        raise FileNotFoundError(f"film tool not found: {path}")
    return [str(cfg.cinematic_python), str(path), "--project", str(project),
            "--plugin", str(cfg.plugin_dir / "scripts"), *args]


def copy_pack_fonts(ep) -> list[str]:
    """Copy the episode's language-pack fonts into film/fonts/; the names copied ([] for none)."""
    src = ep.profile().language.folder / "fonts"
    if not src.is_dir():
        return []
    dest = ep.folder / "film" / "fonts"
    copied = []
    for f in sorted(src.iterdir()):
        if f.suffix.lower() in (".ttf", ".otf"):
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest / f.name)
            copied.append(f.name)
    return copied


def _run(cmd: list[str]) -> int:
    return subprocess.run(cmd).returncode


def _capture(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    return proc.returncode, proc.stdout


CHECK_TOOLS = {
    # style -> check -> how to build the command: ("tool", tools/film script) or ("motion2d", cli args)
    "documentary": {"fonts": ("tool", "export_fonts.py"), "glyphs": ("tool", "check_glyphs.py")},
    "motion2d": {"fonts": ("motion2d", "fonts"), "glyphs": ("motion2d", "texts", "--check")},
    "genvideo": {"fonts": ("genvideo", "fonts"), "glyphs": ("genvideo", "glyphs")},
}


def check_cmd(ep, cfg: Config, check: str) -> list[str]:
    """The episode's style's command for the fonts or glyphs check."""
    from pipeline import profile
    style = profile.load(ep).style.name
    film = ep.folder.resolve() / "film"
    try:
        how = CHECK_TOOLS[style][check]
    except KeyError:
        raise ValueError(f"style {style!r} has no {check} check yet") from None
    if how[0] == "tool":
        return tool_cmd(cfg, how[1], film)
    if how[0] == "genvideo":      # the pipeline venv: genvideo is Pillow and ffmpeg only
        return [sys.executable, str(REPO_ROOT / "pipeline" / "genvideo" / "cli.py"), how[1], "--project", str(film)]
    python = cfg.motion2d_python or cfg.cinematic_python
    return [str(python), str(REPO_ROOT / "motion2d" / "cli.py"), how[1], "--project", str(film), *how[2:]]


def _moments(ep, cfg: Config, times: list[float], size: str, capture) -> list[dict] | None:
    """items_at's JSON lines for the given moments, or None (with a message) when the tool fails."""
    from pipeline import profile
    engine = profile.load(ep).engine(cfg)
    [(_, cmd)] = engine.items_at(ep.folder.resolve() / "film", times, size)
    code, out = capture(cmd)
    if code != 0:
        print(f"items_at failed (exit {code}): {shlex.join(cmd)}")
        return None
    return [json.loads(line) for line in out.splitlines() if line.strip().startswith("{")]


def _timing(ep) -> dict:
    path = ep.folder / "film" / "audio" / "timing.json"
    if not path.is_file():
        raise FileNotFoundError(f"no {path}: build the narration first")
    return json.loads(path.read_text())


def idle(ep, cfg: Config, size: str = "1920x1080", capture=_capture) -> int:
    timing = _timing(ep)
    times = even_times(float(timing["total_duration"]))
    moments = _moments(ep, cfg, times, size, capture)
    if moments is None:
        return 2
    stretches = idle_stretches(moments, voiced_spans(timing))
    for t0, t1 in stretches:
        print(f"FAIL {t0:.1f}-{t1:.1f}s: nothing moves for {t1 - t0:.1f}s while the voice runs")
    if not stretches:
        print(f"ok   no still stretch over {IDLE_LIMIT:g}s while the voice runs ({len(times)} moments)")
    return 1 if stretches else 0


def safe(ep, cfg: Config, size: str, capture=_capture) -> int:
    from pipeline import profile
    w, h = (int(v) for v in size.lower().split("x"))
    roles = None
    if h > w and ep.standalone_short:      # the whole film is the Short
        zones, roles = pack_zones(profile.load(ep).style)
        times = even_times(float(_timing(ep)["total_duration"]))
    elif h > w:
        spans_path = ep.folder.resolve() / "meta" / "shorts.json"
        if not spans_path.is_file():
            print(f"no {spans_path}: write the Shorts spans first (/yt-shorts)")
            return 2
        samples = sample_times(json.loads(spans_path.read_text()))
        zones, roles = pack_zones(profile.load(ep).style)
        times = [t for _, t in samples]
    else:
        times, zones = even_times(float(_timing(ep)["total_duration"])), LANDSCAPE_ZONES
    moments = _moments(ep, cfg, times, size, capture)
    if moments is None:
        return 2
    problems = safe_problems(moments, zones, roles=roles)
    for line in problems:
        print(line)
    if not problems:
        print(f"ok   no hero or number in the {'/'.join(zones)} safe zone(s) at {size}")
    return 1 if problems else 0


def frames(ep, cfg: Config, size: str, capture=_capture) -> int:
    """The frames check through the episode's style engine; prints the result, returns the exit code."""
    spans_path = ep.folder.resolve() / "meta" / "shorts.json"
    if not spans_path.is_file():
        print(f"no {spans_path}: write the Shorts spans first (/yt-shorts)")
        return 2
    spans = json.loads(spans_path.read_text())
    samples = sample_times(spans)
    moments = _moments(ep, cfg, [t for _, t in samples], size, capture)
    if moments is None:
        return 2
    problems = frame_problems(samples, moments)
    for line in problems:
        print(line)
    if not problems:
        print(f"ok   {len(spans)} Short span(s) at {size}: nothing clipped while the camera is settled")
    return 1 if problems else 0


def main(argv: list[str] | None = None, run=_run, capture=_capture) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.filmcheck", description=__doc__.split("\n")[0])
    ap.add_argument("check", choices=("glyphs", "frames", "fonts", "idle", "safe"))
    ap.add_argument("--episode", required=True)
    ap.add_argument("--size", help="frames and safe: the size to check (frames default 1080x1920, "
                                   "safe 1080x1920; idle 1920x1080)")
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    from pipeline.episode import Episode, EpisodeError
    try:
        ep = Episode.load(cfg, args.episode)
    except EpisodeError as e:
        print(e)
        return 2
    try:
        if args.check == "glyphs":
            cmd = check_cmd(ep, cfg, "glyphs")
        elif args.check == "fonts":
            copied = copy_pack_fonts(ep)
            if copied:
                print(f"language pack fonts: {', '.join(copied)}")
            cmd = check_cmd(ep, cfg, "fonts")
        elif args.check == "idle":
            return idle(ep, cfg, args.size or "1920x1080", capture)
        elif args.check == "safe":
            return safe(ep, cfg, args.size or "1080x1920", capture)
        else:
            return frames(ep, cfg, args.size or "1080x1920", capture)
    except (FileNotFoundError, EpisodeError, ValueError) as e:
        print(e)
        return 2
    return run(cmd)


if __name__ == "__main__":
    sys.exit(main())
