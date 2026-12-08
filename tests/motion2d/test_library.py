"""motion2d's library (shapes, charts, numbers, icons, maps, photos) and prepare, through the CLI in
the motion2d interpreter. Works on a copy of templates/motion2d_explainer, plus small scenes written
into tmp_path that use the same prepared fonts.
"""
import json
import shutil
import subprocess
import textwrap

import pytest

from tests.motion2d.test_engine import PY, REPO, _has_skia, cli

pytestmark = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")

TEMPLATE = REPO / "templates" / "motion2d_explainer"


@pytest.fixture
def film(tmp_path):
    p = tmp_path / "film"
    shutil.copytree(TEMPLATE, p, ignore=shutil.ignore_patterns("out", "sfx_cues.json", "__pycache__", "fonts",
                                                             "build.json"))
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    return p


def scene(film, body: str, name="test_scene.py", duration=3.0):
    """Write a small scene next to the template's timing and fonts; returns its file name."""
    src = "from motion2d.core.film import Film\n" + textwrap.dedent(body) + textwrap.dedent(f"""
        def build_film(doc):
            film = Film(doc, duration={duration})
            w = film.world("w")
            w.shot(0, 960, 540, 1.0)
            populate(film, w, doc)
            return film
        """)
    (film / name).write_text(src)
    return name


# ---------------------------------------------------------------- prepare and the template


def test_prepare_copies_the_pack_fonts_by_role(film):
    fonts = json.loads((film / "fonts" / "fonts.json").read_text())
    assert set(fonts["roles"]) == {"display", "label", "body", "mono", "cond", "labelm"}
    for role in fonts["roles"]:
        assert (film / "fonts" / f"{role}.ttf").is_file()
    assert (film / "fonts" / "licenses" / "WorkSans-OFL.txt").is_file()
    build = json.loads((film / "build.json").read_text())
    assert build["problems"] == [] and len(build["worlds"]) == 6 and build["figures"] >= 15


