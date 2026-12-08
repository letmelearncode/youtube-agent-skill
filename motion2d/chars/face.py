"""Character face drawing: eyes (open, blink, look-at), brows, mouths, optional blush/sweat, named expressions."""
from __future__ import annotations

import math

import skia

from motion2d.core.node import paint
from motion2d.lib.theme import shade, tint

# expression name -> dict(brows, mouth, eye_scale, blush, sweat)
EXPRESSIONS: dict[str, dict] = {
    "neutral": {"brows": "neutral", "mouth": "neutral", "eye_scale": 1.0, "blush": False, "sweat": False},
    "happy": {"brows": "raised", "mouth": "smile", "eye_scale": 1.0, "blush": True, "sweat": False},
    "excited": {"brows": "raised", "mouth": "open", "eye_scale": 1.15, "blush": True, "sweat": False},
    "thinking": {"brows": "raised", "mouth": "neutral", "eye_scale": 0.92, "blush": False, "sweat": False},
    "worried": {"brows": "worried", "mouth": "frown", "eye_scale": 1.05, "blush": False, "sweat": True},
    "angry": {"brows": "angry", "mouth": "frown", "eye_scale": 0.90, "blush": False, "sweat": False},
    "sad": {"brows": "worried", "mouth": "frown", "eye_scale": 0.85, "blush": False, "sweat": False},
    "surprised": {"brows": "raised", "mouth": "open", "eye_scale": 1.20, "blush": False, "sweat": False},
    "determined": {"brows": "angry", "mouth": "neutral", "eye_scale": 0.95, "blush": False, "sweat": False},
}


