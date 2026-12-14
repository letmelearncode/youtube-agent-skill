"""Overnight render queue: turns each packaged episode into a final film.

For every episode in `packaged`, first gives the caption pass the scene's fonts
and checks every caption character has a glyph (fonts, glyphs: seconds, so a
missing glyph fails before the long render), then runs the
style engine's steps in order (cues, sfx, mix, render, burn, captions; the episode's profile picks
the engine, the cinematic-film plugin by default), then the thumbnail, then advances
the episode to `rendered`. Then, for each `rendered` episode (just finished or
left from an earlier run), renders its Shorts from meta/shorts.json and advances
to `shorts_rendered`. Each finished sub-step and Short is recorded in state.json
("progress"), so a re-run resumes where a failed run stopped. A failure (a
missing or invalid meta/shorts.json included) is recorded on the episode, the
queue moves on, and the exit code is 1.

Before any command runs, a pre-flight checks that prep_assets.py has prepared
film/ (its board textures in film/assets/prep/, and, when film/photos.json
exists, assets/prep/photos/meta.json plus a graded jpg for every photo id);
otherwise the episode fails at "preflight" with the command to run. Every
plugin command runs under a time limit in its own process group: the full
render gets render_timeout_minutes (default 360), every other step, Short and
thumbnail probe step_timeout_minutes (default 30), both from config.toml. On
timeout the whole group is killed and the step is recorded as failed, so one
hung render (render.py waits forever when a worker dies on a missing image)
cannot stall the queue.

    python -m pipeline.overnight [--episode SLUG] [--dry-run] [--config PATH]

--dry-run prints each packaged episode's commands and runs nothing. Outside
--dry-run the queue re-executes itself under `caffeinate -i` (env
YTP_CAFFEINATED=1 marks that it already did). The render size is 1920x1080
unless env YTP_TEST_SIZE is set (tests use a small size).
"""
import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from pipeline import profile
from pipeline.config import REPO_ROOT, Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.film import Runner, bounded_runner
from pipeline.filmcheck import check_cmd, copy_pack_fonts
from pipeline.package import thumbnail
from pipeline.shorts import render as shorts_render

THUMBNAIL = "thumbnail"
RENDER = "render"
# The board textures prep_assets.py writes into film/assets/prep/ (engine.LOOKS draws on them).
PREP_TEXTURES = ("cork.png", "cork_dark.png", "paper.png", "slate.png", "charcoal.png",
                 "relief.png", "studio.png", "night.png", "blueprint.png")
_RAW = "out/film_raw.mp4"
_MIX = "audio/mix.m4a"


def render_size(cfg: Config | None = None) -> str:
    """The long film's frame: YTP_TEST_SIZE (tests), else config.toml's render_size, else 1920x1080."""
    return os.environ.get("YTP_TEST_SIZE") or (cfg.render_size if cfg is not None else "1920x1080")


def _plan(ep: Episode, cfg: Config) -> list[tuple[str, list[str] | None]]:
    """Ordered (step name, command) pairs; the thumbnail step has command None.

    Plugin scripts resolve relative paths against --project (film/), so the
    film-local files stay relative. The two burn_captions.py calls get "../out/..." paths: that
    script crashes on an absolute --out (it calls .parent on a str), so the path stays relative.
    """
    project = ep.folder.resolve() / "film"
    engine = profile.load(ep).engine(cfg)
    if ep.standalone_short:
        return _standalone_plan(ep, cfg, project, engine)
    return [
        ("fonts", check_cmd(ep, cfg, "fonts")),
        ("glyphs", check_cmd(ep, cfg, "glyphs")),
        # The pre-flight has already checked the assets, so only the sound half of prepare runs here.
        *engine.prepare(project, assets=False),
        *engine.render(project, _RAW, render_size(cfg), audio=_MIX),
        *engine.captions(project, "../out/final.mp4", video=_RAW, audio=_MIX),
        *engine.captions(project, "../out/captions.srt", srt_only=True),
        ("outro", outro_cmd(ep, [ep.folder.resolve() / "out" / "final.mp4"])),
        (THUMBNAIL, None),
    ]


