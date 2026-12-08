"""motion2d.chars: 2D articulated characters, poses, IK, expressions, and cast builder."""
from __future__ import annotations

from motion2d.chars import cast, ik, poses, rig
from motion2d.chars.cast import CLOTHES, EXPRESSIONS_DEFAULT, GLASSES, HAIR_STYLES, HEADWEAR, Cast, CharacterSpec

__all__ = [
    "CLOTHES",
    "EXPRESSIONS_DEFAULT",
    "GLASSES",
    "HAIR_STYLES",
    "HEADWEAR",
    "Cast",
    "CharacterSpec",
    "Character",
    "cast",
    "ik",
    "poses",
    "rig",
]


def __getattr__(name: str):
    if name in ("Character", "acting", "face", "parts"):
        from motion2d.chars import acting, face, parts

        return {"Character": acting.Character, "acting": acting, "face": face, "parts": parts}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
