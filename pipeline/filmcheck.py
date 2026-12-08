"""Checks on a film project that catch what this pipeline once shipped by mistake.

Two checks, each run in the cinematic venv by a tool in tools/film/ (they need skia and the
plugin's engine), with the plain-Python parts here so they are tested in the pipeline venv:

- glyphs: every character the captions and the scene draw exists in the font that draws it.
  Burned captions run in their own process and never load scene.py, so a font role patched in
  scene.py does not reach them; the rupee sign came out as a box that way (2026-W50).
- frames: on a vertical (Shorts) render, no card, chart or headline runs off the left or right
  edge while the camera is settled. Wide boards rendered at 9:16 clipped exactly that way.

    python -m pipeline.filmcheck glyphs --episode <slug>
    python -m pipeline.filmcheck frames --episode <slug>      # the spans in meta/shorts.json, 9:16
    python -m pipeline.filmcheck fonts --episode <slug>       # export scene fonts for the captions

`fonts` first copies the fonts of the episode's language pack (packs/languages/<L>/fonts/, one
file per role, e.g. body.ttf) into film/fonts/, then exports the scene's roles; a pack with no
fonts (en-IN) leaves film/fonts/ to the scene, as before profiles.

Each prints one line per problem and exits 1 when there is any, 0 when clean, 2 on an error.
"""
import argparse
import ast
import json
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


def main(argv: list[str] | None = None, run=_run) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.filmcheck", description=__doc__.split("\n")[0])
    ap.add_argument("check", choices=("glyphs", "frames", "fonts"))
    ap.add_argument("--episode", required=True)
    ap.add_argument("--size", default="1080x1920", help="frames: the render size to check (default 9:16)")
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    from pipeline.episode import Episode, EpisodeError
    try:
        ep = Episode.load(cfg, args.episode)
    except EpisodeError as e:
        print(e)
        return 2
    film = ep.folder.resolve() / "film"
    try:
        if args.check == "glyphs":
            cmd = tool_cmd(cfg, "check_glyphs.py", film)
        elif args.check == "fonts":
            copied = copy_pack_fonts(ep)
            if copied:
                print(f"language pack fonts: {', '.join(copied)}")
            cmd = tool_cmd(cfg, "export_fonts.py", film)
        else:
            spans = ep.folder.resolve() / "meta" / "shorts.json"
            if not spans.is_file():
                print(f"no {spans}: write the Shorts spans first (/yt-shorts)")
                return 2
            cmd = tool_cmd(cfg, "check_frames.py", film, "--spans", str(spans), "--size", args.size)
    except (FileNotFoundError, EpisodeError) as e:
        print(e)
        return 2
    return run(cmd)


if __name__ == "__main__":
    sys.exit(main())