_SHORT_RAW = "../out/shorts/short1_raw.mp4"


def _standalone_plan(ep: Episode, cfg: Config, project: Path, engine) -> list[tuple[str, list[str] | None]]:
    """A standalone Short (genvideo spec §7.2): one 9:16 film, burned captions and the SRT the upload
    attaches; no 16:9 final, no thumbnail. Paths are relative to film/."""
    (ep.folder / "out" / "shorts").mkdir(parents=True, exist_ok=True)
    return [
        ("fonts", check_cmd(ep, cfg, "fonts")),
        ("glyphs", check_cmd(ep, cfg, "glyphs")),
        *engine.prepare(project, assets=False),
        *engine.render(project, _SHORT_RAW, shorts_render.vertical_size(), audio=_MIX),
        *engine.captions(project, "../out/shorts/short1.mp4", video=_SHORT_RAW, audio=_MIX),
        *engine.captions(project, "../out/captions.srt", srt_only=True),
        ("outro", outro_cmd(ep, [ep.folder.resolve() / "out" / "shorts" / "short1.mp4"])),
    ]


def outro_cmd(ep: Episode, videos: list[Path]) -> list[str]:
    """Append the end slide and its voice-over (pipeline.outro) to each video: every video ends on it."""
    from pipeline import outro
    cmd = [sys.executable, str(REPO_ROOT / "pipeline" / "outro.py"), "add", "--language", outro.language_of(ep)]
    for v in videos:
        cmd += ["--file", str(v)]
    return cmd


