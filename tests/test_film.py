import os
import subprocess
import sys
import time

import pytest

from pipeline import film
from pipeline.episode import EpisodeError
from pipeline.film import film_cmd


def test_film_cmd_shape(cfg, tmp_path):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "render.py").write_text("")
    project = tmp_path / "proj"
    cmd = film_cmd(cfg, "render.py", project, "--fps", "30")
    assert cmd == [
        str(cfg.cinematic_python),
        str(scripts / "render.py"),
        "--project",
        str(project),
        "--fps",
        "30",
    ]


def test_film_cmd_missing_script_raises(cfg, tmp_path):
    with pytest.raises(FileNotFoundError):
        film_cmd(cfg, "render.py", tmp_path / "proj")


# -- R24: every plugin command is bounded ---------------------------------------

_SPAWNS_SLEEPER = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
open(sys.argv[1], "w").write(str(child.pid))
time.sleep(60)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_timeout_kills_whole_group_and_names_step(tmp_path):
    pidfile = tmp_path / "child.pid"
    script = tmp_path / "render.py"
    script.write_text(_SPAWNS_SLEEPER)
    start = time.monotonic()
    with pytest.raises(EpisodeError) as e:
        film.run_bounded([sys.executable, str(script), str(pidfile)], "render", 0.02)  # 1.2 s
    assert time.monotonic() - start < 15
    msg = str(e.value)
    assert "render timed out after 0.02 min" in msg and "prep_assets.py" in msg
    child = int(pidfile.read_text())
    for _ in range(50):          # the orphan is reaped by launchd/init shortly after the kill
        if not _alive(child):
            break
        time.sleep(0.1)
    assert not _alive(child), "the grandchild (a render pool worker) survived the timeout"


def test_nonzero_exit_raises_called_process_error():
    with pytest.raises(subprocess.CalledProcessError):
        film.run_bounded([sys.executable, "-c", "raise SystemExit(3)"], "mix", 1)


def test_bounded_runner_and_default_runner_run_commands(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(film, "run_bounded", lambda cmd, step, minutes: seen.append((step, minutes)))
    film.bounded_runner("render", 360)(["py", "render.py"])
    film.default_runner(["py", "/x/build_sfx.py", "--project", "p"])
    film.default_runner(["ffmpeg", "-y", "-i", "a"])
    assert seen == [("render", 360), ("build_sfx.py", 30), ("ffmpeg", 30)]
