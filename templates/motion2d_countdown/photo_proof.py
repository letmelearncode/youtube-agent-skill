"""A look test for the photo plates, on three real public-domain photographs (images/CREDITS.md).

The pictures are real; the words are placeholders for a look test, not a script. Render stills:

    python -m motion2d.cli prepare --project templates/motion2d_countdown
    python -m motion2d.cli probe --scene photo_proof.py --project templates/motion2d_countdown \\
        --times 2,6,10,14,18,23 --size 1920x1080
"""
from motion2d.core.film import Film
from motion2d.lib.explainer import ChapterCard, KeyCaption, Medallion
from motion2d.lib.photo import Photo
from motion2d.lib.plate import Plate
from motion2d.lib.shapes import SourceTag


def build_film(doc):
    film = Film(doc, theme="blueprint")
    img = doc.dir / "images"

    # 1. a painting as the plate, with the chapter card over it
    w1 = film.world("plassey")
    w1.add(Plate(img / "plassey_1757.jpg", grade="archive", dim=0.38, vignette=0.55)
           .ken(0.0, 11.0, zoom=(1.0, 1.1), focus=((0.45, 0.5), (0.58, 0.45))))
    w1.add(ChapterCard(170, 360, "THE BATTLE OF PLASSEY · 1757", [("The Banker", "ink"), ("and the Nawab", "accent")],
                       at=1.0, size=150))
    w1.add(KeyCaption("a painting, not a photograph", 520, 900, key="painting", size=60).enter("rise", 2.6))
    w1.add(SourceTag("Painting: Francis Hayman, public domain (Wikimedia Commons)", 40, 1048, size=22))
    w1.shot(0.0, 960, 540, 1.0)

    # 2. a small street photograph framed over its own defocused self: it is only 1170 px wide
    w2 = film.world("byculla")
    w2.add(Plate(img / "byculla_1870.jpg", grade="archive", dim=0.45, vignette=0.6, blur=14.0,
                 zoom=1.25).ken(11.0, 17.0, zoom=(1.25, 1.3), focus=((0.4, 0.5), (0.55, 0.5))))
    w2.add(Photo(img / "byculla_1870.jpg", 1350, 520, 1000, 752, credit="Photo: Francis Frith, c. 1850-70, public domain")
           .enter("pop", 12.0))
    w2.add(ChapterCard(150, 330, "BOMBAY · 1850s", [("A City", "ink"), ("of Traders", "accent")], at=12.4, size=112))
    w2.shot(11.0, 960, 540, 1.0)

    # 3. a portrait in a medallion over the street, defocused
    w3 = film.world("nizam")
    w3.add(Plate(img / "byculla_1870.jpg", grade="noir", dim=0.5, vignette=0.7, blur=22.0, zoom=1.3))
    w3.add(Medallion(1450, 520, 250, photo=img / "nizam_1915.jpg", ring="accent", focus=(0.5, 0.3)).enter("pop", 18.0))
    w3.add(ChapterCard(170, 360, "THE 7TH NIZAM · 1915", [("A Ruler", "ink"), ("on Paper", "accent")], at=18.3, size=150))
    w3.add(SourceTag("Portrait: The Sun, 10 November 1915, public domain (Wikimedia Commons)", 40, 1048, size=22))
    w3.shot(17.0, 960, 540, 1.0)

    film.transition(11.0, "fade", w1, w2, dur=0.6)
    film.transition(17.0, "fade", w2, w3, dur=0.6)
    return film
