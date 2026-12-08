"""Themes: one named palette per episode (spec §2 rule 1). Library items take colours as role names
("primary", "accent", "ink", ...) and resolve them through the film's theme, so changing the theme
recolours everything. A literal colour (tuple or '#rrggbb') is always allowed too.

Each theme has 6-9 colours plus ink and paper, and the darker tone used for the far side of a shape.
"""
from __future__ import annotations

ROLES = ("ink", "paper", "bg", "primary", "secondary", "accent", "good", "bad", "muted", "sky", "ground",
         "neutral")

THEMES = {
    # warm paper, navy and green: the spike's palette (business explainer default)
    "ledger": {
        "ink": (38, 41, 54), "paper": (250, 248, 242), "bg": (243, 233, 214), "primary": (52, 74, 112),
        "secondary": (196, 92, 70), "accent": (232, 160, 52), "good": (74, 150, 110), "bad": (196, 62, 52),
        "muted": (222, 208, 182), "sky": (176, 210, 222), "ground": (206, 190, 160), "neutral": (150, 146, 140),
    },
    # teal and saffron on cool off-white
    "monsoon": {
        "ink": (28, 38, 46), "paper": (252, 252, 248), "bg": (228, 238, 236), "primary": (22, 110, 118),
        "secondary": (240, 140, 40), "accent": (250, 196, 60), "good": (60, 160, 110), "bad": (214, 74, 64),
        "muted": (198, 216, 212), "sky": (190, 222, 230), "ground": (170, 196, 168), "neutral": (130, 146, 150),
    },
    # slate and red on light grey: hard news, regulation, collapse stories
    "steel": {
        "ink": (30, 32, 38), "paper": (248, 248, 246), "bg": (226, 228, 232), "primary": (60, 72, 92),
        "secondary": (120, 138, 160), "accent": (226, 70, 56), "good": (70, 140, 100), "bad": (200, 50, 46),
        "muted": (204, 208, 216), "sky": (200, 214, 226), "ground": (182, 184, 186), "neutral": (140, 144, 150),
    },
    # dark navy ground, paper-white line art, three signal colours with fixed meanings (spec §6.1):
    # lime = good (the fix, the answer), red = bad (danger, the problem), amber = accent (a measure)
    "blueprint": {
        "ink": (236, 242, 248), "paper": (236, 242, 248), "bg": (14, 26, 46), "primary": (120, 170, 226),
        "secondary": (64, 96, 140), "accent": (246, 180, 52), "good": (164, 222, 62), "bad": (236, 72, 64),
        "muted": (40, 62, 94), "sky": (20, 36, 62), "ground": (28, 46, 74), "neutral": (130, 150, 176),
    },
}
DARK_THEMES = {"blueprint"}      # ink is light on these: text reads light-on-dark

SKIN = [(244, 208, 177), (224, 172, 130), (198, 134, 92), (160, 102, 66), (118, 74, 46)]
HAIR = [(30, 26, 24), (70, 48, 36), (120, 86, 56), (200, 170, 120), (180, 180, 180)]


def shade(rgb, k: float = 0.18):
    """The style's one darker tone of a colour (k = 0.18 darker)."""
    r, g, b = rgb[:3]
    out = (round(r * (1 - k)), round(g * (1 - k)), round(b * (1 - k)))
    return out + tuple(rgb[3:])


def tint(rgb, k: float = 0.5):
    """Lighter: mix toward white by k."""
    r, g, b = rgb[:3]
    out = (round(r + (255 - r) * k), round(g + (255 - g) * k), round(b + (255 - b) * k))
    return out + tuple(rgb[3:])


class Theme:
    def __init__(self, name: str = "ledger", **overrides):
        if name not in THEMES:
            raise ValueError(f"unknown theme {name!r}; one of {', '.join(THEMES)}")
        self.name = name
        self.colors = dict(THEMES[name])
        for k, v in overrides.items():
            if k not in ROLES:
                raise ValueError(f"unknown colour role {k!r}; one of {', '.join(ROLES)}")
            self.colors[k] = tuple(v)
        self.skin, self.hair = SKIN, HAIR

    def __getitem__(self, role: str):
        if role.endswith("_dark"):
            return shade(self[role[:-5]])
        if role.endswith("_light"):
            return tint(self[role[:-6]])
        try:
            return self.colors[role]
        except KeyError:
            raise KeyError(f"theme {self.name!r} has no colour role {role!r}; roles: {', '.join(ROLES)} "
                           "(add _dark or _light for the shades)") from None
