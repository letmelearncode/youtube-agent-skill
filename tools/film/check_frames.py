"""Check that no card, chart or headline runs off the side of the frame in the Shorts' spans.

Builds the film at the given size (portrait sets FILM_PORTRAIT=1, which scene.py reads), samples
each span in meta/shorts.json every --step seconds, skips moments when the camera is moving, and
reports every item that is partly in view but overhangs the left or right edge by more than 4% of
its width. Backdrops (z <= 2) and items without a known size are not checked.

Exits 1 when anything is clipped.
"""
import json
import os
import sys

from _common import load_scene, parser, setup


def item_rect(item, res, engine, fc):
    """World rectangle of an item, or None when its size is unknown or it is a backdrop."""
    if getattr(item, "z", 0) <= 2 and isinstance(item, engine.Print):
        return None
    if isinstance(item, engine.BigText):
        w = engine.text_width(res, item.text, item.size, item.font, item.track)
        return fc.centred_rect(item.x, item.y - item.size * 0.35, w, item.size)
    w, h = getattr(item, "w", None), getattr(item, "h", None)
    if isinstance(w, (int, float)) and isinstance(h, (int, float)):
        return fc.centred_rect(item.x, item.y, w, h)
    if isinstance(item, engine.Print):
        try:
            w, h = item.size(res)
        except Exception:
            return None
        return fc.centred_rect(item.x, item.y, w, h)
    return None


def main() -> int:
    ap = parser(__doc__.split("\n")[0])
    ap.add_argument("--spans", required=True, help="meta/shorts.json")
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--step", type=float, default=0.25)
    args = ap.parse_args()
    width, height = (int(v) for v in args.size.lower().split("x"))
    if height > width:
        os.environ["FILM_PORTRAIT"] = "1"
    setup(args)
    import engine
    from pipeline import filmcheck as fc

    project = args.project.resolve()
    doc = engine.Doc(str(project))
    film = load_scene(project).build_film(doc)
    res = engine.Res(width / 3840.0, doc.prep, project / "fonts")
    spans = json.loads(open(args.spans).read())
    found = {}
    for n, span in enumerate(spans, 1):
        t = float(span["t0"])
        while t <= float(span["t1"]):
            if film.screen_speed(t) <= fc.SETTLED_SPEED:
                cx, cy, z, _ = film.camera(t)
                view = fc.view_rect(cx, cy, z, width, height)
                for item in film.items:
                    if not item.visible(t):
                        continue
                    rect = item_rect(item, res, engine, fc)
                    if rect is None:
                        continue
                    sides = fc.clipped(rect, view)
                    if sides:
                        key = (n, id(item))
                        worst = max(sides.values())
                        if key not in found or worst > found[key][2]:
                            label = getattr(item, "text", None) or getattr(item, "title", None) or ""
                            found[key] = (t, f"{type(item).__name__} {str(label)[:40]!r}".strip(), worst,
                                          "/".join(sorted(sides)))
            t += args.step
    for (n, _), (t, what, worst, sides) in sorted(found.items(), key=lambda kv: (kv[0][0], kv[1][0])):
        print(f"FAIL short {n} at {t:.2f}s: {what} runs off the {sides} edge by {worst:.0%} of its width")
    if not found:
        print(f"ok   {len(spans)} Short span(s) at {args.size}: nothing clipped while the camera is settled")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
