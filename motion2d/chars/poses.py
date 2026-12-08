"""Character poses, eased blending, distance-locked walk/run cycle, blinking, and action validation."""
from __future__ import annotations

import math

from motion2d.core import ease as E
from motion2d.chars import ik, rig

DEFAULT_STEP = 165.0
RUN_STEP = 235.0
DEFAULT_BLEND = 0.28
_MASK = (1 << 64) - 1


def seeded_rand(*keys) -> float:
    """Pure splitmix64 PRNG matching motion2d.core.node.rand without requiring skia."""
    x = 0x9E3779B97F4A7C15
    for k in keys:
        if isinstance(k, str):
            k = sum((ord(ch) * 131 ** i) & _MASK for i, ch in enumerate(k))
        x = (x ^ (int(k) & _MASK)) & _MASK
        x = (x + 0x9E3779B97F4A7C15) & _MASK
        z = x
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK
        x = z ^ (z >> 31)
    return (x >> 11) / float(1 << 53)


def blink_open(char_id: str, t: float) -> float:
    """Deterministic eye openness in [0.08, 1.0]: seeded blink every 2.5-4.0 s."""
    if t < 0:
        return 1.0
    slot = int(t // 2.8)
    period = 2.5 + 1.5 * seeded_rand("blink_p", char_id, slot)
    t_blink = slot * 2.8 + (period - 1.5) * seeded_rand("blink_t", char_id, slot)
    dt = t - t_blink
    dur = 0.14
    if 0.0 <= dt <= dur:
        return max(0.08, 1.0 - 0.92 * math.sin(math.pi * dt / dur))
    return 1.0


# 15 core poses matching spec §4.4 and the hand-over brief.
POSES: dict[str, dict[str, float]] = {
    "idle": {
        "upper_arm_l": -7.0, "forearm_l": -12.0,
        "upper_arm_r": 7.0, "forearm_r": -14.0,
        "thigh_l": -2.0, "shin_l": 4.0, "foot_l": -2.0,
        "thigh_r": 2.0, "shin_r": 2.0, "foot_r": -4.0,
    },
    "stand_proud": {
        "chest": -4.0, "head": -3.0,
        "upper_arm_l": 16.0, "forearm_l": -45.0,
        "upper_arm_r": 20.0, "forearm_r": -55.0,
        "thigh_l": -5.0, "shin_l": 5.0,
        "thigh_r": 5.0, "shin_r": 2.0,
    },
    "point": {
        "chest": 4.0, "head": 4.0,
        "upper_arm_l": 10.0, "forearm_l": -16.0,
        "upper_arm_r": -92.0, "forearm_r": -4.0,
    },
    "wave": {
        "head": -5.0,
        "upper_arm_l": 8.0, "forearm_l": -12.0,
        "upper_arm_r": -98.0, "forearm_r": -68.0, "hand_r": 12.0,
    },
    "cheer": {
        "chest": -5.0, "head": -7.0, "root_dy": -6.0,
        "upper_arm_l": -140.0, "forearm_l": -12.0,
        "upper_arm_r": 140.0, "forearm_r": 12.0,
        "thigh_l": -6.0, "shin_l": 10.0, "thigh_r": 4.0, "shin_r": 8.0,
    },
    "shrug": {
        "head": 4.0, "shoulder_l": -8.0, "shoulder_r": -8.0,
        "upper_arm_l": -34.0, "forearm_l": -72.0, "hand_l": 20.0,
        "upper_arm_r": 32.0, "forearm_r": -82.0, "hand_r": 20.0,
    },
    "think": {
        "spine": 3.0, "chest": 3.0, "head": 8.0,
        "upper_arm_l": 10.0, "forearm_l": -62.0,
        "upper_arm_r": -34.0, "forearm_r": -122.0, "hand_r": -12.0,
    },
    "facepalm": {
        "spine": 5.0, "chest": 6.0, "head": 14.0,
        "upper_arm_l": 8.0, "forearm_l": -18.0,
        "upper_arm_r": -52.0, "forearm_r": -128.0, "hand_r": 10.0,
    },
    "sit": {
        "root_dy": 185.0, "spine": 3.0, "chest": -2.0,
        "upper_arm_l": -14.0, "forearm_l": -52.0,
        "upper_arm_r": 10.0, "forearm_r": -65.0,
        "thigh_l": -88.0, "shin_l": 86.0, "foot_l": 2.0,
        "thigh_r": -84.0, "shin_r": 82.0, "foot_r": 2.0,
    },
    "type": {
        "root_dy": 185.0, "spine": 8.0, "chest": 6.0, "head": 10.0,
        "upper_arm_l": -32.0, "forearm_l": -56.0, "hand_l": 12.0,
        "upper_arm_r": -22.0, "forearm_r": -64.0, "hand_r": 10.0,
        "thigh_l": -88.0, "shin_l": 86.0, "foot_l": 2.0,
        "thigh_r": -84.0, "shin_r": 82.0, "foot_r": 2.0,
    },
    "hold": {
        "upper_arm_l": 10.0, "forearm_l": -18.0,
        "upper_arm_r": -24.0, "forearm_r": -74.0, "hand_r": 8.0,
    },
    "count_money": {
        "spine": 4.0, "head": 9.0,
        "upper_arm_l": -36.0, "forearm_l": -68.0,
        "upper_arm_r": -20.0, "forearm_r": -78.0,
    },
    "slump": {
        "root_dy": 16.0, "spine": 14.0, "chest": 14.0, "neck": 8.0, "head": 18.0,
        "upper_arm_l": -12.0, "forearm_l": 8.0,
        "upper_arm_r": 14.0, "forearm_r": 6.0,
        "thigh_l": -8.0, "shin_l": 16.0, "foot_l": -8.0,
        "thigh_r": -6.0, "shin_r": 14.0, "foot_r": -8.0,
    },
    "run": {
        "root_dy": 28.0, "spine": 10.0, "chest": 8.0, "head": -4.0,
        "upper_arm_l": 34.0, "forearm_l": -88.0,
        "upper_arm_r": -42.0, "forearm_r": -92.0,
        "thigh_l": 20.0, "shin_l": 32.0,
        "thigh_r": -28.0, "shin_r": 22.0,
    },
    "handshake": {
        "spine": 4.0, "head": 3.0,
        "upper_arm_l": 8.0, "forearm_l": -14.0,
        "upper_arm_r": -80.0, "forearm_r": -14.0, "hand_r": 6.0,
    },
}

DEFAULT_POSE_EXPRESSION = {
    "idle": "neutral",
    "stand_proud": "happy",
    "point": "determined",
    "wave": "happy",
    "cheer": "excited",
    "shrug": "surprised",
    "think": "thinking",
    "facepalm": "worried",
    "sit": "neutral",
    "type": "neutral",
    "hold": "neutral",
    "count_money": "happy",
    "slump": "sad",
    "run": "determined",
    "handshake": "happy",
}


def get_pose(name: str) -> dict[str, float]:
    if name not in POSES:
        raise ValueError(f"unknown pose {name!r}; one of {', '.join(sorted(POSES))}")
    return dict(POSES[name])


def blend_pose(a: dict[str, float], b: dict[str, float], k: float) -> dict[str, float]:
    """Interpolate two joint-angle dicts cleanly; k in [0, 1]."""
    k = E.clamp(k)
    keys = set(a) | set(b)
    return {j: a.get(j, 0.0) + (b.get(j, 0.0) - a.get(j, 0.0)) * k for j in keys}


def _arm_swing_deg(phase: float, amp: float) -> tuple[float, float]:
    s = math.sin(phase * 2.0 * math.pi)
    return s * amp, -s * amp


def walk_gait(
    dist: float,
    props: rig.RigProportions,
    *,
    is_run: bool = False,
    direction: int = 1,
    blend: float = 1.0,
    step_len: float | None = None,
) -> dict:
    """Compute non-sliding walk/run joint angles from travelled distance `dist`.

    Solves leg IK directly from planted ground positions so a foot in stance maintains zero horizontal
    drift (< 0.5 units) relative to world space while pelvis advances continuously.
    """
    s_len = (RUN_STEP if is_run else DEFAULT_STEP) if step_len is None else step_len
    d_abs = abs(dist)
    cycle = 2.0 * s_len
    u = (d_abs % cycle) / cycle
    s_mod = u * cycle
    lift = (92.0 if is_run else 46.0) * props.scale
    stance_sink = (34.0 if is_run else 22.0) * props.scale
    bob_amp = (18.0 if is_run else 8.0) * props.scale

    if u < 0.5:
        # Right foot planted; left foot swings forward.
        q = s_mod / s_len
        qe = 0.5 - 0.5 * math.cos(math.pi * q)
        rx, ry, r_plant, r_foot_ang = 0.5 * s_len - s_mod, 0.0, True, 0.0
        lx, ly, l_plant = -0.5 * s_len + s_len * qe, -lift * math.sin(math.pi * q), False
        l_foot_ang = 18.0 * math.sin(math.pi * q) - 10.0 * math.cos(math.pi * q)
    else:
        # Left foot planted; right foot swings forward.
        q = (s_mod - s_len) / s_len
        qe = 0.5 - 0.5 * math.cos(math.pi * q)
        lx, ly, l_plant, l_foot_ang = 0.5 * s_len - (s_mod - s_len), 0.0, True, 0.0
        rx, ry, r_plant = -0.5 * s_len + s_len * qe, -lift * math.sin(math.pi * q), False
        r_foot_ang = 18.0 * math.sin(math.pi * q) - 10.0 * math.cos(math.pi * q)

    # Hip sink keeps max hip-to-ankle extension <= 99% of leg reach across full stride.
    bob = stance_sink - bob_amp * abs(math.sin(2.0 * math.pi * u))
    hip_y = -props.leg_height + bob
    ankle_base_y = -props.ankle_h

    gait_pose: dict[str, float] = {
        "spine": 10.0 if is_run else 4.0,
        "chest": 8.0 if is_run else 2.0,
        "head": -4.0 if is_run else -1.0,
    }
    arm_amp = 46.0 if is_run else 24.0
    arm_l, arm_r = _arm_swing_deg(u, arm_amp)
    elbow_bend = -86.0 if is_run else -28.0
    gait_pose.update({
        "upper_arm_l": arm_l,
        "forearm_l": elbow_bend - max(0.0, -arm_l) * 0.25,
        "upper_arm_r": arm_r,
        "forearm_r": elbow_bend - max(0.0, -arm_r) * 0.25,
    })

    hip_l_xy = (props.hip_x, hip_y)
    hip_r_xy = (-props.hip_x, hip_y)
    l_target = (lx, ankle_base_y + ly)
    r_target = (rx, ankle_base_y + ry)
    gait_pose.update(ik.solve_leg_pose(hip_l_xy, 0.0, l_target, props, "l", l_foot_ang))
    gait_pose.update(ik.solve_leg_pose(hip_r_xy, 0.0, r_target, props, "r", r_foot_ang))

    if blend < 1.0:
        idle = POSES["idle"]
        kb = E.in_out(blend)
        # Keep the planted foot locked via IK; blend only upper body, bob, and swing foot toward idle.
        plant_side = "r" if r_plant else "l"
        swing_side = "l" if plant_side == "r" else "r"
        bob_b = bob * kb
        hip_b_y = -props.leg_height + bob_b
        upper_b = blend_pose(idle, gait_pose, kb)
        for k in ("thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"):
            upper_b.pop(k, None)
        plant_t = r_target if plant_side == "r" else l_target
        swing_raw = l_target if plant_side == "r" else r_target
        swing_ang = l_foot_ang if plant_side == "r" else r_foot_ang
        swing_t = (swing_raw[0] * kb, ankle_base_y + (swing_raw[1] - ankle_base_y) * kb)
        upper_b.update(ik.solve_leg_pose(
            (props.hip_x if plant_side == "l" else -props.hip_x, hip_b_y),
            0.0, plant_t, props, plant_side, 0.0,
        ))
        upper_b.update(ik.solve_leg_pose(
            (props.hip_x if swing_side == "l" else -props.hip_x, hip_b_y),
            0.0, swing_t, props, swing_side, swing_ang * kb,
        ))
        gait_pose = upper_b
        bob = bob_b

    return {
        "pose": gait_pose,
        "bob_y": bob,
        "planted_l": l_plant,
        "planted_r": r_plant,
        "l_ankle_xy": l_target,
        "r_ankle_xy": r_target,
        "l_foot_ang": l_foot_ang,
        "r_foot_ang": r_foot_ang,
        "direction": direction,
    }


def _overlaps(a0: float, a1: float, b0: float, b1: float, eps: float = 1e-6) -> bool:
    return a0 < b1 - eps and b0 < a1 - eps


def compile_actions(
    actions: list[tuple],
    *,
    start_x: float = 0.0,
    start_y: float = 0.0,
    start_facing: int = 1,
    default_pose: str = "idle",
    default_expr: str = "neutral",
    walk_speed: float = 280.0,
    run_speed: float = 460.0,
) -> dict:
    """Validate and compile word-timed actions into non-overlapping timeline channels.

    Supported entries:
      (t, "walk_to", target_x[, dur])
      (t, "run_to", target_x[, dur])
      (t, "pose", pose_name[, extra])       # extra: dur float or target for point/hold
      (t, "point_at", target[, dur])
      (t, "look_at", target[, dur])
      (t, "hold", node_or_obj[, t_end])
      (t, "expression", expr_name[, dur])
      (t, "say", t_end)
      (t, "shake_hands", target[, dur])
    """
    locomotion: list[dict] = []
    postures: list[dict] = []
    speeches: list[dict] = []
    looks: list[dict] = []
    expressions: list[dict] = []
    holds: list[dict] = []

    cur_x, cur_y = float(start_x), float(start_y)
    sorted_acts = sorted(actions, key=lambda a: float(a[0]))

    for item in sorted_acts:
        if len(item) < 2:
            raise ValueError(f"action must have at least (t, kind, ...): got {item!r}")
        t0 = float(item[0])
        kind = str(item[1]).lower()
        arg = item[2] if len(item) > 2 else None
        extra = item[3] if len(item) > 3 else None

        if kind in ("walk_to", "run_to"):
            if arg is None:
                raise ValueError(f"{kind} requires target_x at t={t0}")
            tx = float(arg)
            spd = run_speed if kind == "run_to" else walk_speed
            dur = float(extra) if extra is not None else max(0.35, abs(tx - cur_x) / spd)
            if dur <= 0:
                raise ValueError(f"{kind} duration must be positive at t={t0}")
            t1 = t0 + dur
            for prev in locomotion:
                if _overlaps(t0, t1, prev["t0"], prev["t1"]):
                    raise ValueError(f"overlapping locomotion {kind} at [{t0:.2f}, {t1:.2f}] collides with [{prev['t0']:.2f}, {prev['t1']:.2f}]")
            for p in postures:
                if _overlaps(t0, t1, p["t0"], p["t1"]):
                    raise ValueError(f"{kind} at [{t0:.2f}, {t1:.2f}] overlaps posture {p['pose']!r} at [{p['t0']:.2f}, {p['t1']:.2f}]")
            locomotion.append({
                "kind": kind, "t0": t0, "t1": t1, "x0": cur_x, "x1": tx, "y0": cur_y, "y1": cur_y,
                "is_run": kind == "run_to",
            })
            cur_x = tx
        elif kind == "say":
            if arg is None:
                raise ValueError(f"say requires end time t_end at t={t0}")
            t1 = float(arg)
            if t1 <= t0:
                raise ValueError(f"say end time {t1} must exceed start {t0}")
            for prev in speeches:
                if _overlaps(t0, t1, prev["t0"], prev["t1"]):
                    raise ValueError(f"overlapping say intervals [{t0:.2f}, {t1:.2f}] and [{prev['t0']:.2f}, {prev['t1']:.2f}]")
            speeches.append({"t0": t0, "t1": t1})
        elif kind in ("pose", "point_at", "shake_hands"):
            if kind == "point_at":
                pose_name, target, dur = "point", arg, float(extra) if extra is not None else DEFAULT_BLEND
            elif kind == "shake_hands":
                pose_name, target, dur = "handshake", arg, float(extra) if extra is not None else DEFAULT_BLEND
            else:
                pose_name = str(arg)
                get_pose(pose_name)
                if isinstance(extra, (int, float)):
                    target, dur = None, float(extra)
                else:
                    target, dur = extra, DEFAULT_BLEND
            t1 = t0 + max(0.05, dur)
            for l in locomotion:
                if _overlaps(t0, t1, l["t0"], l["t1"]):
                    raise ValueError(f"pose {pose_name!r} at [{t0:.2f}, {t1:.2f}] overlaps {l['kind']} at [{l['t0']:.2f}, {l['t1']:.2f}]")
            for p in postures:
                if _overlaps(t0, t1, p["t0"], p["t1"]):
                    raise ValueError(f"overlapping pose {pose_name!r} at [{t0:.2f}, {t1:.2f}] collides with {p['pose']!r} at [{p['t0']:.2f}, {p['t1']:.2f}]")
            postures.append({"t0": t0, "t1": t1, "pose": pose_name, "target": target})
        elif kind == "hold":
            if arg is None:
                raise ValueError(f"hold requires an object/Node at t={t0}")
            t1 = float(extra) if extra is not None else float("inf")
            if t1 <= t0:
                raise ValueError(f"hold end time {t1} must exceed start {t0}")
            for h in holds:
                if _overlaps(t0, t1, h["t0"], h["t1"]):
                    raise ValueError(f"overlapping hold intervals starting at {t0:.2f}s and {h['t0']:.2f}s")
            holds.append({"t0": t0, "t1": t1, "obj": arg})
        elif kind == "look_at":
            if arg is None:
                raise ValueError(f"look_at requires a target at t={t0}")
            t1 = t0 + (float(extra) if extra is not None else 0.15)
            for lk in looks:
                if _overlaps(t0, t1, lk["t0"], lk["t1"]):
                    raise ValueError(f"overlapping look_at transitions at {t0:.2f}s and {lk['t0']:.2f}s")
            looks.append({"t0": t0, "t1": t1, "target": arg})
        elif kind == "expression":
            if not arg:
                raise ValueError(f"expression requires a name at t={t0}")
            t1 = t0 + (float(extra) if extra is not None else 0.12)
            for ex in expressions:
                if _overlaps(t0, t1, ex["t0"], ex["t1"]):
                    raise ValueError(f"overlapping expression changes at {t0:.2f}s and {ex['t0']:.2f}s")
            expressions.append({"t0": t0, "t1": t1, "expr": str(arg)})
        else:
            raise ValueError(f"unknown action {kind!r}")

    return {
        "default_pose": default_pose,
        "default_expr": default_expr,
        "start_x": float(start_x),
        "start_y": float(start_y),
        "start_facing": 1 if start_facing >= 0 else -1,
        "locomotion": locomotion,
        "postures": postures,
        "speeches": speeches,
        "looks": looks,
        "expressions": expressions,
        "holds": holds,
    }
