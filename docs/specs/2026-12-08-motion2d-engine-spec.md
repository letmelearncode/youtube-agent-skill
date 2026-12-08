# Spec: motion2d, a 2D motion-graphics render engine (the second style)

Status: DRAFT for owner review · 2026-12-08 · implements the style-pack interface of
`2026-12-08-profiles-spec.md` §4.3 · spike code in `docs/specs/motion2d-spike/`

**No engine code is written until the owner approves this spec.**

## 1. Objective

### What and why

The pipeline has one visual style, `documentary`: the cinematic-film plugin's camera gliding over a
board of photos and documents. A /yt-viral comparison of 627 videos found that 2D motion graphics had
the most consistent outliers (23% of videos at 2x or more of their channel's median), and
Business Casual's founder and empire stories reached up to 7.4x. This spec adds a second style,
`motion2d`: flat illustrated characters, objects, icons and animated charts, drawn entirely in code.

Reference videos (the look to aim for, not to copy):

| Video | What to take from it |
| --- | --- |
| Business Casual, "J.P. Morgan Documentary: How One Man Financed America" | a period figure drawn flat, labelled cues of era (top hat, office, ticker), slow camera pans across one wide illustrated world |
| Business Casual, "How Andrew Carnegie Became The Richest Man In The World" | the founder arc in poses: poor boy, clerk, owner; factories and money as recurring icons; numbers as large type |
| Business Casual, "The Rise of Nike" | product and brand objects as flat icons; charts that grow on the word; maps with routes |
| The Infographics Show, "Adobe Is (Finally) Paying for Its Subscription Traps" | dense explainer pacing: a new visual every 2–4 s, icons, UI recreations, comparison layouts |

Our version keeps the India and Asia angle: rupee and crore formatting, Indian and Asian
characters and places, Devanagari available for later Hindi episodes.

### Done means

1. This spec, with the spike results and the library choice, is approved by the owner.
2. The engine is built in the phases of §11, each with tests.
3. One reference episode (category `business`, language `en-IN`, style `motion2d`) passes all three
   gates in the owner's own words. Until the owner promotes it, the `motion2d` pack stays
   `experimental`, and Gate 3 refuses it (profiles spec §1, criterion 2).

### Not in scope (v1)

- AI images, of any kind. Everything is drawn in code, or is a Wikimedia Commons file (with the
  existing licence check), or is a recreation drawn in code and labelled as one.
- Third-party animation packs (LottieFiles, Envato, Freepik and so on). Their licences vary, and the
  look would drift away from one house style.
- Lip sync to the narrator. The channel is faceless: characters act out the story, they do not
  speak the voice-over. A character "talks" (a mouth flap) only during a quoted line.
- Hand-drawn or frame-by-frame animation, and 3D.
- Any change to the cinematic-film plugin. It stays read-only. Its scripts are *run* where useful
  (§5), never edited or imported for their internals.

## 2. The look, as rules the engine enforces

These go in the pack's `reference/STYLE.md` and are checked in the look-at-it loop (§9).

1. **Flat colour, one palette per episode.** 6–9 colours from a named theme (`ledger`, `monsoon`,
   `steel`, ...), plus ink and paper. Shapes have no outline, or one consistent 0.6% ink stroke per
   episode. Shading is a single darker tone of the same hue, never a gradient on a character.
2. **One soft ground shadow** under every standing thing. No drop shadows on text.
3. **A scene is a world, not a slide.** Each section (take) is one wide illustrated world (a
   street, a factory floor, a map, a boardroom). The camera moves across it. A hard cut to a new
   world happens at a section break, through a transition (§4.5).
4. **One hero per line**, as in the documentary style. Everything that is not the hero is either
   still or quiet (ambient loops: smoke, clouds, blinking).
5. **Something moves every 2–4 s.** A frame that is fully still for more than 4 s while the voice
   runs is a pacing fault, and the `idle` check (§7) reports it.
6. **Type is big and short.** Labels are at least 3.5% of frame height (38 px at 1080p), numbers 7%
   or more. One typeface family per episode (§4.7).
7. **Real people are drawn as characters, never as likenesses.** A founder gets the era's clothes and
   one or two cues (a moustache, glasses) and is named on screen at first appearance. No
   caricature of features, skin or ethnicity. Real logos are not drawn; a company is shown by its
   name in our type and a generic icon of what it makes.
8. **Recreations say so.** A drawn document, screenshot, UI or headline carries a small
   `RECREATION` tag, and quotes only words that were really written (the plugin's rule 7 holds).
9. **Captions own the bottom 26%.** Nothing important is laid out there in 16:9 (the shared
   `burn_captions.py` composites into that band).

## 3. Library choice

### 3.1 What the engine needs from a library

From the interface (§5) and the checks (§7), in order of weight:

- **Random access:** any frame at any time, alone, in any order. `probe`, `strip`, chunked parallel
  render and `filmcheck frames` all depend on it.
- **Geometry out:** the rectangle of every item at time t (`items_at`).
- **Fonts under our control:** a missing glyph must be detectable, not silently substituted.
- **Runs headless and unattended** on the M2 Pro overnight, inside the 16 GB budget.
- **Draw quality:** antialiased paths, rounded shapes, clipping, text, SVG import for Commons
  icons and flags, blur for soft shadows.
- **Cost:** free for this channel, now and if it grows.
- **Fit with the repo:** Python where possible, so the checks, evals and tests stay in one language.

### 3.2 Candidates

| Candidate | Random access | Geometry out | Fonts / glyph check | Headless | Install on this Mac | Licence | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **skia-python (our own engine)** | yes: a frame is a pure function of t | yes: we own every item | yes: explicit typefaces, `unicharToGlyph` | yes, CPU raster | already in the cinematic venv (skia 144.1) | BSD | **spiked: recommended** |
| **Remotion** (React + SVG, headless Chrome) | yes: a frame is a pure function of the frame number | possible: `getBBox()` in the page, through a separate JS pass | weak: Chrome falls back to another font for a missing glyph, silently | yes, downloads chrome-headless-shell | `npm install`, 239 MB, plus the headless shell | free for an individual or a company of up to 3 people; a paid company licence beyond that | **spiked: strong second** |
| Manim Community | **no**: scenes are imperative `self.play()` calls; frame t means replaying from the start | yes (mobject bounding boxes) | Pango, falls back silently | yes | **failed twice here**: Python 3.14 has no `av` wheel; Python 3.13 needs pycairo built from source (needs `pkg-config` and cairo headers through brew) | MIT | not spiked: no random access, weak for characters |
| pycairo directly | yes | yes | yes | yes | same pycairo build problem as Manim | LGPL/MPL | not spiked: skia does all of this and more (SVG, blur, picture caching) |
| Lottie (JSON) through a headless renderer | yes (seek a frame) | partial | fonts embedded or glyph-shaped | yes | `skia.skottie` is **not** in skia-python 144.1 (checked); rlottie or python-lottie (AGPL) would be added | format MIT; python-lottie AGPL | not spiked: Lottie is made to be exported from After Effects. Writing it by hand in code is a verbose detour, and a third-party Lottie library breaks the "drawn in code" rule |
| Rive | yes | no | — | runtime only | — | free runtime; scenes are authored in the Rive editor | rejected: not authored in code |
| Blender (Grease Pencil, `bpy`, Eevee) | yes (`frame_set`) | yes (project the bounding boxes) | Blender's own text objects, which can be checked | yes (`blender -b -P`) | not installed, about 1 GB | GPL, free at any scale | not spiked: heavy per worker, Eevee shares one GPU, `bpy` is verbose for flat design; worth it only for 3D or hand-drawn strokes (see §13 Q6) |

### 3.3 The spikes

The same 10-second test scene was built in both: a founder character walks in, waves and points at a
factory (a rig with shoulder, elbow, head, blink and mouth joints, and pose blending); smoke and
clouds loop; five rupee coins pop in; a title types on in screen space; a circle-wipe transition;
a five-bar revenue chart grows bar by bar with counting `₹` labels; a big `₹4,200 cr` card counts up;
an arrow draws on; the camera holds, pushes in and pans. Code: `motion2d-spike/skia_scene.py`
(about 430 lines) and `motion2d-spike/Scene.tsx` (about 200 lines).

**Speed** (M2 Pro, 12 cores, 16 GB; 300 frames at 30 fps; x264 `medium`, CRF 16):

| | skia-python | Remotion 4.0.549 |
| --- | --- | --- |
| Drawing only, 1920x1080, one process | **2.9 ms/frame** (340 fps) | not separable (Chrome screenshot pipeline) |
| Drawing only, 2560x1440 / 1080x1920 | 5.0 / 2.8 ms/frame | — |
| 10 s film, 1920x1080, 1 worker, encoded | **5.0 s** | 16 s |
| 10 s film, 1920x1080, 4 workers | **2.1 s** | 7 s |
| 10 s film, 1920x1080, 8 workers | — | 5 s |
| 10 s film, 1080x1920, 4 workers | **1.9 s** | 6 s |
| One probe still, cold | 0.07 s (0.03 s warm) | 20.8 s the first time, about 2.4 s each after |
| Peak memory, 4 workers at 2560x1440 | about 2.9 GB (all processes) | about 2.9 GB (all processes) |

Remotion's times include 3–4 s of bundling per call. That is a fixed cost, but it lands on every
`probe` and `strip` call, which is the look-at-it loop's inner loop.

**Quality.** The two outputs are, by eye, the same picture (`motion2d-spike/skia_vs_remotion.jpg`:
skia left, Remotion right, at 3.0 s, 5.1 s and 9.5 s). Measured on decoded frames: PSNR 49.1 dB at
9.5 s and 42.8 dB at 5.1 s, with 0.03% and 0.14% of pixels differing by more than 16 levels. The
28.7 dB at 3.0 s is the drifting clouds sitting a few pixels apart (a timing difference in the loop,
not a rendering one). Edge antialiasing, rounded rectangles and text (Helvetica Neue Bold, with the
rupee sign) are indistinguishable at 100% zoom. Neither library limits the look. The look depends on
the library of shapes, characters and motion we build, which is the same work in either.

**What the probes caught** (the look-at-it loop working as intended): the first wave pose swung the
arm across the face (a sign error on the shoulder angle), and the title was in world space, so it
slid with the camera push. Both were fixed in minutes from the stills. The portrait render of the
same scene (`motion2d-spike/portrait_unadapted.jpg`) clips the chart and the number card in both
libraries. Nothing re-lays it out for 9:16 by itself, so §6 is required work, whichever library.

### 3.4 Recommendation: skia-python, our own engine

1. **3–4x faster** at every size measured, and probes in milliseconds instead of seconds.
2. **One language.** `items_at`, the glyph check, the evals and the tests stay in Python, next to
   `pipeline.filmcheck`. Remotion would need a second geometry pass in JavaScript and a font check
   that Chrome undermines (it silently substitutes a font for a missing glyph, which is exactly
   how the W50 rupee box would come back).
3. **Nothing new to install.** skia-python 144.1, numpy and Pillow are already in the cinematic
   venv. Remotion adds a 239 MB `node_modules`, a headless Chrome download and a Node toolchain to
   `doctor`.
4. **No licence ceiling.** BSD, against Remotion's company-licence threshold.
5. **Proven here.** The cinematic plugin is skia too. Its performance lessons (bounds culling,
   cached vector art, worker memory) carry over. Its code is read for ideas, never imported.

What we give up: React's component model and Remotion's ecosystem (`@remotion/shapes`,
`@remotion/paths`, Lottie embedding). §4 gets the component model with plain Python classes.
`skia.Path` interpolation gives morphs. And `skia.SVGDOM` (present in 144.1) imports Commons SVG
icons and flags, which covers most of what the ecosystem would add.

## 4. Authoring scenes in code

### 4.1 Where it lives

```
motion2d/                    the engine package (repo top level; runs in the motion2d interpreter)
  core/      time.py  ease.py  node.py  film.py  camera.py  render.py  text.py  cues.py
  lib/       theme.py  shapes.py  icons/  props/  places/  charts.py  numbers.py  maps.py
  chars/     rig.py  parts.py  poses.py  cast.py  motion.py
  fx/        transitions.py  morph.py  particles.py
  cli.py     scaffold | prepare | probe | strip | render | cues | items | texts
packs/styles/motion2d/
  pack.toml  engine.py (the adapter of §5)  layouts/  reference/  STYLE.md
templates/motion2d/           scene.py starter, both layouts, one of each item kind
tests/motion2d/
```

Interpreter: `motion2d_python` in `config.toml`, defaulting to `cinematic_python` (it already has
skia-python 144.1, numpy and Pillow). `doctor` checks that it imports `skia` and that
`skia.SVGDOM` exists.

### 4.2 The time and node model

Everything is a **pure function of t**. There is no state carried from frame to frame, and
randomness is seeded from the item id and the frame number. That is what makes probes, strips,
chunked rendering and `items_at` possible, and it is enforced by a test that renders frames in
shuffled order and compares them byte for byte with frames rendered in order.

- **Timing comes from narration**, exactly as in the documentary style: `doc.L(n)` is line n's
  start, `doc.W(n, "word")` is the time that word is spoken, both read from `film/audio/timing.json`.
  A new voice re-times the film without touching `scene.py`.
- **Node:** `id`, transform (`x, y, scale, rot, anchor`), `opacity`, `z`, `t_in`, `t_out`,
  `children`, `bounds()` (local rectangle) and `draw(c, t)`. Every property can be a constant or a
  `Track`: `Track([(t, value, ease), ...])` interpolates numbers, tuples, colours and paths.
- **Entrances and exits** are named and timed by a word: `n.enter("pop", doc.W(4, "crore"))`,
  `n.exit("fade", doc.L(6))`. The library has `pop`, `fade`, `rise`, `slide(dir)`, `wipe(dir)`,
  `draw_on` (paths), `type_on` (text), `count` (numbers), `scale_x` (bars) and `stamp`.
- **Layers:** `world` (moved by the camera), `hud` (screen space: titles, lower thirds, source
  tags), and the reserved caption band.
- **Scenes and worlds:** `film.world("factory", origin=(x, y))` groups the items of one section.
  Worlds sit on one big plane, far enough apart that a camera move can travel between them (a
  "whip" through empty space), or are joined by a transition (§4.5).

A scene file reads like the documentary one:

```python
def build_film(doc):
    film = Film(doc, theme="ledger")
    w = film.world("mill", origin=(0, 0))
    w.add(places.Street(era="1890s", width=7000))
    founder = w.add(cast.person("jamsetji", era="1890s", x=-800, y=0))
    founder.act([(doc.L(2), "walk_to", 400), (doc.W(3, "mill"), "point_at", "mill"),
                 (doc.W(4, "profit"), "cheer")])
    mill = w.add(props.Factory(id="mill", x=1600, y=0, chimneys=2, smoke=True))
    w.add(numbers.Stat("₹1.5 crore", x=1600, y=-900, source="S3")).enter("pop", doc.W(4, "crore"))
    film.shot(doc.L(2), x=0, y=-300, zoom=1.0)
    film.shot(doc.W(3, "mill"), x=1100, y=-350, zoom=1.15)
    film.transition(doc.L(5), "iris", at="mill")
    ...
    return film
```

### 4.3 The asset library (drawn in code)

All shapes are `skia.Path`s built in code, sized in world units (a person is 1000 units tall), and
coloured only through theme roles (`ink`, `paper`, `primary`, `accent`, `good`, `bad`, `skin[n]`,
`hair[n]`, ...), so a theme change recolours everything.

| Group | v1 contents (each with `bounds()`, theme roles and at least one ambient loop where natural) |
| --- | --- |
| `shapes` | rounded rect, pill, blob, arc, ring, arrow (straight, curved, draw-on), speech bubble, badge, ribbon, burst, ground shadow, dashed line |
| `icons` (about 60) | rupee coin, note stack, money bag, bank, factory, office tower, shop and kirana, warehouse, truck, ship, train, plane, phone, laptop, app window, cart, box, chart-up, chart-down, handshake, contract, gavel, scales, calendar, clock, lightbulb, gear, globe, pin, flag (via Commons SVG), crown, rocket, warning, check, cross |
| `props` | desk, chair, door, window, crowd (instanced people), queue, stage, podium, newspaper (a recreation, tagged), billboard, cash counter |
| `places` | street (era: 1890s, 1950s, modern), skyline (Mumbai, Shanghai, Singapore, generic), factory floor, office, boardroom, market, port, village, stock exchange floor |
| `charts` | §4.6 |
| `maps` | country and region outlines from Natural Earth (public domain), drawn flat; pins, routes with a travelling dot, region fills, labels on the side away from neighbours |
| `photo` | a Commons photo in a flat frame (rounded, with a thin paper border), fetched with the plugin's `fetch_commons.py` (run as a tool), so the licence check and `credits.md` stay as they are |

SVG: `skia.SVGDOM` renders Commons SVG files (flags, some icons) inside a node. They are recoloured
to the theme where the licence allows changes, which `fetch_commons.py` records.

### 4.4 Characters: rigs and poses

**The rig** is a 2D skeleton of 15 bones: hips → spine → chest → neck → head; shoulder → upper arm →
forearm → hand (x2); hip → thigh → shin → foot (x2). Each bone carries parts drawn in its own
frame, back to front, with the far arm and leg in the darker tone. The spike's rig (10 joints) is
the seed.

**The cast** is built from a `CharacterSpec` (body build, height, skin tone, hair style and colour,
facial hair, glasses, clothes by era and role: suit, sherwani, kurta, sari, salwar, overalls,
uniform, hoodie; headwear: top hat, cap, turban, topi). Presets are named per episode
(`cast.person("jamsetji", ...)`). The variety covers Indian, East and Southeast Asian, and Western
characters, treated alike under §2 rule 7.

**The face** has eyes (open, blink, look-at), brows (neutral, raised, angry, worried), a mouth
(neutral, smile, open, frown, talk-flap) and an optional blush or sweat drop. An expression is a
named set of these.

**Poses** are joint-angle sets: `idle`, `stand_proud`, `point` (aimed at a world target by two-bone
IK), `wave`, `cheer`, `shrug`, `think` (hand to chin), `facepalm`, `sit`, `type` (at a laptop),
`hold` (an object attached to the hand), `count_money`, `slump`, `run`, `handshake` (two
characters). Poses blend with eased interpolation over 0.2–0.4 s. Procedural layers run on top:
breathing, a blink every 2.5–4 s (seeded), a walk or run cycle driven by distance travelled (so the
feet never slide), and a talk-flap.

**Acting** is a list of word-timed actions: `act([(t, "walk_to", x), (t, "pose", "think"),
(t, "look_at", "chart"), (t, "hold", icons.MoneyBag())])`. An action that would overlap another
raises an error when the scene is built, not a broken frame later.

### 4.5 Transitions

| Name | What | Typical use |
| --- | --- | --- |
| `cut` | hard cut on a word | within a section, between beats |
| `iris` | circle wipe from a point (the spike's) | into a detail ("inside the mill") |
| `push` | the new world slides in, the old one out | the next chapter of the same story |
| `whip` | a fast camera move across the plane with 4–8 sub-frame motion blur | travel in space or time |
| `zoom_through` | the camera zooms into an object (a window, a phone screen) that becomes the next world | a change of scale |
| `morph` | one shape becomes another (a coin into a bar, a map into a chart): paths matched by `fx/morph.py` | match cuts |
| `paper` | a flat colour sheet sweeps across with the theme's accent edge | section breaks and the chapter titles |

Each transition is a node with `t0`, `t1`, and the two worlds it composites. The spike's iris cost
about 1 extra ms a frame (two scenes drawn, one clipped).

### 4.6 Charts and number animations

Every chart takes its data as `[(label, value, source_id), ...]`. `pipeline.sources` already demands
a source for every number in `script.json`. The chart nodes register their values, and `texts`
(§7.1) exports them, so a chart number with no source fails Gate 1's sources check like any other
number.

- `BarChart` (vertical and horizontal, grouped, a highlighted bar, bars growing one after another
  on cue words, value labels counting with the bar: the spike's), `LineChart` (the line draws on,
  with a travelling dot and an event marker), `AreaChart`, `Donut` (segments sweep on),
  `Waffle` (100 squares: "1 in 4"), `Versus` (two columns, a vs badge), `Timeline` (years along a
  draw-on line), `Ladder` (ranked list climbing), `ShareBar` (one bar split by share), and `Table`
  (rows reveal).
- `Stat` and `Counter`: big numbers that count, with formatters: `inr` (₹4,200 crore, ₹1.2 lakh
  crore), `inr_grouped` (₹42,00,00,000, the Indian grouping), `usd`, `pct`, `x` (3.4x), plus
  compact forms (₹4.2K cr). The count eases out and lands exactly on the source value on the cue
  word.
- Axis rules: bars start at zero (no truncated axis, enforced: a bar chart with a non-zero
  baseline raises an error unless `broken_axis=True` is declared, and then a visible break is
  drawn). Every chart carries a source tag in the HUD (`Source: S3 · Annual report FY24`).

### 4.7 Text and fonts

- Roles: `display` (titles, big numbers), `label` (chart labels, names), `body` (rare),
  `mono` (recreated screens and terminals). Fonts are OFL files kept in the pack
  (`packs/styles/motion2d/fonts/`) and copied into `film/fonts/` by `prepare`. The candidates are
  Poppins (Indian Type Foundry: Latin and Devanagari) for display and label, and JetBrains Mono
  for mono. The rupee sign and Devanagari coverage are confirmed with `filmcheck glyphs` in phase 2
  before anything depends on them. If a candidate misses `₹`, it is replaced, not patched.
- The spike found that Avenir Next, Futura and Gill Sans on this Mac have **no** `₹`, while
  Helvetica Neue, Bebas Neue and Kohinoor Devanagari do. That is why fonts are files in the pack,
  never names resolved by the system.
- Text never falls back silently. `text.py` resolves each string against its role's typeface, and
  a missing glyph raises an error when the scene is built, naming the string and the character.

### 4.8 The camera

`film.shot(t, x, y, zoom, rot=0, ease="in_out", hold=None)`, the same shape as the documentary
engine's `film.shot`, so agents already know it. Keys interpolate on an eased spline. On top:

- **Parallax:** each world layer has a depth (`0.6` far skyline, `1.0` the stage, `1.15`
  foreground props), applied to the camera's offset only.
- **Settled detection:** `film.screen_speed(t)` in screen pixels per frame, the measure
  `filmcheck frames` already uses (`SETTLED_SPEED`) to skip moments mid-move.
- **Motion blur** only during `whip` (sub-frames), never on holds.
- **Rules (linted when the film is built):** a take opens on a settled camera, and no two shots
  are less than 0.4 s apart. A zoom stays within 0.7–1.6 of the world's design scale, so line
  weights and type stay legible.

## 5. The style-pack interface (profiles spec §4.3)

`packs/styles/motion2d/pack.toml`:

```toml
status = "experimental"
engine = "engine.py:Motion2DEngine"
reference_doc = "motion2d/README.md"        # what the agent reads before writing scene.py
portrait = "templates/motion2d/portrait.py"
python = "motion2d_python"                  # config key of the interpreter
```

`engine.py` is a thin adapter. Each method runs `motion2d/cli.py` in the motion2d interpreter as a
subprocess, the same way `pipeline.film` runs the plugin today. So the pipeline venv never imports
skia, and every step can be bounded by the overnight run's timeouts.

| Method | motion2d does | Writes |
| --- | --- | --- |
| `scaffold(project, title)` | copies `templates/motion2d/` into `film/`: `scene.py` (both layouts), `script.json` symlink as yt-week does today, `theme.toml`, empty `credits.md` | `film/` |
| `prepare(project)` | copies the pack's fonts into `film/fonts/`, fetches and frames Commons photos and SVGs listed in `photos.json` (through `fetch_commons.py`), pre-renders static vector art into cached `skia.Picture`s, builds the film once and runs the build-time lints (§4.4, §4.6, §4.7, §4.8) | `film/fonts/`, `film/assets/prep/`, `film/build.json` |
| `probe(project, times, size)` | one PNG per time, in milliseconds each | `film/out/probe/tNNNN.NN.png` (the plugin's naming, so the evals' `--stills film/out/probe` path works unchanged) |
| `strip(project, t0, t1, n, size)` | contact sheet of n frames, 4 columns (the plugin's layout) | `film/out/probe/strip_*.jpg` |
| `render(project, out, size, t0=None, t1=None, audio=None)` | chunked parallel render: k workers, each a contiguous frame range piped into its own ffmpeg, joined losslessly, then muxed. k from memory (§8). Portrait when height > width (§6) | `out` |
| `captions(project, out, srt_only=False)` | runs the plugin's `burn_captions.py` unchanged (styles, SRT, the bottom-26% band). It reads `film/fonts/`, which `prepare` filled, so `filmcheck fonts`/`glyphs` cover it exactly as today | `out` |
| `items_at(project, t, size)` | `[{id, kind, text, rect: (l, t, r, b) in screen px, z, role}]` for every visible item, from the same node tree the renderer draws. Backdrops (`role="backdrop"`) are flagged so `frames` skips them | JSON on stdout |

**One gap in the interface.** The overnight plan runs `render.py --cues` → `build_sfx.py` →
`mix_soundtrack.py` before the render. §4.3 of the profiles spec has no `cues` method. motion2d
can write `film/sfx_cues.json` in the plugin's format (`{"duration", "cues": [{"type", "t",
"gain"}], "room_tone"}`, using the plugin's sound names: `pop`, `whoosh`, `slide`, `tick`,
`ticks`, `click`, `stamp`, `impact`, `riser`, `shimmer`, `drop`, `marker`, `pencil`). Each item
kind declares its cue (a `pop` entrance cues `pop`, a counter cues `ticks`, a whip cues `whoosh`),
and the plugin's `build_sfx.py` and `mix_soundtrack.py` then run unchanged. The profiles spec says
any change to the engine interface is "ask first". **Proposed:** add an eighth method,
`cues(project)`, to §4.3 (the documentary engine maps it to `render.py --cues`). The alternative
is folding it into `prepare`. See §13 Q1.

Unit tests drive every method through the adapter on `templates/motion2d/` at 320x180, as
`tests/test_e2e_*` do for the documentary template today.

## 6. Native 9:16 for Shorts

A Short is not a crop. The W50 lesson was that both letterboxing and naive native rendering
failed. The 16:9 world is wider than a phone frame, so items clip at the sides.

1. **Layouts are explicit.** `film.layout` is `"landscape"` or `"portrait"`, set from the render
   size (height > width), passed into `build_film(doc)` (`doc.layout`) rather than sniffed from
   `argv` as the documentary template must do. Every world declares how it adapts:
   - `stack` (the default for clusters): side-by-side groups become one centred column, top to
     bottom, in reading order. The library's layout helpers (`Row`, `Column`, `Grid`) switch
     direction by layout. Charts switch orientation (vertical bars become horizontal bars, a
     line chart's x axis is compressed and labels move above).
   - `reframe`: the world stays, and the portrait camera gets its own `shot`s (zoom about 1.6–1.9,
     so one character and one prop fill the width).
   - `custom`: the scene author writes a portrait branch.
2. **Portrait camera keys** come from the landscape ones by default (the same targets, a zoom set so
   the hero's bounds fill 86% of the width), and the author can override any of them. A Short starts
   on a settled camera: a key is added 0.3 s before each span's `t0`.
3. **Safe zones for Shorts:** the top 14% (the channel name and title overlay), the bottom 30% (the
   caption band plus YouTube's controls and description), and the right 12% (the like and comment
   buttons) are kept free of heroes and numbers. `items_at` reports every item, and the portrait
   lint fails a hero or number inside a safe zone while the camera is settled.
4. **The landscape film must not change.** The test builds the film at 1920x1080 before and after a
   portrait branch is added, and compares the camera keys, the item count and a hash of five
   probe frames.
5. `pipeline/shorts/render.py` already renders natively (`MODE = "native"`); for a motion2d episode it
   calls `engine.render(..., size="1080x1920", t0, t1)` instead of the plugin's `render.py`. The
   hook-card overlay stays.

### 6.1 The blueprint theme and the Shorts text kit (added 2026-12-08, owner's yes)

Reference: the @explainaryy Short "What Happens When a Train Travels at 320 km/h?" (150 s, 9:16),
analysed on 2026-12-08. Its flat diagram scenes and its on-screen text system are in motion2d's
reach and are adopted. Its low-poly 3D scenes are not: they need a 3D renderer, which v1 leaves
out (§1).

**The `blueprint` theme.** A dark navy ground with a faint grid (an optional backdrop node,
`Grid(spacing, alpha)`, drawn in screen-stable world units), paper-white line art, and three
signal colours with fixed meanings: lime = good, the fix, the answer; red = bad, danger, the
problem; amber = neutral, a measure. The roles map as `good` = lime, `bad` = red, `accent` = amber,
so library charts keep their meaning. Glow is allowed only as one soft halo around a signal-coloured
stroke (a blurred copy under it), never on text and never a gradient fill (§2 rule 1 holds).

**The Shorts text kit** (`motion2d/lib/kit.py`), HUD nodes in the portrait design frame:
- `SectionTag("THE TRACK")`: top left, mono font, small, with a dot in `good`. It changes at each
  section (world), so it is the chapter marker.
- `StatusTag("STONES", "FLYING", tone="bad")`: top right, a tiny mono label over a status word in
  the tone's colour. It changes on a beat, and its change is a cue (`tick`).
- `Headline`: the narration, cut into phrases of 2–7 words, two lines at most, white with one
  keyword per phrase in a tone colour, big bold sans (display role, at least 6% of frame height).
  Each phrase appears on its first spoken word (doc.W) and is replaced, not faded, by the next.
  A sentence split across shots carries ellipses at the break ("…the stones under the track…",
  "…fly up…"). The phrases and keywords come from a `headlines` list in the scene, checked
  against `timing.json` so every phrase is words the narrator actually says.
- `Pill("500 KM", tone)`: the in-diagram label, mono font in a dark rounded pill with a tone dot.
- The handle watermark sits bottom centre inside the caption-free band YouTube's UI leaves.

**Placement and captions.** The section and status tags sit in the top 14% (they are not heroes
or numbers, so the safe-zone rule in item 3 allows them); the headline sits from 15% to 30% of the
height. In a kit Short the headline IS the caption, so `captions()` burns no bottom captions for
it (it writes the SRT only), and `glyphs` still covers every phrase through `texts`. The bottom 30%
stays free, as item 3 requires.

**Checks.** A lint fails: a phrase longer than 7 words or over two lines at the design size; a
phrase on screen for less than 0.8 s; a tone colour used against its meaning on a sourced number
(a fall shown in `good`); more than one coloured keyword in a phrase.

## 7. The existing checks and evals on motion2d

### 7.1 `pipeline.filmcheck`

| Check | Today (documentary) | For motion2d |
| --- | --- | --- |
| `fonts` | `export_fonts.py`: copies the scene's patched font roles into `film/fonts/` for the captions | `prepare` already copies the pack's fonts into `film/fonts/`. `filmcheck fonts` calls the engine's `prepare` font step (or verifies that the copied files match the pack's), so the captions draw with the same files the scene draws with |
| `glyphs` | `check_glyphs.py`: captions, the `script.json` strings and the scene's string *literals* (AST) against each role's font | **stronger:** motion2d has a `texts` command that builds the film and returns every string the film will draw (literals *and* runtime strings: counter values at every landing, formatted currency, chart labels), each with its role. `check_glyphs` uses that list for motion2d. The AST pass would miss `f"₹{v:,}"`; this one does not |
| `frames` | (built, profiles follow-up) every style: `engine.items_at` for all sampled moments in one call, judged in `pipeline.filmcheck`; documentary's is `tools/film/items_at.py` | calls `engine.items_at` at each `--step` inside the spans of `meta/shorts.json`, skips unsettled moments with `screen_speed`, and applies the same `pipeline.filmcheck.clipped()` rule (4% tolerance, 15% minimum visible). Plus the Shorts safe-zone rule of §6.3 |

`pipeline/filmcheck.py` dispatches on `profile.style`. The pure-Python geometry and text functions it
already has are reused, not copied.

Two new motion2d-only checks, in the same command and with the same exit codes:

- `filmcheck idle`: any stretch of more than 4 s, while the voice runs, in which no item enters,
  exits or animates and the camera is still (§2 rule 5).
- `filmcheck safe`: heroes and numbers in the caption band (16:9) or in the Shorts safe zones
  (9:16) while the camera is settled.

### 7.2 Quality evals (branch `feat/quality-evals`)

- **facts** and **audio** are style-independent and apply unchanged.
- **visuals** applies with a **style-specific calibration**. Its current thresholds were fitted to
  the documentary W50 set, where the approved take was dense photo texture and the rejected one
  was bare cards on a flat board. A good flat-illustration frame has large flat areas by design,
  so `emptiness` and `detail` would mark good motion2d frames down. Changes:
  1. `visuals.score()` takes a `profile` argument. Thresholds and weights move into the style pack
     (`packs/styles/<name>/evals.toml`). The documentary values are today's, so its scores do not
     move (a regression test pins them).
  2. For motion2d, `detail` is replaced with **coverage**: the share of the frame covered by item
     rectangles from `items_at`, excluding backdrops (target 35–75%: too little is sparse, too much
     is clutter). This uses geometry, not texture.
  3. `text_px`, `contrast`, `glyph_boxes` and `dead_band` apply unchanged (they are exactly what a
     flat style must get right).
  4. The model rubric (`VISUAL_RUBRIC`) gets a motion2d variant, scored 1–5: is the hero obvious,
     does the frame show what the line says, is the character's pose readable, is the chart honest,
     does it match STYLE.md.
- **Calibration set** for motion2d, built in phase 5 as the owner reviews the reference episode:
  every still the owner rejects or approves at the look gate goes into
  `reports/evals/labelled/` with its label, as W50's did. Until calibration says "separates"
  (AUC ≥ 0.8 on that set), the motion2d visual score is shown, and never quoted as a reason to ship.
- **New eval, `motion`** (motion2d only): from the film's build, it measures the number of visual
  events per minute, the longest idle stretch, and the share of narration words that have an event
  within ±0.25 s (that is, hits landing on the word). It is reported only and calibrated like the
  rest.

## 8. Render performance on the M2 Pro (16 GB)

**Measured** (spike, §3.3): 2.9 ms/frame of drawing at 1080p and 5.0 ms at 1440p for a scene of about
60 shapes, a rig and a chart; with encoding, 10 s of film in 2.1 s on 4 workers at 1080p.

**Planned for**: a real motion2d frame is busier: a full illustrated world, 2–5 characters, a crowd,
parallax and a transition. Budget: **≤ 40 ms/frame at 2560x1440 at the 95th percentile**, about 8x
the spike.

**Projection for a 10-minute episode** at 2560x1440, 30 fps (18,000 frames), 5 workers: drawing at
18,000 × 40 ms ÷ 5 ≈ **2.4 min**. Encoding (x264 medium at 1440p, about 25–35 fps per encoder with
2 threads) ≈ 18,000 ÷ (5 × 30) ≈ **2 min**. Captions burn, the same as today. Target: **the full
episode in under 15 minutes, captions included**, against several hours for the documentary
engine at 1440p. Shorts: under 1 minute each.

**Memory:** about 0.7 GB per worker plus its encoder at 1440p (spike: about 2.9 GB for 4). Worker
count = min(cores − 1, 60% of RAM ÷ per-worker), the formula `render.py` uses, capped at 6, which
leaves headroom for the owner using the machine.

**How the budget is kept:**
- `bounds()` on every node; anything off screen is skipped (the plugin's lesson).
- Static subtrees (a skyline, a street, a map) are recorded once into a `skia.Picture` and replayed;
  they are rasterised to an image only when far away and small.
- No per-frame allocation of paths for static art; tracks are evaluated, not rebuilt.
- `motion2d/cli.py bench --project film` times every 10th frame and names the slowest nodes. A frame
  over budget is a build warning, and `doctor` shows the last bench.
- 1440p is the default size for motion2d (flat edges and type benefit most from YouTube's 1440p
  encode, and it is cheap here). The overnight run takes the size from the pack.

## 9. How "good enough to ship" is judged

A layered decision. Each layer can stop a take; only the owner can pass the last one.

1. **Hard checks (code, must pass):** build-time lints (§4.4, §4.6–4.8), `filmcheck fonts`,
   `glyphs`, `frames`, `idle` and `safe` exit 0; `pipeline.sources` passes with the chart values
   included; the shuffled-frame determinism test passes on the episode's own `scene.py`.
2. **The look-at-it loop (the agent, every take):** one probe per narration line at 1280x720, a
   strip on every transition and whip, and the portrait probes of every Short at 540x960. The agent
   looks at each still against the motion2d checklist in `AGENTS.md` (added in phase 4): is the
   hero obvious within one second? Is the pose readable as the action the line says? Is every
   number legible on a phone and sourced? Does anything overlap or clip? Is anything in the caption
   band or a Shorts safe zone? Does the frame look like STYLE.md (palette, shadows, one typeface)?
   Is anything drawn that implies a real event or likeness it should not? Fix, re-probe, look again.
3. **Scores (advisory until calibrated):** `pipeline.evals` facts, audio, visuals (motion2d
   calibration) and motion, recorded in `reports/evals.json`. A score below the reference
   episode's is flagged at Gate 2 with the stills that pulled it down.
4. **Side-by-side review (the owner, reference episode and the first three after it):** six stills
   from the episode next to six frames from the reference videos (§1), kept privately for review and
   never published. The owner scores six dimensions 1–5: clarity of the hero, character
   appeal, motion and pacing, chart clarity, polish (no jaggies, no clipping, consistent type), and
   "would I click play on this?". The reference episode needs no score below 3 and an average of
   4 or more. Those scores go in `packs/styles/motion2d/reference/scores.json`, and later changes
   to the pack must not lower the evals on the reference episode (profiles spec §7).
5. **The gates, in the owner's own words.** Gate 2 (the scene, from the look-test stills and the
   first-30-seconds draft) and Gate 3 (the final film and Shorts). Gate 3 refuses the episode
   while the pack is `experimental`; once the reference episode has passed, the owner may promote
   the pack.

After launch, retention and CTR of motion2d episodes against documentary ones are reported by the
existing retention job. That is a signal for the owner, not a gate.

## 10. Testing

- **Unit (pipeline venv, no skia):** the adapter's command building, `filmcheck` dispatch, the
  safe-zone and idle rules on synthetic `items_at` output, the evals' profile-specific thresholds,
  and the formatters (`inr`, `inr_grouped`, compact forms; `₹1,00,000` grouping edge cases).
- **Unit (motion2d interpreter):** tracks and easing (endpoints exact, monotone where promised);
  every node kind's `bounds()` against its drawn pixels (rendered alone, the bounds contain every
  non-transparent pixel, within 2 px); pose blending, IK reach and feet that do not slide (foot
  speed is zero in stance); chart values landing exactly on cue; the zero-baseline rule; missing
  glyph errors; portrait stacking.
- **Determinism:** 30 frames rendered in shuffled order equal the frames rendered in order,
  byte for byte; two workers produce identical chunks for the same range.
- **Golden stills:** the template's 8 probe stills at 640x360 compared with stored PNGs (mean
  absolute difference below 1.0). An intended change updates them in the same commit.
- **End-to-end (deselected by default, like the others):** scaffold → prepare → probe → render
  (320x180) → captions → `filmcheck` all → `pipeline.evals --only visuals`, on the template.
- **Performance:** `bench` on the template; fails when the 95th percentile exceeds 2x the
  stored baseline.

## 11. Phases

Each phase is its own branch and PR off the previous, ends with its tests passing, and is reviewed
before the next starts. The profiles spec's phase 1 (the profile scaffold and `packs/`) must land
first, or phase 4 here carries the minimum of it (the `style` key and the pack loader) and nothing
else.

1. **Core.** `motion2d/core`: time, tracks, nodes, the camera, the renderer, chunked render,
   `probe`, `strip`, `items_at`, `texts`, `cues`, `bench`. Exit: the spike's scene, rewritten on
   the core, renders identically, plus the determinism and bounds tests.
2. **Library, part 1.** Theme, shapes, text and fonts (the pack fonts checked for `₹`), numbers,
   charts, icons (the first 30), maps, Commons photo frames. Exit: a 60-second template explainer
   (no characters) that passes every check, and its stills reviewed by the owner (look only, not
   a gate).
3. **Characters.** The rig, parts, the cast builder, faces, the pose library, IK, walk and acting.
   Exit: a "cast sheet" film (eight characters, every pose) reviewed by the owner. This is the
   phase where the look is won or lost, so it gets the owner's eye before anything else depends
   on it.
4. **Integration.** Transitions, morph, portrait layouts and safe zones, the `blueprint` theme and
   the Shorts text kit (§6.1, with a 60-90 s kit Short template rebuilt from the explainer's
   material), the pack and adapter,
   `filmcheck` dispatch and the `idle`/`safe` checks, the overnight plan and Shorts calling the
   engine, `cues` (per the owner's answer to §13 Q1), `doctor`, the `AGENTS.md` and yt-week
   sections. Exit: the end-to-end test, and a documentary episode rebuilt with an identical plan
   (the default does not move).
5. **Reference episode and calibration.** One business, en-IN, motion2d episode through all three
   gates; the motion2d calibration set from the owner's look-gate verdicts; `reference/scores.json`.
   Exit: the owner's approval at Gate 3 on the episode, then the owner decides on promotion.

## 12. Boundaries

- **Always:** every frame a pure function of t; every number on screen sourced; fonts from files in
  the pack; the landscape film unchanged by a portrait branch; recreations tagged; the plugin
  only run, never edited.
- **Ask first:** adding `cues` (or any method) to the engine interface; a new dependency or
  interpreter; promoting the pack; using any third-party art set or font not on OFL/public-domain
  terms; drawing a living person.
- **Never:** AI images; real logos; a likeness or a caricature of ethnicity; a truncated chart axis
  without a visible break; an upload that is not private; printing or committing a key; treating a
  gate as passed without the owner's words.

## 13. Open questions for the owner

1. **The `cues` method.** Add `cues(project)` as an eighth method of the style interface (the
   documentary engine maps it to `render.py --cues`), or fold it into `prepare`? The recommendation
   is to add it: it is explicit, and the overnight plan reads it like the other steps.
   **Decided: fold it into `prepare`; the interface stays at 7 methods.**
   - motion2d's `prepare` writes `film/sfx_cues.json`; the `cues` CLI command stays as a
     convenience.
   - The documentary engine's `prepare` runs `prep_assets.py`, then `render.py --cues`.
   - genvideo does the same (genvideo spec §12 item 4).

   (Owner decision, 2026-12-08: "Yes, record all three".)
2. **Rupee formatting.** On screen: `₹4,200 crore` (recommended for an international English
   audience), or Indian grouping `₹42,00,00,000` where the exact figure matters? Both will exist.
   Which is the default?
3. **Reference episode topic.** A founder story fits the format best (the 7.4x outliers were founder
   and empire stories). A candidate list comes at the next Monday planning; which story would you
   like to see first in this style?
4. **Look target.** Of the four reference videos, which one is closest to the look you want? The
   theme and STYLE.md are tuned to that one first.
5. **Characters of real people.** Is drawing living founders (labelled, no likeness, §2 rule 7)
   acceptable, or only historical figures in v1?
6. **Blender.** It is free at any scale and could add hand-drawn Grease Pencil strokes or 3D props
   later. It is not needed for v1's flat look, and costs more per frame and per worker here. Spike
   it as a v2 add-on, or drop it?
7. **Render size.** 2560x1440 for motion2d (recommended, §8), while documentary stays at 1920x1080?
