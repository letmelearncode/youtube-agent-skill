"""motion2d explainer template: 60 seconds, no characters, every library piece once.

A fictional company (Kettle & Co., a made-up tea chain) and demo numbers, so nothing here is a
claim: every chart says "demo data" and every figure's source is the id "DEMO". Six worlds joined
by push, iris and fade transitions; every beat lands on a spoken word through doc.W.

    python -m motion2d.cli prepare --project templates/motion2d_explainer     # fonts, build.json
    python -m motion2d.cli probe   --project templates/motion2d_explainer --times 3,14,26,39,48,58
"""
from motion2d.core.film import Film
from motion2d.core.node import Text
from motion2d.lib import fmt as F
from motion2d.lib.charts import BarChart, Donut, LineChart, ShareBar, Timeline, Versus, Waffle
from motion2d.lib.icons import Icon
from motion2d.lib.maps import Map
from motion2d.lib.numbers import Stat
from motion2d.lib.shapes import Arrow, Badge, Blob, Box, Ribbon, SourceTag

SRC = "DEMO"
CREDIT = "Source: demo data (fictional company)"


def title_world(film, doc):
    w = film.world("title")
    for i, (x, y, r, col) in enumerate(((260, 240, 220, "muted"), (1700, 860, 260, "muted"), (1650, 200, 120, "sky"),
                                        (300, 900, 140, "sky"))):
        w.add(Blob(x, y, r, fill=col, seed=i + 2, breathe=0.03, role="backdrop", z=-5))
    w.add(Ribbon("A DEMO STORY", 960, 300, 520, h=96).enter("pop", doc.L(1) + 0.2))
    w.add(Text("Kettle & Co.", 960, 560, 190, font="display", id="name", hero=True).enter("rise", doc.W(1, "Kettle")))
    w.add(Text("a made-up tea chain", 960, 660, 56, font="label", fill="secondary")
          .enter("fade", doc.W(1, "made-up")))
    w.add(Icon("store", 700, 860, 200, id="stall").enter("pop", doc.W(2, "stall")))
    w.add(Text("one railway station stall", 840, 850, 44, font="label", align="left").enter("fade", doc.W(2, "railway")))
    w.add(Badge("2012", 1000, 930, size=48, fill="accent").enter("stamp", doc.W(2, "twenty")))
    w.shot(0.0, 960, 560, 1.0).shot(doc.L(2), 960, 600, 1.08)
    return w


def flow_world(film, doc):
    w = film.world("flow")
    steps = [("leaf", "Farm", "farm"), ("factory", "Factory", "factory"), ("store", "Shop", "shop"),
             ("person", "You", "you")]
    xs = [300, 740, 1180, 1620]
    for i, ((icon, name, word), x) in enumerate(zip(steps, xs)):
        t = doc.W(3, word) - 0.1
        w.add(Box(x, 400, 300, 300, fill="paper", radius=40, depth=14, z=-1).enter("pop", t))
        w.add(Icon(icon, x, 380, 190, id=f"step-{name.lower()}").enter("pop", t + 0.08, cue=False))
        w.add(Text(name, x, 620, 48, font="label").enter("fade", t + 0.1, cue=False))
        if i:
            a = w.add(Arrow([(xs[i - 1] + 165, 400), (x - 165, 400)], fill="ink", width=10, head=30, bend=-0.25))
            a.draw_on(t - 0.35, 0.4)
            w.add(Badge("+ cost", (xs[i - 1] + x) / 2, 270, size=30, fill="bad_light")
                  .enter("pop", doc.W(4, "cost") + 0.15 * i))
    w.add(Stat(18, 960, 900, at=doc.W(4, "eighteen") + 0.25, dur=0.9, fmt=F.inr, fmt_kw={"unit": None}, size=130,
               label="kept by the shop on every cup", label_size=40, source=SRC, id="per-cup", hero=True))
    w.shot(0.0, 960, 440, 1.06).shot(doc.L(4), 960, 440, 1.06).shot(doc.L(4) + 0.9, 960, 560, 1.0)
    return w


def growth_world(film, doc):
    w = film.world("growth")
    w.add(Text("SALES, ₹ CRORE", 520, 150, 52, font="display"))
    w.add(BarChart(520, 560, 760, 560, [1200, 1700, 2300, 3100, 4200], ["FY20", "FY21", "FY22", "FY23", "FY24"],
                   t=doc.W(5, "grew"), stagger=0.32, fmt=F.inr, fmt_kw={"short": True}, value_size=34, highlight=4,
                   source=SRC, credit=CREDIT, id="sales", hero=True))
    w.add(Text("MARGIN, %", 1420, 150, 52, font="display").enter("fade", doc.L(6)))
    w.add(LineChart(1420, 560, 700, 520, [6, 7, 9, 11, 14], ["FY20", "FY21", "FY22", "FY23", "FY24"],
                    t=doc.W(6, "margins"), dur=1.8, fmt=F.pct, area=True, events=[(3, "price rise")], source=SRC,
                    id="margin"))
    w.shot(0.0, 560, 540, 1.3).shot(doc.W(5, "four thousand") - 0.3, 560, 540, 1.3).shot(doc.L(6), 960, 540, 1.0)
    return w


