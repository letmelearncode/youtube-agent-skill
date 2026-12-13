"""motion2d phase 4b (spec §4.5, §6, §6.1): transitions (whip, paper, zoom_through, morph), portrait
layouts (Row/Column/Grid, reframe, the settled Short camera), the blueprint theme and the Shorts text
kit, the kit template, Commons photos in prepare, and the kit's captions in the engine.

The drawing parts run in the motion2d interpreter (skia); the Commons and engine parts are plain
Python and run here.
"""
import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.motion2d.test_engine import PY, REPO, _has_skia, cli

skia_only = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")
KIT = REPO / "templates" / "motion2d_kit"

LINT_SCENE = '''
from motion2d.core.film import Film
from motion2d.lib.kit import Headline, Pill
def build_film(doc):
    film = Film(doc, theme="blueprint")
    w = film.world("w")
    w.add(Pill("-50%", 500, 500, tone="good", trend="down", source="S1"))
    film.hud.add(Headline(doc, [
        {"line": 1, "text": "Meet the founder of the mill", "key": "founder", "tone": "accent"},
        {"line": 1, "text": "the mill", "key": ["the", "mill"], "tone": "accent", "word": "mill"},
        {"line": 2, "text": "Profits fell by half in one year, and then", "key": "fell", "tone": "bad"},
        {"line": 2, "text": "they came roaring back", "key": "back", "tone": "good", "word": "came"},
        {"line": 2, "text": "came", "key": "nope", "tone": "good", "word": "came", "nth": 0},
    ]))
    return film
'''

REFRAME_SCENE = '''
from motion2d.core.film import Film
from motion2d.core.node import Rect
def build_film(doc):
    film = Film(doc)
    w = film.world("w").reframe()
    w.add(Rect(400, 300, 600, 100, "accent", hero=True))
    w.add(Rect(1500, 800, 300, 300, "primary"))
    w.shot(0.0, 960, 540, 1.0).shot(5.0, 900, 500, 1.1)
    return film
'''

BRANCH_BASE = """from motion2d.core.film import Film
from motion2d.core.node import Rect, Text
from motion2d.lib.kit import Headline
def build_film(doc):
    film = Film(doc)
    w = film.world("w")
    w.add(Rect(960, 540, 600, 300, "accent", hero=True).enter("pop", doc.W(1, "founder")))
    w.add(Text("Mill", 960, 300, 90))
    w.shot(0.0, 960, 540, 1.0).shot(doc.L(2), 1000, 560, 1.1)
"""
BRANCH = """    if doc.portrait:
        w.reframe()
        film.hud.add(Headline(doc, [{"line": 1, "text": "Meet the founder", "key": "founder"}]))
"""

TIMING = {"total_duration": 10.0, "segments": [
    {"id": 1, "vo": "Meet the founder of the mill.", "start": 0.5, "end": 3.0},
    {"id": 2, "vo": "Profits fell by half in one year, and then they came back.", "start": 3.2, "end": 8.0},
]}


