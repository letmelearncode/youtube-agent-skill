from pathlib import Path

import pytest

from pipeline import filmcheck as fc
from pipeline.episode import Episode


def test_caption_text_reads_caption_and_vo():
    timing = {"segments": [{"caption": "Instamart for ₹577.", "vo": "Instamart for five seventy seven."},
                           {"vo": "Only vo here"}, {"caption": None}]}
    text = fc.caption_text(timing)
    assert "₹577" in text and "Only vo here" in text


def test_script_text_reads_on_screen_fields():
    script = {"takes": [{"lines": [{"text": "a", "typed": "3,500 → ~5,000", "hero": "h", "spoken": "SKIP"}]}]}
    text = fc.script_text(script)
    assert "→" in text and "h" in text and "SKIP" not in text


def test_scene_literals_leave_out_docstrings():
    src = '"""Module doc → never drawn."""\n\ndef f():\n    """Fn doc ✓."""\n    return "₹100-200"\n'
    lits = fc.scene_literals(src)
    assert "₹100-200" in lits and "→" not in lits and "✓" not in lits


def test_missing_chars_distinct_sorted_no_whitespace():
    have = set("abc ")
    assert fc.missing_chars("a b\tc ₹ ₹ →\n", lambda c: c in have) == ["₹", "→"]
    assert "U+20B9" in fc.describe(["₹"])


def test_view_rect_landscape_and_portrait_show_same_width():
    land = fc.view_rect(0, 0, 1.0, 1920, 1080)
    port = fc.view_rect(0, 0, 1.0, 1080, 1920)
    assert land == pytest.approx((-1920, -1080, 1920, 1080))
    assert port[2] - port[0] == pytest.approx(3840)          # same world width at the same zoom ...
    assert port[3] - port[1] == pytest.approx(3840 * 16 / 9)  # ... three times the height


def test_clipped_flags_real_overhang_only():
    view = (-1000, -1000, 1000, 1000)
    assert fc.clipped(fc.centred_rect(0, 0, 1000, 500), view) == {}                 # inside
    assert fc.clipped(fc.centred_rect(0, 0, 2040, 500), view) == {}                 # 1% each side: tolerated
    assert set(fc.clipped(fc.centred_rect(900, 0, 1000, 500), view)) == {"right"}    # 40% off the right
    assert fc.clipped(fc.centred_rect(3000, 0, 1000, 500), view) == {}              # elsewhere on the board
    assert fc.clipped(fc.centred_rect(1450, 0, 1000, 500), view) == {}              # a 5% sliver peeking in
    assert set(fc.clipped(fc.centred_rect(0, 0, 4000, 500), view)) == {"left", "right"}


def test_tool_cmd_runs_repo_tool_in_cinematic_venv(cfg, tmp_path):
    cmd = fc.tool_cmd(cfg, "check_glyphs.py", tmp_path / "film")
    assert cmd[0] == str(cfg.cinematic_python)
    assert Path(cmd[1]) == fc.TOOLS / "check_glyphs.py" and Path(cmd[1]).is_file()
    assert cmd[2:4] == ["--project", str(tmp_path / "film")]
    assert cmd[cmd.index("--plugin") + 1] == str(cfg.plugin_dir / "scripts")
    with pytest.raises(FileNotFoundError):
        fc.tool_cmd(cfg, "nope.py", tmp_path)


def _conf(cfg):
    path = cfg.config_dir / "c.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                    f'cinematic_python = "{cfg.cinematic_python}"\n')
    return str(path)


def test_main_builds_each_check(cfg):
    ep = Episode.create(cfg, "jio-400m")
    seen = []
    run = lambda cmd: seen.append(cmd) or 0  # noqa: E731
    assert fc.main(["glyphs", "--episode", "jio-400m", "--config", _conf(cfg)], run=run) == 0
    assert fc.main(["fonts", "--episode", "jio-400m", "--config", _conf(cfg)], run=run) == 0
    assert fc.main(["frames", "--episode", "jio-400m", "--config", _conf(cfg)], run=run) == 2  # no shorts.json
    (ep.folder / "meta").mkdir(exist_ok=True)
    (ep.folder / "meta" / "shorts.json").write_text("[]")
    assert fc.main(["frames", "--episode", "jio-400m", "--config", _conf(cfg)], run=run) == 0
    assert [Path(c[1]).name for c in seen] == ["check_glyphs.py", "export_fonts.py", "check_frames.py"]
    assert seen[-1][seen[-1].index("--size") + 1] == "1080x1920"


def test_main_passes_tool_failure_through(cfg):
    Episode.create(cfg, "jio-400m")
    assert fc.main(["glyphs", "--episode", "jio-400m", "--config", _conf(cfg)], run=lambda c: 1) == 1
    assert fc.main(["glyphs", "--episode", "nope", "--config", _conf(cfg)], run=lambda c: 0) == 2
