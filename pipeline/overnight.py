"""Overnight render queue: turns each packaged episode into a final film.

For every episode in `packaged`, runs the cinematic-film scripts in order
(cues, sfx, mix, render, burn, captions), then the thumbnail, then advances
the episode to `rendered`. Then, for each `rendered` episode (just finished or
left from an earlier run), renders its Shorts from meta/shorts.json and advances
to `shorts_rendered`. Each finished sub-step and Short is recorded in state.json
("progress"), so a re-run resumes where a failed run stopped. A failure (a
missing or invalid meta/shorts.json included) is recorded on the episode, the
queue moves on, and the exit code is 1.

    python -m pipeline.overnight [--episode SLUG] [--dry-run] [--config PATH]

--dry-run prints each packaged episode's commands and runs nothing. Outside
--dry-run the queue re-executes itself under `caffeinate -i` (env
YTP_CAFFEINATED=1 marks that it already did). The render size is 1920x1080
unless env YTP_TEST_SIZE is set (tests use a small size).
"""
import argparse
import os
import shlex
import sys
from pathlib import Path

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.film import Runner, default_runner, film_cmd
from pipeline.package import thumbnail
from pipeline.shorts import render as shorts_render

THUMBNAIL = "thumbnail"
_RAW = "out/film_raw.mp4"
_MIX = "audio/mix.m4a"


def render_size() -> str:
    return os.environ.get("YTP_TEST_SIZE") or "1920x1080"


def _plan(ep: Episode, cfg: Config) -> list[tuple[str, list[str] | None]]:
    """Ordered (step name, command) pairs; the thumbnail step has command None.

    Plugin scripts resolve relative paths against --project (film/), so the
    film-local files stay relative. The two burn_captions.py calls get "../out/..." paths: that
    script crashes on an absolute --out (it calls .parent on a str), so the path stays relative.
    """
    project = ep.folder.resolve() / "film"
    scores = sorted((project / "audio").glob("score.*"))
    music = ["--music", f"audio/{scores[0].name}"] if scores else []

    def cmd(script: str, *args: str) -> list[str]:
        return film_cmd(cfg, script, project, *args)

    return [
        ("cues", cmd("render.py", "--cues")),
        ("sfx", cmd("build_sfx.py")),
        ("mix", cmd("mix_soundtrack.py", *music)),
        ("render", cmd("render.py", "--size", render_size(), "--out", _RAW, "--audio", _MIX)),
        ("burn", cmd("burn_captions.py", "--video", _RAW, "--audio", _MIX,
                     "--out", "../out/final.mp4")),
        ("captions", cmd("burn_captions.py", "--srt-only", "--out", "../out/captions.srt")),
        (THUMBNAIL, None),
    ]


def run_episode(ep: Episode, cfg: Config, runner: Runner = default_runner) -> None:
    """Run the remaining sub-steps of one packaged episode; on error record it and re-raise."""
    if ep.state != "packaged":
        raise EpisodeError(f"{ep.folder.name} is {ep.state}, not packaged; refusing to render")
    step = "plan"
    try:
        plan = _plan(ep, cfg)
        (ep.folder / "out").mkdir(parents=True, exist_ok=True)
        for step, command in plan:
            if step in ep.progress:
                continue
            if command is None:
                thumbnail.make(ep, cfg, runner)
            else:
                runner(command)
            ep.mark_progress(step)
        step = "advance"
        ep.advance("rendered")
    except Exception as e:
        ep.fail(step, str(e))
        raise


def run_shorts(ep: Episode, cfg: Config, runner: Runner = default_runner) -> None:
    """Render the Shorts of one rendered episode and advance it; on error record it and re-raise."""
    try:
        shorts_render.render_all(ep, cfg, runner)
        ep.advance("shorts_rendered")
    except Exception as e:
        ep.fail("shorts", str(e))
        raise


def _print_plan(ep: Episode, cfg: Config) -> None:
    print(f"{ep.folder.name}:")
    for step, command in _plan(ep, cfg):
        line = shlex.join(command) if command else "thumbnail.make (probe render + overlay)"
        done = "  (done)" if step in ep.progress else ""
        print(f"  [{step}]{done} {line}")


def _episodes(cfg: Config, only: str | None) -> list[Episode | EpisodeError]:
    """Episodes to consider; with no `only`, a bad folder yields its EpisodeError instead of raising."""
    if only:
        return [Episode.load(cfg, only)]
    if not cfg.episodes_dir.is_dir():
        return []
    found: list[Episode | EpisodeError] = []
    for f in sorted(cfg.episodes_dir.iterdir()):
        if (f / "state.json").exists():
            try:
                found.append(Episode.load(cfg, str(f)))
            except EpisodeError as e:
                found.append(e)
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.overnight",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", help="slug or folder name; default is every packaged episode")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    if not args.dry_run and os.environ.get("YTP_CAFFEINATED") != "1":
        os.execvpe("caffeinate", ["caffeinate", "-i", sys.executable, "-m", "pipeline.overnight",
                                  *(sys.argv[1:] if argv is None else argv)],
                   {**os.environ, "YTP_CAFFEINATED": "1"})
        return 0  # only reached when execvpe is stubbed out
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        episodes = _episodes(cfg, args.episode)
    except EpisodeError as e:
        print(e)
        return 2
    failed = False
    for ep in episodes:
        if isinstance(ep, EpisodeError):
            print(f"WARNING skipping unreadable episode: {ep}")
            failed = True
            continue
        if ep.state not in ("packaged", "rendered"):
            print(f"skip {ep.folder.name}: {ep.state}")
            continue
        if args.dry_run and ep.state == "rendered":
            print(f"skip {ep.folder.name}: rendered (Shorts: python -m pipeline.shorts.render "
                  f"--episode {ep.folder.name} --dry-run)")
            continue
        if args.dry_run:
            try:
                _print_plan(ep, cfg)
            except FileNotFoundError as e:
                print(f"{ep.folder.name}: {e}")
                failed = True
            continue
        try:
            if ep.state == "packaged":
                print(f"render {ep.folder.name}")
                run_episode(ep, cfg, runner=default_runner)
            if ep.state == "rendered":
                print(f"shorts {ep.folder.name}")
                run_shorts(ep, cfg, runner=default_runner)
        except Exception as e:
            print(f"FAILED {ep.folder.name}: {e}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