def run(code: str, tmp_path: Path, scenes: dict | None = None) -> dict:
    """Run code in the motion2d interpreter with a project at tmp_path/film (and its scene files);
    the code prints one JSON line."""
    film = tmp_path / "film"
    (film / "audio").mkdir(parents=True, exist_ok=True)
    (film / "audio" / "timing.json").write_text(json.dumps(TIMING))
    for name, body in (scenes or {}).items():
        (film / name).write_text(textwrap.dedent(body))
    src = "import json, sys\nfrom pathlib import Path\nFILM = Path(sys.argv[1])\n" + textwrap.dedent(code)
    r = subprocess.run([str(PY), "-c", src, str(film)], cwd=REPO, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def copy_kit(tmp_path) -> Path:
    p = tmp_path / "kit"
    shutil.copytree(KIT, p, ignore=shutil.ignore_patterns("out", "fonts", "build.json", "__pycache__"))
    return p


# ---------------------------------------------------------------- the kit template


@skia_only
def test_kit_template_prepares_clean_in_portrait_and_landscape(tmp_path):
    p = copy_kit(tmp_path)
    r = cli("prepare", "--size", "1080x1920", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    portrait = json.loads((p / "build.json").read_text())
    assert portrait["problems"] == [] and portrait["kit"] is True and portrait["layout"] == "portrait"
    assert 60 <= portrait["duration"] <= 90
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    landscape = json.loads((p / "build.json").read_text())
    assert landscape["kit"] is False and landscape["problems"] == []
    r = cli("selfcheck", "--size", "270x480", project=p)
    assert r.returncode == 0, r.stdout + r.stderr


@skia_only
def test_kit_lints_fail_prepare(tmp_path):
    out = run('''
        from motion2d.core.loader import build
        from motion2d.core.text import Fonts
        from motion2d.prepare import copy_fonts
        copy_fonts(FILM, log=lambda *a: None)

        film = build(FILM, (1080, 1920))
        print(json.dumps(film.lint()))
    ''', tmp_path, {"scene.py": LINT_SCENE})
    text = "\n".join(out)
    assert "9 words (at most 7)" in text
    assert "2 keywords" in text
    assert "keyword 'nope' is not in the phrase" in text
    assert "not the narrator's words" in text          # "roaring" was never said
    assert "on screen 0.00s" in text                   # two phrases on the same word
    assert "falling number in `good`" in text


@skia_only
def test_headline_size_floor_and_tones(tmp_path):
    out = run('''
        from motion2d.core.timing import Doc
        from motion2d.lib.kit import Headline, StatusTag
        doc = Doc(FILM, (1080, 1920))
        errs = []
        for f in (lambda: Headline(doc, [{"line": 1, "text": "Meet", "key": "Meet"}], size=80),
                  lambda: Headline(doc, [{"line": 1, "text": "Meet", "key": "Meet", "tone": "pink"}]),
                  lambda: StatusTag("X", [])):
            try:
                f()
                errs.append(None)
            except ValueError as e:
                errs.append(str(e))
        print(json.dumps(errs))
    ''', tmp_path)
    assert "under 6% of the frame height" in out[0]
    assert "tone is one of" in out[1]
    assert "at least one state" in out[2]


# ---------------------------------------------------------------- transitions


@skia_only
@pytest.mark.parametrize("kind", ["whip", "paper", "zoom_through"])
def test_new_transitions_composite_both_worlds_and_are_pure(tmp_path, kind):
    out = run(f'''
        import hashlib
        from motion2d.core.film import Film
        from motion2d.core.node import Rect
        from motion2d.core.render import Renderer
        from motion2d.core.timing import Doc
        from motion2d.prepare import copy_fonts
        copy_fonts(FILM, log=lambda *a: None)
        doc = Doc(FILM, (320, 180))
        film = Film(doc, theme="blueprint")
        a, b = film.world("a", bg=(200, 40, 40)), film.world("b", bg=(40, 40, 200))
        a.add(Rect(960, 540, 400, 400, "good")); b.add(Rect(960, 540, 400, 400, "accent"))
        film.transition(4.0, "{kind}", a, b, dur=1.0, dir="right")
        r = Renderer(film, 320, 180)
        h = lambda t: hashlib.sha1(r.frame_at(t).tobytes()).hexdigest()
        mid = r.frame_at(4.5)
        reds = int(((mid[..., 0] > 150) & (mid[..., 2] < 90)).sum())
        blues = int(((mid[..., 2] > 150) & (mid[..., 0] < 90)).sum())
        print(json.dumps({{"before": h(3.9) != h(4.5), "after": h(5.1) != h(4.5),
                           "again": h(4.5) == h(4.5), "reds": reds, "blues": blues,
                           "cues": [c["type"] for c in film.all_cues()]}}))
    ''', tmp_path)
    assert out["before"] and out["after"] and out["again"]
    if kind != "paper":                 # mid-paper the sheet covers the frame by design
        assert out["reds"] > 0 and out["blues"] > 0
    assert out["cues"]


@skia_only
def test_transition_arguments_checked(tmp_path):
    out = run('''
        from motion2d.core.film import Film
        from motion2d.core.timing import Doc
        film = Film(Doc(FILM, (320, 180)))
        a, b = film.world("a"), film.world("b")
        errs = []
        for kw in ({"kind": "whip", "dir": "diagonal"}, {"kind": "whip", "blur": 12}, {"kind": "morph"}):
            try:
                film.transition(1.0, kw.pop("kind"), a, b, **kw)
                errs.append(None)
            except ValueError as e:
                errs.append(str(e))
        print(json.dumps(errs))
    ''', tmp_path)
    assert "dir is left, right, up or down" in out[0]
    assert "4-8 sub-frames" in out[1]
    assert "unknown transition 'morph'" in out[2]


@skia_only
def test_morph_goes_from_one_shape_to_the_other(tmp_path):
    out = run('''
        from motion2d.core.node import Ctx
        from motion2d.fx.morph import Morph
        m = Morph(("circle", 50), ("rect", 100, 300), t0=1.0, dur=1.0)
        b0, b1 = m.bounds(0.0, None), m.bounds(3.0, None)
        print(json.dumps({"start": [round(v) for v in b0], "end": [round(v) for v in b1],
                          "mid": m.progress(1.5), "cues": m.own_cues()}))
    ''', tmp_path)
    assert out["start"] == [-50, -50, 50, 50]
    assert out["end"] == [-50, -150, 50, 150]
    assert out["mid"] == 0.5 and out["cues"][0]["type"] == "whoosh"


# ---------------------------------------------------------------- portrait layouts


@skia_only
def test_row_stacks_in_portrait_and_grid_uses_portrait_cols(tmp_path):
    out = run('''
        from motion2d.core.node import Rect
        from motion2d.lib.layout import Grid, Row
        res = {}
        for layout in ("landscape", "portrait"):
            row = Row(0, 0, cell=(100, 100), gap=20, layout=layout)
            for _ in range(3):
                row.add(Rect(0, 0, 10, 10, (0, 0, 0)))
            g = Grid(0, 0, cols=3, portrait_cols=2, cell=(100, 100), gap=0, layout=layout)
            for _ in range(4):
                g.add(Rect(0, 0, 10, 10, (0, 0, 0)))
            res[layout] = {"row": [(c.x, c.y) for c in row.children], "grid": [(c.x, c.y) for c in g.children]}
        print(json.dumps(res))
    ''', tmp_path)
    assert out["landscape"]["row"] == [[-120, 0], [0, 0], [120, 0]]
    assert out["portrait"]["row"] == [[0, -120], [0, 0], [0, 120]]
    assert out["portrait"]["grid"] == [[-50, -50], [50, -50], [-50, 50], [50, 50]]
    assert out["landscape"]["grid"][3] == [0, 50]          # a short last row is centred


@skia_only
def test_reframe_aims_portrait_at_heroes_and_leaves_landscape(tmp_path):
    out = run('''
        from motion2d.core.loader import build
        from motion2d.prepare import copy_fonts
        copy_fonts(FILM, log=lambda *a: None)

        land = build(FILM, (1920, 1080)).worlds[0].camera.keys
        port = build(FILM, (1080, 1920)).worlds[0].camera.keys
        print(json.dumps({"land": land, "port": port}))
    ''', tmp_path, {"scene.py": REFRAME_SCENE})
    assert [k[1] for k in out["land"]] == [[960, 540, 1.0, 0.0], [900, 500, 1.1, 0.0]]
    for _, (x, y, z, _r), _ in out["port"]:
        assert (round(x), round(y)) == (400, 300)
        assert z == pytest.approx(1080 * 0.86 / 600, rel=0.02)


@skia_only
def test_a_portrait_branch_does_not_change_the_landscape_film(tmp_path):
    out = run('''
        import hashlib
        from motion2d.core.loader import build
        from motion2d.core.render import Renderer
        from motion2d.prepare import copy_fonts
        copy_fonts(FILM, log=lambda *a: None)
        res = []
        for name in ("plain.py", "branch.py"):
            (FILM / "scene.py").write_text((FILM / name).read_text())
            film = build(FILM, (640, 360))
            r = Renderer(film, 640, 360)
            frames = [hashlib.sha1(r.frame_at(t).tobytes()).hexdigest() for t in (0.2, 1.5, 3.0, 5.0, 9.0)]
            res.append({"keys": film.worlds[0].camera.keys, "items": len(list(film.all_nodes())), "frames": frames})
        print(json.dumps(res))
    ''', tmp_path, {"plain.py": BRANCH_BASE + "    return film\n",
                    "branch.py": BRANCH_BASE + BRANCH + "    return film\n"})
    assert out[0] == out[1]


@skia_only
def test_settle_holds_the_camera_before_a_short_starts(tmp_path):
    out = run('''
        from motion2d.core.film import Film
        from motion2d.core.timing import Doc
        film = Film(Doc(FILM, (1080, 1920)))
        w = film.world("w")
        w.shot(0.0, 500, 500, 1.0).shot(4.0, 1500, 900, 1.4)
        before = w.camera.state(3.0)
        film.settle(3.0)
        states = [w.camera.state(t) for t in (2.7, 2.85, 3.0)]
        print(json.dumps({"before": before, "states": states, "speed": film.screen_speed(2.8),
                          "later": w.camera.state(4.0)}))
    ''', tmp_path)
    assert out["states"][0] == out["states"][1] == out["states"][2] == out["before"]
    assert out["speed"] == 0.0
    assert out["later"] == [1500, 900, 1.4, 0.0]


@skia_only
def test_blueprint_theme_reads(tmp_path):
    out = run('''
        from motion2d.lib.kit import contrast_ok
        from motion2d.lib.theme import Theme
        t = Theme("blueprint")
        print(json.dumps({"ink": contrast_ok(t["ink"], t["bg"]),
                          "signals": [contrast_ok(t[r], t["bg"], 3.0) for r in ("good", "bad", "accent")],
                          "glow_on_ink": None}))
    ''', tmp_path)
    assert out["ink"] and all(out["signals"])


# ---------------------------------------------------------------- Commons photos (plain Python)


class FakeWeb:
    def __init__(self, license="CC BY-SA 4.0"):
        self.license, self.calls = license, []

    def __call__(self, req, timeout=60):
        url = req.full_url
        self.calls.append(url)
        if "api.php" in url:
            body = {"query": {"pages": {"1": {"imageinfo": [{
                "url": "https://upload.example/full.jpg", "thumburl": "https://upload.example/thumb.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Mill.jpg",
                "extmetadata": {"LicenseShortName": {"value": self.license},
                                "Artist": {"value": "<a href='x'>A. Photographer</a>"}}}]}}}}
            data = json.dumps(body).encode()
        else:
            data = b"\xff\xd8jpegbytes"
        return _Resp(data)


class _Resp:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_commons_fetch_downloads_credits_and_caches(tmp_path):
    from motion2d import commons
    film = tmp_path / "film"
    film.mkdir()
    (film / "credits.md").write_text("Music: none\n")
    (film / "photos.json").write_text(json.dumps([{"file": "File:Mill.jpg", "as": "mill.jpg"}]))
    web = FakeWeb()
    recs = commons.fetch(film, opener=web, log=lambda *a: None)
    assert (film / "images" / "mill.jpg").read_bytes() == b"\xff\xd8jpegbytes"
    assert recs[0]["author"] == "A. Photographer" and recs[0]["license"] == "CC BY-SA 4.0"
    credits = (film / "credits.md").read_text()
    assert credits.startswith("Music: none") and "Mill.jpg: A. Photographer, CC BY-SA 4.0" in credits
    assert credits.count(commons.BEGIN) == 1
    n = len(web.calls)
    commons.fetch(film, opener=web, log=lambda *a: None)          # unchanged: nothing fetched again
    assert len(web.calls) == n
    assert (film / "credits.md").read_text().count(commons.BEGIN) == 1


@pytest.mark.parametrize("lic,ok", [("CC BY-SA 4.0", True), ("CC0", True), ("Public domain", True),
                                    ("CC BY-NC 2.0", False), ("CC BY-ND 4.0", False), ("All rights reserved", False)])
def test_commons_licences(lic, ok):
    from motion2d import commons
    assert commons.free(lic) is ok


def test_commons_refuses_a_non_free_photo_and_bad_names(tmp_path):
    from motion2d import commons
    film = tmp_path / "film"
    film.mkdir()
    (film / "photos.json").write_text(json.dumps([{"file": "Mill.jpg", "as": "mill.jpg"}]))
    with pytest.raises(commons.CommonsError, match="not free enough"):
        commons.fetch(film, opener=FakeWeb("CC BY-NC 2.0"), log=lambda *a: None)
    assert not (film / "images" / "mill.jpg").exists()
    (film / "photos.json").write_text(json.dumps([{"file": "Mill.jpg", "as": "../escape.jpg"}]))
    with pytest.raises(commons.CommonsError, match="plain image file name"):
        commons.fetch(film, opener=FakeWeb(), log=lambda *a: None)


# ---------------------------------------------------------------- the engine


def test_engine_copies_a_kit_short_instead_of_burning_captions(cfg, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("m2d_engine", REPO / "packs" / "styles" / "motion2d" / "engine.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    film = tmp_path / "film"
    film.mkdir()
    (cfg.plugin_dir / "scripts").mkdir(parents=True)
    (cfg.plugin_dir / "scripts" / "burn_captions.py").write_text("")
    e = mod.Motion2DEngine(cfg)
    [(step, cmd)] = e.captions(film, "../out/final.mp4", video="out/raw.mp4", audio="audio/mix.m4a")
    assert step == "burn" and "burn_captions.py" in " ".join(cmd)
    (film / "build.json").write_text(json.dumps({"kit": True}))
    [(step, cmd)] = e.captions(film, "../out/final.mp4", video="out/raw.mp4", audio="audio/mix.m4a")
    assert step == "burn" and cmd[0] == "ffmpeg" and "copy" in cmd
    assert cmd[-1] == str(film / "../out/final.mp4")
    [(step, cmd)] = e.captions(film, "../out/captions.srt", srt_only=True)
    assert "--srt-only" in cmd                       # the SRT is still written
