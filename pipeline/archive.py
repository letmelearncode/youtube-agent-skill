"""Archive: free disk after an upload without losing anything that cannot be rebuilt.

An episode takes 2 to 3 GB: render chunks, drafts, a 1 GB final cut and its Shorts. The disk had
13 GB free on 13 Dec 2026 and the episode folders were moved away by hand, which left the daily job
and the retention reports with nothing to read. This removes the scratch files and, on request, the
uploaded videos, and keeps everything needed to fix or re-render the film.

    python -m pipeline.archive --episode <slug> [--final] [--yes]
    python -m pipeline.archive --all [--final] [--yes]

DRY RUN BY DEFAULT: it lists what it would remove and how much it frees; nothing is deleted without
--yes. Only these paths inside the episode folder are ever touched, and a symlink is never followed.

  Scratch (any episode whose video is uploaded: state uploaded_private, published or analysed):
    film/out/                  render chunks, burn temp, probe stills, drafts, review stills
    film/audio/mix_music.wav   the ducked score stem (audio/mix.m4a stays)
    out/shorts/short*_raw.mp4  a Short before its hook card

  The uploaded videos (only with --final, only when published or analysed and a video id is
  recorded, so YouTube holds the copy):
    out/final.mp4, out/shorts/short<N>.mp4 and their .outro.json markers

  Kept: script.json, sources.md, state.json, meta/, reports/, film/scene.py, photos.json,
  credits.md, film/audio/ (takes, narration, timing, score, mix), film/assets/, out/thumbnail.jpg,
  out/captions.srt, the Shorts hook cards. Re-rendering needs only these: python -m
  pipeline.overnight rebuilds the film and the Shorts, in hours.

What was removed is written to reports/archive.json (appended), so a later session can see it.
"""
import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError

UPLOADED = ("uploaded_private", "published", "analysed")
FINAL_STATES = ("published", "analysed")
LOG = "reports/archive.json"
_SHORT_RAW = re.compile(r"^short\d+_raw\.mp4$")
_SHORT_FINAL = re.compile(r"^short\d+(\.mp4|\.outro\.json)$")


@dataclass
class Item:
    path: Path          # absolute
    bytes: int
    is_dir: bool = False


def _size(path: Path) -> int:
    if path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def _inside(folder: Path, path: Path) -> bool:
    return folder.resolve() in path.resolve().parents or path.resolve() == folder.resolve()


def plan(ep: Episode, final: bool = False) -> list[Item]:
    """What would be removed, in order. Raises EpisodeError when the episode does not qualify."""
    if ep.state not in UPLOADED:
        raise EpisodeError(f"{ep.folder.name} is {ep.state}: archive only after the video is uploaded "
                           f"({', '.join(UPLOADED)})")
    folder = ep.folder.resolve()
    found: list[Item] = []

    def add(path: Path, is_dir: bool = False) -> None:
        if path.is_symlink() or not path.exists() or not _inside(folder, path):
            return
        found.append(Item(path, _size(path), is_dir))

    scratch = folder / "film" / "out"
    if scratch.is_dir() and not scratch.is_symlink():
        for child in sorted(scratch.iterdir()):
            add(child, child.is_dir())
    add(folder / "film" / "audio" / "mix_music.wav")
    shorts = folder / "out" / "shorts"
    if shorts.is_dir():
        for f in sorted(shorts.iterdir()):
            if _SHORT_RAW.match(f.name):
                add(f)
    if final:
        if ep.state not in FINAL_STATES or not ep.video_id:
            raise EpisodeError(f"--final needs a published episode with a recorded video id; "
                               f"{ep.folder.name} is {ep.state}")
        add(folder / "out" / "final.mp4")
        add(folder / "out" / "final.outro.json")
        if shorts.is_dir():
            for f in sorted(shorts.iterdir()):
                if _SHORT_FINAL.match(f.name):
                    add(f)
    return found


def human(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def run(ep: Episode, items: list[Item], now: datetime) -> int:
    """Delete the items and append them to reports/archive.json; returns bytes freed."""
    folder = ep.folder.resolve()
    removed = []
    for it in items:
        if it.path.is_symlink() or not _inside(folder, it.path):
            continue
        shutil.rmtree(it.path) if it.is_dir else it.path.unlink()
        removed.append({"path": str(it.path.relative_to(folder)), "bytes": it.bytes})
    log = folder / LOG
    log.parent.mkdir(exist_ok=True)
    history = json.loads(log.read_text()) if log.is_file() else []
    history.append({"at": now.isoformat(timespec="seconds"), "freed_bytes": sum(r["bytes"] for r in removed),
                    "removed": removed})
    log.write_text(json.dumps(history, indent=1) + "\n")
    return sum(r["bytes"] for r in removed)


def episodes(cfg: Config) -> list[Episode]:
    if not cfg.episodes_dir.is_dir():
        return []
    out = []
    for f in sorted(cfg.episodes_dir.iterdir()):
        if (f / "state.json").exists():
            try:
                out.append(Episode.load(cfg, str(f)))
            except (EpisodeError, OSError, ValueError):
                continue
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.archive", description=__doc__.split("\n")[0])
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--episode", help="slug or folder name")
    who.add_argument("--all", action="store_true", help="every episode that qualifies")
    ap.add_argument("--final", action="store_true", help="also remove the uploaded videos (published only)")
    ap.add_argument("--yes", action="store_true", help="really delete; without it this is a dry run")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    now = datetime.now(timezone.utc)
    try:
        eps = episodes(cfg) if args.all else [Episode.load(cfg, args.episode)]
    except EpisodeError as e:
        print(e)
        return 2
    total = 0
    for ep in eps:
        try:
            items = plan(ep, args.final)
        except EpisodeError as e:
            if args.all:                      # --all skips what does not qualify, one line each
                print(f"skip {ep.folder.name}: {e}")
                continue
            print(e)
            return 2
        size = sum(i.bytes for i in items)
        verb = "removed" if args.yes else "would remove"
        for it in items:
            print(f"  {verb} {it.path.relative_to(ep.folder.resolve())}  ({human(it.bytes)})")
        if args.yes and items:
            run(ep, items, now)
        print(f"{ep.folder.name}: {verb} {len(items)} item(s), {human(size)}")
        total += size
    if not args.yes:
        print(f"DRY RUN: {human(total)} would be freed; add --yes to delete")
    else:
        print(f"freed {human(total)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
