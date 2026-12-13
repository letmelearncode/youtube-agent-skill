"""Pure-Python tests for motion2d.chars (no skia required): rig FK, IK reach, poses, cast, walk lock, action overlaps."""
from __future__ import annotations

import math

import pytest

from motion2d.chars import cast, ik, poses, rig


def test_rig_is_1000_units_tall_and_feet_rest_on_ground():
    props = rig.proportions_for("average", height=1.0)
    fk = rig.solve_fk(props, poses.POSES["idle"])
    # Crown sits near -1000 and ankles/soles rest on ground (y ~ 0).
    assert fk["head_top"][1] == pytest.approx(-rig.PERSON_HEIGHT, abs=2.0)
    assert fk["sole_l"][1] == pytest.approx(0.0, abs=1.5)
    assert fk["sole_r"][1] == pytest.approx(0.0, abs=1.5)
    # 15 core articulated joints/bones are present.
    assert set(rig.BONES).issubset(fk.keys())


def test_two_bone_ik_lands_hand_within_tolerance_for_reachable_targets():
    l1, l2 = 148.0, 140.0
    sh = (40.0, -730.0)
    for target in ((210.0, -780.0), (160.0, -600.0), (100.0, -520.0), (240.0, -730.0)):
        ang1, ang2, end_xy = ik.solve_two_bone_ik(sh, target, l1, l2, bend_dir=-1)
        # Forward verify using rig.step matching Skia canvas rotations.
        elbow = rig.step(sh[0], sh[1], ang1, 0.0, l1)
        hand = rig.step(elbow[0], elbow[1], ang1 + ang2, 0.0, l2)
        err = math.hypot(hand[0] - target[0], hand[1] - target[1])
        dist = math.hypot(target[0] - sh[0], target[1] - sh[1])
        assert err <= max(1.0, 0.05 * dist)
        assert end_xy == pytest.approx(hand, abs=1e-4)


def test_two_bone_ik_clamps_gracefully_beyond_max_reach():
    sh = (0.0, -730.0)
    target = (600.0, -730.0)  # well past l1 + l2
    ang1, ang2, end_xy = ik.solve_two_bone_ik(sh, target, 148.0, 140.0, bend_dir=-1)
    reach = math.hypot(end_xy[0] - sh[0], end_xy[1] - sh[1])
    assert 275.0 <= reach <= 288.0
    # Arm points toward target direction (+x).
    assert end_xy[0] > 250.0
    assert abs(end_xy[1] - sh[1]) < 30.0


def test_all_fifteen_poses_exist_and_blend_smoothly():
    expected = {
        "idle", "stand_proud", "point", "wave", "cheer", "shrug", "think", "facepalm",
        "sit", "type", "hold", "count_money", "slump", "run", "handshake",
    }
    assert expected.issubset(poses.POSES.keys())
    a, b = poses.POSES["idle"], poses.POSES["cheer"]
    mid = poses.blend_pose(a, b, 0.5)
    assert poses.blend_pose(a, b, 0.0)["upper_arm_r"] == pytest.approx(a.get("upper_arm_r", 0.0))
    assert poses.blend_pose(a, b, 1.0)["upper_arm_r"] == pytest.approx(b["upper_arm_r"])
    lo, hi = min(a.get("upper_arm_r", 0.0), b["upper_arm_r"]), max(a.get("upper_arm_r", 0.0), b["upper_arm_r"])
    assert lo < mid["upper_arm_r"] < hi


def test_walk_cycle_keeps_planted_foot_within_two_units():
    props = rig.proportions_for("average", height=1.0)
    # Walk 900 units over 3.0s; test every frame during mid-walk stance phases.
    x0, x1 = 0.0, 900.0
    t0, t1 = 0.0, 3.0
    step_len = poses.DEFAULT_STEP

    def world_foot(side: str, t: float) -> tuple[float, float, bool]:
        dist = (x1 - x0) * ((t - t0) / (t1 - t0))
        x = x0 + dist
        gait = poses.walk_gait(dist, props, is_run=False, direction=1, blend=1.0, step_len=step_len)
        fk = rig.solve_fk(props, gait["pose"], offset_x=x, offset_y=gait["bob_y"])
        return fk[f"ankle_{side}"][0], fk[f"ankle_{side}"][1], gait[f"planted_{side}"]

    samples = [world_foot("r", 0.05 * i) for i in range(60)]
    # Group contiguous planted runs (skip first/last sample on boundary transition) and measure drift.
    runs: list[list[float]] = []
    cur: list[float] = []
    for wx, _wy, planted in samples:
        if planted:
            cur.append(wx)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    assert len(runs) >= 2
    for run in runs:
        if len(run) >= 3:
            drift = max(run) - min(run)
            assert drift <= 2.0, f"planted foot slipped by {drift:.2f} units"


def test_action_overlap_validation_rejects_conflicting_intervals():
    # Sequential walk then pose then concurrent say + look_at is valid.
    plan = poses.compile_actions(
        [
            (0.0, "walk_to", 400.0, 1.5),
            (1.6, "pose", "think"),
            (1.7, "say", 3.0),
            (1.8, "look_at", (900.0, -500.0)),
        ],
        start_x=0.0,
    )
    assert plan["locomotion"]

    # Overlapping walk_to + walk_to raises.
    with pytest.raises(ValueError, match="overlap"):
        poses.compile_actions([(0.0, "walk_to", 300.0, 2.0), (1.0, "walk_to", 600.0, 2.0)], start_x=0.0)

    # Pose change during active walk_to raises.
    with pytest.raises(ValueError, match="overlap"):
        poses.compile_actions([(0.0, "walk_to", 300.0, 2.0), (0.8, "pose", "sit")], start_x=0.0)

    # Overlapping say intervals raise.
    with pytest.raises(ValueError, match="overlap"):
        poses.compile_actions([(0.5, "say", 2.0), (1.5, "say", 3.0)], start_x=0.0)


def test_deterministic_blink_and_cast_presets():
    b1 = poses.blink_open("founder", 2.73)
    b2 = poses.blink_open("founder", 5.10)
    assert poses.blink_open("founder", 2.73) == b1
    assert 0.0 <= b1 <= 1.0 and 0.0 <= b2 <= 1.0
    # Across a 10s span at least one blink happens.
    vals = [poses.blink_open("founder", i * 0.04) for i in range(250)]
    assert min(vals) < 0.3

    assert len(cast.PRESETS) >= 8
    spec = cast.get_spec("vikram")
    assert spec.name == "Vikram"
    assert spec.clothes in cast.CLOTHES
    assert spec.headwear in cast.HEADWEAR
    assert 0 <= spec.skin <= 4 and 0 <= spec.hair_color <= 4


def test_head_scale_enlarges_the_head_only():
    base = rig.proportions_for("average", 1.0)
    big = rig.proportions_for("average", 1.0, head_scale=1.25)
    assert big.head_h == pytest.approx(base.head_h * 1.25) and big.head_w == pytest.approx(base.head_w * 1.25)
    assert (big.leg_height, big.torso_w, big.upper_arm_len) == (base.leg_height, base.torso_w, base.upper_arm_len)
    assert cast.CharacterSpec(name="x").head_scale == 1.25          # the owner's default, 2026-12-08
    with pytest.raises(ValueError):
        cast.CharacterSpec(name="x", head_scale=2.0)


def test_glasses_are_a_cue_and_presets_are_generic():
    wearing = [k for k, s in cast.PRESETS.items() if s.glasses != "none"]
    assert 2 <= len(wearing) <= 3, wearing
    assert "jamshedji" not in cast.PRESETS and "jamsetji" not in cast.PRESETS
