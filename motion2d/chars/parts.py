"""Body parts, outfits, hair, facial hair, glasses, and headwear drawn as crisp skia.Paths."""
from __future__ import annotations

import math

import skia

from motion2d.chars.face import draw_face
from motion2d.chars.rig import step
from motion2d.core.node import ground_shadow, paint, union
from motion2d.lib.theme import shade, tint

R = skia.Rect.MakeLTRB


def _poly(pts: list[tuple[float, float]]) -> skia.Path:
    path = skia.Path()
    path.moveTo(*pts[0])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.close()
    return path


def _capsule(c: skia.Canvas, length: float, r_top: float, r_bot: float, rgb) -> None:
    """Draw a slightly tapered rounded segment from (0, 0) down to (0, length)."""
    r_max = max(r_top, r_bot)
    if abs(r_top - r_bot) < 1.0:
        c.drawRoundRect(R(-r_max, -r_top * 0.55, r_max, length + r_bot * 0.55), r_max, r_max, paint(rgb))
        return
    p = skia.Path()
    p.moveTo(-r_top, 0.0)
    p.lineTo(r_top, 0.0)
    p.lineTo(r_bot, length)
    p.lineTo(-r_bot, length)
    p.close()
    c.drawPath(p, paint(rgb))
    c.drawCircle(0.0, 0.0, r_top, paint(rgb))
    c.drawCircle(0.0, length, r_bot, paint(rgb))


def _outfit_palette(spec, ctx) -> dict:
    skin = ctx.theme.skin[spec.skin]
    hair = ctx.theme.hair[spec.hair_color]
    main = ctx.col(spec.role)
    acc = ctx.col(spec.accent_role)
    paper = ctx.col(spec.paper_role)
    ink = ctx.col("ink")
    neutral = ctx.col("neutral")

    # Contrast pants/bottom color depending on outfit style
    if spec.clothes in ("suit", "uniform"):
        bottom = shade(main, 0.10)
    elif spec.clothes == "overalls":
        bottom = main
    elif spec.clothes in ("kurta", "salwar"):
        bottom = shade(paper, 0.14)
    elif spec.clothes == "hoodie":
        bottom = shade(ink, 0.05) if spec.role != "ink" else shade(neutral, 0.20)
    else:
        bottom = main

    return {
        "skin": skin,
        "skin_d": shade(skin, 0.18),
        "hair": hair,
        "hair_d": shade(hair, 0.22),
        "main": main,
        "main_d": shade(main, 0.18),
        "acc": acc,
        "acc_d": shade(acc, 0.18),
        "paper": paper,
        "paper_d": shade(paper, 0.14),
        "bottom": bottom,
        "bottom_d": shade(bottom, 0.18),
        "ink": ink,
        "neutral": neutral,
        "neutral_d": shade(neutral, 0.18),
        "shoe": ink,
        "shoe_d": shade(ink, 0.18),
    }


def _sleeve_mode(clothes: str) -> str:
    if clothes in ("overalls", "sari"):
        return "short"
    if clothes in ("kurta", "uniform"):
        return "three_quarter"
    return "full"


