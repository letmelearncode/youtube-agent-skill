"""Check that every character the film draws exists in the font that draws it.

Captions first, the way burn_captions.py sees fonts: the engine's own font roles plus any
film/fonts/<role>.ttf, and NOT scene.py's patches (the caption pass never imports scene.py).
A missing caption glyph is a FAIL: it burns into every frame as a box.

Then the scene, after importing scene.py (its patches applied): the characters in scene.py's
string literals and the script's text against each text role. A role that lacks a character
is a WARN, because a role may never draw that string; look at the probe stills.

Exits 1 on any FAIL.
"""
import json
import sys

from _common import load_scene, parser, setup


def main() -> int:
    ap = parser(__doc__.split("\n")[0])
    ap.add_argument("--style", default="highlighter", help="the caption style burn_captions.py uses")
    args = ap.parse_args()
    setup(args)
    import engine
    from pipeline import filmcheck as fc

    project = args.project.resolve()
    fonts = project / "fonts"
    problems = 0

    timing = json.loads((project / "audio" / "timing.json").read_text())
    role = fc.CAPTION_ROLES.get(args.style, "cond")
    tf, how = engine.resolve_typeface(role, fonts)
    gone = fc.missing_chars(fc.caption_text(timing), lambda c: tf.unicharToGlyph(ord(c)) != 0)
    if gone:
        problems += 1
        print(f"FAIL captions ({args.style}, role {role}, {how}): no glyph for {fc.describe(gone)}. "
              f"Run: python -m pipeline.filmcheck fonts --episode <slug>, or put a font that has them "
              f"at {fonts / (role + '.ttf')}")
    else:
        print(f"ok   captions ({args.style}, role {role}, {how})")

    load_scene(project)   # applies scene.py's font-role patches to engine.FONT_ROLES
    text = fc.scene_literals((project / "scene.py").read_text())
    script = project / "script.json"
    script_only = fc.script_text(json.loads(script.read_text())) if script.exists() else ""
    tfs = {r: engine.resolve_typeface(r, fonts) for r in fc.SCENE_ROLES}
    for r, (tf, how) in tfs.items():
        gone = fc.missing_chars(text, lambda c: tf.unicharToGlyph(ord(c)) != 0)
        if gone:
            print(f"WARN scene role {r} ({how}) has no glyph for {fc.describe(gone)}: "
                  "check the stills of any text drawn in this role")
        else:
            print(f"ok   scene role {r} ({how})")
    # script.json's text/typed reach the screen only if scene.py draws them; flag characters no role has
    nowhere = fc.missing_chars(script_only, lambda c: any(tf.unicharToGlyph(ord(c)) != 0 for tf, _ in tfs.values()))
    if nowhere:
        print(f"INFO script.json has characters no scene font draws: {fc.describe(nowhere)} "
              "(fine if scene.py does not draw those lines' text or typed fields)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