def test_the_explainer_passes_selfcheck_lint_and_glyphs(film):
    r = cli("selfcheck", "--size", "480x270", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    assert cli("lint", project=film).returncode == 0
    r = cli("texts", "--check", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    texts = {t["text"] for t in json.loads(r.stdout)["texts"]}
    assert "₹4,200 cr" in texts and "₹18" in texts      # counters' landing values, made at runtime


def test_every_number_on_screen_has_a_source(film):
    r = cli("figures", "--check", project=film)
    assert r.returncode == 0, r.stdout
    figs = json.loads(r.stdout)
    assert {f["text"] for f in figs} >= {"₹4,200 cr", "₹18", "52%", "37"}
    assert all(f["source"] == "DEMO" for f in figs)


def test_a_number_without_a_source_fails_figures_check(film):
    name = scene(film, """
        from motion2d.lib.numbers import Stat
        def populate(film, w, doc):
            w.add(Stat(4200, 960, 540, at=1.5))
        """)
    r = cli("figures", "--check", "--scene", name, project=film)
    assert r.returncode == 1 and "has no source" in r.stdout


def test_cues_include_library_sounds(film):
    r = cli("cues", project=film)
    assert r.returncode == 0, r.stderr
    kinds = {c["type"] for c in json.loads((film / "sfx_cues.json").read_text())["cues"]}
    assert {"pop", "whoosh", "ticks", "impact"} <= kinds


# ---------------------------------------------------------------- every shape, chart and icon


def test_every_shape_and_icon_keeps_inside_its_bounds(film):
    name = scene(film, """
        from motion2d.lib.icons import ICONS, Icon
        from motion2d.lib.shapes import (Arrow, Badge, Blob, Box, Bubble, Burst, DashedLine, Pill, Ribbon, Ring,
                                         RecreationTag, Shadow, SourceTag)
        def populate(film, w, doc):
            w.add(Box(200, 150, 240, 160, depth=12, stroke="ink"))
            w.add(Pill(520, 150, 260, 80))
            w.add(Blob(820, 150, 90, breathe=0.05))
            w.add(Ring(1080, 150, 80, width=24, track="muted", sweep=270).draw_on(0.2, 1.0))
            w.add(Arrow([(1250, 150), (1550, 200)], bend=0.3).draw_on(0.2, 1.0))
            w.add(Arrow([(1600, 100), (1700, 250), (1850, 120)], dashed=True))
            w.add(DashedLine(100, 330, 600, 330).draw_on(0.3, 0.6))
            w.add(Bubble(800, 330, 300, 120))
            w.add(Burst(1100, 330, 80, spin=30))
            w.add(Shadow(1300, 360, 200))
            w.add(Badge("DEMO ₹", 1500, 330))
            w.add(Ribbon("CHAPTER 1", 1750, 330, 260, h=80))
            w.add(SourceTag("Source: S1", 100, 1040))
            w.add(RecreationTag(1700, 1040))
            for i, n in enumerate(sorted(ICONS)):
                r, k = divmod(i, 16)
                w.add(Icon(n, 70 + k * 118, 520 + r * 130, 100, rot=7 * (i % 3)))
        """)
    r = cli("selfcheck", "--scene", name, "--size", "960x540", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_chart_keeps_inside_its_bounds(film):
    name = scene(film, """
        from motion2d.lib import fmt as F
        from motion2d.lib.charts import (BarChart, Donut, Ladder, LineChart, ShareBar, Table, Timeline, Versus,
                                         Waffle)
        def populate(film, w, doc):
            w.add(BarChart(300, 250, 400, 300, [5, 8, 13], ["a", "b", "c"], t=0.2, fmt=F.pct, highlight=2,
                           dim_at=1.5, credit="Source: S1", source="S1"))
            w.add(BarChart(800, 250, 300, 300, [120, 140], ["x", "y"], t=0.3, start=100, broken_axis=True,
                           source="S1"))
            w.add(Ladder(1450, 220, 300, [("p", 3), ("q", 9), ("r", 5)], t=0.4, row_h=50, source="S1"))
            w.add(LineChart(400, 700, 500, 260, [[1, 3, 2, 6], [2, 2, 3, 4]], ["1", "2", "3", "4"], t=0.2,
                            dur=1.2, area=True, events=[(2, "dip")], names=["A", "B"], source="S2"))
            w.add(Donut(1000, 700, 120, [("u", 2), ("v", 1)], t=0.2, center="3", source="S3"))
            w.add(Waffle(1500, 700, 42, t=0.2, cell=18, gap=4, source="S3"))
            w.add(ShareBar(1000, 1000, 600, [("m", 70), ("n", 30)], t=0.3, h=40, source="S4"))
            w.add(Versus(960, 540, dict(label="L", value=1), dict(label="R", value=9), t=0.1, w=500, h=200,
                         number_size=60, source="S5", scale=0.6))
            w.add(Timeline(400, 960, 500, [(1, "a"), (2, "b"), (3, "c")], t=0.2, step=0.3))
            w.add(Table(1500, 960, [["k", "v"], ["one", "1"], ["two", "2"]], [120, 100], t=0.2, size=22,
                        row_h=40, highlight=1, source="S6"))
        """)
    r = cli("selfcheck", "--scene", name, "--size", "960x540", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    r = cli("figures", "--check", "--scene", name, project=film)
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("call, message", [
    ("BarChart(960, 540, 400, 300, [120, 140], t=0.2, start=100)", "broken_axis=True"),
    ("BarChart(960, 540, 400, 300, [1, -2], t=0.2)", ">= 0"),
    ("BarChart(960, 540, 400, 300, [1, 2], ['a'], t=0.2)", "1 labels for 2 values"),
    ("Waffle(960, 540, 120, t=0.2)", "outside 0..100"),
])
def test_charts_refuse_misleading_or_broken_input(film, call, message):
    name = scene(film, f"""
        from motion2d.lib.charts import BarChart, Waffle
        def populate(film, w, doc):
            w.add({call})
        """)
    r = cli("lint", "--scene", name, project=film)
    assert r.returncode == 2 and message in r.stdout, r.stdout + r.stderr


# ---------------------------------------------------------------- maps and photos


def test_a_map_of_india_is_refused_without_indias_own_boundaries(film):
    name = scene(film, """
        from motion2d.lib.maps import Map
        def populate(film, w, doc):
            w.add(Map(960, 540, 1500, 900, bbox=(60, 5, 100, 38)))
        """)
    r = cli("lint", "--scene", name, project=film)
    assert r.returncode == 2
    assert "India" in r.stdout and "point of view" in r.stdout


def test_a_map_near_india_that_does_not_show_it_is_fine(film):
    name = scene(film, """
        from motion2d.lib.maps import Map
        def populate(film, w, doc):
            m = w.add(Map(960, 540, 1500, 900, bbox=(95, -9, 122, 17.5)))
            m.highlight("Thailand", t=0.5)
            m.pin(100.5, 13.75, "Bangkok", t=0.8)
            m.route([(100.5, 13.75), (101.7, 3.14)], t=1.0, dur=1.0)
        """)
    r = cli("selfcheck", "--scene", name, "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_map_with_indias_point_of_view_data_is_allowed(film):
    data = json.loads((REPO / "packs" / "styles" / "motion2d" / "data" / "ne_110m_countries.geojson").read_text())
    data["pov"] = "IND"        # stands in for India's own edition: the check reads the declared point of view
    (film / "ind.geojson").write_text(json.dumps(data))
    name = scene(film, """
        from motion2d.lib.maps import Map
        def populate(film, w, doc):
            w.add(Map(960, 540, 1500, 900, bbox=(60, 5, 100, 38), data=doc.dir / "ind.geojson"))
        """)
    r = cli("lint", "--scene", name, project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_photo_is_cropped_framed_and_credited(film):
    img = film / "images" / "test.png"
    img.parent.mkdir()
    subprocess.run([str(PY), "-c", f"from PIL import Image; Image.new('RGB', (800, 400), (200, 40, 40)).save({str(img)!r})"],
                   check=True)
    name = scene(film, """
        from motion2d.lib.photo import Photo
        def populate(film, w, doc):
            w.add(Photo(doc.dir / "images/test.png", 960, 500, 600, 600, credit="Photo: test / CC0"))
        """)
    r = cli("selfcheck", "--scene", name, "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    r = cli("probe", "--scene", name, "--times", "1", "--size", "960x540", project=film)
    assert r.returncode == 0
    from PIL import Image
    px = Image.open(film / "out" / "probe" / "t0001.00.png").convert("RGB").getpixel((480, 250))
    assert px[0] > 150 and px[1] < 90          # the photo's red fills the frame's centre (cover crop)


def test_a_missing_photo_fails_when_the_scene_is_built(film):
    name = scene(film, """
        from motion2d.lib.photo import Photo
        def populate(film, w, doc):
            w.add(Photo(doc.dir / "images/nope.jpg", 960, 500, 600, 400))
        """)
    r = cli("lint", "--scene", name, project=film)
    assert r.returncode == 2 and "not found" in r.stdout