def draw_face(
    c: skia.Canvas,
    t: float,
    ctx,
    *,
    head_w: float,
    head_h: float,
    skin_rgb,
    hair_rgb,
    expression: str = "neutral",
    blink: float = 1.0,
    talk: float = 0.0,
    look_dx: float = 0.0,
    look_dy: float = 0.0,
) -> None:
    """Draw face inside the head bone's local frame (origin at neck top, crown at -head_h)."""
    expr = EXPRESSIONS.get(expression, EXPRESSIONS["neutral"])
    ink = ctx.col("ink")
    skin_d = shade(skin_rgb, 0.16)
    mouth_fill = shade(ctx.col("bad"), 0.25)
    blush_rgb = tint(ctx.col("bad"), 0.30)
    sweat_rgb = ctx.col("sky")
    sweat_d = ctx.col("sky_dark")
    brow_rgb = shade(hair_rgb, 0.15) if sum(hair_rgb[:3]) > 420 else hair_rgb

    # 3/4 view slight shift toward +x (facing right).
    fcx = head_w * 0.10
    eye_y = -head_h * 0.46
    nose_y = -head_h * 0.33
    mouth_y = -head_h * 0.20

    # Eye centers (far eye narrower & closer to front contour for crisp 3/4 perspective).
    eye_positions = (fcx - head_w * 0.15, fcx + head_w * 0.17)
    eye_rx = head_w * 0.048
    eye_ry = head_h * 0.042 * expr["eye_scale"] * max(0.08, blink)

    # Subtle pupil look offset clamped inside sclera socket.
    px = max(-eye_rx * 0.65, min(eye_rx * 0.65, look_dx * eye_rx * 0.65))
    py = max(-eye_ry * 0.45, min(eye_ry * 0.45, look_dy * eye_ry * 0.45))

    for ex in eye_positions:
        if blink <= 0.22:
            c.drawLine(ex - eye_rx * 1.1, eye_y, ex + eye_rx * 1.1, eye_y, paint(ink, stroke=max(2.5, head_w * 0.022)))
        else:
            c.drawOval(
                skia.Rect.MakeXYWH(ex + px - eye_rx, eye_y + py - eye_ry, eye_rx * 2.0, eye_ry * 2.0),
                paint(ink),
            )

    # Eyebrows
    brow_y = eye_y - head_h * 0.085
    brow_w = head_w * 0.105
    brow_p = paint(brow_rgb, stroke=max(3.2, head_w * 0.026))
    b_style = expr["brows"]
    for idx, ex in enumerate(eye_positions):
        side = -1.0 if idx == 0 else 1.0
        dy0, dy1 = 0.0, 0.0
        if b_style == "raised":
            dy0, dy1 = -head_h * 0.022, -head_h * 0.022
        elif b_style == "angry":
            dy0, dy1 = -head_h * 0.015 * side, head_h * 0.018 * side
        elif b_style == "worried":
            dy0, dy1 = head_h * 0.016 * side, -head_h * 0.018 * side
        path = skia.Path()
        path.moveTo(ex - brow_w * 0.5, brow_y + dy0)
        path.quadTo(ex, brow_y - head_h * 0.018 + (dy0 + dy1) * 0.5, ex + brow_w * 0.5, brow_y + dy1)
        c.drawPath(path, brow_p)

    # Minimalist nose stroke
    nose = skia.Path()
    nose.moveTo(fcx + head_w * 0.04, eye_y + head_h * 0.03)
    nose.lineTo(fcx + head_w * 0.09, nose_y)
    nose.lineTo(fcx + head_w * 0.02, nose_y + head_h * 0.02)
    c.drawPath(nose, paint(skin_d, stroke=max(2.8, head_w * 0.020)))

    # Optional blush cheeks
    if expr["blush"]:
        br = head_w * 0.065
        for bx in (fcx - head_w * 0.22, fcx + head_w * 0.25):
            c.drawOval(skia.Rect.MakeXYWH(bx - br, nose_y + head_h * 0.02, br * 2.0, br * 1.1), paint(blush_rgb, 0.35))

    # Optional worry sweat drop on temple
    if expr["sweat"]:
        sx, sy = fcx - head_w * 0.30, brow_y - head_h * 0.02
        sw, sh = head_w * 0.048, head_h * 0.075
        drop = skia.Path()
        drop.moveTo(sx, sy - sh)
        drop.cubicTo(sx + sw, sy - sh * 0.2, sx + sw, sy + sh * 0.3, sx, sy + sh * 0.35)
        drop.cubicTo(sx - sw, sy + sh * 0.3, sx - sw, sy - sh * 0.2, sx, sy - sh)
        drop.close()
        c.drawPath(drop, paint(sweat_d))
        c.drawPath(drop, paint(sweat_rgb))

    # Mouth + talk flap
    mw = head_w * 0.14
    mcx = fcx + head_w * 0.02
    flap = abs(math.sin(t * 14.5)) * head_h * 0.055 * talk if talk > 0.0 else 0.0
    m_style = expr["mouth"]

    if flap > 1.8:
        mh = max(3.5, flap)
        c.drawRoundRect(
            skia.Rect.MakeXYWH(mcx - mw * 0.55, mouth_y - mh * 0.35, mw * 1.1, mh),
            mh * 0.45, mh * 0.45, paint(mouth_fill),
        )
    elif m_style == "open":
        mh = head_h * 0.052
        c.drawOval(skia.Rect.MakeXYWH(mcx - mw * 0.45, mouth_y - mh * 0.4, mw * 0.9, mh), paint(mouth_fill))
    elif m_style == "smile":
        smile = skia.Path()
        smile.moveTo(mcx - mw * 0.65, mouth_y - head_h * 0.01)
        smile.quadTo(mcx, mouth_y + head_h * 0.045, mcx + mw * 0.65, mouth_y - head_h * 0.015)
        c.drawPath(smile, paint(ink, stroke=max(3.0, head_w * 0.022)))
    elif m_style == "frown":
        frown = skia.Path()
        frown.moveTo(mcx - mw * 0.55, mouth_y + head_h * 0.022)
        frown.quadTo(mcx, mouth_y - head_h * 0.025, mcx + mw * 0.55, mouth_y + head_h * 0.022)
        c.drawPath(frown, paint(ink, stroke=max(3.0, head_w * 0.022)))
    else:
        c.drawLine(
            mcx - mw * 0.5, mouth_y, mcx + mw * 0.5, mouth_y, paint(ink, stroke=max(3.0, head_w * 0.022))
        )