def share_world(film, doc):
    w = film.world("share")
    w.add(Text("WHERE THE MONEY COMES FROM", 960, 140, 56, font="display"))
    w.add(Donut(560, 520, 230, [("Own stores", 52), ("Online", 31), ("Export", 17)], t=doc.W(7, "stores"),
                center="₹4,200 cr", source=SRC, id="mix", hero=True))
    w.add(Text("THE OTHER 48%", 1500, 330, 44, font="label").enter("fade", doc.L(8)))
    w.add(Icon("phone", 1380, 450, 120).enter("pop", doc.W(8, "Online")))
    w.add(Icon("ship", 1640, 450, 140).enter("pop", doc.W(8, "exports")))
    w.add(ShareBar(1500, 620, 560, [("Online", 65), ("Export", 35)], t=doc.W(8, "Online") + 0.2, dur=1.2, h=70,
                   label_size=30, colors=("secondary", "accent"), source=SRC))
    w.add(SourceTag(CREDIT, 330, 900, size=24).enter("fade", doc.L(7) + 1.5, cue=False))
    w.shot(0.0, 960, 540, 1.0).shot(doc.L(8), 1100, 540, 1.08)
    return w


def map_world(film, doc):
    w = film.world("map", bg="bg")
    m = w.add(Map(960, 560, 1500, 900, bbox=(95, -9, 122, 17.5), id="sea-map", hero=True))
    m.highlight("THA", "accent", t=doc.W(10, "Bangkok"))
    m.highlight("MYS", "secondary", t=doc.W(10, "Kuala"))
    m.pin(100.5, 13.75, "Bangkok", t=doc.W(10, "Bangkok"))
    m.pin(101.7, 3.14, "Kuala Lumpur", t=doc.W(10, "Kuala") + 0.3)
    m.route([(100.5, 13.75), (101.7, 3.14)], t=doc.W(10, "then"), dur=1.0)
    w.add(Text("SOUTHEAST ASIA", 960, 80, 56, font="display").enter("fade", doc.L(9)))
    m.add(Badge("a year later", *m.point(104.2, 8.6), size=32, fill="paper").enter("pop", doc.W(10, "year")))
    w.shot(0.0, 960, 540, 0.92).shot(doc.L(9) + 0.5, 960, 540, 0.92).shot(doc.W(10, "Bangkok"), 820, 520, 1.12)
    return w


def finish_world(film, doc):
    w = film.world("finish")
    w.add(Waffle(520, 470, 37, t=doc.W(11, "seven"), dur=1.6, cell=44, gap=9, source=SRC, label="customers back weekly",
                 id="loyal", hero=True))
    w.add(Stat(37, 1060, 440, at=doc.W(11, "hundred") + 0.2, dur=1.0, size=170, label="in every 100 come back weekly",
               label_size=42, source=SRC, fill="primary"))
    w.add(Versus(2900, 470, dict(label="2012", value=1, sub="tea stall"), dict(label="2024", value=640, sub="stores",
                                                                                fill="accent"),
                 t=doc.W(12, "one") - 0.2, w=1300, h=440, number_size=130, source=SRC))
    w.add(Timeline(2900, 900, 1300, [(2012, "First stall"), (2016, "Own factory"), (2021, "100 stores"),
                                     (2024, "Southeast Asia")], t=doc.W(12, "became"), step=0.35, source=SRC))
    w.shot(0.0, 820, 540, 1.0).shot(doc.L(12) - 0.4, 820, 540, 1.0).shot(doc.L(12) + 0.4, 2900, 600, 1.0)
    return w


def build_film(doc):
    film = Film(doc, theme="ledger")
    title = title_world(film, doc)
    flow = flow_world(film, doc)
    growth = growth_world(film, doc)
    share = share_world(film, doc)
    smap = map_world(film, doc)
    fin = finish_world(film, doc)
    film.transition(doc.E(2) + 0.35, "push", title, flow, dur=0.6)
    film.transition(doc.E(4) + 0.3, "iris", flow, growth, dur=0.7, ring="accent")
    film.transition(doc.E(6) + 0.3, "push", growth, share, dur=0.6, dir="right")
    film.transition(doc.E(8) + 0.3, "fade", share, smap, dur=0.6)
    film.transition(doc.E(10) + 0.3, "iris", smap, fin, dur=0.7, ring="secondary", at=(0.3, 0.45))
    film.hud.add(SourceTag("Kettle & Co. is fictional: every number here is demo data", 40, 1048, size=24))
    return film
