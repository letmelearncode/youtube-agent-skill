"""15-bone 2D character skeleton and forward kinematics (pure Python, Skia coordinate convention).

A standing neutral character is PERSON_HEIGHT = 1000.0 world units tall with soles resting on y = 0
and crown near y = -1000.0, facing right (+x) by default.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

PERSON_HEIGHT = 1000.0

# The 15 primary articulated skeleton bones (matching spec §4.4):
# centerline: hips -> spine -> chest -> neck -> head (5, or grouped as 3+2)
# arms (x2): upper_arm -> forearm -> hand (6)
# legs (x2): thigh -> shin -> foot (6)
# Core 15 bones used directly in IK/pose tables plus auxiliary clavicle/hip/neck sockets.
BONES = (
    "hips",
    "spine",
    "chest",
    "head",
    "upper_arm_l",
    "forearm_l",
    "hand_l",
    "upper_arm_r",
    "forearm_r",
    "hand_r",
    "thigh_l",
    "shin_l",
    "foot_l",
    "thigh_r",
    "shin_r",
    "foot_r",
)

JOINT_KEYS = (
    "root_dx",
    "root_dy",
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "shoulder_l",
    "upper_arm_l",
    "forearm_l",
    "hand_l",
    "shoulder_r",
    "upper_arm_r",
    "forearm_r",
    "hand_r",
    "hip_l",
    "thigh_l",
    "shin_l",
    "foot_l",
    "hip_r",
    "thigh_r",
    "shin_r",
    "foot_r",
)

BUILD_PRESETS: dict[str, dict[str, float]] = {
    "slim": {"w": 0.84, "limb": 0.84, "head": 0.96},
    "average": {"w": 1.00, "limb": 1.00, "head": 1.00},
    "broad": {"w": 1.24, "limb": 1.16, "head": 1.04},
    "tall": {"w": 0.95, "limb": 0.95, "head": 0.95},
    "compact": {"w": 1.12, "limb": 1.06, "head": 1.08},
}


@dataclass(frozen=True)
class RigProportions:
    scale: float
    torso_w: float
    hip_w: float
    shoulder_x: float
    hip_x: float
    thigh_len: float
    shin_len: float
    ankle_h: float
    foot_len: float
    foot_h: float
    upper_arm_len: float
    forearm_len: float
    hand_len: float
    spine_len: float
    chest_len: float
    neck_len: float
    head_h: float
    head_w: float
    limb_r: float

    @property
    def leg_height(self) -> float:
        return self.thigh_len + self.shin_len + self.ankle_h

    @property
    def total_height(self) -> float:
        return self.leg_height + self.spine_len + self.chest_len + self.neck_len + self.head_h


def proportions_for(build: str = "average", height: float = 1.0, head_scale: float = 1.0) -> RigProportions:
    """Build proportional dimensions in world units (1000 units tall at height=1.0).

    head_scale enlarges the head alone (CharacterSpec's default is 1.25, the owner's choice of
    2026-12-08: faces read at 1080p and in Shorts); the body below the neck does not change."""
    p = BUILD_PRESETS.get(build, BUILD_PRESETS["average"])
    s = float(height)
    w = p["w"]
    lb = p["limb"]
    hd = p["head"]
    # Total vertical sum = 1000 * s at head_scale 1: 490 legs + 255 torso + 35 neck + 220 head.
    return RigProportions(
        scale=s,
        torso_w=116.0 * s * w,
        hip_w=96.0 * s * w,
        shoulder_x=48.0 * s * w,
        hip_x=22.0 * s * w,
        thigh_len=235.0 * s,
        shin_len=235.0 * s,
        ankle_h=20.0 * s,
        foot_len=76.0 * s,
        foot_h=28.0 * s,
        upper_arm_len=148.0 * s,
        forearm_len=140.0 * s,
        hand_len=40.0 * s,
        spine_len=110.0 * s,
        chest_len=145.0 * s,
        neck_len=35.0 * s,
        head_h=220.0 * s * head_scale,
        head_w=174.0 * s * hd * head_scale,
        limb_r=23.0 * s * lb,
    )


def step(x: float, y: float, angle_deg: float, lx: float, ly: float) -> tuple[float, float]:
    """Transform local (lx, ly) by translation (x, y) then rotation angle_deg (Skia y-down)."""
    r = math.radians(angle_deg)
    c, s = math.cos(r), math.sin(r)
    return (x + lx * c - ly * s, y + lx * s + ly * c)


def solve_fk(
    props: RigProportions,
    pose: dict[str, float],
    *,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> dict[str, tuple[float, ...]]:
    """Compute world-space bone origins, angles, and tip points from a joint-angle pose dict.

    Angles follow Skia canvas clockwise degrees (0 is downward for arms/legs, upward for torso).
    """
    hx = offset_x + pose.get("root_dx", 0.0)
    hy = -props.leg_height + offset_y + pose.get("root_dy", 0.0)
    hip_rot = pose.get("hips", 0.0)

    spine_ang = hip_rot * 0.4 + pose.get("spine", 0.0)
    spine_end = step(hx, hy, spine_ang, 0.0, -props.spine_len)

    chest_ang = spine_ang + pose.get("chest", 0.0)
    chest_end = step(spine_end[0], spine_end[1], chest_ang, 0.0, -props.chest_len)

    neck_ang = chest_ang + pose.get("neck", 0.0)
    neck_end = step(chest_end[0], chest_end[1], neck_ang, 0.0, -props.neck_len)

    head_ang = neck_ang + pose.get("head", 0.0)
    head_top = step(neck_end[0], neck_end[1], head_ang, 0.0, -props.head_h)
    head_center = step(neck_end[0], neck_end[1], head_ang, 0.0, -props.head_h * 0.50)

    out: dict[str, tuple[float, ...]] = {
        "hips": (hx, hy, hip_rot, hx, hy),
        "spine": (hx, hy, spine_ang, spine_end[0], spine_end[1]),
        "chest": (spine_end[0], spine_end[1], chest_ang, chest_end[0], chest_end[1]),
        "neck": (chest_end[0], chest_end[1], neck_ang, neck_end[0], neck_end[1]),
        "head": (neck_end[0], neck_end[1], head_ang, head_top[0], head_top[1]),
        "head_top": head_top,
        "head_center": head_center,
        "chin": step(neck_end[0], neck_end[1], head_ang, props.head_w * 0.24, -props.head_h * 0.14),
        "forehead": step(neck_end[0], neck_end[1], head_ang, props.head_w * 0.28, -props.head_h * 0.68),
    }

    # Arms: far (_l) attaches at +shoulder_x, near (_r) at -shoulder_x (3/4 right-facing rig).
    for side, sx_sign in (("l", 1.0), ("r", -1.0)):
        sh_x, sh_y = step(chest_end[0], chest_end[1], chest_ang, sx_sign * props.shoulder_x, 14.0 * props.scale)
        sh_ang = chest_ang + pose.get(f"shoulder_{side}", 0.0)
        u_ang = sh_ang + pose.get(f"upper_arm_{side}", 0.0)
        el_x, el_y = step(sh_x, sh_y, u_ang, 0.0, props.upper_arm_len)
        f_ang = u_ang + pose.get(f"forearm_{side}", 0.0)
        wr_x, wr_y = step(el_x, el_y, f_ang, 0.0, props.forearm_len)
        h_ang = f_ang + pose.get(f"hand_{side}", 0.0)
        tp_x, tp_y = step(wr_x, wr_y, h_ang, 0.0, props.hand_len)
        out[f"shoulder_{side}"] = (sh_x, sh_y, sh_ang, sh_x, sh_y)
        out[f"upper_arm_{side}"] = (sh_x, sh_y, u_ang, el_x, el_y)
        out[f"forearm_{side}"] = (el_x, el_y, f_ang, wr_x, wr_y)
        out[f"hand_{side}"] = (wr_x, wr_y, h_ang, tp_x, tp_y)
        out[f"elbow_{side}"] = (el_x, el_y)
        out[f"wrist_{side}"] = (wr_x, wr_y)
        out[f"hand_tip_{side}"] = (tp_x, tp_y)

    # Legs: far (_l) at +hip_x, near (_r) at -hip_x.
    for side, hx_sign in (("l", 1.0), ("r", -1.0)):
        hip_px, hip_py = step(hx, hy, hip_rot * 0.3, hx_sign * props.hip_x, 0.0)
        h_ang = hip_rot * 0.25 + pose.get(f"hip_{side}", 0.0)
        th_ang = h_ang + pose.get(f"thigh_{side}", 0.0)
        kn_x, kn_y = step(hip_px, hip_py, th_ang, 0.0, props.thigh_len)
        sh_ang = th_ang + pose.get(f"shin_{side}", 0.0)
        an_x, an_y = step(kn_x, kn_y, sh_ang, 0.0, props.shin_len)
        ft_ang = sh_ang + pose.get(f"foot_{side}", 0.0)
        toe_x, toe_y = step(an_x, an_y, ft_ang, props.foot_len * 0.72, props.ankle_h * 0.5)
        sole_x, sole_y = step(an_x, an_y, ft_ang, 0.0, props.ankle_h)
        out[f"hip_{side}"] = (hip_px, hip_py, h_ang, hip_px, hip_py)
        out[f"thigh_{side}"] = (hip_px, hip_py, th_ang, kn_x, kn_y)
        out[f"shin_{side}"] = (kn_x, kn_y, sh_ang, an_x, an_y)
        out[f"foot_{side}"] = (an_x, an_y, ft_ang, toe_x, toe_y)
        out[f"knee_{side}"] = (kn_x, kn_y)
        out[f"ankle_{side}"] = (an_x, an_y)
        out[f"sole_{side}"] = (sole_x, sole_y)

    return out
