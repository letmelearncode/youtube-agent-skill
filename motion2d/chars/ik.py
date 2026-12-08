"""Two-bone analytic inverse kinematics (pure Python) for arms and non-sliding legs."""
from __future__ import annotations

import math

from motion2d.chars.rig import step


def _wrap180(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def solve_two_bone_ik(
    root_xy: tuple[float, float],
    target_xy: tuple[float, float],
    l1: float,
    l2: float,
    bend_dir: int = -1,
    max_reach: float = 0.995,
) -> tuple[float, float, tuple[float, float]]:
    """Solve planar two-bone IK in Skia downward-zero degree coordinates.

    At angle 0 a bone points down along (0, +L). bend_dir (+1 or -1) picks the elbow/knee side.
    Returns (upper_world_deg, lower_rel_deg, achieved_end_xy).
    """
    dx = target_xy[0] - root_xy[0]
    dy = target_xy[1] - root_xy[1]
    raw_d = math.hypot(dx, dy)
    min_d = abs(l1 - l2) + 1e-3
    max_d = (l1 + l2) * max_reach
    d = max(min_d, min(max_d, raw_d))

    # Angle of vector (dx, dy) relative to downward +y axis in Skia rotate(deg) coordinates:
    # step(0, 0, ang, 0, L) = (-L*sin(ang), +L*cos(ang)) => ang = atan2(-dx, dy).
    dir_deg = math.degrees(math.atan2(-dx, dy)) if raw_d > 1e-6 else 0.0

    cos_a = max(-1.0, min(1.0, (l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d)))
    alpha = math.degrees(math.acos(cos_a))

    cos_b = max(-1.0, min(1.0, (l1 * l1 + l2 * l2 - d * d) / (2.0 * l1 * l2)))
    interior_b = math.degrees(math.acos(cos_b))

    sign = 1.0 if bend_dir >= 0 else -1.0
    ang1 = _wrap180(dir_deg - sign * alpha)
    ang2 = _wrap180(sign * (180.0 - interior_b))

    mid = step(root_xy[0], root_xy[1], ang1, 0.0, l1)
    end_xy = step(mid[0], mid[1], ang1 + ang2, 0.0, l2)
    return ang1, ang2, end_xy


def aim_arm_pose(
    fk: dict[str, tuple[float, ...]],
    props,
    target_xy: tuple[float, float],
    side: str = "r",
    bend_dir: int = -1,
    hand_length_fraction: float = 0.55,
) -> dict[str, float]:
    """Return local joint angle overrides for `upper_arm_{side}`, `forearm_{side}`, `hand_{side}`."""
    sh_x, sh_y, sh_ang, _, _ = fk[f"shoulder_{side}"]
    effective_l2 = props.forearm_len + props.hand_len * hand_length_fraction
    ang1, ang2, _ = solve_two_bone_ik((sh_x, sh_y), target_xy, props.upper_arm_len, effective_l2, bend_dir=bend_dir)
    return {
        f"upper_arm_{side}": _wrap180(ang1 - sh_ang),
        f"forearm_{side}": ang2,
        f"hand_{side}": 0.0,
    }


def solve_leg_pose(
    hip_xy: tuple[float, float],
    hip_base_ang: float,
    ankle_target_xy: tuple[float, float],
    props,
    side: str = "r",
    foot_world_deg: float = 0.0,
) -> dict[str, float]:
    """Compute local leg angles (`thigh_{side}`, `shin_{side}`, `foot_{side}`) for an ankle target.

    bend_dir=+1 bends knees naturally forward (+x) and keeps shins sweeping behind.
    """
    ang1, ang2, _ = solve_two_bone_ik(
        hip_xy, ankle_target_xy, props.thigh_len, props.shin_len, bend_dir=1, max_reach=0.998
    )
    shin_world = ang1 + ang2
    return {
        f"thigh_{side}": _wrap180(ang1 - hip_base_ang),
        f"shin_{side}": ang2,
        f"foot_{side}": _wrap180(foot_world_deg - shin_world),
    }
