"""Bridge to the cinematic-film plugin scripts.

Builds the command line for a plugin script and runs it under the cinematic
venv's Python. Callers pass a `Runner` so tests can record commands instead of
executing them.

Every real run is bounded: the command runs in its own process group and, past
its time limit, the whole group is killed (render.py's pool workers included,
which otherwise wait forever when one dies on a missing image) and an
EpisodeError names the step and the limit.

    cmd = film_cmd(cfg, "render.py", project_dir, "--fps", "30")
    default_runner(cmd)                          # 30-minute limit
    bounded_runner("render", 360)(cmd)           # named step, limit in minutes
"""
import os
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path

from pipeline.config import DEFAULT_STEP_TIMEOUT_MINUTES, Config
from pipeline.episode import EpisodeError

Runner = Callable[[list[str]], None]
KILL_GRACE_SECONDS = 5.0


def _what(cmd: list[str]) -> str:
    """The script a command runs (render.py), or its program (ffmpeg)."""
    if len(cmd) > 1 and cmd[1].endswith(".py"):
        return Path(cmd[1]).name
    return Path(cmd[0]).name if cmd else "command"


def _kill_group(proc: subprocess.Popen) -> None:
    """SIGTERM the process group, then SIGKILL whatever is left of it, and reap the leader."""
    for sig, wait in ((signal.SIGTERM, KILL_GRACE_SECONDS), (signal.SIGKILL, None)):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break  # the whole group is already gone
        if wait is not None:
            try:
                proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                pass
    proc.wait()


def run_bounded(cmd: list[str], step: str, minutes: float) -> None:
    """Run cmd in a new process group; raise CalledProcessError on a non-zero exit, and
    EpisodeError (after killing the whole group) when it runs longer than `minutes`."""
    proc = subprocess.Popen(cmd, start_new_session=True)
    try:
        code = proc.wait(timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        raise EpisodeError(
            f"{step} timed out after {minutes:g} min and was killed ({_what(cmd)}). "
            "render.py hangs when an image or texture is missing: check that prep_assets.py ran "
            "and probe the scene; raise render_timeout_minutes/step_timeout_minutes in "
            "config.toml only if the step is genuinely slow") from None
    except BaseException:  # Ctrl-C or a kill of this process: take the group down with us
        _kill_group(proc)
        raise
    if code != 0:
        raise subprocess.CalledProcessError(code, cmd)


def bounded_runner(step: str, minutes: float) -> Runner:
    """A Runner that runs each command through run_bounded under the given step name and limit."""
    return lambda cmd: run_bounded(cmd, step, minutes)


def default_runner(cmd: list[str]) -> None:
    run_bounded(cmd, _what(cmd), DEFAULT_STEP_TIMEOUT_MINUTES)


def film_cmd(cfg: Config, script: str, project: Path, *args: str) -> list[str]:
    path = cfg.plugin_dir / "scripts" / script
    if not path.is_file():
        raise FileNotFoundError(f"cinematic-film script not found: {path}")
    return [str(cfg.cinematic_python), str(path), "--project", str(project), *args]
