"""motion2d: the 2D motion-graphics render engine (style `motion2d`).

See docs/specs/2026-12-08-motion2d-engine-spec.md. Every frame is a pure function of t.

Pure-Python parts (motion2d.core.ease, track, timing, camera, fmt) import without skia, so the
pipeline venv can test them. Drawing (node, film, render, text) needs skia-python and runs in the
motion2d interpreter (by default the cinematic venv).
"""
