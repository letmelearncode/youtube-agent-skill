"""motion2d's photo plates (motion2d/lib/plate.py): a photograph behind the graphics with a slow camera
move, a grade, a vignette, a dim and film grain. Run in the motion2d interpreter through its CLI and small
inline scripts; images are generated, so no photo is needed.
"""
import shutil
import subprocess
import textwrap

import pytest

from tests.motion2d.test_engine import PY, REPO, _has_skia, cli
from tests.motion2d.test_explainer_kit import TEMPLATE, run_py, scene

pytestmark = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")


@pytest.fixture
def film(tmp_path):
    p = tmp_path / "film"
    shutil.copytree(TEMPLATE, p, ignore=shutil.ignore_patterns("out", "sfx_cues.json", "__pycache__", "fonts",
                                                             "build.json"))
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    return p


def make_image(path, kind: str):
    code = {
        "halves": "im = Image.new('RGB', (1600, 900)); d = ImageDraw.Draw(im); "
                  "d.rectangle((0, 0, 799, 899), fill=(210, 30, 30)); d.rectangle((800, 0, 1599, 899), fill=(30, 30, 210))",
        "red": "im = Image.new('RGB', (1600, 900), (210, 30, 30))",
        "grey": "im = Image.new('RGB', (1600, 900), (200, 200, 200))",
    }[kind]
    subprocess.run([str(PY), "-c", f"from PIL import Image, ImageDraw; {code}; im.save({str(path)!r})"], check=True)
    return path


def plate_scene(film, img, args: str, extra: str = ""):
    return scene(film, f"""
        from pathlib import Path
        from motion2d.lib.plate import Plate
        def populate(film, w, doc):
            p = Plate(Path({str(img)!r}), {args})
            {extra}
            w.add(p)
        """, theme="ledger")


def probe(film, name, times, size="960x540"):
    r = cli("probe", "--scene", name, "--times", ",".join(map(str, times)), "--size", size, project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    from PIL import Image
    return [Image.open(film / "out" / "probe" / f"t{t:07.2f}.png").convert("RGB") for t in times]


def lum(p):
    return 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2]


# ---------------------------------------------------------------- the camera move


def test_the_ken_burns_move_pans_across_the_photo(film, tmp_path):
    img = make_image(tmp_path / "halves.png", "halves")
    name = plate_scene(film, img, "grade='none', vignette=0, grain=0",
                       "p.ken(1.0, 3.0, zoom=(2.0, 2.0), focus=((0.25, 0.5), (0.75, 0.5)))")
    start, end = probe(film, name, [0.5, 4.0])
    r, b = (lambda p: p[0] > 150 and p[2] < 90), (lambda p: p[2] > 150 and p[0] < 90)       # noqa: E731
    assert r(start.getpixel((480, 270))) and b(end.getpixel((480, 270)))     # the centre moved from red to blue


def test_before_and_after_the_move_the_plate_holds_still(film, tmp_path):
    img = make_image(tmp_path / "halves.png", "halves")
    name = plate_scene(film, img, "grade='none', vignette=0, grain=0",
                       "p.ken(1.0, 3.0, zoom=(1.0, 1.4), focus=((0.3, 0.5), (0.7, 0.5)))")
    a, b, c, d = probe(film, name, [0.2, 0.9, 3.2, 5.0])
    assert a.tobytes() == b.tobytes()
    assert c.tobytes() == d.tobytes()


# ---------------------------------------------------------------- grade, vignette, dim, grain


def test_the_mono_grade_removes_the_colour(film, tmp_path):
    img = make_image(tmp_path / "red.png", "red")
    name = plate_scene(film, img, "grade='mono', vignette=0, grain=0")
    (im,) = probe(film, name, [1.0])
    r, g, b = im.getpixel((480, 270))
    assert max(r, g, b) - min(r, g, b) <= 12 and 40 < r < 200


def test_the_archive_grade_is_warmer_than_the_photo(film, tmp_path):
    img = make_image(tmp_path / "grey.png", "grey")
    name = plate_scene(film, img, "grade='archive', vignette=0, grain=0")
    (im,) = probe(film, name, [1.0])
    r, g, b = im.getpixel((480, 270))
    assert r > g > b                                              # a grey photo comes out warm


def test_the_vignette_darkens_the_corners_and_dim_darkens_everything(film, tmp_path):
    img = make_image(tmp_path / "grey.png", "grey")
    name = plate_scene(film, img, "grade='none', vignette=0.8, grain=0")
    (im,) = probe(film, name, [1.0])
    assert lum(im.getpixel((6, 6))) < 0.7 * lum(im.getpixel((480, 270)))
    name = plate_scene(film, img, "grade='none', vignette=0, grain=0, dim=0.5")
    (dimmed,) = probe(film, name, [1.0])
    assert 85 < lum(dimmed.getpixel((480, 270))) < 115             # 200 under 50% black


def test_grain_changes_every_frame_but_a_frame_is_always_the_same(film, tmp_path):
    img = make_image(tmp_path / "grey.png", "grey")
    grainy = plate_scene(film, img, "grade='none', vignette=0, grain=0.4")
    a1, a2 = probe(film, grainy, [1.0, 1.0])
    b = probe(film, grainy, [1.1])[0]
    same = sum(1 for p, q in zip(a1.tobytes(), a2.tobytes()) if p == q)
    moved = sum(1 for p, q in zip(a1.tobytes(), b.tobytes()) if p != q)
    assert same == 960 * 540 * 3                                      # the same frame renders the same
    assert moved > 20000                                           # the next frame has new grain
    clean = plate_scene(film, img, "grade='none', vignette=0, grain=0")
    c1, c2 = probe(film, clean, [1.0, 1.1])
    assert c1.tobytes() == c2.tobytes()                # no grain: nothing moves


