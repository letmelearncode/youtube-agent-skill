"""CLI and skia-backed tests for motion2d.chars and templates/motion2d_cast."""
from __future__ import annotations

import json
import math
import shutil

import pytest

from tests.motion2d.test_engine import PY, REPO, _has_skia, cli

pytestmark = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")

TEMPLATE = REPO / "templates" / "motion2d_cast"


@pytest.fixture
def cast_film(tmp_path):
    p = tmp_path / "film"
    shutil.copytree(
        TEMPLATE,
        p,
        ignore=shutil.ignore_patterns("out", "sfx_cues.json", "__pycache__", "fonts", "build.json"),
    )
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    return p


def _run_py(code: str, cwd=None) -> str:
    import subprocess
    r = subprocess.run([str(PY), "-c", code], cwd=str(cwd or REPO), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def test_cast_sheet_passes_selfcheck_lint_texts_and_cues(cast_film):
    build = json.loads((cast_film / "build.json").read_text())
    assert build["problems"] == [] and len(build["worlds"]) == 4

    r = cli("selfcheck", "--size", "640x360", project=cast_film)
    assert r.returncode == 0, r.stdout + r.stderr
    assert cli("lint", project=cast_film).returncode == 0
    assert cli("texts", "--check", project=cast_film).returncode == 0
    r_cues = cli("cues", project=cast_film)
    assert r_cues.returncode == 0, r_cues.stderr
    cues = json.loads((cast_film / "sfx_cues.json").read_text())["cues"]
    assert len(cues) >= 3


def test_every_pose_renders_cleanly_for_every_cast_member(cast_film):
    out = _run_py(f"""
import sys; sys.path.insert(0, {str(REPO)!r})
from motion2d.chars.cast import Cast
from motion2d.chars.poses import POSES
from motion2d.core.checks import bounds_problems
from motion2d.core.film import Film
from motion2d.core.timing import Doc

names = ("jamshedji", "ananya", "harpreet", "meera", "kenji", "lin", "arthur", "zoya")
doc = Doc({str(cast_film)!r})
for pose_name in sorted(POSES):
    film = Film(doc, duration=1.0)
    w = film.world("w")
    w.shot(0.0, 960, 540, 0.8)
    for i, name in enumerate(names):
        w.add(Cast.person(name, x=150 + i * 230, y=750, scale=0.45, pose=pose_name, id=f"{{name}}_{{pose_name}}"))
    probs = bounds_problems(film, 640, 360, [0.5])
    assert not probs, f"pose {{pose_name}} failed bounds: {{probs}}"
print("ok", len(POSES), len(names))
""")
    assert f"ok {15} {8}" in out


def test_feet_do_not_slide_point_lands_within_5pct_blink_deterministic_and_overlap_errors(cast_film):
    out = _run_py(f"""
import math, sys; sys.path.insert(0, {str(REPO)!r})
from motion2d.chars.cast import Cast
from motion2d.chars import poses

c = Cast.person("harpreet", x=100.0, y=750.0, scale=0.5, id="walk_test")
c.act([(0.0, "walk_to", 900.0, 3.0)])
planted_xs = []
for i in range(61):
    t = i * 0.05
    wx = c._world_x(t)
    g = poses.walk_gait(abs(wx - 100.0) / 0.5, c.props, blend=1.0)
    fk, facing, *_ = c.fk_at(t)
    if 0.25 <= t <= 2.75 and g["planted_r"]:
        planted_xs.append((i, wx + fk["ankle_r"][0] * facing * 0.5))
# Group consecutive planted intervals and verify each stays <= 2.0 world units
runs, cur = [], []
prev_i = -99
for idx, ax in planted_xs:
    if idx == prev_i + 1:
        cur.append(ax)
    else:
        if cur: runs.append(cur)
        cur = [ax]
    prev_i = idx
if cur: runs.append(cur)
assert len(runs) >= 2
for run in runs:
    assert max(run) - min(run) <= 2.0, f"foot slipped {{max(run) - min(run):.2f}}"

# Point IK lands hand within 5% of target
p = Cast.person("kenji", x=400.0, y=750.0, scale=1.0, id="point_test")
tx, ty = 600.0, 120.0
p.act([(0.0, "point_at", (tx, ty))])
fk, facing, *_ = p.fk_at(0.5)
sh_world = (400.0 + fk["shoulder_r"][0] * facing, 750.0 + fk["shoulder_r"][1])
hx, hy, hang, txp, typ = fk["hand_r"]
hand_world = (400.0 + ((hx + txp) * 0.5) * facing, 750.0 + (hy + typ) * 0.5)
err = math.hypot(hand_world[0] - tx, hand_world[1] - ty)
reach_d = math.hypot(tx - sh_world[0], ty - sh_world[1])
assert err <= 0.05 * reach_d, f"point err={{err:.2f}} > 5% of {{reach_d:.2f}}"

# Deterministic blinks
assert poses.blink_open("kenji", 3.14) == poses.blink_open("kenji", 3.14)

# Overlapping actions raise
try:
    Cast.person("ananya", x=0, y=750).act([(1.0, "walk_to", 400.0, 2.0), (1.5, "pose", "think")])
    raise AssertionError("expected ValueError")
except ValueError:
    pass
print("all_assertions_ok")
""")
    assert "all_assertions_ok" in out


def test_handshake_hands_meet_within_six_units_and_headwear_and_run_settle(cast_film):
    out = _run_py(f"""
import math, sys; sys.path.insert(0, {str(REPO)!r})
import skia
from motion2d.chars.cast import Cast
from motion2d.chars.parts import headwear_rim_points
from motion2d.chars.poses import POSES
from motion2d.core.node import Ctx, Node
from motion2d.lib.theme import Theme

# 1. Handshake at scale=1.0: both characters' rendered hand grip points meet within <= 6 units
root = Node()
p1 = root.add(Cast.person("jamshedji", x=0.0, y=950.0, scale=1.0, facing=1, id="hs_1"))
p2 = root.add(Cast.person("arthur", x=270.0, y=950.0, scale=1.0, facing=-1, id="hs_2"))
p1.act([(0.0, "shake_hands", "hs_2")])
p2.act([(0.0, "shake_hands", "hs_1")])
fk1, f1, *_ = p1.fk_at(0.6)
fk2, f2, *_ = p2.fk_at(0.6)
hx1, hy1, _, tx1, ty1 = fk1["hand_r"]
hx2, hy2, _, tx2, ty2 = fk2["hand_l"]
w1 = (0.0 + ((hx1 + tx1) * 0.5) * f1, 950.0 + (hy1 + ty1) * 0.5)
w2 = (270.0 + ((hx2 + tx2) * 0.5) * f2, 950.0 + (hy2 + ty2) * 0.5)
hs_dist = math.hypot(w1[0] - w2[0], w1[1] - w2[1])
assert hs_dist <= 6.0, f"handshake hands {{hs_dist:.2f}} units apart (> 6.0)"

# 2. Headwear lower rim touches/overlaps the head outline in every pose (geometry + rendered pixels)
for name in ("lin", "jamshedji", "arthur", "harpreet"):
    for pose_name in POSES:
        ch = Cast.person(name, x=0.0, y=950.0, scale=1.0, pose=pose_name)
        rim = headwear_rim_points(ch.spec, ch.props)
        assert rim, f"no rim points for {{name}}"
        w, h = ch.props.head_w, ch.props.head_h
        for rx, ry in rim:
            ell = (rx / (w * 0.46)) ** 2 + ((ry + h * 0.49) / (h * 0.47)) ** 2
            assert ell <= 1.02, f"{{name}} in {{pose_name}} rim ({{rx:.1f}}, {{ry:.1f}}) outside head outline ({{ell:.2f}})"

# Pixel check: along the head-to-headwear seam of lin (cap) and jamshedji (topi) in idle & slump,
# no background-colored gap separates headwear from head/hair.
surf = skia.Surface(400, 400)
c = surf.getCanvas()
bg = (243, 233, 214)
ctx = Ctx(None, 400, 400, "landscape", 30.0, theme=Theme("ledger"))
for name in ("lin", "jamshedji"):
    for pose_name in ("idle", "slump"):
        c.clear(skia.Color4f(bg[0]/255, bg[1]/255, bg[2]/255, 1.0))
        ch = Cast.person(name, x=200.0, y=380.0, scale=0.34, pose=pose_name)
        ch.render(c, 0.5, ctx)
        img = surf.makeImageSnapshot()
        arr = img.toarray()
        fk, *_ = ch.fk_at(0.5)
        hx, hy, hang, _, _ = fk["head"]
        rad = math.radians(hang)
        for rx, ry in headwear_rim_points(ch.spec, ch.props):
            lx = hx + rx * math.cos(rad) - ry * math.sin(rad)
            ly = hy + rx * math.sin(rad) + ry * math.cos(rad)
            px = int(round(200.0 + lx * 0.34))
            py = int(round(380.0 + ly * 0.34))
            r, g, b = int(arr[py, px, 2]), int(arr[py, px, 1]), int(arr[py, px, 0])
            diff = abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2])
            assert diff > 25, f"gap at rim of {{name}} {{pose_name}} at ({{px}}, {{py}}): rgb=({{r}},{{g}},{{b}})"

# 3. Raised near arm stays clear of the face oval in wave and cheer
for name in ("arthur", "zoya", "ananya"):
    for pose_name in ("wave", "cheer"):
        ch = Cast.person(name, x=0.0, y=950.0, scale=1.0, pose=pose_name)
        fk, *_ = ch.fk_at(0.5)
        hc_x, hc_y = fk["head_center"]
        for pt_key in ("wrist_r", "hand_tip_r"):
            px, py = fk[pt_key]
            d_face = ((px - hc_x) / (ch.props.head_w * 0.44)) ** 2 + ((py - hc_y) / (ch.props.head_h * 0.45)) ** 2
            assert d_face > 1.0, f"{{name}} {{pose_name}} {{pt_key}} overlaps face ({{d_face:.2f}})"

# 4. Run blend-out keeps the planted foot locked (no 8-unit skid at t=2.45 of a 0.5..2.5 run)
kenji = Cast.person("kenji", x=100.0, y=950.0, scale=1.0, id="run_settle")
kenji.act([(0.5, "run_to", 900.0, 2.0)])
# Sample the last 0.18s blend-out [2.32, 2.50] at 60 fps
plant_samples = []
for step_i in range(12):
    t = 2.32 + step_i * (0.18 / 11.0)
    wx = kenji._world_x(t)
    fk, facing, *_ = kenji.fk_at(t)
    # Identify planted foot at blend-out start (lowest sole)
    if step_i == 0:
        side = "r" if fk["sole_r"][1] >= fk["sole_l"][1] else "l"
    plant_samples.append(wx + fk[f"sole_{{side}}"][0] * facing)
drift = max(plant_samples) - min(plant_samples)
assert drift <= 1.5, f"run blend-out planted foot skidded by {{drift:.2f}} units"

# Post-arrival settle [2.50, 2.68]: other foot stays planted cleanly at target x=900
settle_side = "l" if side == "r" else "r"
settle_samples = []
for step_i in range(11):
    t = 2.50 + step_i * (0.18 / 10.0)
    wx = kenji._world_x(t)
    fk, facing, *_ = kenji.fk_at(t)
    settle_samples.append(wx + fk[f"sole_{{settle_side}}"][0] * facing)
settle_drift = max(settle_samples) - min(settle_samples)
assert settle_drift <= 1.5, f"post-run settle foot drifted by {{settle_drift:.2f}} units"
print("must_fix_checks_ok")
""")
    assert "must_fix_checks_ok" in out
