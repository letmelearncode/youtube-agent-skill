"""motion2d kit Short template (spec §6.1): 61 s, 9:16 first, the blueprint theme and the Shorts text
kit, rebuilt from the explainer's material (Kettle & Co., a made-up tea chain, demo numbers).

Portrait is the design: the headline is the caption (the engine burns no bottom captions for it),
section and status tags sit in the top band, the bottom 30% stays free. The same scene builds in
landscape (`doc.portrait` False) without the HUD kit, so the film and the Short share one scene.
Worlds use reframe (the portrait camera aims at each key's heroes) and Row (side by side in
landscape, a column in portrait). Transitions: paper, whip, zoom_through and a morph.

    python -m motion2d.cli prepare --project templates/motion2d_kit --size 1080x1920
    python -m motion2d.cli probe   --project templates/motion2d_kit --size 1080x1920 --times 3,14,26,39,50,58
"""
from motion2d.core.film import Film
from motion2d.core.node import Text
from motion2d.fx.morph import Morph
from motion2d.lib import fmt as F
from motion2d.lib.charts import BarChart
from motion2d.lib.icons import Icon
from motion2d.lib.kit import Grid, Headline, Pill, SectionTag, StatusTag, Trace, Watermark
from motion2d.lib.layout import Row
from motion2d.lib.numbers import Stat

SRC = "DEMO"

PHRASES = [
    {"line": 1, "text": "Meet Kettle and Company", "key": "Kettle", "tone": "accent"},
    {"line": 1, "text": "…a made-up tea chain…", "key": "made-up", "tone": "neutral", "word": "made-up"},
    {"line": 2, "text": "one stall at a railway station", "key": "stall", "tone": "accent", "word": "one"},
    {"line": 3, "text": "from the farm, to the factory", "key": "farm", "tone": "good", "word": "from"},
    {"line": 3, "text": "…to the shop, and then to you", "key": "you", "tone": "good", "word": "shop"},
    {"line": 4, "text": "Each step adds cost", "key": "cost", "tone": "bad"},
    {"line": 4, "text": "the shop keeps eighteen rupees", "key": "eighteen", "tone": "accent", "word": "keeps",
     "source": SRC},
    {"line": 5, "text": "Sales grew", "key": "grew", "tone": "good"},
    {"line": 5, "text": "…four thousand two hundred", "key": "thousand", "tone": "accent", "word": "four",
     "source": SRC, "trend": "up"},
    {"line": 6, "text": "margins grew even faster", "key": "faster", "tone": "good", "word": "margins"},
    {"line": 7, "text": "its own stores bring in", "key": "stores", "tone": "accent", "word": "its"},
    {"line": 7, "text": "…just over half of the money", "key": "half", "tone": "accent", "word": "just",
     "source": SRC},
    {"line": 8, "text": "Online orders and exports", "key": "exports", "tone": "accent"},
    {"line": 9, "text": "across Southeast Asia", "key": "Asia", "tone": "good", "word": "across"},
    {"line": 10, "text": "Bangkok first", "key": "Bangkok", "tone": "accent"},
    {"line": 10, "text": "then Kuala Lumpur", "key": "Lumpur", "tone": "accent", "word": "then"},
    {"line": 11, "text": "Thirty seven in every hundred", "key": "Thirty", "tone": "accent", "source": SRC},
    {"line": 11, "text": "…now come back each week", "key": "back", "tone": "good", "word": "now"},
    {"line": 12, "text": "one tea stall", "key": "stall", "tone": "accent", "word": "one"},
    {"line": 12, "text": "…became a company", "key": "company", "tone": "good", "word": "became"},
]


def _world(film, name):
    w = film.world(name).reframe()
    w.add(Grid(960, 540))
    return w


def title_world(film, doc):
    w = _world(film, "title")
    w.add(Icon("store", 960, 520, 300, id="stall", hero=True).enter("pop", doc.W(2, "stall")))
    w.add(Text("Kettle & Co.", 960, 300, 150, font="display", fill="ink").enter("rise", doc.W(1, "Kettle")))
    w.add(Pill("DEMO STORY", 960, 760, tone="accent").enter("pop", doc.W(1, "made-up")))
    w.add(Pill("SINCE 2012", 960, 860, tone="good").enter("pop", doc.W(2, "twenty")))
    w.shot(0.0, 960, 560, 1.0).shot(doc.L(2), 960, 560, 1.06)
    return w


