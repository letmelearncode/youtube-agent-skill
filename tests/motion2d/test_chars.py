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
