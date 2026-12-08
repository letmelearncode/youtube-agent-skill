"""Rendering: one frame to RGB pixels, item rectangles on screen, and the chunked parallel MP4.

Renderer(film, w, h).frame(n) draws frame n alone, from nothing: the live worlds through their
cameras, an active transition's two worlds composited, then the HUD in screen space. Nothing is
carried between frames, so frames may be rendered in any order by any worker.
"""
from __future__ import annotations

import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import skia

from motion2d.core import ease as E
from motion2d.core.node import color4f, map_rect, paint


def camera_matrix(world, t: float, width: int, height: int) -> skia.Matrix:
    cx, cy, z, rot = world.camera.state(t)
    k = world.camera.scale(width, z)
    m = skia.Matrix.Translate(width / 2, height / 2)
    if rot:
        m.preRotate(rot)
    m.preScale(k, k)
    m.preTranslate(-cx, -cy)
    return m


def hud_matrix(film, width: int) -> skia.Matrix:
    k = width / film.design[0]
    return skia.Matrix.Scale(k, k)


class Renderer:
    def __init__(self, film, width: int, height: int):
        self.film, self.W, self.H = film, int(width), int(height)
        self.surf = skia.Surface(self.W, self.H)
        self._tmp = None
        self.clip = (0.0, 0.0, float(self.W), float(self.H))

    def ctx(self, strings=None):
        return self.film.ctx(self.W, self.H, strings)

    def _tmp_surface(self):
        if self._tmp is None:
            self._tmp = skia.Surface(self.W, self.H)
        return self._tmp

    def _draw_world(self, c: skia.Canvas, world, t: float, ctx) -> None:
        c.clear(color4f(self.film.col(world.bg if world.bg is not None else self.film.bg)))
        c.save()
        c.concat(camera_matrix(world, t, self.W, self.H))
        world.render(c, t, ctx, self.clip)
        c.restore()

    def draw(self, c: skia.Canvas, t: float, ctx=None) -> None:
        ctx = ctx or self.ctx()
        film = self.film
        tr = film.active_transition(t)
        if tr is None:
            live = film.live_worlds(t)
            if not live:
                c.clear(color4f(film.col(film.bg)))
            for w in live:
                self._draw_world(c, w, t, ctx)
        else:
            self._draw_transition(c, tr, t, ctx)
        c.save()
        c.concat(hud_matrix(film, self.W))
        film.hud.render(c, t, ctx, self.clip)
        c.restore()

    def _draw_transition(self, c, tr, t, ctx):
        p = E.in_out((t - tr.t) / tr.dur)
        self._draw_world(c, tr.a, t, ctx)
        tmp = self._tmp_surface()
        self._draw_world(tmp.getCanvas(), tr.b, t, ctx)
        img = tmp.makeImageSnapshot()
        if tr.kind == "fade":
            c.drawImage(img, 0, 0, skia.SamplingOptions(), paint((255, 255, 255), p))
            return
        if tr.kind == "push":
            dx = {"left": -1, "right": 1}.get(tr.dir, -1) * self.W
            c.clear(color4f(self.film.col(self.film.bg)))
            self._draw_world_offset(c, tr.a, t, ctx, dx * p)
            c.drawImage(img, -dx * (1 - p), 0)
            return
        # iris
        cx, cy = self.W * tr.at[0], self.H * tr.at[1]
        far = max(math.hypot(cx - x, cy - y) for x in (0, self.W) for y in (0, self.H))
        r = max(0.1, p * far)
        clip = skia.Path()
        clip.addCircle(cx, cy, r)
        c.save()
        c.clipPath(clip, doAntiAlias=True)
        c.drawImage(img, 0, 0)
        c.restore()
        if tr.ring is not None and p < 1:
            c.drawCircle(cx, cy, r, paint(self.film.col(tr.ring), 1.0, stroke=tr.ring_width * self.H / self.film.design[1]))

    def _draw_world_offset(self, c, world, t, ctx, dx):
        c.save()
        c.translate(dx, 0)
        c.concat(camera_matrix(world, t, self.W, self.H))
        world.render(c, t, ctx, None)
        c.restore()

    def frame_at(self, t: float) -> np.ndarray:
        """Frame at t as an RGBA array (h, w, 4), contiguous: piped to ffmpeg as rgba, no copy."""
        c = self.surf.getCanvas()
        c.resetMatrix()
        self.draw(c, t)
        return self.surf.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)

    def frame(self, n: int) -> np.ndarray:
        return self.frame_at(n / self.film.fps)

    def frame_rgb(self, n: int) -> np.ndarray:
        """Frame n as RGB (for PNG stills)."""
        return np.ascontiguousarray(self.frame(n)[:, :, :3])

    # -- geometry
    def items_at(self, t: float) -> list[dict]:
        """Every live node that draws, with its rectangle in screen pixels (unclipped)."""
        film, ctx = self.film, self.ctx()
        out = []
        tr = film.active_transition(t)
        for w in film.live_worlds(t):
            base = camera_matrix(w, t, self.W, self.H)
            out += self._items(w, t, base, ctx, w.name, transition=tr is not None)
        out += self._items(film.hud, t, hud_matrix(film, self.W), ctx, "hud", transition=False)
        return out

    def _items(self, root, t, base, ctx, world, transition):
        out = []
        for node, m, op in root.walk(t, base):
            b = node.bounds(t, ctx)
            if b is None:
                continue
            l, tp, r, bt = map_rect(m, b)
            text = None
            strs = node.strings(t, ctx)
            if strs:
                text = strs[0][1]
            out.append({"id": node.id, "kind": node.kind, "role": node.role, "hero": node.hero,
                        "world": world, "text": text, "z": node.z, "opacity": round(op, 3),
                        "in_transition": transition,
                        "rect": [round(l, 2), round(tp, 2), round(r, 2), round(bt, 2)]})
        return out


