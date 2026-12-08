"""motion2d phase-3 cast sheet (68 seconds): eight varied characters, 15 poses, 9 expressions, acting.

    python -m motion2d.cli prepare   --project templates/motion2d_cast
    python -m motion2d.cli selfcheck --project templates/motion2d_cast
    python -m motion2d.cli probe     --project templates/motion2d_cast --times 3,18,38,50,60
    python -m motion2d.cli bench     --project templates/motion2d_cast --size 2560x1440
"""
from __future__ import annotations

from motion2d.chars.cast import EXPRESSIONS_DEFAULT, Cast
from motion2d.chars.poses import POSES
from motion2d.core.film import Film
from motion2d.core.node import Rect, Text
from motion2d.lib.icons import Icon
from motion2d.lib.shapes import Badge, Box, Ribbon, SourceTag

CAST_NAMES = ("jamshedji", "ananya", "harpreet", "meera", "kenji", "lin", "arthur", "zoya")
ALL_POSES = (
    "idle", "stand_proud", "point", "wave", "cheer", "shrug", "think", "facepalm",
    "sit", "type", "hold", "count_money", "slump", "run", "handshake",
)
ALL_EXPRESSIONS = tuple(EXPRESSIONS_DEFAULT)


def _lineup_world(film: Film, doc):
    w = film.world("lineup")
    w.add(Rect(960, 960, 3200, 420, "ground", role="backdrop", z=-10))
    w.add(Ribbon("CAST SHEET: 8 CHARACTERS", 960, 110, 720, h=84).enter("pop", doc.L(1)))
    xs = [190 + i * 220 for i in range(8)]
    for i, (name, x) in enumerate(zip(CAST_NAMES, xs)):
        c = Cast.person(name, x=x, y=750, scale=0.46, hero=(i == 0), id=f"cast-{name}")
        t0 = doc.L(1) + 0.12 * i
        c.enter("rise", t0, 0.45)
        w.add(c)
        c.act([(doc.L(2) + 0.2 * i, "pose", "wave"), (doc.L(2) + 2.0 + 0.2 * i, "pose", "stand_proud")])
        w.add(Text(c.spec.name, x, 795, 38, font="label", fill="ink").enter("fade", t0, cue=False))
    w.shot(0.0, 960, 520, 1.0).shot(doc.L(2), 960, 520, 1.04)
    return w


def _poses_world(film: Film, doc):
    w = film.world("poses")
    w.add(Rect(960, 960, 3200, 420, "ground", role="backdrop", z=-10))
    w.add(Ribbon("ALL 15 POSES ACROSS THE CAST", 960, 95, 760, h=76).enter("pop", doc.L(3)))

    t_start = doc.L(3) + 0.4
    step = 1.15
    xs = [190 + i * 220 for i in range(8)]
    for idx, (name, x) in enumerate(zip(CAST_NAMES, xs)):
        c = Cast.person(name, x=x, y=750, scale=0.46, hero=(idx == 1), id=f"pose-{name}")
        w.add(c)
        acts = []
        for j in range(len(ALL_POSES)):
            p_name = ALL_POSES[(idx + j) % len(ALL_POSES)]
            acts.append((t_start + j * step, "pose", p_name))
        c.act(acts)
        w.add(Text(c.spec.name, x, 795, 38, font="label", fill="ink"))

    # Show crisp current pose label badges at the top for each cycle
    for j, p_name in enumerate(ALL_POSES):
        t0 = t_start + j * step
        t1 = t_start + (j + 1) * step if j + 1 < len(ALL_POSES) else doc.E(4) + 1.0
        w.add(Badge(p_name.upper(), 1680, 95, size=38, fill="accent").during(t0, t1))

    w.shot(doc.L(3), 960, 510, 1.0).shot(doc.L(4), 960, 510, 1.02)
    return w


def _expressions_world(film: Film, doc):
    w = film.world("expressions")
    w.add(Rect(960, 960, 3200, 420, "ground", role="backdrop", z=-10))
    w.add(Ribbon("9 EXPRESSIONS & BLINKS", 960, 95, 680, h=76).enter("pop", doc.L(5)))

    t_start = doc.L(5) + 0.4
    step = 1.35
    xs = [190 + i * 220 for i in range(8)]
    for idx, (name, x) in enumerate(zip(CAST_NAMES, xs)):
        c = Cast.person(name, x=x, y=755, scale=0.49, hero=(idx == 2), id=f"expr-{name}")
        w.add(c)
        acts = [(t_start + j * step, "expression", ALL_EXPRESSIONS[(idx + j) % len(ALL_EXPRESSIONS)])
                for j in range(len(ALL_EXPRESSIONS))]
        c.act(acts)
        w.add(Text(c.spec.name, x, 800, 38, font="label", fill="ink"))

    w.shot(doc.L(5), 960, 480, 1.02).shot(doc.L(5) + 6.0, 960, 470, 1.06)
    return w


def _acting_world(film: Film, doc):
    w = film.world("acting")
    w.add(Rect(960, 960, 3200, 420, "ground", role="backdrop", z=-10))
    w.add(Ribbon("ACTING: WALK, IK POINT, HANDSHAKE & TALK", 960, 95, 920, h=76).enter("pop", doc.L(6)))

    target_box = w.add(Box(900, 340, 130, 130, fill="accent", radius=24, stroke="ink", id="target-box", hero=True))
    target_box.add(Text("GOAL", 0, 14, 38, font="label", fill="ink"))

    walker = w.add(Cast.person("harpreet", x=180, y=750, scale=0.46, id="act-harpreet", hero=True))
    walker.act([
        (doc.L(6) + 0.2, "walk_to", 560, 4.6),
        (doc.L(7) + 0.4, "point_at", "target-box"),
        (doc.L(7) + 2.0, "say", doc.E(7) - 0.5),
    ])

    holder = w.add(Cast.person("ananya", x=1190, y=750, scale=0.46, facing=-1, id="act-ananya"))
    holder.act([
        (doc.L(6) + 0.5, "hold", Icon("bag", 0, 0, size=100)),
        (doc.L(7) + 0.8, "look_at", "act-harpreet"),
        (doc.L(7) + 1.0, "say", doc.L(7) + 5.0),
    ])

    p1 = w.add(Cast.person("jamshedji", x=1535, y=750, scale=0.46, facing=1, id="act-jamshedji"))
    p2 = w.add(Cast.person("arthur", x=1665, y=750, scale=0.46, facing=-1, id="act-arthur"))
    t_hs = doc.L(7) + 0.2
    p1.act([(t_hs, "shake_hands", "act-arthur"), (t_hs + 1.2, "expression", "happy")])
    p2.act([(t_hs, "shake_hands", "act-jamshedji"), (t_hs + 1.2, "expression", "happy")])

    w.shot(doc.L(6), 960, 500, 1.0).shot(doc.L(7), 960, 500, 1.04)
    return w


def build_film(doc) -> Film:
    film = Film(doc, theme="ledger")
    w1 = _lineup_world(film, doc)
    w2 = _poses_world(film, doc)
    w3 = _expressions_world(film, doc)
    w4 = _acting_world(film, doc)

    film.transition(doc.E(2) + 0.25, "push", w1, w2, dur=0.55)
    film.transition(doc.E(4) + 0.25, "fade", w2, w3, dur=0.55)
    film.transition(doc.E(5) + 0.25, "iris", w3, w4, dur=0.60, ring="accent")
    film.hud.add(SourceTag("Cast sheet: motion2d phase 3 (demo characters)", 40, 1048, size=24))
    assert len(POSES) >= 15
    return film
