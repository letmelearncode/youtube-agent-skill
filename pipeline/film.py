"""Bridge to the cinematic-film plugin scripts.

Builds the command line for a plugin script and runs it under the cinematic
venv's Python. Callers pass a `Runner` so tests can record commands instead of
executing them.

    cmd = film_cmd(cfg, "render.py", project_dir, "--fps", "30")
    default_runner(cmd)
"""
import subprocess
from collections.abc import Callable
from pathlib import Path

from pipeline.config import Config

Runner = Callable[[list[str]], None]


def default_runner(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def film_cmd(cfg: Config, script: str, project: Path, *args: str) -> list[str]:
    path = cfg.plugin_dir / "scripts" / script
    if not path.is_file():
        raise FileNotFoundError(f"cinematic-film script not found: {path}")
    return [str(cfg.cinematic_python), str(path), "--project", str(project), *args]
