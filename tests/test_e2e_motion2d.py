"""End-to-end: a motion2d episode on templates/motion2d through prepare, the overnight render, the
Shorts and the items_at checks, with the real motion2d engine and the plugin's sound and caption
scripts. Needs the plugin, its venv (skia), ffmpeg; skipped when any is missing. Renders at 640x360.

The editorial walk (research, Gates 1 and 2, packaging copy) is the documentary e2e's job; this
test puts the episode straight into `packaged` so it covers what is new for the style: every
rendering and checking step going through Motion2DEngine.

Run with: python -m pytest -m e2e tests/test_e2e_motion2d.py
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import overnight, profile
from pipeline.config import DEFAULT_CINEMATIC_PYTHON, DEFAULT_PLUGIN_DIR, load_config
from pipeline.episode import Episode
from pipeline.film import default_runner

PLUGIN = DEFAULT_PLUGIN_DIR.expanduser()
CPY = DEFAULT_CINEMATIC_PYTHON.expanduser()
REPO = Path(__file__).resolve().parent.parent

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not PLUGIN.is_dir(), reason=f"cinematic-film plugin not found at {PLUGIN}"),
    pytest.mark.skipif(not CPY.is_file(), reason=f"cinematic venv python not found at {CPY}"),
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed"),
]


def _probe(path: Path, entries: str, stream: bool = False) -> str:
    args = ["ffprobe", "-v", "error"] + (["-select_streams", "v:0"] if stream else [])
    out = subprocess.run(args + ["-show_entries", entries, "-of", "csv=s=x:p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _filmcheck(check: str, ep, config_path, *extra) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pipeline.filmcheck", check, "--episode", ep.folder.name,
                           "--config", str(config_path), *extra], capture_output=True, text=True, cwd=REPO)


def test_motion2d_episode_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "640x360")
    monkeypatch.setenv("YTP_CAFFEINATED", "1")
    from pipeline.shorts import render as shorts_render
    monkeypatch.setattr(shorts_render, "MIN_LEN", 5.0)     # the template film is 10 s; a real Short is 15+
    config_path = tmp_path / "config.toml"
    config_path.write_text(f'episodes_dir = "{tmp_path / "episodes"}"\nplugin_dir = "{PLUGIN}"\n'
                           f'cinematic_python = "{CPY}"\nconfig_dir = "{tmp_path}"\n')
    cfg = load_config(config_path)
    ep = Episode.create(cfg, "e2e-flat", style="motion2d")
    assert profile.load(ep).style.name == "motion2d"
    film = ep.folder.resolve() / "film"
    engine = profile.load(ep).engine(cfg)

    # scaffold and prepare through the engine, as yt-week does for any style
    for _, cmd in engine.scaffold(film, "The founder"):
        default_runner(cmd)
    assert (film / "scene.py").is_file() and (film / "audio" / "timing.json").is_file()
    total = json.loads((film / "audio" / "timing.json").read_text())["total_duration"]
    # a silent scratch narration of the timing's length (the template has the timing, not the take)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                    "-t", f"{total}", "-c:a", "aac", str(film / "audio" / "narration.m4a")], check=True)
    steps = engine.prepare(film)
    assert [s for s, _ in steps] == ["prep", "cues", "sfx", "mix"]
    for _, cmd in steps:
        default_runner(cmd)
    cues = json.loads((film / "sfx_cues.json").read_text())
    assert cues["cues"] and {"duration", "room_tone"} <= set(cues)
    assert (film / "audio" / "mix.m4a").is_file()

    # the checks that read items_at, on the real film
    meta = ep.folder / "meta"
    meta.mkdir(exist_ok=True)
    (meta / "shorts.json").write_text(json.dumps([{"t0": 1.0, "t1": 7.0, "hook": "One founder"}]))
    (meta / "thumbnail.json").write_text(json.dumps({"text": "THE FOUNDER", "t": 4.2}))
    for check, extra in (("frames", ()), ("idle", ()), ("safe", ("--size", "1920x1080")), ("safe", ())):
        out = _filmcheck(check, ep, config_path, *extra)
        assert out.returncode in (0, 1), (check, out.stdout, out.stderr)
        assert out.stdout.startswith(("ok ", "FAIL ")), (check, out.stdout)
    assert _filmcheck("glyphs", ep, config_path).returncode == 0
    assert _filmcheck("fonts", ep, config_path).returncode == 0

    # straight to packaged (the editorial gates are the documentary e2e's), then the overnight run
    ep._d["state"] = "packaged"
    ep._save()
    assert overnight.main(["--config", str(config_path), "--episode", ep.folder.name]) == 0
    ep = Episode.load(cfg, ep.folder.name)
    assert ep.state == "shorts_rendered", ep._d["errors"]
    final, short = ep.folder / "out" / "final.mp4", ep.folder / "out" / "shorts" / "short1.mp4"
    assert final.is_file() and short.is_file() and (ep.folder / "out" / "thumbnail.jpg").is_file()
    assert abs(float(_probe(final, "format=duration")) - total) <= 0.5
    assert abs(float(_probe(short, "format=duration")) - 6.0) <= 0.5
    assert _probe(final, "stream=width,height", True) == "640x360"
    assert _probe(short, "stream=width,height", True) == "360x640"     # native portrait, not a crop
    assert (ep.folder / "out" / "captions.srt").read_text().strip()
