import json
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
    (ep.folder / "meta" / "shorts.json").write_text('[{"t0": 1, "t1": 1.5}]')
    captured = []
    view = [0, 0, 100, 100]
    line = lambda t: json.dumps({"t": t, "view": view, "settled": True, "items": []})  # noqa: E731
    capture = lambda cmd: captured.append(cmd) or (0, "\n".join(line(t) for t in (1, 1.25, 1.5)))  # noqa: E731
    assert fc.main(["frames", "--episode", "jio-400m", "--config", _conf(cfg)], run=run, capture=capture) == 0
    assert [Path(c[1]).name for c in seen] == ["check_glyphs.py", "export_fonts.py"]
    [cmd] = captured                       # the documentary engine's items_at, every moment in one call
    assert Path(cmd[1]).name == "items_at.py"
    assert cmd[cmd.index("--t") + 1] == "1,1.25,1.5" and cmd[cmd.index("--size") + 1] == "1080x1920"
    assert fc.main(["frames", "--episode", "jio-400m", "--config", _conf(cfg)], run=run,
                   capture=lambda cmd: (1, "")) == 2


def test_sample_times_cover_each_span_inclusively():
    assert fc.sample_times([{"t0": 2, "t1": 2.5}, {"t0": 10, "t1": 10.3}]) == [
        (1, 2.0), (1, 2.25), (1, 2.5), (2, 10.0), (2, 10.25)]


def test_frame_problems_reports_the_worst_moment_once_per_item():
    view = [0, 0, 100, 100]
    card = lambda r: {"kind": "Card", "text": "Revenue", "rect": r, "role": "item"}  # noqa: E731
    moments = [
        {"t": 1.0, "view": view, "settled": True, "items": [card([-10, 10, 90, 20])]},     # 10% off left
        {"t": 1.25, "view": view, "settled": True, "items": [card([-30, 10, 70, 20])]},    # 30% off left
        {"t": 1.5, "view": view, "settled": False, "items": [card([-60, 10, 40, 20])]},    # moving: skipped
        {"t": 1.75, "view": view, "settled": True, "items": [
            {"kind": "Print", "text": "", "rect": None, "role": "backdrop"},
            {"kind": "Card", "text": "ok", "rect": [10, 10, 90, 20], "role": "item"},
            {"kind": "Card", "text": "edge", "rect": [-95, 10, 5, 20], "role": "item"}]},   # 5% in view: a neighbour
    ]
    samples = [(1, 1.0), (1, 1.25), (1, 1.5), (1, 1.75)]
    assert fc.frame_problems(samples, moments) == [
        "FAIL short 1 at 1.25s: Card 'Revenue' runs off the left edge by 30% of its width"]
    assert fc.frame_problems(samples, []) == []


def test_main_passes_tool_failure_through(cfg):
    Episode.create(cfg, "jio-400m")
    assert fc.main(["glyphs", "--episode", "jio-400m", "--config", _conf(cfg)], run=lambda c: 1) == 1
    assert fc.main(["glyphs", "--episode", "nope", "--config", _conf(cfg)], run=lambda c: 0) == 2
