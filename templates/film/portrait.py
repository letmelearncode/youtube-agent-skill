"""Portrait (Shorts) layout pattern for a film/scene.py. Copy the parts you need; do not import this file.

Why: a 1080x1920 render shows the SAME world width as the 16:9 film at the same camera zoom, plus
three times the height. A cluster laid out side by side for 16:9 therefore sits small in the middle
of a vertical frame, and its wide cards run off the left and right edges. The fix is a second layout
for the clusters a Short covers: one centred column, cards stacked top to bottom, and a camera framed
for 9:16 (zoom about 0.85-1.1, so a 3,300-3,800-wide card fills the phone's width).

render.py does not pass the render size to build_film, so scene.py reads it from the command line
(spawned render workers get the parent's argv) and also sets FILM_PORTRAIT for any child process.
pipeline.filmcheck frames sets FILM_PORTRAIT=1 itself.

Check it:  python -m pipeline.filmcheck frames --episode <slug>   (exit 0 = nothing clipped)
and look at vertical probes:  render.py --project film --probe <t,...> --size 540x960
"""


def _portrait():
    """True when this render is taller than wide (the Shorts' native 1080x1920 pass)."""
    import os
    import sys
    if os.environ.get("FILM_PORTRAIT") == "1":
        return True
    a = sys.argv
    for i, x in enumerate(a):
        v = a[i + 1] if x == "--size" and i + 1 < len(a) else (x.split("=", 1)[1] if x.startswith("--size=") else None)
        if v:
            try:
                w, h = (int(n) for n in v.lower().split("x"))
            except ValueError:
                continue
            if h > w:
                os.environ["FILM_PORTRAIT"] = "1"
                return True
    return False


PORTRAIT = _portrait()


# Inside build_film(doc), for each cluster that a Short in meta/shorts.json covers:
#
#     ox, oy = C["T08"]
#     if not PORTRAIT:
#         ...the 16:9 layout and its shot() calls, unchanged...
#     else:
#         # one centred column; every item at x = ox, stacked down the y axis
#         add(backdrop("P04", ox, oy + 2000, 12000, dim=0.78))      # wide and tall enough to fill 9:16
#         add(BigText("HEADLINE", ox, oy - 3200, 300, L(37) + 0.2))
#         add(Sheet(ox, oy + 200, 3500, 4400, ...))                  # the main document, full phone width
#         add(IndexCard(ox, oy + 3450, 3300, 1450, ...))             # what sat beside it now sits below
#         R = 4200                                                   # focus radius: a tall frame needs a big one
#         shot(L(37) + 0.4, ox, oy - 1700, 0.9, radius=R)
#         shot(W(39, "alleged") + 0.3, ox, oy + 2300, 0.92, radius=R)
#         ...one key per beat, moving DOWN the column...
#
# Keep the 16:9 branch byte-for-byte as it was: the main film must not change. Prove it by building
# the film both ways in landscape and comparing film.cam_keys and len(film.items).
# Leave room between clusters' columns (the column can run 7,000+ units tall) or a neighbour's
# items will sit in the top or bottom of the frame; shift a column with `oy += 3500` if they meet.
# Start each Short on a settled camera: add a key just before the span's t0 at the first framing.