def _draw_arm(
    c: skia.Canvas, fk, props, side: str, pal: dict, clothes: str, *, handshake_clasp: bool = False
) -> None:
    far = side == "l"
    sleeve_col = pal["main_d"] if far else pal["main"]
    if clothes == "overalls":
        sleeve_col = pal["paper_d"] if far else pal["paper"]
    elif clothes == "sari":
        sleeve_col = pal["acc_d"] if far else pal["acc"]
    skin_col = pal["skin_d"] if far else pal["skin"]
    sleeve = _sleeve_mode(clothes)

    ux, uy, uang, _, _ = fk[f"upper_arm_{side}"]
    fx, fy, fang, _, _ = fk[f"forearm_{side}"]
    hx, hy, hang, _, _ = fk[f"hand_{side}"]
    r = props.limb_r * 0.78

    # Upper arm
    sleeve_d = shade(sleeve_col, 0.18)
    s = props.scale
    c.save()
    c.translate(ux, uy)
    c.rotate(uang)
    if sleeve == "short":
        _capsule(c, props.upper_arm_len, r * 0.92, r * 0.80, skin_col)
        cut = props.upper_arm_len * 0.56
        _capsule(c, cut, r * 1.05, r * 1.00, sleeve_col)
        c.drawRoundRect(R(-r * 1.02, cut - 10 * s, r * 1.02, cut + 6 * s), 4 * s, 4 * s, paint(sleeve_d))
    else:
        _capsule(c, props.upper_arm_len, r * 1.02, r * 0.90, sleeve_col)
        if not far:
            c.drawRoundRect(R(-r * 0.98, 4 * s, -r * 0.42, props.upper_arm_len - 4 * s), 6 * s, 6 * s, paint(sleeve_d))
    c.restore()

    # Forearm
    c.save()
    c.translate(fx, fy)
    c.rotate(fang)
    if sleeve == "full":
        _capsule(c, props.forearm_len, r * 0.88, r * 0.72, sleeve_col)
        if not far:
            c.drawRoundRect(R(-r * 0.84, 4 * s, -r * 0.36, props.forearm_len - 6 * s), 5 * s, 5 * s, paint(sleeve_d))
        c.drawRoundRect(R(-r * 0.76, props.forearm_len - 12 * s, r * 0.76, props.forearm_len + 2 * s), 4 * s, 4 * s, paint(sleeve_d))
    elif sleeve == "three_quarter":
        _capsule(c, props.forearm_len, r * 0.76, r * 0.64, skin_col)
        cut = props.forearm_len * 0.45
        _capsule(c, cut, r * 0.88, r * 0.84, sleeve_col)
        c.drawRoundRect(R(-r * 0.86, cut - 9 * s, r * 0.86, cut + 5 * s), 4 * s, 4 * s, paint(sleeve_d))
    else:
        _capsule(c, props.forearm_len, r * 0.78, r * 0.62, skin_col)
        if not far:
            c.drawRoundRect(R(-r * 0.72, 4 * s, -r * 0.30, props.forearm_len - 6 * s), 4 * s, 4 * s, paint(pal["skin_d"]))
    c.restore()

    # Hand (rounded palm + thumb curve + subtle palm crease, or clasped grip during handshake)
    c.save()
    c.translate(hx, hy)
    c.rotate(hang)
    hr = r * 0.78
    if handshake_clasp and not far:
        # Interlocked two-hand clasp centered at palm (0, hand_len * 0.45)
        cy = props.hand_len * 0.45
        c.drawOval(R(-hr * 1.15, cy - hr * 0.92, hr * 1.15, cy + hr * 0.92), paint(pal["skin_d"]))
        c.drawOval(R(-hr * 0.95, -hr * 0.20, hr * 1.00, props.hand_len * 0.92), paint(skin_col))
        c.drawRoundRect(R(-hr * 0.65, cy - hr * 0.55, hr * 0.85, cy + hr * 0.55), hr * 0.38, hr * 0.38, paint(pal["skin_d"]))
        c.drawRoundRect(R(-hr * 0.55, cy - hr * 0.45, hr * 0.75, cy + hr * 0.15), hr * 0.30, hr * 0.30, paint(skin_col))
        c.drawLine(-hr * 0.45, cy + hr * 0.12, hr * 0.65, cy + hr * 0.12, paint(pal["ink"], a=0.28, stroke=max(1.6, 2.0 * s)))
    else:
        c.drawOval(R(-hr * 0.92, -hr * 0.25, hr * 0.95, props.hand_len * 0.95), paint(skin_col))
        c.drawCircle(hr * 0.72, props.hand_len * 0.30, hr * 0.42, paint(skin_col))
        if not far:
            c.drawLine(-hr * 0.15, props.hand_len * 0.34, hr * 0.45, props.hand_len * 0.48, paint(pal["skin_d"], stroke=max(1.8, 2.2 * s)))
    c.restore()


def _draw_leg(c: skia.Canvas, fk, props, side: str, pal: dict, clothes: str) -> None:
    far = side == "l"
    if clothes == "sari":
        leg_col = pal["skin_d"] if far else pal["skin"]
        leg_d = pal["skin_d"]
    else:
        leg_col = pal["bottom_d"] if far else pal["bottom"]
        leg_d = shade(leg_col, 0.18)
    shoe_col = pal["shoe_d"] if far else pal["shoe"]
    sole_col = pal["neutral_d"] if far else pal["neutral"]
    s = props.scale

    tx, ty, tang, _, _ = fk[f"thigh_{side}"]
    sx, sy, sang, _, _ = fk[f"shin_{side}"]
    ax, ay, aang, _, _ = fk[f"foot_{side}"]
    r = props.limb_r

    if clothes != "sari":
        c.save()
        c.translate(tx, ty)
        c.rotate(tang)
        tw = r * (1.28 if clothes == "salwar" else 1.12)
        _capsule(c, props.thigh_len, tw, r * 0.98, leg_col)
        if not far:
            c.drawRoundRect(R(-tw * 0.96, 6 * s, -tw * 0.46, props.thigh_len - 6 * s), 6 * s, 6 * s, paint(leg_d))
        c.restore()

    c.save()
    c.translate(sx, sy)
    c.rotate(sang)
    sw = r * (1.14 if clothes == "salwar" else 0.72 if clothes == "sari" else 0.95)
    _capsule(c, props.shin_len, sw, r * (0.58 if clothes == "sari" else 0.74), leg_col)
    if not far and clothes != "sari":
        c.drawRoundRect(R(-sw * 0.92, 6 * s, -sw * 0.42, props.shin_len - 8 * s), 5 * s, 5 * s, paint(leg_d))
    if clothes != "sari":
        c.drawRoundRect(R(-r * 0.78, props.shin_len - 12 * s, r * 0.78, props.shin_len + 2 * s), 4 * s, 4 * s, paint(leg_d))
    c.restore()

    # Shoe / foot: flat sole step + clean toe bevel at y = +props.ankle_h
    c.save()
    c.translate(ax, ay)
    c.rotate(aang)
    ah = props.ankle_h
    fl = props.foot_len
    shoe = skia.Path()
    shoe.moveTo(-r * 0.80, ah)
    shoe.lineTo(-r * 0.80, -ah * 0.25)
    shoe.lineTo(r * 0.55, -ah * 0.35)
    shoe.cubicTo(fl * 0.72, -ah * 0.35, fl * 0.92, ah * 0.15, fl * 0.82, ah)
    shoe.close()
    c.drawPath(shoe, paint(shoe_col))
    sole_h = max(3.0, ah * 0.24)
    c.drawRoundRect(R(-r * 0.78, ah - sole_h, fl * 0.80, ah), 2 * s, 2 * s, paint(sole_col))
    c.restore()


