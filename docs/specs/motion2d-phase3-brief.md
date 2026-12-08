# motion2d phase 3: characters (hand-over brief for an outside agent)

You are building phase 3 of motion2d, a 2D motion-graphics render engine written in Python on
skia-python. Phases 1 and 2 are done. Your work will be reviewed line by line before it is
accepted, so follow the rules here exactly and say plainly where you could not.

Read first, in this order:
1. `docs/specs/2026-12-08-motion2d-engine-spec.md`: §2 (the look rules), §4.2 (time and nodes),
   §4.4 (characters: this phase), §10 (testing), §12 (boundaries).
2. `motion2d/core/node.py` (the Node API), `motion2d/lib/shapes.py` and `motion2d/lib/icons.py`
   (how library items are written), `templates/motion2d/scene.py` (the spike's Founder rig: the
   seed for yours).

## Where to work

- Folder: `/Users/abhishekkumar/work/projects/yt-pipeline/youtube-agent-skill-motion2d-chars`
  (its own git worktree, already on branch `feat/motion2d-chars`, cut from `feat/motion2d-library`).
- Work and commit only on `feat/motion2d-chars`. Do not push, merge, rebase, reset, stash or switch
  branches. Do not touch any other folder or worktree.
- Python for drawing, the CLI and probes: `~/claude-folder/.venv-cinematic/bin/python` (skia-python
  144.1, numpy, Pillow; no pytest). Python for tests: `~/.venvs/yt-pipeline/bin/python -m pytest`.
- Do not install packages or add dependencies. Do not edit anything under `~/.claude/plugins`.

## What to build

A new package `motion2d/chars/`, suggested layout:

| File | Contents |
| --- | --- |
| `rig.py` | The 15-bone skeleton (hips → spine → chest → neck → head; shoulder → upper arm → forearm → hand ×2; hip → thigh → shin → foot ×2), forward kinematics, the far arm and leg in the darker tone |
| `parts.py` | Body parts drawn in each bone's frame as `skia.Path`s: torsos by build, limbs, hands, feet, clothes (suit, sherwani, kurta, sari, salwar, overalls, uniform, hoodie), hair styles, facial hair, glasses, headwear (top hat, cap, turban, topi) |
| `face.py` | Eyes (open, blink, look-at), brows (neutral, raised, angry, worried), mouth (neutral, smile, open, frown, talk-flap), optional blush or sweat; named expressions |
| `cast.py` | `CharacterSpec` (build, height, skin tone index, hair style and colour, facial hair, glasses, clothes by era and role, headwear) and `Cast.person(name, ...)` presets |
| `poses.py` | Joint-angle sets: idle, stand_proud, point, wave, cheer, shrug, think, facepalm, sit, type, hold, count_money, slump, run, handshake (two characters); eased blending over 0.2–0.4 s |
| `ik.py` | Two-bone IK for `point` (aim at a world target) and `hold` |
| `acting.py` | `Character(Node)` with `act([(t, "walk_to", x), (t, "pose", "think"), (t, "look_at", target), (t, "hold", node), (t, "say", t_end)])`; procedural breathing, a seeded blink every 2.5–4 s, a walk/run cycle driven by distance travelled (feet never slide), talk-flap. Overlapping actions raise a clear error when the scene is built |

And a template film `templates/motion2d_cast/` (`scene.py` + `audio/timing.json`): the **cast
sheet**: eight characters of varied build, skin, age, era and clothes, each shown in every pose and
expression, a walk across the frame, a point at a target, a handshake, and talking. About 60–90 s.

## Rules you must keep (the reviewer checks every one)

1. **Every frame is a pure function of t.** No state carried between frames, no `random` module,
   no time-of-day. Randomness comes only from `motion2d.core.node.rand(*keys)`. `selfcheck` proves
   it by rendering frames out of order.
2. **Bounds hold.** Every node that draws returns `bounds(t, ctx)` containing all its pixels, in
   local units. `selfcheck` draws each node alone and fails on any pixel outside.
3. **Colours only through theme roles** (`ink`, `paper`, `primary`, ..., `role_dark`,
   `role_light`; skin and hair from `ctx.theme.skin[i]` / `ctx.theme.hair[i]`). No literal colours
   in the library except where `theme.py` defines them. Shading is one darker tone, never a
   gradient on a character (spec §2 rule 1). One soft ground shadow under each standing character.
4. **Scale:** a person is 1000 world units tall (spec §4.3).
5. **No likenesses, no caricature** of features, skin or ethnicity (spec §2 rule 7). Indian, East and
   Southeast Asian and Western characters are drawn with the same care and the same proportions.
6. **No AI images, no downloaded art, no new fonts.** Everything is drawn in code.
7. **Do not change `motion2d/core` or `motion2d/lib`** unless you cannot avoid it. If you must, keep
   it minimal, keep every existing test passing, and list each change and why in your hand-back.
8. Never print or commit keys or secrets. Never upload anything.

## Tests

- `tests/motion2d/test_chars_pure.py`: pure-Python parts (pose blending, IK maths, action overlap
  errors) where they import without skia.
- `tests/motion2d/test_chars.py`: through the CLI, like `tests/motion2d/test_library.py` (copy the
  template to `tmp_path`, run `prepare`, then `selfcheck`, `lint`, `texts --check`, `cues`), plus:
  feet do not slide during a walk (a planted foot's world x stays within 2 units while planted); a
  point lands its hand within 5% of the target; blinks are deterministic; an overlapping action
  raises; every pose renders for every cast member.
- The whole suite must pass: `~/.venvs/yt-pipeline/bin/python -m pytest -q` (368 pass at hand-over).

## Useful commands (run in your worktree)

```
PY=~/claude-folder/.venv-cinematic/bin/python
$PY -m motion2d.cli prepare   --project templates/motion2d_cast
$PY -m motion2d.cli selfcheck --project templates/motion2d_cast
$PY -m motion2d.cli lint      --project templates/motion2d_cast
$PY -m motion2d.cli probe     --project templates/motion2d_cast --times 2,10,20 --size 1920x1080
$PY -m motion2d.cli bench     --project templates/motion2d_cast --size 2560x1440
```

Look at your own probe stills and fix what looks wrong before handing back. Keep the render cost in
budget: mean frame time at 2560x1440 should stay under 15 ms with eight characters on screen.

## Hand-back

When done, commit on `feat/motion2d-chars` and write `docs/specs/motion2d-phase3-handback.md`:
what you built, the commits, test results (paste the pytest summary line and the `selfcheck` /
`bench` output), a contact sheet of cast-sheet stills (`docs/specs/motion2d-spike/cast_sheet.jpg`),
any change outside `motion2d/chars/` and `templates/motion2d_cast/` with the reason, and what you
did not finish. Do not mark anything as approved: the reviewer and then the owner decide.