def flow_world(film, doc):
    w = _world(film, "flow")
    w.stack()
    row = w.add(Row(960, 540, cell=(240, 240), gap=30, layout=doc.layout))
    row.exit("fade", doc.W(4, "keeps") - 0.5, 0.3)          # the number takes the stage alone
    for icon, word in (("leaf", "farm"), ("factory", "factory"), ("store", "shop"), ("person", "you")):
        row.add(Icon(icon, 0, 0, 180, id=f"step-{word}").enter("pop", doc.W(3, word) - 0.1))
    if doc.portrait:
        # the column is 1050 units tall: at zoom 0.7 it fills the band between the headline and the
        # bottom safe zone (32% to 70% of the height)
        w.add(Trace([(960, 15), (960, 1065)], tone="good", width=8, glow=True, z=-1).enter("fade", doc.W(3, "travels"))
              .exit("fade", doc.W(4, "keeps") - 0.5, 0.3))
        w.shot(0.0, 960, 515, 0.7).shot(doc.W(4, "keeps"), 960, 560, 1.5)
    else:
        w.add(Trace([(330, 540), (1590, 540)], tone="good", width=8, glow=True, z=-1).enter("fade", doc.W(3, "travels"))
              .exit("fade", doc.W(4, "keeps") - 0.5, 0.3))
        w.shot(0.0, 960, 540, 1.0)
    w.add(Stat(18, 960, 540, at=doc.W(4, "eighteen"), dur=0.9, fmt=F.inr, fmt_kw={"unit": None}, size=150,
               fill="accent", source=SRC, id="per-cup", hero=True).during(doc.W(4, "keeps") - 0.2, doc.E(4) + 1))
    return w


def growth_world(film, doc):
    w = _world(film, "growth")
    w.add(BarChart(960, 560, 900, 620, [1200, 1700, 2300, 3100, 4200], ["FY20", "FY21", "FY22", "FY23", "FY24"],
                   t=doc.W(5, "grew"), stagger=0.32, fmt=F.inr, fmt_kw={"short": True}, value_size=34, highlight=4,
                   horizontal=doc.portrait, fill="primary", hl_fill="good", source=SRC, id="sales", hero=True))
    w.add(Morph(("circle", 56), ("rect", 110, 190, 14), t0=doc.W(6, "margins"), dur=0.9, x=960, y=880,
                fill="accent", fill_to="good", id="margin-morph"))
    w.shot(0.0, 960, 560, 1.0).shot(doc.L(6), 960, 700, 0.9)
    return w


def reach_world(film, doc):
    w = _world(film, "reach")
    w.add(Pill("OWN STORES 52%", 960, 380, tone="accent", size=48, source=SRC, id="own")
          .enter("pop", doc.W(7, "stores")))
    w.add(Pill("ONLINE 31%", 960, 510, tone="neutral", size=48, source=SRC).enter("pop", doc.W(8, "Online")))
    w.add(Pill("EXPORT 17%", 960, 640, tone="neutral", size=48, source=SRC).enter("pop", doc.W(8, "exports")))
    w.add(Icon("ship", 960, 820, 220, id="ship", hero=True).enter("pop", doc.W(9, "opening")))
    w.add(Trace([(700, 900), (960, 760), (1220, 900)], tone="good", width=7, glow=True)
          .enter("fade", doc.W(10, "Bangkok")))
    w.shot(0.0, 960, 520, 1.0).shot(doc.L(9), 960, 700, 1.1)
    return w


def finish_world(film, doc):
    w = _world(film, "finish")
    w.add(Stat(37, 960, 480, at=doc.W(11, "seven"), dur=1.0, size=220, fill="good", source=SRC,
               label="in every 100 come back weekly", label_size=44, id="loyal", hero=True))
    w.add(Icon("person", 960, 740, 180).enter("pop", doc.W(12, "how")))
    w.shot(0.0, 960, 560, 1.0).shot(doc.L(12), 960, 640, 1.08)
    return w


def build_film(doc):
    film = Film(doc, theme="blueprint")
    worlds = [title_world(film, doc), flow_world(film, doc), growth_world(film, doc), reach_world(film, doc),
              finish_world(film, doc)]
    film.transition(doc.E(2) + 0.35, "paper", worlds[0], worlds[1], dur=0.7, dir="right")
    film.transition(doc.E(4) + 0.3, "whip", worlds[1], worlds[2], dur=0.5)
    film.transition(doc.E(8) + 0.3, "zoom_through", worlds[2], worlds[3], dur=0.7, at=(0.5, 0.4))
    film.transition(doc.E(10) + 0.3, "paper", worlds[3], worlds[4], dur=0.7, dir="left")
    if doc.portrait:
        tags = [("THE STALL", 0.0, doc.E(2) + 0.35), ("THE CUP", doc.E(2) + 0.35, doc.E(4) + 0.3),
                ("THE GROWTH", doc.E(4) + 0.3, doc.E(8) + 0.3), ("THE REACH", doc.E(8) + 0.3, doc.E(10) + 0.3),
                ("THE HABIT", doc.E(10) + 0.3, film.duration)]
        for text, t0, t1 in tags:
            film.hud.add(SectionTag(text).during(t0, t1))
        film.hud.add(StatusTag("STAGE", [(doc.L(1), "ONE STALL", "neutral"), (doc.W(5, "grew"), "GROWING", "good"),
                                         (doc.W(9, "opening"), "ABROAD", "accent")]))
        film.hud.add(Headline(doc, PHRASES))
        film.hud.add(Watermark("@kettle.demo"))
    else:
        film.hud.add(Text("Kettle & Co. is fictional: every number here is demo data", 960, 1048, 24,
                          font="mono", fill="neutral", role="tag"))
    return film