def prep_problems(ep: Episode) -> list[str]:
    """What the style's prepare should have produced for film/ and did not; [] when prepped."""
    style = profile.load(ep).style.name
    if style == "motion2d":
        return _motion2d_prep_problems(ep)
    if style == "genvideo":
        return _genvideo_prep_problems(ep)
    prep = ep.folder / "film" / "assets" / "prep"
    missing = [name for name in PREP_TEXTURES if not (prep / name).is_file()]
    problems = [f"missing textures in {prep}: {', '.join(missing)}"] if missing else []
    photos_json = ep.folder / "film" / "photos.json"
    if not photos_json.is_file():
        return problems
    meta_path = prep / "photos" / "meta.json"
    try:
        ids = [str(p["id"]) for p in json.loads(photos_json.read_text())["photos"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return problems + [f"cannot read photo ids from {photos_json}: {e!r}"]
    try:
        meta = json.loads(meta_path.read_text())
    except FileNotFoundError:
        return problems + [f"missing {meta_path}"]
    except (OSError, ValueError) as e:
        return problems + [f"{meta_path} is unreadable: {e!r}"]
    for pid in ids:
        if pid not in meta or not (prep / "photos" / f"{pid}.jpg").is_file():
            problems.append(f"photo {pid} is not prepped (not in {meta_path} or no {pid}.jpg; "
                            "is its file in film/assets/photos/?)")
    return problems


def _motion2d_prep_problems(ep: Episode) -> list[str]:
    """motion2d's prepare writes film/fonts/fonts.json and film/build.json (with its problems)."""
    film = ep.folder / "film"
    problems = [f"missing {film / name}" for name in ("fonts/fonts.json", "build.json")
                if not (film / name).is_file()]
    if not problems:
        try:
            found = json.loads((film / "build.json").read_text()).get("problems", [])
        except (OSError, ValueError) as e:
            return [f"{film / 'build.json'} is unreadable: {e!r}"]
        problems += [f"build problem: {p}" for p in found]
    return problems


def _genvideo_prep_problems(ep: Episode) -> list[str]:
    """genvideo renders from the script, the narration and its timing (genvideo spec §4)."""
    film = ep.folder / "film"
    return [f"missing {film / name}" for name in ("script.json", "audio/timing.json", "audio/narration.m4a")
            if not (film / name).is_file()]


def _prepare_fix(ep: Episode, cfg: Config) -> str:
    """The command that prepares film/, for the error message (a hint, so it never raises)."""
    film = ep.folder.resolve() / "film"
    try:
        return shlex.join(profile.load(ep).engine(cfg).prepare(film)[0][1])
    except (FileNotFoundError, ValueError):
        return shlex.join([str(cfg.cinematic_python), str(cfg.plugin_dir / "scripts" / "prep_assets.py"),
                           "--project", str(film)])


def preflight(ep: Episode, cfg: Config) -> None:
    """Raise EpisodeError, without starting any command, when film/ has not been prepped."""
    problems = prep_problems(ep)
    if problems:
        raise EpisodeError("film is not prepped for rendering (render.py would hang on it): "
                           + "; ".join(problems) + f". Run the style's prepare first: {_prepare_fix(ep, cfg)}")


def _runner(cfg: Config, step: str, runner: Runner | None) -> Runner:
    """The given runner (tests), else a bounded one with this step's time limit."""
    if runner is not None:
        return runner
    minutes = cfg.render_timeout_minutes if step == RENDER else cfg.step_timeout_minutes
    return bounded_runner(step, minutes)


def run_episode(ep: Episode, cfg: Config, runner: Runner | None = None) -> None:
    """Run the remaining sub-steps of one packaged episode; on error record it and re-raise.

    With no runner, each step runs bounded by its configured time limit."""
    if ep.state != "packaged":
        raise EpisodeError(f"{ep.folder.name} is {ep.state}, not packaged; refusing to render")
    step = "preflight"
    try:
        preflight(ep, cfg)
        step = "plan"
        plan = _plan(ep, cfg)
        (ep.folder / "out").mkdir(parents=True, exist_ok=True)
        for step, command in plan:
            if step in ep.progress:
                continue
            run = _runner(cfg, step, runner)
            if step == "fonts":
                copy_pack_fonts(ep)       # the language pack's fonts first, then the scene's roles
            if command is None:
                thumbnail.make(ep, cfg, run)
            else:
                run(command)
            ep.mark_progress(step)
        step = "advance"
        ep.advance("rendered")
    except Exception as e:
        ep.fail(step, str(e))
        raise


def run_shorts(ep: Episode, cfg: Config, runner: Runner | None = None) -> None:
    """Render the Shorts of one rendered episode and advance it; on error record it and re-raise."""
    step = "preflight"
    try:
        preflight(ep, cfg)
        step = "shorts"
        if ep.standalone_short:
            if not (ep.folder / "out" / "shorts" / "short1.mp4").is_file():
                raise EpisodeError("a standalone Short renders out/shorts/short1.mp4 in its render step; it is missing")
        else:
            outs = shorts_render.render_all(ep, cfg, _runner(cfg, step, runner))
            step = "outro"
            if outs:
                _runner(cfg, step, runner)(outro_cmd(ep, outs))
        ep.advance("shorts_rendered")
    except Exception as e:
        ep.fail(step, str(e))
        raise


def _print_plan(ep: Episode, cfg: Config) -> bool:
    """Print the plan; False when the pre-flight would refuse the episode."""
    print(f"{ep.folder.name}:")
    try:
        preflight(ep, cfg)
        ok = True
        print("  [preflight] ok")
    except EpisodeError as e:
        ok = False
        print(f"  [preflight] WOULD FAIL: {e}")
    for step, command in _plan(ep, cfg):
        line = shlex.join(command) if command else "thumbnail.make (probe render + overlay)"
        done = "  (done)" if step in ep.progress else ""
        print(f"  [{step}]{done} {line}")
    return ok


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
    # No paid provider call ever happens overnight or in a dry run (genvideo spec §4): every step inherits this.
    os.environ["GENVIDEO_NO_SPEND"] = "1"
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
                failed = not _print_plan(ep, cfg) or failed
            except FileNotFoundError as e:
                print(f"{ep.folder.name}: {e}")
                failed = True
            continue
        try:
            if ep.state == "packaged":
                print(f"render {ep.folder.name}")
                run_episode(ep, cfg)
            if ep.state == "rendered":
                print(f"shorts {ep.folder.name}")
                run_shorts(ep, cfg)
        except Exception as e:
            print(f"FAILED {ep.folder.name}: {e}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
