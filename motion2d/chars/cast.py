"""Character specification and named cast presets across diverse builds, clothes, and eras."""
from __future__ import annotations

from dataclasses import dataclass, replace

BUILDS = ("slim", "average", "broad", "tall", "compact")
HAIR_STYLES = (
    "side_part",
    "short_crop",
    "wavy",
    "bun",
    "ponytail",
    "bob",
    "braid",
    "curly",
    "pompadour",
    "bald",
)
FACIAL_HAIR = ("none", "moustache", "beard", "goatee", "stubble")
GLASSES = ("none", "round", "square", "half")
CLOTHES = ("suit", "sherwani", "kurta", "sari", "salwar", "overalls", "uniform", "hoodie")
HEADWEAR = ("none", "top_hat", "cap", "turban", "topi")
ERAS = ("1890s", "1950s", "modern")
EXPRESSIONS_DEFAULT = (
    "neutral", "happy", "excited", "thinking", "worried", "angry", "sad", "surprised", "determined",
)


@dataclass(frozen=True)
class CharacterSpec:
    name: str
    build: str = "average"
    height: float = 1.0
    skin: int = 2
    hair_style: str = "side_part"
    hair_color: int = 0
    facial_hair: str = "none"
    glasses: str = "none"
    clothes: str = "suit"
    headwear: str = "none"
    era: str = "modern"
    role: str = "primary"
    accent_role: str = "accent"
    paper_role: str = "paper"
    head_scale: float = 1.25

    def __post_init__(self) -> None:
        if not 0.8 <= self.head_scale <= 1.6:
            raise ValueError(f"head_scale {self.head_scale} must be in 0.8..1.6")
        if self.build not in BUILDS:
            raise ValueError(f"unknown build {self.build!r}")
        if self.hair_style not in HAIR_STYLES:
            raise ValueError(f"unknown hair_style {self.hair_style!r}")
        if self.facial_hair not in FACIAL_HAIR:
            raise ValueError(f"unknown facial_hair {self.facial_hair!r}")
        if self.glasses not in GLASSES:
            raise ValueError(f"unknown glasses {self.glasses!r}")
        if self.clothes not in CLOTHES:
            raise ValueError(f"unknown clothes {self.clothes!r}")
        if self.headwear not in HEADWEAR:
            raise ValueError(f"unknown headwear {self.headwear!r}")
        if not 0 <= self.skin <= 4:
            raise ValueError(f"skin index {self.skin} must be in 0..4")
        if not 0 <= self.hair_color <= 4:
            raise ValueError(f"hair_color index {self.hair_color} must be in 0..4")


_VIKRAM = CharacterSpec(
    name="Vikram", build="broad", height=1.02, skin=2, hair_style="short_crop", hair_color=4,
    facial_hair="moustache", glasses="none", clothes="sherwani", headwear="topi", era="1890s",
    role="primary", accent_role="accent",
)

PRESETS: dict[str, CharacterSpec] = {
    "vikram": _VIKRAM,
    "ananya": CharacterSpec(
        name="Ananya", build="average", height=0.98, skin=2, hair_style="bun", hair_color=0,
        facial_hair="none", glasses="none", clothes="sari", headwear="none", era="modern",
        role="secondary", accent_role="accent",
    ),
    "rajesh": CharacterSpec(
        name="Rajesh", build="compact", height=0.96, skin=3, hair_style="short_crop", hair_color=1,
        facial_hair="stubble", glasses="none", clothes="kurta", headwear="cap", era="modern",
        role="good", accent_role="accent",
    ),
    "meera": CharacterSpec(
        name="Meera", build="slim", height=0.97, skin=3, hair_style="braid", hair_color=0,
        facial_hair="none", glasses="none", clothes="salwar", headwear="none", era="modern",
        role="primary", accent_role="secondary",
    ),
    "kenji": CharacterSpec(
        name="Kenji", build="slim", height=1.00, skin=1, hair_style="pompadour", hair_color=0,
        facial_hair="none", glasses="square", clothes="hoodie", headwear="none", era="modern",
        role="accent", accent_role="primary",
    ),
    "lin": CharacterSpec(
        name="Lin", build="average", height=0.98, skin=1, hair_style="bob", hair_color=0,
        facial_hair="none", glasses="half", clothes="uniform", headwear="cap", era="modern",
        role="good", accent_role="primary",
    ),
    "claire": CharacterSpec(
        name="Claire", build="tall", height=1.03, skin=0, hair_style="wavy", hair_color=2,
        facial_hair="none", glasses="none", clothes="suit", headwear="none", era="modern",
        role="primary", accent_role="bad",
    ),
    "arthur": CharacterSpec(
        name="Arthur", build="broad", height=1.04, skin=0, hair_style="side_part", hair_color=3,
        facial_hair="beard", glasses="round", clothes="suit", headwear="top_hat", era="1890s",
        role="primary", accent_role="accent",
    ),
    "harpreet": CharacterSpec(
        name="Harpreet", build="tall", height=1.03, skin=2, hair_style="short_crop", hair_color=0,
        facial_hair="beard", glasses="none", clothes="kurta", headwear="turban", era="1950s",
        role="secondary", accent_role="good",
    ),
    "zoya": CharacterSpec(
        name="Zoya", build="average", height=0.99, skin=4, hair_style="curly", hair_color=0,
        facial_hair="none", glasses="none", clothes="overalls", headwear="none", era="modern",
        role="good", accent_role="accent",
    ),
}


def get_spec(name: str | CharacterSpec, **overrides) -> CharacterSpec:
    """Resolve a preset CharacterSpec by name (or fallback spec) with field overrides."""
    if isinstance(name, CharacterSpec):
        return replace(name, **overrides) if overrides else name
    key = name.strip().lower()
    base = PRESETS.get(key, CharacterSpec(name=name))
    return replace(base, **overrides) if overrides else base


class Cast:
    """Factory creating `Character` scene nodes from named cast presets or custom specs."""

    @staticmethod
    def spec(name: str | CharacterSpec, **overrides) -> CharacterSpec:
        return get_spec(name, **overrides)

    @staticmethod
    def person(name: str | CharacterSpec, *, x: float = 0.0, y: float = 0.0, **kw):
        from motion2d.chars.acting import Character

        spec_fields = {f for f in CharacterSpec.__dataclass_fields__ if f in kw}
        spec_kw = {k: kw.pop(k) for k in spec_fields}
        spec = get_spec(name, **spec_kw)
        kw.setdefault("id", name if isinstance(name, str) else spec.name.lower())
        return Character(spec, x=x, y=y, **kw)
