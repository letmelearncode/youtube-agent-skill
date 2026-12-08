"""Engine self-checks: drawn pixels inside reported bounds, and frames independent of order."""
from __future__ import annotations

import hashlib
import random

import numpy as np
import skia

from motion2d.core.render import Renderer, camera_matrix, hud_matrix


def ink_bbox(surface: skia.Surface):
    """(l, t, r, b) of pixels with any alpha, or None when the surface is empty."""
    a = surface.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)[:, :, 3]
    ys, xs = np.nonzero(a > 2)
    if len(xs) == 0:
        return None
    return (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))


def bounds_problems(film, width: int, height: int, times, tol: float = 2.0) -> list[str]:
    """For each live drawing node at each time, draw only that node (no children) onto a clear
    surface through its full matrix and report pixels outside its bounds by more than tol px."""
    r = Renderer(film, width, height)
    ctx = r.ctx()
    surf = skia.Surface(width, height)
    out, seen = [], set()
    for t in times:
        roots = [(w, camera_matrix(w, t, width, height)) for w in film.live_worlds(t)]
        roots.append((film.hud, hud_matrix(film, width)))
        for root, base in roots:
            for node, m, op in root.walk(t, base):
                b = node.bounds(t, ctx)
                if b is None:
                    continue
                c = surf.getCanvas()
                c.clear(skia.Color4f(0, 0, 0, 0))
                c.save()
                c.setMatrix(m)
                node.draw_self(c, t, ctx)
                c.restore()
                ink = ink_bbox(surf)
                if ink is None:
                    continue
                br = m.mapRect(skia.Rect.MakeLTRB(*b))
                over = (br.left() - ink[0], ink[2] - br.right(), br.top() - ink[1], ink[3] - br.bottom())
                if max(over) > tol:
                    key = (id(node), tuple(round(v) for v in over))
                    if key in seen:
                        continue
                    seen.add(key)
                    sides = [s for s, v in zip(("left", "right", "top", "bottom"), over) if v > tol]
                    out.append(f"{node!r} at {t:.2f}s draws {max(over):.1f}px outside its bounds ({'/'.join(sides)})")
    return out


def frame_hashes(film, width: int, height: int, frames) -> dict[int, str]:
    r = Renderer(film, width, height)
    return {n: hashlib.sha256(r.frame(n).tobytes()).hexdigest() for n in frames}


def order_problems(film, width: int, height: int, frames, seed: int = 7) -> list[str]:
    """Render frames in order with one renderer and shuffled with another; any difference is state
    carried between frames."""
    frames = list(frames)
    a = frame_hashes(film, width, height, frames)
    shuffled = frames[:]
    random.Random(seed).shuffle(shuffled)
    b = frame_hashes(film, width, height, shuffled)
    return [f"frame {n} differs when rendered out of order" for n in frames if a[n] != b[n]]