def _draw_torso(c: skia.Canvas, fk, props, pal: dict, clothes: str) -> None:
    hx, hy, _, _, _ = fk["hips"]
    _, _, sang, sx_top, sy_top = fk["spine"]
    _, _, cang, cx_top, cy_top = fk["chest"]
    tw = props.torso_w
    hw = props.hip_w
    s = props.scale

    c.save()
    c.translate(hx, hy)
    c.rotate((sang + cang) * 0.5)
    total_h = props.spine_len + props.chest_len

    # Base torso body path from y=0 (hips) up to y=-total_h (shoulders)
    body = skia.Path()
    body.moveTo(-hw * 0.50, 12.0 * s)
    body.cubicTo(-tw * 0.58, -total_h * 0.42, -tw * 0.56, -total_h * 0.84, -tw * 0.48, -total_h)
    body.lineTo(tw * 0.48, -total_h)
    body.cubicTo(tw * 0.56, -total_h * 0.84, tw * 0.58, -total_h * 0.42, hw * 0.50, 12.0 * s)
    body.close()

    body_shadow = skia.Path()
    body_shadow.moveTo(-hw * 0.50, 12.0 * s)
    body_shadow.cubicTo(-tw * 0.58, -total_h * 0.42, -tw * 0.56, -total_h * 0.84, -tw * 0.48, -total_h)
    body_shadow.lineTo(-tw * 0.24, -total_h)
    body_shadow.cubicTo(-tw * 0.30, -total_h * 0.82, -tw * 0.32, -total_h * 0.40, -hw * 0.24, 12.0 * s)
    body_shadow.close()

    # Available vertical clearance below hips before floor (keeps seated hems above ground)
    hem_max = max(32.0 * s, -hy - props.ankle_h * 0.2)

    if clothes == "suit":
        c.drawPath(body, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        # Shirt V & tie
        c.drawPath(_poly([(-18 * s, -total_h), (0, -total_h + 70 * s), (22 * s, -total_h)]), paint(pal["paper"]))
        c.drawPath(_poly([
            (-6 * s, -total_h + 22 * s), (8 * s, -total_h + 22 * s),
            (11 * s, -total_h + 118 * s), (1 * s, -total_h + 136 * s), (-9 * s, -total_h + 118 * s),
        ]), paint(pal["acc"]))
        # Lapels
        for sg in (-1.0, 1.0):
            c.drawPath(_poly([
                (sg * 18 * s, -total_h), (sg * 32 * s, -total_h + 38 * s), (sg * 4 * s, -total_h + 84 * s)
            ]), paint(pal["main_d"]))
        c.drawRect(R(-tw * 0.34, -total_h + 90 * s, -tw * 0.14, -total_h + 100 * s), paint(pal["acc"]))

    elif clothes == "sherwani":
        c.drawPath(body, paint(pal["main"]))
        hem = min(180.0 * s, hem_max)
        skirt = _poly([
            (-hw * 0.50, 4 * s), (hw * 0.50, 4 * s),
            (hw * 0.62, hem), (-hw * 0.62, hem),
        ])
        c.drawPath(skirt, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        c.drawPath(_poly([(-hw * 0.50, 4 * s), (-hw * 0.24, 4 * s), (-hw * 0.30, hem), (-hw * 0.62, hem)]), paint(pal["main_d"]))
        c.drawRect(R(-6 * s, -total_h + 8 * s, 10 * s, max(0.0, hem - 15 * s)), paint(pal["main_d"]))
        c.drawRoundRect(R(-24 * s, -total_h - 14 * s, 26 * s, -total_h + 14 * s), 6 * s, 6 * s, paint(pal["main_d"]))
        for k in range(5):
            c.drawCircle(2 * s, -total_h + 34 * s + k * 34 * s, 5.5 * s, paint(pal["acc"]))

    elif clothes == "kurta":
        c.drawPath(body, paint(pal["main"]))
        hem = min(130.0 * s, hem_max)
        tunic = _poly([(-hw * 0.49, 4 * s), (hw * 0.49, 4 * s), (hw * 0.55, hem), (-hw * 0.55, hem)])
        c.drawPath(tunic, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        c.drawPath(_poly([(-hw * 0.49, 4 * s), (-hw * 0.22, 4 * s), (-hw * 0.26, hem), (-hw * 0.55, hem)]), paint(pal["main_d"]))
        c.drawRoundRect(R(-20 * s, -total_h - 10 * s, 22 * s, -total_h + 12 * s), 5 * s, 5 * s, paint(pal["acc"]))
        c.drawRect(R(-4 * s, -total_h + 10 * s, 8 * s, -total_h + 86 * s), paint(pal["acc"]))

    elif clothes == "sari":
        # Fitted choli blouse + diagonal pallu drape (single skirt drape is drawn over both legs by _draw_sari_drape)
        c.drawPath(body, paint(pal["acc"]))
        c.drawPath(body_shadow, paint(pal["acc_d"]))
        pallu = _poly([
            (-tw * 0.46, -total_h), (tw * 0.12, -total_h),
            (hw * 0.52, -10 * s), (-hw * 0.42, -10 * s),
        ])
        c.drawPath(pallu, paint(pal["main"]))
        c.drawLine(tw * 0.08, -total_h + 4 * s, hw * 0.48, -12 * s, paint(pal["acc"], stroke=7 * s))

    elif clothes == "salwar":
        c.drawPath(body, paint(pal["main"]))
        hem = min(155.0 * s, hem_max)
        kameez = _poly([(-hw * 0.48, 2 * s), (hw * 0.48, 2 * s), (hw * 0.58, hem), (-hw * 0.58, hem)])
        c.drawPath(kameez, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        c.drawPath(_poly([(-hw * 0.48, 2 * s), (-hw * 0.22, 2 * s), (-hw * 0.28, hem), (-hw * 0.58, hem)]), paint(pal["main_d"]))
        c.drawPath(_poly([(-22 * s, -total_h), (0, -total_h + 52 * s), (22 * s, -total_h)]), paint(pal["acc"]))
        c.drawRect(R(-hw * 0.57, max(0.0, hem - 21 * s), hw * 0.57, hem), paint(pal["acc"]))

    elif clothes == "overalls":
        # Under-shirt with far-side cel shadow
        c.drawPath(body, paint(pal["paper"]))
        c.drawPath(body_shadow, paint(pal["paper_d"]))
        # Bib + lower waist
        bib = _poly([
            (-tw * 0.34, -total_h * 0.68), (tw * 0.34, -total_h * 0.68),
            (hw * 0.50, -10 * s), (hw * 0.50, 20 * s), (-hw * 0.50, 20 * s), (-hw * 0.50, -10 * s),
        ])
        c.drawPath(bib, paint(pal["main"]))
        c.drawPath(_poly([(-tw * 0.34, -total_h * 0.68), (-tw * 0.14, -total_h * 0.68), (-hw * 0.24, 20 * s), (-hw * 0.50, 20 * s)]), paint(pal["main_d"]))
        for sg in (-1.0, 1.0):
            c.drawRect(R(sg * tw * 0.28 - 8 * s, -total_h, sg * tw * 0.28 + 8 * s, -total_h * 0.66), paint(pal["main_d"]))
            c.drawCircle(sg * tw * 0.26, -total_h * 0.65, 6 * s, paint(pal["acc"]))
        c.drawRoundRect(R(-22 * s, -total_h * 0.45, 22 * s, -total_h * 0.20), 6 * s, 6 * s, paint(pal["main_d"]))

    elif clothes == "uniform":
        c.drawPath(body, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        c.drawPath(_poly([(-20 * s, -total_h), (0, -total_h + 36 * s), (20 * s, -total_h)]), paint(pal["main_d"]))
        for sg in (-1.0, 1.0):
            c.drawRect(R(sg * tw * 0.30, -total_h - 4 * s, sg * tw * 0.46, -total_h + 10 * s), paint(pal["acc"]))
        c.drawRoundRect(R(10 * s, -total_h + 62 * s, 38 * s, -total_h + 94 * s), 5 * s, 5 * s, paint(pal["main_d"]))
        c.drawRect(R(-hw * 0.50, -26 * s, hw * 0.50, -6 * s), paint(pal["ink"]))
        c.drawRoundRect(R(-10 * s, -28 * s, 14 * s, -4 * s), 3 * s, 3 * s, paint(pal["acc"]))

    elif clothes == "hoodie":
        c.drawPath(body, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))
        # Layered hood roll + pocket + drawstrings
        c.drawRoundRect(R(-tw * 0.34, -total_h - 14 * s, tw * 0.34, -total_h + 24 * s), 14 * s, 14 * s, paint(pal["main_d"]))
        pocket = _poly([
            (-tw * 0.34, -82 * s), (tw * 0.34, -82 * s),
            (hw * 0.42, -14 * s), (-hw * 0.42, -14 * s),
        ])
        c.drawPath(pocket, paint(pal["main_d"]))
        for lx in (-10 * s, 14 * s):
            c.drawLine(lx, -total_h + 22 * s, lx, -total_h + 94 * s, paint(pal["paper"], stroke=4.5 * s))
    else:
        c.drawPath(body, paint(pal["main"]))
        c.drawPath(body_shadow, paint(pal["main_d"]))

    c.restore()


def _draw_hair_back(c: skia.Canvas, spec, props, pal: dict) -> None:
    w, h = props.head_w, props.head_h
    hc = pal["hair"]
    hd = pal["hair_d"]
    style = spec.hair_style
    if style == "bun":
        c.drawCircle(-w * 0.48, -h * 0.72, w * 0.22, paint(hd))
    elif style == "ponytail":
        tail = skia.Path()
        tail.moveTo(-w * 0.44, -h * 0.66)
        tail.cubicTo(-w * 0.78, -h * 0.56, -w * 0.80, -h * 0.22, -w * 0.58, -h * 0.06)
        tail.cubicTo(-w * 0.56, -h * 0.32, -w * 0.48, -h * 0.50, -w * 0.40, -h * 0.56)
        tail.close()
        c.drawPath(tail, paint(hd))
    elif style == "bob":
        c.drawRoundRect(R(-w * 0.54, -h * 0.94, w * 0.42, -h * 0.04), w * 0.28, w * 0.28, paint(hd))
    elif style == "wavy":
        wave = skia.Path()
        wave.moveTo(-w * 0.50, -h * 0.78)
        wave.cubicTo(-w * 0.72, -h * 0.40, -w * 0.68, h * 0.02, -w * 0.42, h * 0.14)
        wave.lineTo(w * 0.22, -h * 0.15)
        wave.lineTo(w * 0.36, -h * 0.82)
        wave.close()
        c.drawPath(wave, paint(hd))
    elif style == "braid":
        bx, by = -w * 0.46, -h * 0.58
        for k in range(5):
            r = w * (0.13 - k * 0.012)
            c.drawCircle(bx - k * w * 0.02, by + k * h * 0.15, r, paint(hd if k % 2 else hc))
        c.drawCircle(bx - 5 * w * 0.02, by + 5 * h * 0.14, w * 0.07, paint(pal["acc"]))
    elif style == "curly":
        for ox, oy, cr in ((-0.46, -0.68, 0.22), (-0.52, -0.44, 0.20), (-0.42, -0.22, 0.18), (0.32, -0.82, 0.18)):
            c.drawCircle(w * ox, h * oy, w * cr, paint(hd))


def _draw_hair_front(c: skia.Canvas, spec, props, pal: dict) -> None:
    w, h = props.head_w, props.head_h
    hc = pal["hair"]
    style = spec.hair_style
    if style == "bald" or spec.headwear == "turban":
        return

    cap = skia.Path()
    if style == "pompadour":
        cap.moveTo(-w * 0.46, -h * 0.48)
        cap.cubicTo(-w * 0.54, -h * 1.10, w * 0.48, -h * 1.24, w * 0.48, -h * 0.64)
        cap.cubicTo(w * 0.22, -h * 0.80, -w * 0.18, -h * 0.78, -w * 0.46, -h * 0.48)
    elif style == "curly":
        cap.addOval(R(-w * 0.46, -h * 1.04, w * 0.44, -h * 0.66))
        c.drawPath(cap, paint(hc))
        for ox, oy, cr in ((-0.34, -0.92, 0.16), (-0.10, -0.99, 0.18), (0.18, -0.96, 0.17), (0.36, -0.82, 0.14)):
            c.drawCircle(w * ox, h * oy, w * cr, paint(hc))
        return
    else:
        cap.moveTo(-w * 0.46, -h * 0.50)
        cap.cubicTo(-w * 0.52, -h * 1.06, w * 0.44, -h * 1.12, w * 0.46, -h * 0.58)
        if style == "side_part":
            cap.cubicTo(w * 0.24, -h * 0.74, -w * 0.08, -h * 0.76, -w * 0.46, -h * 0.50)
        else:
            cap.cubicTo(w * 0.18, -h * 0.78, -w * 0.20, -h * 0.78, -w * 0.46, -h * 0.50)
    cap.close()
    c.drawPath(cap, paint(hc))


def _draw_facial_hair(c: skia.Canvas, spec, props, pal: dict) -> None:
    fh = spec.facial_hair
    if fh == "none":
        return
    w, h = props.head_w, props.head_h
    fcx = w * 0.10
    hc = pal["hair"]
    if fh == "beard":
        # Full tailored jawline beard connecting sideburns seamlessly under chin, with clean lip cutout.
        bd = skia.Path()
        bd.moveTo(-w * 0.42, -h * 0.46)
        bd.cubicTo(-w * 0.48, -h * 0.12, -w * 0.24, h * 0.04, 0.0, h * 0.04)
        bd.cubicTo(w * 0.28, h * 0.03, w * 0.46, -h * 0.14, w * 0.43, -h * 0.44)
        bd.cubicTo(w * 0.34, -h * 0.31, fcx + w * 0.16, -h * 0.27, fcx, -h * 0.275)
        bd.cubicTo(fcx - w * 0.18, -h * 0.27, -w * 0.32, -h * 0.33, -w * 0.42, -h * 0.46)
        bd.close()
        c.drawPath(bd, paint(hc))
        # Clean skin opening around mouth so expressions and talk-flap always read sharply.
        c.drawOval(R(fcx - w * 0.12, -h * 0.245, fcx + w * 0.15, -h * 0.145), paint(pal["skin"]))
    elif fh == "goatee":
        c.drawRoundRect(R(fcx - w * 0.10, -h * 0.17, fcx + w * 0.12, -h * 0.03), 6 * props.scale, 6 * props.scale, paint(hc))
    elif fh == "stubble":
        c.drawOval(R(-w * 0.28, -h * 0.26, w * 0.38, -h * 0.02), paint(pal["hair_d"], 0.24))

    if fh in ("moustache", "beard", "goatee"):
        my = -h * 0.26
        m = skia.Path()
        m.moveTo(fcx - w * 0.17, my + h * 0.022)
        m.quadTo(fcx, my - h * 0.048, fcx + w * 0.18, my + h * 0.022)
        m.quadTo(fcx, my + h * 0.008, fcx - w * 0.17, my + h * 0.022)
        m.close()
        c.drawPath(m, paint(hc))


def _draw_glasses(c: skia.Canvas, spec, props, pal: dict) -> None:
    if spec.glasses == "none":
        return
    w, h = props.head_w, props.head_h
    fcx = w * 0.10
    ey = -h * 0.46
    ex0, ex1 = fcx - w * 0.15, fcx + w * 0.17
    rw, rh = w * 0.115, h * 0.095
    frame_p = paint(pal["ink"], stroke=max(3.2, w * 0.022))

    if spec.glasses == "round":
        c.drawCircle(ex0, ey, rw, frame_p)
        c.drawCircle(ex1, ey, rw * 0.94, frame_p)
    elif spec.glasses == "square":
        c.drawRoundRect(R(ex0 - rw, ey - rh * 0.85, ex0 + rw, ey + rh * 0.85), 6 * props.scale, 6 * props.scale, frame_p)
        c.drawRoundRect(R(ex1 - rw * 0.95, ey - rh * 0.85, ex1 + rw * 0.95, ey + rh * 0.85), 6 * props.scale, 6 * props.scale, frame_p)
    elif spec.glasses == "half":
        for ex, r_w in ((ex0, rw), (ex1, rw * 0.94)):
            p = skia.Path()
            p.moveTo(ex - r_w, ey)
            p.lineTo(ex - r_w, ey + rh * 0.72)
            p.lineTo(ex + r_w, ey + rh * 0.72)
            p.lineTo(ex + r_w, ey)
            c.drawPath(p, frame_p)
    c.drawLine(ex0 + rw, ey - rh * 0.1, ex1 - rw * 0.94, ey - rh * 0.1, frame_p)
    c.drawLine(-w * 0.42, ey - rh * 0.15, ex0 - rw, ey - rh * 0.1, frame_p)


def headwear_rim_points(spec, props) -> list[tuple[float, float]]:
    """Head-bone local (x, y) contact points along the headwear's lower rim."""
    hw = spec.headwear
    w, h = props.head_w, props.head_h
    if hw == "top_hat":
        return [(-w * 0.36, -h * 0.78), (0.0, -h * 0.78), (w * 0.36, -h * 0.78)]
    if hw == "cap":
        return [(-w * 0.39, -h * 0.72), (0.0, -h * 0.72), (w * 0.39, -h * 0.72)]
    if hw == "topi":
        return [(-w * 0.37, -h * 0.74), (0.0, -h * 0.74), (w * 0.37, -h * 0.74)]
    if hw == "turban":
        return [(-w * 0.42, -h * 0.56), (0.0, -h * 0.62), (w * 0.42, -h * 0.62)]
    return []


def _draw_headwear(c: skia.Canvas, spec, props, pal: dict) -> None:
    hw = spec.headwear
    if hw == "none":
        return
    w, h = props.head_w, props.head_h
    s = props.scale
    if hw == "top_hat":
        c.drawRoundRect(R(-w * 0.54, -h * 0.85, w * 0.54, -h * 0.75), 6 * s, 6 * s, paint(pal["ink"]))
        c.drawRoundRect(R(-w * 0.36, -h * 1.38, w * 0.36, -h * 0.78), 8 * s, 8 * s, paint(pal["ink"]))
        c.drawRect(R(-w * 0.36, -h * 0.90, w * 0.36, -h * 0.80), paint(pal["acc"]))
    elif hw == "cap":
        c.drawArc(R(-w * 0.40, -h * 1.02, w * 0.40, -h * 0.42), 180, 180, True, paint(pal["acc"]))
        c.drawRoundRect(R(-w * 0.05, -h * 0.76, w * 0.66, -h * 0.67), 6 * s, 6 * s, paint(pal["acc_d"]))
    elif hw == "turban":
        # Wrapped dastar hugging upper brow & temples with clean peaked crest and diagonal wrap folds.
        fcx = w * 0.10
        crown = skia.Path()
        crown.moveTo(-w * 0.50, -h * 0.54)
        crown.cubicTo(-w * 0.56, -h * 0.96, -w * 0.18, -h * 1.18, fcx - w * 0.04, -h * 1.16)
        crown.cubicTo(w * 0.34, -h * 1.15, w * 0.50, -h * 0.88, w * 0.46, -h * 0.62)
        crown.cubicTo(w * 0.34, -h * 0.66, fcx + w * 0.08, -h * 0.60, fcx + w * 0.02, -h * 0.61)
        crown.cubicTo(-w * 0.16, -h * 0.62, -w * 0.36, -h * 0.60, -w * 0.50, -h * 0.54)
        crown.close()
        c.drawPath(crown, paint(pal["acc"]))
        # Right-to-left overlapping cloth band & shadow fold
        band1 = skia.Path()
        band1.moveTo(-w * 0.49, -h * 0.58)
        band1.quadTo(-w * 0.06, -h * 0.72, w * 0.42, -h * 0.96)
        band1.lineTo(w * 0.46, -h * 0.86)
        band1.quadTo(-w * 0.04, -h * 0.62, -w * 0.49, -h * 0.54)
        band1.close()
        c.drawPath(band1, paint(pal["acc_d"]))
        # Counter-wrap diagonal layer meeting at front peak
        band2 = skia.Path()
        band2.moveTo(-w * 0.40, -h * 0.92)
        band2.quadTo(fcx, -h * 0.74, w * 0.46, -h * 0.66)
        band2.lineTo(w * 0.44, -h * 0.74)
        band2.quadTo(fcx + w * 0.02, -h * 0.82, -w * 0.34, -h * 0.98)
        band2.close()
        c.drawPath(band2, paint(pal["acc_d"]))
        # Small subtle brow center triangle fold
        c.drawPath(_poly([(fcx - w * 0.06, -h * 0.61), (fcx + w * 0.08, -h * 0.61), (fcx + w * 0.02, -h * 0.68)]), paint(pal["paper"]))
    elif hw == "topi":
        topi = _poly([
            (-w * 0.37, -h * 0.74), (-w * 0.25, -h * 1.02),
            (w * 0.25, -h * 1.02), (w * 0.37, -h * 0.74),
        ])
        c.drawPath(topi, paint(pal["paper"]))
        c.drawLine(-w * 0.36, -h * 0.75, w * 0.36, -h * 0.75, paint(pal["paper_d"], stroke=6 * s))


def _draw_sari_drape(c: skia.Canvas, fk, props, pal: dict) -> None:
    """Draw a single draped sari skirt spanning across both legs as they stride or sit."""
    hx, hy, _, _, _ = fk["hips"]
    _, _, sang, _, _ = fk["spine"]
    _, _, cang, _, _ = fk["chest"]
    kx_l, ky_l = fk["knee_l"]
    kx_r, ky_r = fk["knee_r"]
    ax_l, ay_l = fk["ankle_l"]
    ax_r, ay_r = fk["ankle_r"]
    s = props.scale
    hw = props.hip_w
    lr = props.limb_r

    waist_y = hy - 26.0 * s
    waist_l, waist_r = step(hx, hy, (sang + cang) * 0.5, -hw * 0.50, -26.0 * s), step(hx, hy, (sang + cang) * 0.5, hw * 0.50, -26.0 * s)
    hem_y = min(max(ay_l, ay_r) - 10.0 * s, -props.ankle_h * 1.15)
    hem_y = max(hem_y, waist_y + 40.0 * s)

    hem_l = min(hx - hw * 0.64, kx_l - lr * 1.15, kx_r - lr * 1.15, ax_l - lr * 1.05, ax_r - lr * 1.05)
    hem_r = max(hx + hw * 0.64, kx_l + lr * 1.15, kx_r + lr * 1.15, ax_l + lr * 1.05, ax_r + lr * 1.05)
    knee_max_x = max(kx_l, kx_r) + lr * 1.25
    knee_min_y = min(ky_l, ky_r) - lr * 0.7

    if knee_max_x > hem_r + 12.0 * s:
        # Seated bent-knee silhouette
        skirt_pts = [waist_l, waist_r, (knee_max_x, knee_min_y), (hem_r, hem_y), (hem_l, hem_y)]
        shade_pts = [waist_l, (hx - hw * 0.22, waist_y), (hem_l + (hem_r - hem_l) * 0.28, hem_y), (hem_l, hem_y)]
    else:
        # Ensure stride-bent front knee never pokes out past the straight waist-to-hem edge
        k_front_x, k_front_y = (kx_r, ky_r) if kx_r >= kx_l else (kx_l, ky_l)
        front_x = k_front_x + lr * 0.95
        t_k = max(0.0, min(1.0, (k_front_y - waist_r[1]) / max(1.0, hem_y - waist_r[1])))
        edge_x_at_k = waist_r[0] + (hem_r - waist_r[0]) * t_k
        if front_x > edge_x_at_k:
            skirt_pts = [waist_l, waist_r, (front_x, k_front_y), (hem_r, hem_y), (hem_l, hem_y)]
        else:
            skirt_pts = [waist_l, waist_r, (hem_r, hem_y), (hem_l, hem_y)]
        shade_pts = [waist_l, (hx - hw * 0.22, waist_y), (hem_l + (hem_r - hem_l) * 0.30, hem_y), (hem_l, hem_y)]

    c.drawPath(_poly(skirt_pts), paint(pal["main"]))
    c.drawPath(_poly(shade_pts), paint(pal["main_d"]))
    # Subtle center pleat + gold hem border
    pleat_top_x = hx
    pleat_bot_x = (hem_l + hem_r) * 0.5
    c.drawLine(pleat_top_x, hy, pleat_bot_x, hem_y - 4.0 * s, paint(pal["main_d"], stroke=max(6.0, 12.0 * s)))
    border_h = min(24.0 * s, (hem_y - waist_y) * 0.22)
    c.drawPath(_poly([
        (hem_l + (waist_l[0] - hem_l) * (border_h / max(1.0, hem_y - waist_y)), hem_y - border_h),
        (hem_r + (waist_r[0] - hem_r) * (border_h / max(1.0, hem_y - waist_y)), hem_y - border_h),
        (hem_r, hem_y),
        (hem_l, hem_y),
    ]), paint(pal["acc"]))


def _draw_head(
    c: skia.Canvas,
    t: float,
    ctx,
    fk,
    spec,
    props,
    pal: dict,
    *,
    expression: str,
    blink: float,
    talk: float,
    look_dx: float,
    look_dy: float,
) -> None:
    nx, ny, nang, _, _ = fk["neck"]
    c.save()
    c.translate(nx, ny)
    c.rotate(nang)
    nw = props.head_w * 0.13
    neck_col = shade(pal["skin"], 0.10)
    c.drawRoundRect(R(-nw, -props.neck_len - 12 * props.scale, nw, 18 * props.scale), nw * 0.5, nw * 0.5, paint(neck_col))
    c.restore()

    hx, hy, hang, _, _ = fk["head"]
    w, h = props.head_w, props.head_h
    c.save()
    c.translate(hx, hy)
    c.rotate(hang)

    _draw_hair_back(c, spec, props, pal)
    # Head oval + flat 2.5D far-side cel shadow crescent clipped strictly to head contour
    head_rect = R(-w * 0.46, -h * 0.96, w * 0.46, -h * 0.02)
    c.drawOval(head_rect, paint(pal["skin"]))
    head_clip = skia.Path()
    head_clip.addOval(head_rect)
    c.save()
    c.clipPath(head_clip)
    c.drawOval(R(-w * 0.56, -h * 1.00, -w * 0.14, h * 0.04), paint(pal["skin_d"]))
    c.drawOval(R(-w * 0.52, -h * 0.14, w * 0.46, h * 0.08), paint(pal["skin_d"], 0.45))
    c.restore()
    # Subtle near ear with inner depth
    c.drawCircle(-w * 0.44, -h * 0.44, w * 0.11, paint(pal["skin"]))
    c.drawCircle(-w * 0.43, -h * 0.44, w * 0.055, paint(pal["skin_d"]))

    _draw_facial_hair(c, spec, props, pal)
    draw_face(
        c, t, ctx, head_w=w, head_h=h, skin_rgb=pal["skin"], hair_rgb=pal["hair"],
        expression=expression, blink=blink, talk=talk, look_dx=look_dx, look_dy=look_dy,
    )
    _draw_hair_front(c, spec, props, pal)
    _draw_glasses(c, spec, props, pal)
    _draw_headwear(c, spec, props, pal)
    c.restore()


def character_bounds(fk, props, spec, facing: int = 1, held_bounds=None) -> tuple[float, float, float, float]:
    """Conservative local bounds containing ground shadow, rig extremes, clothes, hair, headwear, held prop."""
    s = props.scale
    hw = props.head_w
    hh = props.head_h
    xs = [0.0, -props.torso_w * 0.72, props.torso_w * 0.72]
    ys = [-16.0 * s, 20.0 * s]

    for key in (
        "hips", "spine", "chest", "neck", "head",
        "elbow_l", "elbow_r", "wrist_l", "wrist_r", "hand_tip_l", "hand_tip_r",
        "knee_l", "knee_r", "ankle_l", "ankle_r", "sole_l", "sole_r",
    ):
        pt = fk[key]
        xs.append(pt[0])
        ys.append(pt[1])

    # Head + headwear + hair back extremes around head origin
    hx, hy, _, htx, hty = fk["head"]
    xs.extend((hx - hw * 0.85, hx + hw * 0.75, htx - hw * 0.75, htx + hw * 0.75))
    hat_extra = hh * (0.55 if spec.headwear == "top_hat" else 0.25 if spec.headwear != "none" else 0.10)
    ys.extend((hty - hat_extra, hy - hh * 1.15 - hat_extra, hy + hh * 0.22))

    # Foot toe length & limb thickness pad
    pad_x = max(props.foot_len, props.limb_r * 2.2)
    pad_y = max(props.ankle_h * 1.5, props.limb_r * 1.6)
    l = min(xs) - pad_x
    r = max(xs) + pad_x
    t = min(ys) - pad_y
    b = max(ys) + pad_y

    # Ground shadow width + foot/hem extremes
    sh_hw = max(145.0 * s, props.torso_w * 1.35)
    l, r = min(l, -sh_hw), max(r, sh_hw)
    b = max(b, 26.0 * s)

    if facing < 0:
        l, r = -r, -l

    out = (l, t, r, b)
    if held_bounds is not None:
        out = union(out, held_bounds)
    return out


def draw_character(
    c: skia.Canvas,
    t: float,
    ctx,
    *,
    fk,
    spec,
    props,
    facing: int = 1,
    expression: str = "neutral",
    blink: float = 1.0,
    talk: float = 0.0,
    look_dx: float = 0.0,
    look_dy: float = 0.0,
    held_node=None,
    pose_name: str = "idle",
    handshake_clasp: bool = False,
) -> None:
    """Draw ground shadow, articulated body parts back-to-front, face, accessories, and held prop."""
    pal = _outfit_palette(spec, ctx)
    s = props.scale

    # Spec §2 rule 2: one soft ground shadow under every standing character
    sh_w = max(250.0 * s, props.torso_w * 2.3)
    ground_shadow(c, 0.0, 0.0, sh_w, 26.0 * s, pal["ink"], 0.12)

    c.save()
    if facing < 0:
        c.scale(-1.0, 1.0)

    # Keep raised near arm behind head unless pose explicitly brings hand to face (think / facepalm).
    near_arm_behind = (
        pose_name not in ("think", "facepalm")
        and fk["hand_r"][1] < fk["shoulder_r"][1]
    )

    # Back to front: far arm, far leg, near leg, sari drape (if sari), torso, [near arm if behind], head, [near arm], held prop
    _draw_arm(c, fk, props, "l", pal, spec.clothes)
    _draw_leg(c, fk, props, "l", pal, spec.clothes)
    _draw_leg(c, fk, props, "r", pal, spec.clothes)
    if spec.clothes == "sari":
        _draw_sari_drape(c, fk, props, pal)
    _draw_torso(c, fk, props, pal, spec.clothes)
    if near_arm_behind:
        _draw_arm(c, fk, props, "r", pal, spec.clothes, handshake_clasp=handshake_clasp)
    _draw_head(
        c, t, ctx, fk, spec, props, pal,
        expression=expression, blink=blink, talk=talk, look_dx=look_dx, look_dy=look_dy,
    )
    if not near_arm_behind:
        _draw_arm(c, fk, props, "r", pal, spec.clothes, handshake_clasp=handshake_clasp)

    if held_node is not None:
        hx, hy, hang, tx, ty = fk["hand_r"]
        px, py = (hx + tx) * 0.5, (hy + ty) * 0.5
        c.save()
        c.translate(px, py)
        c.rotate(hang * 0.35)
        held_node.render(c, t, ctx)
        c.restore()

    c.restore()
