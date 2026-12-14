"""motion2d's explainer kit (motion2d/lib/explainer.py) and the countdown template: the scale gag, stat
cards, medallions, key-word captions, chapter cards, ranked lists and the balance scale. Everything runs
in the motion2d interpreter, through its CLI (selfcheck, lint, texts, figures, probe) and small inline
scripts for geometry.
"""
import json
import shutil
import subprocess
import textwrap

import pytest

from tests.motion2d.test_engine import PY, REPO, _has_skia, cli

pytestmark = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")

TEMPLATE = REPO / "templates" / "motion2d_countdown"


def run_py(code: str) -> dict:
    """Run a snippet in the motion2d interpreter from the repo root; it prints one JSON object."""
    r = subprocess.run([str(PY), "-c", textwrap.dedent(code)], cwd=REPO, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.fixture
def film(tmp_path):
    p = tmp_path / "film"
    shutil.copytree(TEMPLATE, p, ignore=shutil.ignore_patterns("out", "sfx_cues.json", "__pycache__", "fonts",
                                                             "build.json"))
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    return p


def scene(film, body: str, *, name="kit_scene.py", theme="blueprint", duration=6.0):
    """A one-world scene file next to the template's timing and fonts; `body` defines populate(film, w, doc)."""
    src = "from motion2d.core.film import Film\n" + textwrap.dedent(body) + textwrap.dedent(f"""
        def build_film(doc):
            film = Film(doc, duration={duration}, theme={theme!r})
            w = film.world("w")
            w.shot(0, 960, 540, 1.0)
            populate(film, w, doc)
            return film
        """)
    (film / name).write_text(src)
    return name


# ---------------------------------------------------------------- the template


def test_the_countdown_template_passes_every_engine_check(film):
    build = json.loads((film / "build.json").read_text())
    assert build["problems"] == [] and len(build["worlds"]) == 5
    r = cli("selfcheck", "--size", "480x270", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    assert cli("lint", project=film).returncode == 0
    r = cli("texts", "--check", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_number_in_the_template_has_a_demo_source(film):
    r = cli("figures", "--check", project=film)
    assert r.returncode == 0, r.stdout
    figs = json.loads(r.stdout)
    assert {f["text"] for f in figs} == {"₹365 cr", "₹3,650 cr", "₹7.4 lakh cr", "₹7.6 lakh cr"}
    assert {f["source"] for f in figs} == {"DEMO"}


def test_a_delta_card_without_a_source_fails_the_figures_check(film):
    name = scene(film, """
        from motion2d.lib.explainer import DeltaCard
        def populate(film, w, doc):
            w.add(DeltaCard(960, 540, "NAME", "₹1 lakh cr", direction="up"))
        """)
    r = cli("figures", "--check", "--scene", name, project=film)
    assert r.returncode != 0


# ---------------------------------------------------------------- geometry


def test_two_stacks_on_one_scale_keep_their_ratio_and_grow_from_nothing():
    out = run_py("""
        import json
        from motion2d.lib.explainer import MoneyStack
        a = MoneyStack(0, 0, 365, per_unit=0.11, at=2.0, dur=1.0)
        b = MoneyStack(0, 0, 3650, per_unit=0.11, at=2.0, dur=1.0)
        print(json.dumps({"a": [a.height(t) for t in (0, 1.0, 1.5, 2.0, 9)], "b": b.height(2.0),
                          "still": MoneyStack(0, 0, 10, per_unit=2).height(0)}))
        """)
    assert out["a"][0] == 0 and out["a"][1] == 0                 # nothing before the growth starts
    assert 0 < out["a"][2] < out["a"][3] == pytest.approx(365 * 0.11)
    assert out["a"][4] == out["a"][3]                            # full from `at` on
    assert out["b"] / out["a"][3] == pytest.approx(10.0)         # one scale: ten times the units, ten times tall
    assert out["still"] == 20


def test_bad_arguments_are_refused_when_the_scene_is_built():
    out = run_py("""
        import json
        from motion2d.lib.explainer import ChapterCard, KeyCaption, Medallion, MoneyStack
        errors = {}
        for name, fn in {
            "stack": lambda: MoneyStack(0, 0, 5, per_unit=0),
            "key": lambda: KeyCaption("hello world", 0, 0, key="rocket"),
            "medallion": lambda: Medallion(0, 0, 50),
            "chapter": lambda: ChapterCard(0, 0, "KICKER", [], at=1.0),
        }.items():
            try:
                fn()
                errors[name] = None
            except ValueError as e:
                errors[name] = str(e)
        print(json.dumps(errors))
        """)
    assert all(out.values()), out
    assert "rocket" in out["key"] and "photo or an initial" in out["medallion"]


def test_balance_scale_tips_the_chosen_way_and_the_pans_follow_the_beam():
    out = run_py("""
        import json
        from motion2d.lib.explainer import BalanceScale
        s = BalanceScale(0, 0, w=1000, tilt=-12, at=1.0, dur=1.0)
        at = lambda t: (s.angle(t), s.left_pan.state(t)["y"], s.right_pan.state(t)["y"])
        print(json.dumps({"level": at(0), "mid": at(1.5), "end": at(5)}))
        """)
    assert out["level"][0] == 0 and out["level"][1] == pytest.approx(out["level"][2])      # level: pans at one height
    assert out["end"][0] == pytest.approx(-12)
    assert out["end"][1] > out["end"][2]                         # a negative tilt sinks the left pan
    assert out["mid"][1] > out["level"][1]                       # the left pan has started down
    assert abs(out["mid"][0]) < abs(out["end"][0])               # in between, still tipping


def test_the_caption_text_is_dark_on_its_paper_pill_on_every_theme():
    out = run_py("""
        import json
        from types import SimpleNamespace as NS
        from motion2d.lib.explainer import _on_paper
        col = lambda role: role
        print(json.dumps({n: _on_paper(NS(theme=NS(name=n), col=col)) for n in ("blueprint", "ledger", "steel")}))
        """)
    assert out == {"blueprint": "bg", "ledger": "ink", "steel": "ink"}


# ---------------------------------------------------------------- the pieces in a frame


PIECES = """
    from motion2d.lib.explainer import (BalanceScale, ChapterCard, DeltaCard, HeatTiles, KeyCaption, Medallion,
                                        MoneyStack, RankList)
    def populate(film, w, doc):
        w.add(HeatTiles(960, 540, 1900, 1060, seed=5))
        w.add(MoneyStack(300, 900, 200, per_unit=0.5, w=200))
        w.add(DeltaCard(900, 200, "NAME", "₹7.4 lakh cr", direction="down", source="DEMO"))
        w.add(DeltaCard(1500, 200, "OTHER", "₹7.6 lakh cr", direction="up", source="DEMO"))
        w.add(Medallion(1700, 800, 120, initial="J"))
        w.add(KeyCaption("his tip = a rocket", 960, 960, key="rocket"))
        w.add(ChapterCard(100, 120, "NAME · 1992", [("The Big", "ink"), ("Bull", "accent")], at=0.5, size=120))
        w.add(RankList(1150, 330, "THE LIST", [("A one", "tag"), ("B two", "tag")], at=0.5, w=700, row_h=100,
                       mystery="legends"))
        w.add(BalanceScale(500, 480, w=700, tilt=10, at=1.0))
    """


@pytest.mark.parametrize("theme", ["blueprint", "ledger", "steel"])
def test_every_piece_keeps_its_bounds_and_renders_in_any_order_on_every_theme(film, theme):
    name = scene(film, PIECES, theme=theme)
    r = cli("selfcheck", "--scene", name, "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    r = cli("texts", "--check", "--scene", name, project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_medallion_crops_its_photo_to_the_circle(film, tmp_path):
    img = tmp_path / "red.png"
    subprocess.run([str(PY), "-c", f"from PIL import Image; Image.new('RGB', (800, 400), (200, 40, 40)).save({str(img)!r})"],
                   check=True)
    name = scene(film, f"""
        from pathlib import Path
        from motion2d.lib.explainer import Medallion
        def populate(film, w, doc):
            w.add(Medallion(960, 540, 200, photo=Path({str(img)!r}), ring="accent"))
        """)
    assert cli("selfcheck", "--scene", name, "--size", "640x360", project=film).returncode == 0
    r = cli("probe", "--scene", name, "--times", "1", "--size", "960x540", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    from PIL import Image
    im = Image.open(film / "out" / "probe" / "t0001.00.png").convert("RGB")
    red = lambda p: p[0] > 150 and p[1] < 90 and p[2] < 90          # noqa: E731
    assert red(im.getpixel((480, 270)))                              # the photo, at the centre
    assert not red(im.getpixel((480 + 105, 270 - 105)))              # outside the circle: not photo
    assert not red(im.getpixel((20, 20)))


def test_dark_text_on_the_caption_pill_in_a_dark_theme(film):
    """The first render of this kit had light text on the paper pill: only the marker showed."""
    name = scene(film, """
        from motion2d.lib.explainer import KeyCaption
        def populate(film, w, doc):
            w.add(KeyCaption("one banker lends to kings", 960, 540, key="kings", size=90))
        """, theme="blueprint")
    r = cli("probe", "--scene", name, "--times", "1", "--size", "960x540", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    from PIL import Image
    im = Image.open(film / "out" / "probe" / "t0001.00.png").convert("RGB")
    # inside the pill only (it spans about x 205-755 here): the dark navy of the background must not count
    pixels = [im.getpixel((x, y)) for x in range(240, 720) for y in range(255, 285)]
    dark = sum(1 for p in pixels if sum(p) < 200)                    # text is dark navy on a near-white pill
    light = sum(1 for p in pixels if sum(p) > 600)
    assert dark > 300 and light > dark
