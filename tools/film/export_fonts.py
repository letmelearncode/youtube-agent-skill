"""Give the caption pass the same fonts as the scene: export scene.py's caption-role fonts to film/fonts/.

burn_captions.py never imports scene.py, so a font role that scene.py patches (for example
cond -> Bebas Neue, for the rupee sign) falls back to the engine default in the captions. The
engine does read film/fonts/<role>.ttf, so this writes the scene's typeface for each caption role
there, rebuilt from its font tables. A role whose file already exists is left alone (--force
replaces it); a role scene.py does not change needs no file.
"""
import struct
import sys

from _common import load_scene, parser, setup


def sfnt_bytes(tf) -> bytes:
    """A standalone .ttf/.otf for a skia Typeface, rebuilt from its tables."""
    tabs = [(t, bytes(tf.copyTableData(t))) for t in sorted(tf.getTableTags())]
    n = len(tabs)
    es = 1
    while es * 2 <= n:
        es *= 2
    sr = es * 16
    cff = any(struct.pack(">I", t) == b"CFF " for t, _ in tabs)
    head = (b"OTTO" if cff else struct.pack(">I", 0x00010000)) + struct.pack(">HHHH", n, sr, es.bit_length() - 1, n * 16 - sr)

    def checksum(b: bytes) -> int:
        b = b + b"\0" * ((4 - len(b) % 4) % 4)
        return sum(struct.unpack(f">{len(b) // 4}I", b)) & 0xFFFFFFFF

    offset = 12 + 16 * n
    directory, body = b"", b""
    for t, data in tabs:
        directory += struct.pack(">I", t) + struct.pack(">III", checksum(data), offset + len(body), len(data))
        body += data + b"\0" * ((4 - len(data) % 4) % 4)
    return head + directory + body


def main() -> int:
    ap = parser(__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="replace an existing film/fonts/<role>.ttf")
    args = ap.parse_args()
    setup(args)
    import skia
    import engine
    from pipeline import filmcheck as fc

    project = args.project.resolve()
    fonts = project / "fonts"
    roles = sorted(set(fc.CAPTION_ROLES.values()))
    before = {r: engine.resolve_typeface(r, None)[0].getFamilyName() for r in roles}
    load_scene(project)
    for r in roles:
        out = fonts / f"{r}.ttf"
        tf, how = engine.resolve_typeface(r, None)
        if tf.getFamilyName() == before[r]:
            print(f"ok   {r}: scene.py does not change it ({how})")
            continue
        if out.exists() and not args.force:
            print(f"ok   {r}: {out} already exists (--force to replace)")
            continue
        fonts.mkdir(exist_ok=True)
        out.write_bytes(sfnt_bytes(tf))
        back = skia.Typeface.MakeFromFile(str(out))
        if back is None or back.getFamilyName() != tf.getFamilyName():
            out.unlink(missing_ok=True)
            print(f"FAIL {r}: could not write a readable copy of {how}")
            return 1
        print(f"wrote {out} ({how})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
