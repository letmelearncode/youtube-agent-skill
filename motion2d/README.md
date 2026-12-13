# motion2d: writing a scene

Read this before writing `film/scene.py` for an episode whose style is `motion2d` (the pack's
`reference_doc`). The full design is `docs/specs/2026-12-08-motion2d-engine-spec.md`. The style is
**experimental**: an episode may use it, and Gate 3 refuses to ship it until the owner promotes the
pack after its reference episode.

## The rules the engine holds you to

- Every frame is a pure function of `t`. No `random`, no clock, no state carried between frames
  (`selfcheck` renders frames out of order and compares).
- Flat shapes, theme colours by role (`"primary"`, `"accent"`, `"good"`, `"bad"`, `"ink"`,
  `"paper"`...), never literal RGB in a scene, never gradients.
- Every number on screen has a source id (`source="S3"`, the id in `sources.md`); `prepare`
  fails an unsourced number. Demo data says so on screen.
- Every beat lands on a spoken word: time things with `doc.W(line, "word")`, not with seconds.
- Fonts come from the pack (`prepare` copies them into `film/fonts/`); `prepare` fails a string a
  font cannot draw, runtime strings (counters, formatted rupees) included.

## Shape of a scene

```python
from motion2d.core.film import Film
from motion2d.core.node import Text
from motion2d.lib import fmt as F
from motion2d.lib.numbers import Stat
from motion2d.chars.cast import Cast

def build_film(doc):
    film = Film(doc, theme="ledger")                 # ledger, monsoon or steel
    w = film.world("intro")                          # one designed place; the camera moves inside it
    w.add(Text("Jio", 960, 400, 180, font="display", hero=True).enter("rise", doc.W(1, "Jio")))
    w.add(Stat(400, 960, 700, at=doc.W(2, "million"), fmt=F.inr, source="S1", label="users"))
    founder = w.add(Cast.person("vikram", x=500, y=900, scale=0.5, id="founder"))
    founder.act([(doc.W(2, "built"), "pose", "point"), (doc.W(3, "proud"), "expression", "happy")])
    w.shot(0.0, 960, 540, 1.0).shot(doc.L(3), 960, 560, 1.1)   # camera keys: t, x, y, zoom
    nxt = film.world("growth")
    film.transition(doc.E(3) + 0.3, "push", w, nxt)  # cut, fade, push, iris
    return film
```

- **Timing** (`doc`, from `audio/timing.json`): `doc.L(i)` line i starts, `doc.E(i)` it ends,
  `doc.W(i, "word")` the word is spoken. `doc.layout` is `"landscape"` or `"portrait"` (taller
  than wide), so one scene serves the film and the Shorts.
- **Entrances and exits:** `.enter(kind, t)` / `.exit(kind, t)` with `pop`, `fade`, `rise`,
  `slide`, `grow_x`, `grow_y`, `stamp`; `.during(t0, t1)` to show an item for a span. Each
  declares its sound cue (`pop`, `slide`, `stamp`), which `cues` writes to `sfx_cues.json`;
  pass `cue=False` to keep one quiet.
- **Library** (`motion2d.lib`): `shapes` (Box, Badge, Ribbon, Arrow, Blob, SourceTag), `numbers`
  (Stat, a counting number), `charts` (BarChart, LineChart, Donut, ShareBar, Waffle, Versus, Timeline, Table),
  `icons` (Icon by name), `maps` (Map from the pack's country data), `photo` (Photo: a framed Commons photo from `images/`),
  `fmt` (inr in crore or lakh, usd, pct, times, compact). `templates/motion2d_explainer/` uses every piece once.
- **Characters** (`motion2d.chars`): `Cast.person(name_or_spec, x, y, scale, facing, id)`. The
  presets are generic (vikram, ananya, rajesh, meera, kenji, lin, claire, arthur, harpreet, zoya);
  an episode names its own people with `Cast.person("ratan", build=..., clothes=...)` or a
  `CharacterSpec`. `head_scale` defaults to 1.25. `.act([...])` takes word-timed actions:
  `walk_to`, `run_to`, `pose`, `point_at`, `look_at`, `hold`, `expression`, `say`,
  `shake_hands`. Poses: idle, stand_proud, point, wave, cheer, shrug, think, facepalm, sit, type,
  hold, count_money, slump, run, handshake. `templates/motion2d_cast/` shows all of them.

## Commands (the pipeline runs these through the style engine)

```
python motion2d/cli.py prepare --project film      # fonts, build, lints, glyphs, sources -> build.json
python motion2d/cli.py probe   --project film --times 2,10.5 [--size 1080x1920]
python motion2d/cli.py strip   --project film --t0 4 --t1 6 --n 12
python motion2d/cli.py lint|selfcheck|texts --check|figures --check --project film
```

Run them in the motion2d interpreter (config `motion2d_python`, by default the cinematic venv).
Then, through the pipeline, for any style:

```
python -m pipeline.filmcheck frames --episode <slug>   # nothing clipped at 9:16 in the Shorts spans
python -m pipeline.filmcheck idle   --episode <slug>   # no still stretch over 4 s while the voice runs
python -m pipeline.filmcheck safe   --episode <slug>   # heroes and numbers out of the Shorts UI zones
python -m pipeline.filmcheck safe   --episode <slug> --size 1920x1080   # and out of the caption band
```

## Not built yet (motion2d phase 4b)

Portrait layout helpers (`stack`/`reframe`), the `blueprint` theme and the Shorts text kit
(spec §6.1), morph transitions, and Commons photo fetching in `prepare` (photos go in `images/`
by hand). Until then a portrait branch is written by hand with `if doc.portrait:`.
