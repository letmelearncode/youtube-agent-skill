"""Fonts by role, with no silent fallback.

A film's fonts are files in film/fonts/, named by role: display.ttf, label.ttf, body.ttf, mono.ttf
(.otf also works). The pack's fonts are copied there by `prepare` (spec §4.7). Until then, a scene
may bind a role to a system family explicitly, film.fonts.bind("display", "system:Helvetica Neue"),
and that binding fails loudly if the family is not installed.

Every string is checked when it is drawn or registered: a character the role's typeface has no
glyph for raises MissingGlyph naming the string, the character and the role. That is the W50 rupee
box, caught at build time instead of in the burned captions.
"""
from __future__ import annotations

from pathlib import Path

import skia

ROLES = ("display", "label", "body", "mono")
EXTS = (".ttf", ".otf")


class MissingGlyph(ValueError):
    pass


class FontError(ValueError):
    pass


class Fonts:
    def __init__(self, fonts_dir: Path | None = None):
        self.dir = Path(fonts_dir) if fonts_dir else None
        self.bindings: dict[str, str] = {}
        self._tf: dict[str, skia.Typeface] = {}
        self._ok: set[tuple[str, str]] = set()

    def bind(self, role: str, source: str) -> None:
        """source: a font file path, or "system:<Family>[:bold]"."""
        self.bindings[role] = source
        self._tf.pop(role, None)
        self._ok = {k for k in self._ok if k[0] != role}

    def _file_for(self, role: str) -> Path | None:
        if self.dir is None:
            return None
        for ext in EXTS:
            p = self.dir / f"{role}{ext}"
            if p.is_file():
                return p
        return None

    def typeface(self, role: str) -> skia.Typeface:
        if role in self._tf:
            return self._tf[role]
        src = self.bindings.get(role)
        if src is None:
            f = self._file_for(role)
            if f is None:
                raise FontError(f"no font for role {role!r}: put {role}.ttf in {self.dir} or bind it")
            src = str(f)
        if src.startswith("system:"):
            parts = src.split(":")
            family = parts[1]
            bold = len(parts) > 2 and parts[2] == "bold"
            tf = skia.Typeface(family, skia.FontStyle.Bold() if bold else skia.FontStyle.Normal())
            if tf is None or tf.getFamilyName() != family:
                raise FontError(f"system font {family!r} for role {role!r} is not installed")
        else:
            tf = skia.Typeface.MakeFromFile(src)
            if tf is None:
                raise FontError(f"cannot load font file {src} for role {role!r}")
        self._tf[role] = tf
        return tf

    def font(self, role: str, size: float) -> skia.Font:
        f = skia.Font(self.typeface(role), size)
        f.setSubpixel(True)
        f.setEdging(skia.Font.Edging.kAntiAlias)
        f.setHinting(skia.FontHinting.kNone)
        return f

    def missing(self, role: str, text: str) -> list[str]:
        tf = self.typeface(role)
        return sorted({c for c in text if not c.isspace() and tf.unicharToGlyph(ord(c)) == 0})

    def check(self, role: str, text: str) -> None:
        if (role, text) in self._ok:
            return
        miss = self.missing(role, text)
        if miss:
            chars = " ".join(f"{c!r} (U+{ord(c):04X})" for c in miss)
            raise MissingGlyph(f"role {role!r} has no glyph for {chars} in {text!r}")
        self._ok.add((role, text))

    def describe(self, role: str) -> str:
        return self.bindings.get(role) or str(self._file_for(role) or "(none)")
