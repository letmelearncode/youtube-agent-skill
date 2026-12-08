"""Print, as JSON, the rectangles of the items on screen at one moment of a documentary film.

The documentary style's `items_at` (profiles spec §4.3). Builds the film at the given size (portrait
sets FILM_PORTRAIT=1, which scene.py reads) and prints one object per visible item with a known
size: {"kind", "text", "rect": [l, t, r, b] in world units, "z", "role"}. Backdrops (z <= 2 prints)
come out with role "backdrop"; everything else with role "item". The view rectangle at that moment
is printed alongside, so a caller can apply pipeline.filmcheck.clipped() itself.
"""
import json
import os
import sys

from _common import load_scene, parser, setup
from check_frames import item_rect


def main() -> int:
    ap = parser(__doc__.split("\n")[0])
    ap.add_argument("--t", type=float, required=True, help="the moment, in seconds")
    ap.add_argument("--size", default="1920x1080")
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
    cx, cy, z, _ = film.camera(args.t)
    items = []
    for item in film.items:
        if not item.visible(args.t):
            continue
        backdrop = getattr(item, "z", 0) <= 2 and isinstance(item, engine.Print)
        rect = None if backdrop else item_rect(item, res, engine, fc)
        if rect is None and not backdrop:
            continue
        label = getattr(item, "text", None) or getattr(item, "title", None) or ""
        items.append({"kind": type(item).__name__, "text": str(label),
                      "rect": list(rect) if rect else None, "z": getattr(item, "z", 0),
                      "role": "backdrop" if backdrop else "item"})
    print(json.dumps({"t": args.t, "size": args.size,
                      "view": list(fc.view_rect(cx, cy, z, width, height)),
                      "settled": film.screen_speed(args.t) <= fc.SETTLED_SPEED,
                      "items": items}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
