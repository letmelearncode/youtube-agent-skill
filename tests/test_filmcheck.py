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


def _m(t, items, settled=True, view=(0, 0, 100, 100)):
    return {"t": t, "view": list(view), "settled": settled, "items": items}


def test_idle_finds_a_still_stretch_only_while_the_voice_runs():
    card = {"id": "c", "kind": "card", "text": "x", "rect": [10, 10, 50, 50], "opacity": 1}
    moved = {**card, "rect": [12, 10, 52, 50]}
    moments = [_m(t / 2, [card]) for t in range(0, 13)]          # 0..6 s, nothing changes
    moments[4] = _m(2.0, [moved])                                  # a move at 2 s breaks it
    # still 2.5..6.0 (3.5 s) and 0..1.5: neither is over 4 s
    assert fc.idle_stretches(moments, [(0, 6)]) == []
    still = [_m(t / 2, [card]) for t in range(0, 13)]              # 0..6 s all still
    assert fc.idle_stretches(still, [(0, 6)]) == [(0.0, 6.0)]
    assert fc.idle_stretches(still, [(0, 3)]) == []                # only 3 s of it has voice over it
    panning = [_m(t / 2, [card], settled=t % 4 != 0) for t in range(0, 13)]
    assert fc.idle_stretches(panning, [(0, 6)]) == []              # a moving camera is not idle


def test_safe_flags_heroes_and_numbers_in_ui_zones_once():
    zones = fc.PORTRAIT_ZONES
    items = [
        {"kind": "text", "text": "₹4,000 cr", "rect": [20, 80, 60, 90]},          # number in the bottom 30%
        {"kind": "text", "text": "THE TRACK", "rect": [2, 2, 30, 8], "role": "tag"},   # kit tag: allowed up top
        {"kind": "person", "id": "hero", "hero": True, "rect": [70, 40, 95, 60]},  # hero in the right 12%
        {"kind": "text", "text": "a word", "rect": [20, 2, 60, 8]},              # neither hero nor number
        {"kind": "rect", "role": "backdrop", "rect": [0, 0, 100, 100]},
    ]
    found = fc.safe_problems([_m(1.0, items), _m(1.25, items), _m(1.5, items, settled=False)], zones)
    assert found == ["FAIL 1.00s: text '₹4,000 cr' is in the bottom safe zone",
                     "FAIL 1.00s: person 'hero' is in the right safe zone"]
    assert fc.safe_problems([_m(1.0, items)], fc.LANDSCAPE_ZONES) == [
        "FAIL 1.00s: text '₹4,000 cr' is in the bottom safe zone"]


def test_even_times_and_voiced_spans():
    assert fc.even_times(1.2) == [0.0, 0.5, 1.0]
    timing = {"segments": [{"start": 0.5, "end": 2, "vo": "hello there"}, {"start": 2, "end": 3, "vo": ""},
                           {"start": 3, "end": 4, "caption": "x"}]}
    assert fc.voiced_spans(timing) == [(0.5, 2.0), (3.0, 4.0)]


def test_fonts_and_glyphs_dispatch_on_the_style(cfg):
    doc = Episode.create(cfg, "doc")
    flat = Episode.create(cfg, "flat", style="motion2d")
    assert Path(fc.check_cmd(doc, cfg, "glyphs")[1]).name == "check_glyphs.py"
    cmd = fc.check_cmd(flat, cfg, "glyphs")
    assert cmd[1].endswith("motion2d/cli.py") and cmd[2] == "texts" and cmd[-1] == "--check"
    assert fc.check_cmd(flat, cfg, "fonts")[2] == "fonts"
    with pytest.raises(ValueError):
        fc.check_cmd(flat, cfg, "nope")


def test_idle_and_safe_commands_read_items_at(cfg):
    ep = Episode.create(cfg, "flat", style="motion2d")
    audio = ep.folder / "film" / "audio"
    audio.mkdir(parents=True)
    (audio / "timing.json").write_text(json.dumps({"total_duration": 1.0,
                                                   "segments": [{"start": 0, "end": 1, "vo": "hi"}]}))
    seen = []

    def capture(cmd):
        seen.append(cmd)
        times = [float(v) for v in cmd[cmd.index("--times") + 1].split(",")]
        return 0, "\n".join(json.dumps(_m(t, [])) for t in times)

    assert fc.main(["idle", "--episode", "flat", "--config", _conf(cfg)], capture=capture) == 0
    assert seen[-1][2] == "items" and seen[-1][seen[-1].index("--times") + 1] == "0,0.5,1"
    assert fc.main(["safe", "--episode", "flat", "--size", "1920x1080", "--config", _conf(cfg)],
                   capture=capture) == 0
    assert fc.main(["safe", "--episode", "flat", "--config", _conf(cfg)], capture=capture) == 2  # no shorts.json


def test_safe_zones_and_roles_come_from_the_pack():
    from pipeline import profile
    motion2d = profile.load_pack("style", "motion2d")
    assert fc.pack_zones(motion2d) == ({"top": 0.14, "bottom": 0.30, "right": 0.12}, None)
    assert fc.pack_zones(profile.load_pack("style", "documentary")) == (fc.PORTRAIT_ZONES, None)
    genvideo_like = {"safe_zone": {"top": 0.14, "bottom": 0.30, "right": 0.12,
                                   "checked_roles": ["hero", "stat", "hud", "caption"]}}
    zones, roles = fc.pack_zones(genvideo_like)
    tag = {"kind": "text", "text": "THE TRACK", "rect": [2, 2, 30, 8], "role": "tag"}
    stat = {"kind": "card", "text": "fast", "rect": [2, 2, 30, 8], "role": "stat"}
    for z, r in ((zones, roles), fc.pack_zones(motion2d)):
        assert fc.safe_problems([_m(1.0, [tag])], z, roles=r) == []          # a tag may sit up top in both
    assert fc.safe_problems([_m(1.0, [stat])], zones, roles=roles) == [
        "FAIL 1.00s: card 'fast' is in the top safe zone"]
