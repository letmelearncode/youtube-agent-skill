"""Character Node: procedural breathing, blinking, distance-driven walk/run, IK aiming, and acting."""
from __future__ import annotations

import math

from motion2d.chars import ik, poses, rig
from motion2d.chars.cast import CharacterSpec, get_spec
from motion2d.chars.parts import character_bounds, draw_character
from motion2d.core import ease as E
from motion2d.core.node import Node, map_rect
from motion2d.core.track import value_at
import skia


class Character(Node):
    """Articulated 2D character driven cleanly by pure functions of time t."""

    kind = "character"

    def __init__(
        self,
        spec: str | CharacterSpec,
        x: float = 0.0,
        y: float = 0.0,
        *,
        facing: int = 1,
        pose: str = "idle",
        expression: str = "neutral",
        **kw,
    ):
        kw.setdefault("id", spec if isinstance(spec, str) else spec.name.lower())
        super().__init__(x, y, **kw)
        self.spec: CharacterSpec = get_spec(spec)
        self.props: rig.RigProportions = rig.proportions_for(self.spec.build, self.spec.height, self.spec.head_scale)
        self.base_x = float(x)
        self.base_y = float(y)
        self.facing = 1 if facing >= 0 else -1
        self.default_pose = pose
        self.default_expression = expression
        poses.get_pose(pose)
        self.actions: list[tuple] = []
        self._plan = poses.compile_actions(
            [],
            start_x=self.base_x,
            start_y=self.base_y,
            start_facing=self.facing,
            default_pose=pose,
            default_expr=expression,
        )

    def act(self, actions: list[tuple]) -> "Character":
        """Register word-timed actions; validates overlaps immediately at scene build time."""
        self.actions = list(actions)
        self._plan = poses.compile_actions(
            self.actions,
            start_x=self.base_x,
            start_y=self.base_y,
            start_facing=self.facing,
            default_pose=self.default_pose,
            default_expr=self.default_expression,
        )
        # Keep Node.x synchronized as a callable so Node.matrix/walk track world motion directly.
        if self._plan["locomotion"]:
            self.x = lambda t, self=self: self._world_x(t)
        return self

    def _world_x(self, t: float) -> float:
        x = self.base_x
        for seg in self._plan["locomotion"]:
            if t < seg["t0"]:
                break
            if t >= seg["t1"]:
                x = seg["x1"]
            else:
                k = (t - seg["t0"]) / (seg["t1"] - seg["t0"])
                x = seg["x0"] + (seg["x1"] - seg["x0"]) * E.in_out(k)
                break
        return x

    def _facing_at(self, t: float) -> int:
        f = self.facing
        for seg in self._plan["locomotion"]:
            if t < seg["t0"]:
                break
            dx = seg["x1"] - seg["x0"]
            if abs(dx) > 1.0:
                f = 1 if dx >= 0 else -1
        return f

    def _resolve_target(self, target, t: float, *, anchor: str = "raw") -> tuple[float, float] | None:
        if target is None:
            return None
        if isinstance(target, tuple) and len(target) == 2:
            return (float(target[0]), float(target[1]))
        node = None
        if isinstance(target, Node):
            node = target
        elif isinstance(target, str) and self.parent is not None:
            for n in self.parent.all_nodes():
                if n.id == target:
                    node = n
                    break
        if node is None:
            return None
        tx = float(value_at(node.x, t))
        ty = float(value_at(node.y, t))
        if anchor != "raw" and hasattr(node, "props"):
            sc = float(value_at(node.scale, t))
            if anchor == "waist":
                ty -= node.props.leg_height * 0.96 * sc
            elif anchor == "eye":
                ty -= (node.props.total_height - node.props.head_h * 0.5) * sc
        return (tx, ty)

    def _active_hold(self, t: float):
        for h in self._plan["holds"]:
            if h["t0"] <= t < h["t1"]:
                return h["obj"]
        return None

    def _pose_at(self, t: float, sc: float = 1.0) -> tuple[dict[str, float], float, str, str, object]:
        """Compute active joint dict, bob_y, expression name, pose name, and target at time t."""
        # Check locomotion first; convert world distance into rig local units via scale sc.
        facing = self._facing_at(t)
        wx = self._world_x(t)
        for seg in self._plan["locomotion"]:
            if seg["t0"] <= t <= seg["t1"]:
                dur = seg["t1"] - seg["t0"]
                fade_dur = min(0.18, dur * 0.25)
                t_fade_out = seg["t1"] - fade_dur
                if t <= t_fade_out:
                    dist_local = abs(wx - seg["x0"]) / max(1e-6, abs(sc))
                    fade_in = min(1.0, (t - seg["t0"]) / fade_dur)
                    gait = poses.walk_gait(dist_local, self.props, is_run=seg["is_run"], blend=fade_in)
                    pose_d, bob_y = gait["pose"], gait["bob_y"]
                else:
                    # Keep the planted foot locked in world X throughout the final blend-out.
                    wx_f = self._world_x(t_fade_out)
                    dist_f = abs(wx_f - seg["x0"]) / max(1e-6, abs(sc))
                    g_f = poses.walk_gait(dist_f, self.props, is_run=seg["is_run"], blend=1.0)
                    plant_side = "r" if g_f["planted_r"] else "l"
                    swing_side = "l" if plant_side == "r" else "r"
                    plant_wx = wx_f + g_f[f"{plant_side}_ankle_xy"][0] * facing * sc
                    plant_lx_now = (plant_wx - wx) * facing / max(1e-6, abs(sc))
                    k_out = E.in_out((t - t_fade_out) / max(1e-6, fade_dur))
                    bob_y = g_f["bob_y"] * (1.0 - k_out)
                    pose_d = poses.blend_pose(g_f["pose"], poses.POSES["idle"], k_out)
                    for k in ("thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"):
                        pose_d.pop(k, None)
                    hip_y = -self.props.leg_height + bob_y
                    ankle_base_y = -self.props.ankle_h
                    fk_idle = rig.solve_fk(self.props, poses.POSES["idle"])
                    sw_idle_x, sw_idle_y = fk_idle[f"ankle_{swing_side}"]
                    sw_idle_ang = poses.POSES["idle"].get(f"thigh_{swing_side}", 0.0) + poses.POSES["idle"].get(f"shin_{swing_side}", 0.0) + poses.POSES["idle"].get(f"foot_{swing_side}", 0.0)
                    sw0_x, sw0_y = g_f[f"{swing_side}_ankle_xy"]
                    sw_arc = -24.0 * self.props.scale * math.sin(math.pi * k_out) if sw0_y < ankle_base_y - 2.0 else 0.0
                    sw_x = sw0_x + (sw_idle_x - sw0_x) * k_out
                    sw_y = sw0_y + (sw_idle_y - sw0_y) * k_out + sw_arc
                    sw_ang = g_f[f"{swing_side}_foot_ang"] * (1.0 - k_out) + sw_idle_ang * k_out
                    pose_d.update(ik.solve_leg_pose(
                        (self.props.hip_x if plant_side == "l" else -self.props.hip_x, hip_y),
                        0.0, (plant_lx_now, ankle_base_y), self.props, plant_side, 0.0,
                    ))
                    pose_d.update(ik.solve_leg_pose(
                        (self.props.hip_x if swing_side == "l" else -self.props.hip_x, hip_y),
                        0.0, (sw_x, sw_y), self.props, swing_side, sw_ang,
                    ))
                expr = "determined" if seg["is_run"] else self._expr_at(t, self.default_expression)
                return pose_d, bob_y, expr, ("run" if seg["is_run"] else "walk"), None

        # Post-arrival settle: keep newly-landed foot locked at idle stance and step trailing foot in.
        settle_leg_overrides = None
        for idx, seg in enumerate(self._plan["locomotion"]):
            dur = seg["t1"] - seg["t0"]
            fade_dur = min(0.18, dur * 0.25)
            t_fade_out = seg["t1"] - fade_dur
            next_loco = self._plan["locomotion"][idx + 1]["t0"] if idx + 1 < len(self._plan["locomotion"]) else float("inf")
            next_post = min((p["t0"] for p in self._plan["postures"] if p["t0"] >= seg["t1"] - 1e-6), default=float("inf"))
            settle_end = min(seg["t1"] + 0.18, next_loco, next_post)
            if seg["t1"] < t < settle_end:
                ks = E.in_out((t - seg["t1"]) / max(1e-6, settle_end - seg["t1"]))
                wx_f = self._world_x(t_fade_out)
                dist_f = abs(wx_f - seg["x0"]) / max(1e-6, abs(sc))
                g_f = poses.walk_gait(dist_f, self.props, is_run=seg["is_run"], blend=1.0)
                plant_side = "r" if g_f["planted_r"] else "l"
                swing_side = "l" if plant_side == "r" else "r"
                plant_wx = wx_f + g_f[f"{plant_side}_ankle_xy"][0] * facing * sc
                plant_lx_end = (plant_wx - seg["x1"]) * facing / max(1e-6, abs(sc))
                hip_y = -self.props.leg_height
                ankle_base_y = -self.props.ankle_h
                fk_idle = rig.solve_fk(self.props, poses.POSES["idle"])
                sw_idle_xy = fk_idle[f"ankle_{swing_side}"]
                pl_idle_x, pl_idle_y = fk_idle[f"ankle_{plant_side}"]
                step_x = plant_lx_end + (pl_idle_x - plant_lx_end) * ks
                step_y = ankle_base_y + (pl_idle_y - ankle_base_y) * ks - 20.0 * self.props.scale * math.sin(math.pi * ks)
                settle_leg_overrides = {}
                settle_leg_overrides.update(ik.solve_leg_pose(
                    (self.props.hip_x if swing_side == "l" else -self.props.hip_x, hip_y),
                    0.0, sw_idle_xy, self.props, swing_side, 0.0,
                ))
                settle_leg_overrides.update(ik.solve_leg_pose(
                    (self.props.hip_x if plant_side == "l" else -self.props.hip_x, hip_y),
                    0.0, (step_x, step_y), self.props, plant_side, 0.0,
                ))
                break

        # Check static/blended posture timeline
        postures = self._plan["postures"]
        cur_name = self.default_pose
        cur_target = None
        pose_dict = poses.get_pose(cur_name)

        for p in postures:
            if t < p["t0"]:
                break
            nxt = poses.get_pose(p["pose"])
            if t < p["t1"]:
                k = E.in_out((t - p["t0"]) / (p["t1"] - p["t0"]))
                pose_dict = poses.blend_pose(pose_dict, nxt, k)
                cur_name = p["pose"]
                cur_target = p["target"]
                break
            pose_dict = nxt
            cur_name = p["pose"]
            cur_target = p["target"]

        if self._active_hold(t) is not None and cur_name == "idle":
            pose_dict = poses.blend_pose(pose_dict, poses.get_pose("hold"), 1.0)
        if settle_leg_overrides is not None:
            pose_dict = dict(pose_dict)
            pose_dict.update(settle_leg_overrides)

        expr_fallback = poses.DEFAULT_POSE_EXPRESSION.get(cur_name, self.default_expression)
        return pose_dict, 0.0, self._expr_at(t, expr_fallback), cur_name, cur_target

    def _expr_at(self, t: float, fallback: str) -> str:
        cur = fallback
        for ex in self._plan["expressions"]:
            if t >= ex["t0"]:
                cur = ex["expr"]
            else:
                break
        return cur

    def _talk_at(self, t: float) -> float:
        for sp in self._plan["speeches"]:
            if sp["t0"] <= t <= sp["t1"]:
                return 1.0
        return 0.0

    def _look_at_delta(self, t: float, facing: int, wx: float, wy: float, sc: float, fk) -> tuple[float, float, float]:
        target = None
        for lk in self._plan["looks"]:
            if t >= lk["t0"]:
                target = lk["target"]
            else:
                break
        pt = self._resolve_target(target, t, anchor="eye")
        if pt is None:
            return 0.0, 0.0, 0.0
        hc = fk["head_center"]
        dx = (pt[0] - (wx + hc[0] * facing * sc)) * facing
        dy = pt[1] - (wy + hc[1] * sc)
        dist = max(1.0, math.hypot(dx, dy))
        head_tilt = max(-10.0, min(10.0, dy / dist * 16.0))
        return max(-1.0, min(1.0, dx / 220.0)), max(-1.0, min(1.0, dy / 220.0)), head_tilt

    def fk_at(self, t: float):
        """Evaluate complete pose, FK rig, facing, expression, blink, and talk state at t."""
        wx = self._world_x(t)
        wy = float(value_at(self.y, t))
        sc = float(value_at(self.scale, t))
        safe_sc = sc if abs(sc) > 1e-6 else 1.0
        facing = self._facing_at(t)
        pose_dict, bob_y, expr, pose_name, p_target = self._pose_at(t, safe_sc)

        # Procedural breathing layered cleanly onto chest & shoulders (pure seeded phase)
        phase_off = poses.seeded_rand("breathe", self.id or self.spec.name) * 6.28
        breathe = math.sin(t * 2.1 + phase_off) * 1.4
        pose = dict(pose_dict)
        pose["chest"] = pose.get("chest", 0.0) + breathe * 0.35

        fk = rig.solve_fk(self.props, pose, offset_y=bob_y)

        # Apply two-bone IK for point_at / handshake target in local unflipped frame
        handshake_clasp = False
        if pose_name == "handshake" and p_target is not None:
            grip_pt = self._resolve_handshake_grip(p_target, t, wx, wy, safe_sc)
            if grip_pt is not None:
                lx = (grip_pt[0] - wx) * facing / safe_sc
                ly = (grip_pt[1] - wy) / safe_sc
                hs_side = "r" if facing > 0 else "l"
                if hs_side == "l":
                    pose["upper_arm_r"] = 8.0
                    pose["forearm_r"] = -14.0
                    pose["hand_r"] = 0.0
                    fk = rig.solve_fk(self.props, pose, offset_y=bob_y)
                pose.update(ik.aim_arm_pose(fk, self.props, (lx, ly), side=hs_side, bend_dir=-1, hand_length_fraction=0.50))
                fk = rig.solve_fk(self.props, pose, offset_y=bob_y)
                handshake_clasp = (hs_side == "r")
        else:
            target_pt = self._resolve_target(p_target, t, anchor="raw")
            if target_pt is not None:
                lx = (target_pt[0] - wx) * facing / safe_sc
                ly = (target_pt[1] - wy) / safe_sc
                pose.update(ik.aim_arm_pose(fk, self.props, (lx, ly), side="r", bend_dir=-1))
                fk = rig.solve_fk(self.props, pose, offset_y=bob_y)

        # Gaze tracking + subtle head pitch
        look_dx, look_dy, head_tilt = self._look_at_delta(t, facing, wx, wy, safe_sc, fk)
        if abs(head_tilt) > 0.1:
            pose["head"] = pose.get("head", 0.0) + head_tilt
            fk = rig.solve_fk(self.props, pose, offset_y=bob_y)

        blink = poses.blink_open(self.id or self.spec.name, t)
        talk = self._talk_at(t)
        held = self._active_hold(t)
        return fk, facing, expr, blink, talk, look_dx, look_dy, held, pose_name, handshake_clasp

    def _resolve_handshake_grip(self, target, t: float, wx: float, wy: float, sc: float) -> tuple[float, float] | None:
        """Compute one shared world grip point at natural waist/elbow height between both partners."""
        self_grip_y = wy - (self.props.leg_height + self.props.spine_len * 0.45) * sc
        if isinstance(target, tuple) and len(target) == 2:
            return ((wx + float(target[0])) * 0.5, float(target[1]))
        node = None
        if isinstance(target, Node):
            node = target
        elif isinstance(target, str) and self.parent is not None:
            for n in self.parent.all_nodes():
                if n.id == target:
                    node = n
                    break
        if node is None:
            return None
        ox = float(value_at(node.x, t))
        oy = float(value_at(node.y, t))
        if hasattr(node, "props"):
            osc = float(value_at(node.scale, t))
            osc = osc if abs(osc) > 1e-6 else 1.0
            other_grip_y = oy - (node.props.leg_height + node.props.spine_len * 0.45) * osc
        else:
            other_grip_y = self_grip_y
        return ((wx + ox) * 0.5, (self_grip_y + other_grip_y) * 0.5)

    def _held_bounds(self, t: float, ctx, fk, facing: int, held):
        if held is None:
            return None
        cb = held.subtree_bounds(t, ctx)
        if cb is None:
            return None
        hx, hy, hang, tx, ty = fk["hand_r"]
        px, py = (hx + tx) * 0.5, (hy + ty) * 0.5
        m = skia.Matrix.Scale(facing, 1.0) if facing < 0 else skia.Matrix()
        m.preTranslate(px, py)
        m.preRotate(hang * 0.35)
        return map_rect(m, cb)

    def bounds(self, t: float, ctx):
        fk, facing, _expr, _blink, _talk, _lx, _ly, held, _p, _clasp = self.fk_at(t)
        hb = self._held_bounds(t, ctx, fk, facing, held)
        return character_bounds(fk, self.props, self.spec, facing=facing, held_bounds=hb)

    def draw_self(self, c: skia.Canvas, t: float, ctx) -> None:
        fk, facing, expr, blink, talk, look_dx, look_dy, held, pose_name, handshake_clasp = self.fk_at(t)
        draw_character(
            c, t, ctx, fk=fk, spec=self.spec, props=self.props,
            facing=facing, expression=expr, blink=blink, talk=talk,
            look_dx=look_dx, look_dy=look_dy, held_node=held,
            pose_name=pose_name, handshake_clasp=handshake_clasp,
        )
