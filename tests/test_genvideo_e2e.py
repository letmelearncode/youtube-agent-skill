"""End-to-end fixture test for genvideo Phase 2: Episode + overnight + filmcheck + evals at 180x320."""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from pipeline import filmcheck as fc
from pipeline import overnight
from pipeline.config import load_config
from pipeline.episode import Episode
from pipeline.evals import __main__ as evals_main
from pipeline.evals import audio as evals_audio
from pipeline.genvideo import tts_timing
from pipeline.package import ready
from tests.genvideo_fixture import SCRIPT, make

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed"),
    pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe not installed"),
]


def test_genvideo_standalone_short_fixture_e2e(tmp_path, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")   # vertical_size() swaps -> 180x320
    monkeypatch.setenv("YTP_CAFFEINATED", "1")
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    conf = cfg_dir / "config.toml"
    conf.write_text(f'episodes_dir = "{tmp_path / "eps"}"\nconfig_dir = "{cfg_dir}"\n')
    cfg = load_config(conf)

    ep = Episode.create(cfg, "gv-e2e", style="genvideo", format_mode="standalone_short", when=date(2026, 12, 8))
    film = make(ep.folder / "film")
    (ep.folder / "sources.md").write_text("# Sources\n\n- [S1] Bridge report | https://example.com | accessed 2026-12-08\n")
    (ep.folder / "script.json").write_text(json.dumps(SCRIPT, indent=1))
    ep.advance("researched")
    ep.approve(1)
    ep.advance("script_approved")
    tts_timing.build(film, SCRIPT)
    ep.advance("narrated")
    ep.advance("scene_built")
    ep.approve(2)
    ep.advance("look_approved")

    credits_line = "Test footage: made in code for the pipeline's tests."
    meta = ep.folder / "meta"
    meta.mkdir(exist_ok=True)
    (meta / "description.md").write_text(f"Bridge foundation test.\n\n{credits_line}\n")
    (meta / "tags.txt").write_text("engineering\nshorts\n")
    (meta / "shorts.json").write_text(json.dumps([{"t0": 0.0, "t1": 7.25, "hook": "Why did it sink?"}]))
    (meta / "shorts_upload.json").write_text(json.dumps([{
        "file": "out/shorts/short1.mp4",
        "title": "Why bridges don't sink #shorts",
        "description": f"Test Short\n\n{credits_line}",
        "tags": ["Shorts"],
    }]))
    ep.advance("packaged")

    assert overnight.main(["--episode", "gv-e2e", "--config", str(conf)]) == 0
    ep = Episode.load(cfg, "gv-e2e")
    assert ep.state == "shorts_rendered"
    short = ep.folder / "out" / "shorts" / "short1.mp4"
    assert short.is_file() and (ep.folder / "out" / "captions.srt").is_file()

    assert fc.main(["glyphs", "--episode", "gv-e2e", "--config", str(conf)]) == 0
    assert fc.main(["safe", "--episode", "gv-e2e", "--size", "180x320", "--config", str(conf)]) == 0

    aud = evals_audio.run(ep.folder)
    assert aud["target_lufs"] == -13.0
    assert abs(aud["loudness"]["final"]["lufs"] - (-13.0)) <= 1.0
    assert aud["loudness"]["final"]["true_peak"] <= -1.0

    stills = evals_main.collect_stills(ep.folder)
    assert len(stills) == 3 and all(s["kind"] == "short" for s in stills)
    # the render step regenerated film/credits.md: the descriptions carry the block without its
    # <!-- --> marker lines (YouTube refuses < and > in a description)
    from pipeline.package.ready import _credits
    credits = _credits(ep)
    assert "<" not in credits and "Video: AI-generated" not in credits
    (meta / "description.md").write_text(f"Bridge foundation test.\n\n{credits}\n")
    spec = json.loads((meta / "shorts_upload.json").read_text())
    spec[0]["description"] = f"Test Short\n\n{credits}"
    (meta / "shorts_upload.json").write_text(json.dumps(spec))
    # genvideo is stable (owner-promoted, reference episode chenab-bridge): the package is clean
    assert ready.validate(ep) == []
