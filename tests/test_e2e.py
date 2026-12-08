"""End-to-end dry run: one episode through the whole pipeline on the cinematic-film template.

Needs the plugin, its venv, ffmpeg and macOS `say`; skipped (with the reason) when any is missing.
Everything lives in tmp_path and renders at 640x360 (Shorts 360x640) via YTP_TEST_SIZE.
Run with: python -m pytest -m e2e -v
"""
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest import mock

import pytest

from pipeline import overnight
from pipeline.config import DEFAULT_CINEMATIC_PYTHON, DEFAULT_PLUGIN_DIR, load_config
from pipeline.episode import Episode
from pipeline.film import default_runner, film_cmd
from pipeline.package import ready
from pipeline.youtube import upload

PLUGIN = DEFAULT_PLUGIN_DIR.expanduser()
CPY = DEFAULT_CINEMATIC_PYTHON.expanduser()
REPO = Path(__file__).resolve().parent.parent

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not PLUGIN.is_dir(), reason=f"cinematic-film plugin not found at {PLUGIN}"),
    pytest.mark.skipif(not CPY.is_file(), reason=f"cinematic venv python not found at {CPY}"),
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed"),
    pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed"),
    pytest.mark.skipif(sys.platform != "darwin" or shutil.which("say") is None,
                       reason="macOS `say` not available"),
]

SPAN = 15.0


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def _size(path: Path) -> str:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=s=x:p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _source_the_script(script: dict) -> None:
    """Mark every line that needs a source (it has a digit) as citing S1, as sources.py expects."""
    for take in script["takes"]:
        for line in take["lines"]:
            if any(c.isdigit() for c in line["text"]):
                line["sources"] = ["S1"]


def test_template_episode_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "640x360")
    monkeypatch.setenv("YTP_CAFFEINATED", "1")          # main() must not re-exec under caffeinate
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_path = config_dir / "config.toml"
    config_path.write_text(
        f'episodes_dir = "{tmp_path / "episodes"}"\n'
        f'plugin_dir = "{PLUGIN}"\n'
        f'cinematic_python = "{CPY}"\n'
        f'config_dir = "{config_dir}"\n')
    cfg = load_config(config_path)
    assert cfg.episodes_dir == tmp_path / "episodes"

    def plugin(script: str, *args: str, project: Path | None = None) -> None:
        if project is None:
            subprocess.run([str(CPY), str(PLUGIN / "scripts" / script), *args], check=True)
        else:
            default_runner(film_cmd(cfg, script, project, *args))

    ep = Episode.create(cfg, "e2e-template", when=date(2026, 12, 7))
    film = ep.folder / "film"

    # Scaffold exactly as skills/yt-week section 6: plugin new_project.py, then script.json symlink.
    plugin("new_project.py", str(film), "--title", "From Cherry to Cup")
    script = json.loads((film / "script.json").read_text())
    _source_the_script(script)
    (ep.folder / "script.json").write_text(json.dumps(script, indent=1, ensure_ascii=False) + "\n")
    (film / "script.json").unlink()
    (film / "script.json").symlink_to("../script.json")
    (ep.folder / "sources.md").write_text(
        "# Sources\n\n- [S1] Coffee roasting temperatures | https://example.com/coffee | accessed 2026-12-07\n")

    # Gate 1 (sources check inside approve), then the walk to narrated.
    ep.advance("researched")
    ep.approve(1)
    ep.advance("script_approved")

    # Scratch voice instead of owner takes.
    plugin("tts_say.py", "--project", str(film))
    plugin("split_takes.py", "--project", str(film))
    plugin("build_narration.py", "--project", str(film))
    timing = json.loads((film / "audio" / "timing.json").read_text())
    total = float(timing["total_duration"])
    assert total >= SPAN, f"template narration is {total:.1f} s; the span needs at least {SPAN:g} s"
    ep.advance("narrated")
    # Scene step (yt-week section 7): without prep_assets the render workers hang on missing textures.
    plugin("prep_assets.py", "--project", str(film))
    ep.advance("scene_built")
    ep.set_look("studio")
    ep.approve(2)
    ep.advance("look_approved")

    # Package: credits from the plugin, then the meta files.
    plugin("fetch_commons.py", "credits", "--project", str(film))
    credits = (film / "credits.md").read_text().strip()
    t0 = max(0.0, min(2.0, total - SPAN))
    meta = ep.folder / "meta"
    chapters = "0:00 Cherry\n0:12 Journey\n0:25 Cup"
    (meta / "title.txt").write_text("From Cherry to Cup\n")
    (meta / "description.md").write_text(
        f"A short film on how coffee is made.\n\n{chapters}\n\n{credits}\n")
    (meta / "chapters.txt").write_text(chapters + "\n")
    (meta / "tags.txt").write_text("coffee\nexplainer\n")
    (meta / "thumbnail.json").write_text(json.dumps({"text": "CHERRY TO CUP", "t": min(3.0, total - 1)}))
    (meta / "shorts.json").write_text(json.dumps([{"t0": t0, "t1": t0 + SPAN, "hook": "Every cup starts as a cherry"}]))
    ep.advance("packaged")

    # The frames check through the documentary engine's items_at, on the real film: it must run and
    # judge every sampled moment (the template may or may not clip at 9:16; both are a verdict).
    out = subprocess.run([sys.executable, "-m", "pipeline.filmcheck", "frames", "--episode", ep.folder.name,
                          "--config", str(config_path)], capture_output=True, text=True, cwd=REPO)
    assert out.returncode in (0, 1), out.stdout + out.stderr
    assert out.stdout.startswith(("ok ", "FAIL short 1")), out.stdout
    moments = subprocess.run([str(CPY),
        str(REPO / "tools" / "film" / "items_at.py"), "--project", str(film.resolve()),
        "--plugin", str(PLUGIN / "scripts"), "--t", f"{t0:g},{t0 + 1:g}", "--size", "1080x1920"],
        capture_output=True, text=True, check=True).stdout.splitlines()
    first = json.loads(moments[0])
    assert len(moments) == 2 and len(first["view"]) == 4
    assert any(i["role"] == "item" and len(i["rect"]) == 4 for i in first["items"]), first

    # Overnight render (main renders the film, the thumbnail and the Shorts).
    assert overnight.main(["--config", str(config_path), "--episode", ep.folder.name]) == 0
    ep = Episode.load(cfg, ep.folder.name)
    assert ep.state == "shorts_rendered", ep._d["errors"]

    final = ep.folder / "out" / "final.mp4"
    short = ep.folder / "out" / "shorts" / "short1.mp4"
    assert final.is_file() and short.is_file()
    assert abs(_duration(final) - total) <= 0.5
    assert abs(_duration(short) - SPAN) <= 0.5
    assert _size(final) == "640x360" and _size(short) == "360x640"   # tiny render, swapped for Shorts

    ep.approve(3)
    ep.advance("final_approved")
    assert ready.main(["--config", str(config_path), "--episode", ep.folder.name]) == 0
    ep = Episode.load(cfg, ep.folder.name)
    assert ep.state == "ready_to_upload"
    assert "Visibility: Private" in (ep.folder / "UPLOAD.md").read_text()

    # Dry-run upload must not touch the network or any client.
    client = mock.Mock()
    assert upload.run(ep, cfg, live=False, client=client) is None
    assert client.mock_calls == []
    assert Episode.load(cfg, ep.folder.name).state == "ready_to_upload"