# ---------------------------------------------------------------- chunked MP4 render

def encoder_args(width: int, crf: int) -> list[str]:
    lean = ["-rc-lookahead", "10", "-threads", "2"] if width >= 2000 else []
    return ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), *lean, "-pix_fmt", "yuv420p"]


def total_ram_gb() -> float:
    try:
        if sys.platform == "darwin":
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2 ** 30
        with open("/proc/meminfo") as f:
            return int(f.readline().split()[1]) / 2 ** 20
    except Exception:
        return 8.0


def auto_workers(width: int, height: int, cap: int = 6) -> int:
    """Workers that fit: about 0.45 GB each plus 0.5 GB per 1440p-equivalent of pixels (spike: 4
    workers at 2560x1440 peaked near 2.9 GB with their encoders), using 60% of RAM."""
    per = 0.45 + 0.5 * width * height / (2560 * 1440)
    by_ram = int(total_ram_gb() * 0.6 / per)
    by_cpu = max(1, (os.cpu_count() or 4) - 1)
    return max(1, min(by_ram, by_cpu, cap))


def _worker(job):
    project, scene, size, f0, f1, out, crf = job
    from motion2d.core.loader import build
    film = build(project, size, scene)
    r = Renderer(film, *size)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                           "-s", f"{r.W}x{r.H}", "-r", str(film.fps), "-i", "-", *encoder_args(r.W, crf),
                           str(out)], stdin=subprocess.PIPE)
    t0 = time.time()
    try:
        for n in range(f0, f1):
            ff.stdin.write(r.frame(n).tobytes())
    finally:
        ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for chunk {out}")
    return f0, f1, time.time() - t0


def render_mp4(project: Path, size: tuple[int, int], out: Path, t0: float = 0.0, t1: float | None = None,
               audio: Path | None = None, workers: int = 0, crf: int = 16, scene: str = "scene.py",
               log=print) -> Path:
    from motion2d.core.loader import build
    film = build(project, size, scene)
    fps = film.fps
    t1 = film.duration if t1 is None else min(t1, film.duration)
    f0, f1 = round(t0 * fps), round(t1 * fps)
    n = f1 - f0
    if n <= 0:
        raise ValueError(f"nothing to render between {t0}s and {t1}s")
    k = max(1, min(workers or auto_workers(*size), max(1, n // 30)))
    work = Path(project) / "out" / "chunks"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("m2d_*.mp4"):
        old.unlink()
    bounds = [f0 + n * i // k for i in range(k + 1)]
    jobs = [(str(project), scene, size, bounds[i], bounds[i + 1], work / f"m2d_{i:03d}.mp4", crf) for i in range(k)]
    log(f"rendering {n} frames ({n / fps:.1f}s) at {size[0]}x{size[1]} on {k} worker(s)")
    start = time.time()
    if k == 1:
        _worker(jobs[0])
    else:
        with mp.get_context("spawn").Pool(k) as pool:
            for b0, b1, dt in pool.imap_unordered(_worker, jobs):
                log(f"  frames {b0}-{b1}: {dt:.1f}s ({(b1 - b0) / max(dt, 1e-6):.0f} fps/worker)")
    lst = work / "m2d_list.txt"
    lst.write_text("".join(f"file '{j[5].resolve()}'\n" for j in jobs))
    out = Path(out)
    out = (out if out.is_absolute() else Path(project) / out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        a = Path(audio)
        a = a if a.is_absolute() else Path(project) / a
        cmd += ["-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", str(a.resolve()),
                "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "copy", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    log(f"wrote {out}  ({n} frames in {time.time() - start:.1f}s)")
    return out
