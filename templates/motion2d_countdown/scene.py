"""motion2d countdown template: 60 seconds in the money-and-history explainer look.

A made-up merchant prince and demo numbers, so nothing here is a claim: every figure's source is the id
"DEMO" and the film says so. Five worlds, one per beat of the format: the scale gag (you against a
stack of notes), the market (a heat-map and two stat cards), a chapter card with a medallion, a ranked
list that ends on a question mark, and the balance scale that tips toward you.

    python -m motion2d.cli prepare --project templates/motion2d_countdown     # fonts, build.json
    python -m motion2d.cli probe   --project templates/motion2d_countdown --times 4,13,20,36,52
"""
from motion2d.chars.cast import Cast
from motion2d.core.film import Film
from motion2d.core.node import Text
from motion2d.lib import fmt as F
from motion2d.lib.explainer import (BalanceScale, ChapterCard, DeltaCard, HeatTiles, KeyCaption, Medallion,
                                    MoneyStack, RankList)
from motion2d.lib.numbers import Stat
from motion2d.lib.shapes import Ribbon, SourceTag

SRC = "DEMO"
PER_UNIT = 0.11          # one scale for both stacks: the taller one is drawn, not squeezed


def gag_world(film, doc):
    w = film.world("gag")
    w.add(Ribbon("A DEMO STORY", 960, 120, 480, h=84).enter("pop", doc.L(1) + 0.2))
    you = Cast.person("vikram", x=520, y=900, scale=0.55, hero=True, id="you")
    you.enter("rise", doc.L(1) + 0.3, 0.5)
    w.add(you)
    w.add(Text("you", 520, 250, 56, font="label", fill="neutral").enter("fade", doc.L(1) + 0.4, cue=False))
    w.add(MoneyStack(900, 900, 365, per_unit=PER_UNIT, at=doc.W(1, "hundred") + 0.2, dur=1.4, id="you-stack"))
    w.add(Stat(365, 900, 700, at=doc.W(1, "hundred") + 0.3, dur=1.2, fmt=F.inr, fmt_kw={"short": True}, size=96,
               label="100 years at ₹1 lakh a day", label_size=34, source=SRC, fill="good"))
    w.add(MoneyStack(1500, 900, 3650, per_unit=PER_UNIT, at=doc.W(2, "taller") + 0.2, dur=1.6, w=320,
                     id="prince-stack", hero=True))
    w.add(Stat(3650, 1500, 330, at=doc.W(2, "taller") + 0.3, dur=1.4, fmt=F.inr, fmt_kw={"short": True}, size=110,
               label="the merchant prince", label_size=36, source=SRC, fill="accent"))
    w.shot(0.0, 960, 560, 1.0).shot(doc.W(2, "taller"), 1180, 480, 1.1)
    return w


def market_world(film, doc):
    w = film.world("market")
    w.add(HeatTiles(960, 540, 1960, 1100, seed=3, mood=0.4))
    w.add(DeltaCard(620, 500, "HARBOUR CO.", "₹7.4 lakh cr", direction="down", source=SRC, w=620, size=72)
          .enter("pop", doc.W(3, "top")))
    w.add(DeltaCard(1300, 420, "SUNRISE CO.", "₹7.6 lakh cr", direction="up", source=SRC, w=620, size=72)
          .enter("pop", doc.W(3, "one up")))
    w.add(KeyCaption("the top two keep swapping places", 960, 880, key="swapping", size=70)
          .enter("rise", doc.W(3, "swapping")))
    w.shot(0.0, 960, 540, 1.0)
    return w


def chapter_world(film, doc):
    w = film.world("chapter")
    w.add(ChapterCard(240, 330, "MERCHANT RAO · 1750s", [("The Banker", "ink"), ("of the World", "accent")],
                      at=doc.L(4), size=170))
    w.add(Medallion(1560, 520, 230, initial="R", ring="accent", fill="primary", z=1)
          .enter("pop", doc.W(5, "banker")))
    w.add(KeyCaption("one banker lends to kings", 960, 900, key="kings", size=66).enter("rise", doc.W(4, "kings")))
    w.shot(0.0, 960, 540, 1.0).shot(doc.L(5), 1000, 540, 1.06)
    return w


def ranks_world(film, doc):
    w = film.world("ranks")
    w.add(RankList(960, 130, "THE RICHEST-EVER LIST", [("Merchant Rao", "banker · 1750s"),
                                                      ("Emperor Zahir", "ruler · 1500s"),
                                                      ("Prince Nizar", "ruler · 1930s"),
                                                      ("House of Tala", "industry · 1900s")],
                   at=doc.L(6) + 0.6, subtitle="DEMO · NOT A REAL RANKING", mystery="the legends: beyond math",
                   step=0.55))
    w.shot(0.0, 960, 560, 1.0)
    return w


def scale_world(film, doc):
    w = film.world("scale")
    bal = w.add(BalanceScale(960, 260, w=1100, tilt=-12, at=doc.W(9, "toward") - 0.2, dur=1.6, id="scale"))
    bal.left_pan.add(Cast.person("ananya", x=0, y=-8, scale=0.2, id="you-on-the-scale"))
    bal.right_pan.add(MoneyStack(0, -6, 3650, per_unit=0.03, w=140, id="treasure"))
    w.add(Text("you", 960 - 550, 915, 56, font="label", fill="neutral").enter("fade", doc.W(8, "you"), cue=False))
    w.add(Text("a whole treasure", 960 + 550, 915, 56, font="label", fill="neutral")
          .enter("fade", doc.W(8, "treasure"), cue=False))
    w.add(KeyCaption("richer than any king: you", 1180, 1000, key="you", size=64).enter("rise", doc.W(10, "richer")))
    w.shot(0.0, 960, 540, 1.0)
    return w


def build_film(doc):
    film = Film(doc, theme="blueprint")
    gag = gag_world(film, doc)
    market = market_world(film, doc)
    chapter = chapter_world(film, doc)
    ranks = ranks_world(film, doc)
    scale = scale_world(film, doc)
    film.transition(doc.E(2) + 0.3, "push", gag, market, dur=0.6)
    film.transition(doc.E(3) + 0.3, "fade", market, chapter, dur=0.6)
    film.transition(doc.E(5) + 0.3, "push", chapter, ranks, dur=0.6, dir="right")
    film.transition(doc.E(7) + 0.3, "iris", ranks, scale, dur=0.7, ring="accent")
    film.hud.add(SourceTag("A made-up merchant prince: every number here is demo data", 40, 1048, size=24))
    return film