def test_a_plate_with_everything_on_keeps_its_bounds_and_is_order_independent(film, tmp_path):
    """The first version drew a tiled noise image: its first frame differed, and it went flat at 1080p."""
    img = make_image(tmp_path / "halves.png", "halves")
    name = plate_scene(film, img, "grade='archive', dim=0.25, vignette=0.5, grain=0.06, blur=2.0",
                       "p.ken(0, 5, zoom=(1.0, 1.2), focus=((0.4, 0.5), (0.6, 0.5)))")
    r = cli("selfcheck", "--scene", name, "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_kit_pieces_keep_their_bounds_with_shadows_on_a_plate(film, tmp_path):
    img = make_image(tmp_path / "halves.png", "halves")
    name = scene(film, f"""
        from pathlib import Path
        from motion2d.lib.explainer import (BalanceScale, ChapterCard, DeltaCard, KeyCaption, Medallion, MoneyStack,
                                            RankList)
        from motion2d.lib.plate import Plate
        def populate(film, w, doc):
            w.add(Plate(Path({str(img)!r}), grade="noir", dim=0.3))
            w.add(MoneyStack(300, 900, 200, per_unit=0.5, w=200))
            w.add(DeltaCard(900, 200, "NAME", "₹7.4 lakh cr", direction="down", source="DEMO"))
            w.add(Medallion(1700, 800, 120, initial="J"))
            w.add(KeyCaption("his tip = a rocket", 960, 960, key="rocket"))
            w.add(RankList(1150, 330, "THE LIST", [("A one", "tag"), ("B two", "tag")], at=0.5, w=700, row_h=100))
        """, theme="blueprint")
    r = cli("selfcheck", "--scene", name, "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


# ---------------------------------------------------------------- refused arguments


def test_bad_plate_arguments_are_refused_when_the_scene_is_built(tmp_path):
    img = make_image(tmp_path / "grey.png", "grey")
    out = run_py(f"""
        import json
        from pathlib import Path
        from motion2d.lib.plate import Plate
        errors = {{}}
        for name, fn in {{
            "grade": lambda: Plate(Path({str(img)!r}), grade="sepia"),
            "dim": lambda: Plate(Path({str(img)!r}), dim=1.5),
            "zoom": lambda: Plate(Path({str(img)!r}), zoom=0.5),
            "ken": lambda: Plate(Path({str(img)!r})).ken(3, 1),
            "missing": lambda: Plate(Path({str(tmp_path / "nope.jpg")!r})),
        }}.items():
            try:
                fn()
                errors[name] = None
            except ValueError as e:                  # PhotoError is a ValueError
                errors[name] = str(e)
        print(json.dumps(errors))
        """)
    assert all(out.values()), out
    assert "sepia" in out["grade"] and "not found" in out["missing"]


def test_the_grade_matrices_are_identity_for_none_and_equal_grey_for_mono():
    out = run_py("""
        import json
        from motion2d.lib.plate import GRADES, grade_matrix
        none = grade_matrix(*GRADES["none"])
        mono = grade_matrix(*GRADES["mono"])
        print(json.dumps({"none": none, "mono_rows": [mono[0:3], mono[5:8], mono[10:13]]}))
        """)
    assert out["none"] == pytest.approx([1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0])
    r0, r1, r2 = out["mono_rows"]
    assert r0 == pytest.approx(r1) and r1 == pytest.approx(r2)      # every channel takes the same mix: grey


@pytest.mark.parametrize("size", ["480x270", "960x540", "1920x1080"])
def test_the_grain_is_real_noise_at_every_render_size(film, tmp_path, size):
    """A tiled noise shader came out as a flat tint at 960x540 and above: check the spread, not just a change."""
    img = make_image(tmp_path / "grey.png", "grey")
    name = plate_scene(film, img, "grade='none', vignette=0, grain=0.4")
    (im,) = probe(film, name, [1.0], size=size)
    values = list(im.crop((10, 10, 130, 90)).tobytes()[::3])                       # the red channel
    mean = sum(values) / len(values)
    assert (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5 > 4        # a spread of levels, not one tint


# ---------------------------------------------------------------- the proof scene on real photographs


def test_the_photo_proof_scene_passes_the_engine_checks(film):
    """templates/motion2d_countdown/photo_proof.py: three public-domain photographs as plates, a framed
    photo and a medallion, with chapter cards over them."""
    r = cli("selfcheck", "--scene", "photo_proof.py", "--size", "640x360", project=film)
    assert r.returncode == 0, r.stdout + r.stderr
    r = cli("texts", "--check", "--scene", "photo_proof.py", project=film)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_template_image_is_credited_with_its_licence_and_author():
    images = TEMPLATE / "images"
    credits = (images / "CREDITS.md").read_text()
    files = sorted(p.name for p in images.glob("*.jpg"))
    assert files, "the template ships its photographs"
    for name in files:
        row = next((ln for ln in credits.splitlines() if ln.startswith(f"| {name} ")), None)
        assert row, f"{name} has no row in images/CREDITS.md"
        assert "commons.wikimedia.org/wiki/File:" in row and "Public domain" in row
