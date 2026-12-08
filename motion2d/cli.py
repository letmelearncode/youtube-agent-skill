"""motion2d command line: what the style pack's engine adapter runs (spec §5).

    python -m motion2d.cli prepare --project film                                 # pack fonts into fonts/, build.json
    python -m motion2d.cli fonts  --project film                                  # only the fonts, then check them
    python -m motion2d.cli probe  --project film --times 1,4.5,9 [--size 1280x720]
    python -m motion2d.cli strip  --project film --t0 4.6 --t1 5.6 --n 12 [--size 1280x720]
    python -m motion2d.cli render --project film --out out/raw.mp4 [--size 2560x1440] [--t0 --t1] [--audio a.m4a] [--workers N]
    python -m motion2d.cli items  --project film --times 4.2,5 [--size 1080x1920] # one JSON line per moment
    python -m motion2d.cli texts  --project film [--check]                        # every string the film draws
    python -m motion2d.cli cues   --project film                                  # writes sfx_cues.json
    python -m motion2d.cli figures --project film [--check]                     # numbers on screen and sources
    python -m motion2d.cli lint   --project film
    python -m motion2d.cli bench  --project film [--size 2560x1440] [--every 10]
    python -m motion2d.cli selfcheck --project film [--size 640x360]              # bounds and frame order

Run it in the motion2d interpreter (skia-python). Exit 0 when fine, 1 when a check finds a
problem, 2 on an error (no scene, bad arguments).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def size_arg(s: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in s.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"size is WxH, got {s!r}") from None
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError(f"size must be positive, got {s!r}")
    return w, h


def times_arg(s: str) -> list[float]:
    return [float(x) for x in s.split(",") if x.strip()]


def cmd_probe(a, film):
    from PIL import Image
    from motion2d.core.render import Renderer
    r = Renderer(film, *a.size)
    d = a.project / "out" / "probe"
    d.mkdir(parents=True, exist_ok=True)
    for ts in a.times:
        t0 = time.time()
        p = d / f"t{ts:07.2f}.png"
        Image.fromarray(r.frame_rgb(round(ts * film.fps))).save(p)
        print(f"{p}  ({time.time() - t0:.3f}s)")
    return 0


def cmd_strip(a, film):
    from PIL import Image
    from motion2d.core.render import Renderer
    r = Renderer(film, *a.size)
    n = max(1, a.n)
    frames = [Image.fromarray(r.frame_rgb(round((a.t0 + (a.t1 - a.t0) * i / max(1, n - 1)) * film.fps)))
              for i in range(n)]
    cols = 4
    rows = (n + cols - 1) // cols
    tw, th = frames[0].width // 2, frames[0].height // 2
    sheet = Image.new("RGB", (cols * tw, rows * th), "white")
    for i, f in enumerate(frames):
        sheet.paste(f.resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
    d = a.project / "out" / "probe"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"strip_{a.t0:06.2f}_{a.t1:06.2f}.jpg"
    sheet.save(p, quality=85)
    print(p)
    return 0


SETTLED_SPEED = 12.0   # 4K screen px per frame, pipeline.filmcheck's threshold


def items_line(film, r, t: float, size) -> dict:
    """One moment in the shape pipeline.filmcheck reads from every style's items_at: rectangles and
    the view in the same units (screen px here), and whether the camera is settled."""
    speed = film.screen_speed(t)
    return {"t": t, "size": f"{size[0]}x{size[1]}", "layout": film.layout, "view": [0, 0, size[0], size[1]],
            "screen_speed": None if speed == float("inf") else round(speed, 3),
            "settled": speed <= SETTLED_SPEED, "items": r.items_at(t)}


def cmd_items(a, film):
    """One JSON line per moment: --times 1,2.5,4 (or the single --t)."""
    from motion2d.core.render import Renderer
    r = Renderer(film, *a.size)
    for t in a.times or [a.t]:
        print(json.dumps(items_line(film, r, t, a.size), ensure_ascii=False))
    return 0


def cmd_texts(a, film):
    items = film.texts(*a.size)
    bad = 0
    for it in items:
        miss = film.fonts.missing(it["role"], it["text"]) if a.check else []
        it["missing"] = miss
        if miss:
            bad += 1
    print(json.dumps({"fonts": {r: film.fonts.describe(r) for r in sorted({i["role"] for i in items})},
                      "texts": items}, ensure_ascii=False))
    if a.check:
        for it in items:
            if it["missing"]:
                chars = " ".join(f"{c!r} (U+{ord(c):04X})" for c in it["missing"])
                print(f"FAIL {it['role']}: no glyph for {chars} in {it['text']!r} (first at {it['t']}s)",
                      file=sys.stderr)
    return 1 if bad else 0


def cmd_cues(a, film):
    doc = film.cue_doc()
    p = a.project / "sfx_cues.json"
    p.write_text(json.dumps(doc, indent=1))
    kinds: dict = {}
    for c in doc["cues"]:
        kinds[c["type"]] = kinds.get(c["type"], 0) + 1
    print(f"{p}: {len(doc['cues'])} cues  " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    return 0


def cmd_figures(a, film):
    """Every number on screen and its source; with --check, exit 1 when one has none."""
    figs = film.figures()
    print(json.dumps(figs, ensure_ascii=False, indent=1))
    missing = [f for f in figs if not f.get("source")]
    if a.check and missing:
        for f in missing:
            print(f"FAIL {f['text']!r} ({f['id'] or f['kind']} at {f['t']}s) has no source")
        return 1
    return 0


def cmd_lint(a, film):
    probs = film.lint()
    for p in probs:
        print(f"WARN {p}")
    if not probs:
        print("ok   no lint warnings")
    return 1 if probs else 0


def cmd_bench(a, film):
    from motion2d.core.render import Renderer
    r = Renderer(film, *a.size)
    r.frame(0)
    times = []
    for n in range(0, film.n_frames(), max(1, a.every)):
        t0 = time.perf_counter()
        r.frame(n)
        times.append(((time.perf_counter() - t0) * 1000, n))
    ms = sorted(t for t, _ in times)
    p95 = ms[min(len(ms) - 1, int(len(ms) * 0.95))]
    worst = max(times)
    out = {"size": list(a.size), "frames": len(ms), "mean_ms": round(sum(ms) / len(ms), 2),
           "p95_ms": round(p95, 2), "worst_ms": round(worst[0], 2), "worst_t": round(worst[1] / film.fps, 2)}
    print(json.dumps(out))
    return 0


def cmd_selfcheck(a, film):
    from motion2d.core.checks import bounds_problems, order_problems
    n = film.n_frames()
    step = max(1, n // 24)
    times = [f / film.fps for f in range(0, n, step)]
    probs = bounds_problems(film, *a.size, times)
    probs += order_problems(film, *a.size, list(range(0, n, max(1, n // 30))))
    for p in probs:
        print(f"FAIL {p}")
    if not probs:
        print(f"ok   bounds hold and frames are order-independent at {a.size[0]}x{a.size[1]}")
    return 1 if probs else 0


def cmd_render(a, film_unused):
    from motion2d.core.render import render_mp4
    render_mp4(a.project, a.size, Path(a.out), a.t0, a.t1, Path(a.audio) if a.audio else None,
               a.workers, a.crf, a.scene)
    return 0


def cmd_fonts(a, film_unused):
    """The pack's fonts into fonts/ by role, then check every role file matches the pack's."""
    from motion2d.prepare import copy_fonts, fonts_match
    copy_fonts(a.project)
    probs = fonts_match(a.project)
    for p in probs:
        print(f"FAIL {p}")
    return 1 if probs else 0


def cmd_prepare(a, film_unused):
    from motion2d.prepare import prepare
    report = prepare(a.project, a.size, a.scene)
    return 1 if report["problems"] else 0


COMMANDS = {"fonts": cmd_fonts, "prepare": cmd_prepare, "probe": cmd_probe, "strip": cmd_strip, "render": cmd_render, "items": cmd_items,
            "texts": cmd_texts, "cues": cmd_cues, "figures": cmd_figures, "lint": cmd_lint, "bench": cmd_bench,
            "selfcheck": cmd_selfcheck}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m motion2d.cli", description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--scene", default="scene.py")
    ap.add_argument("--size", type=size_arg, default=None)
    ap.add_argument("--times", type=times_arg, default=[])
    ap.add_argument("--t", type=float, default=0.0)
    ap.add_argument("--t0", type=float, default=0.0)
    ap.add_argument("--t1", type=float, default=None)
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--out", default="")
    ap.add_argument("--audio", default="")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--every", type=int, default=10)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    a.project = a.project.resolve()
    defaults = {"probe": (1280, 720), "strip": (1280, 720), "selfcheck": (640, 360), "bench": (2560, 1440)}
    a.size = a.size or defaults.get(a.command, (1920, 1080))
    if a.command == "render" and not a.out:
        print("render needs --out")
        return 2
    if a.command == "strip" and a.t1 is None:
        print("strip needs --t0 and --t1")
        return 2
    if a.command == "probe" and not a.times:
        print("probe needs --times")
        return 2
    from motion2d.core.loader import SceneError, build
    from motion2d.core.text import FontError, MissingGlyph
    from motion2d.core.timing import TimingError
    from motion2d.lib.charts import ChartError
    from motion2d.lib.maps import MapError
    from motion2d.commons import CommonsError
    from motion2d.lib.photo import PhotoError
    try:
        film = None if a.command in ("render", "prepare", "fonts") else build(a.project, a.size, a.scene)
        return COMMANDS[a.command](a, film)
    except MissingGlyph as e:
        print(f"FAIL {e}")
        return 1
    except (SceneError, TimingError, FontError, MapError, PhotoError, ChartError, CommonsError, ValueError) as e:
        print(e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
